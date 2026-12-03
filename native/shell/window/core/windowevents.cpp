// SPDX-License-Identifier: AGPL-3.0-or-later
#include "windowevents.h"

#include <QJsonArray>
#include <QDateTime>
#include <QJsonDocument>
#include <QThread>
#include <cstdio>

#include "desktopmodes.h"
#include "swayconn.h"
#include "windowops.h"

namespace TaosWin {

bool followWindows(const QString &socketPath, const std::function<void(const WindowEvent &)> &sink,
                   const std::function<bool()> &stop, QString *error, int pollMs, const std::function<void()> &tick) {
    SwayTransport tx(socketPath);
    SwayConnection ev;
    if (!ev.open(socketPath, error)) return false;
    QByteArray reply;
    const QByteArray subs = QJsonDocument(QJsonArray{QStringLiteral("window"), QStringLiteral("workspace"),
                                                     QStringLiteral("shutdown")}).toJson(QJsonDocument::Compact);
    if (!ev.request(Ipc::Subscribe, subs, &reply, error)) return false;
    Tree prev;
    WindowController c(&tx);
    if (!c.list(&prev, error)) return false;
    DesktopModes modes;
    Modes::read(Modes::path(), &modes);
    // desktop.json is polled with the event loop's timeout: a change made by any process becomes `mode` events.
    auto modeEvents = [&](const Tree &tree) {
        DesktopModes now;
        if (!Modes::read(Modes::path(), &now) || now == modes) return;
        QStringList names;
        for (const Workspace &w : tree.workspaces) names << w.name;
        for (const QString &k : modes.workspaces.keys() + now.workspaces.keys()) if (!names.contains(k)) names << k;
        for (const QString &n : std::as_const(names))
            if (modes.modeFor(n) != now.modeFor(n)) {
                WindowEvent e;
                e.kind = QStringLiteral("mode");
                e.workspace = n;
                e.mode = now.modeFor(n);
                sink(e);
            }
        modes = now;
    };
    while (!stop()) {
        quint32 type = 0;
        QByteArray payload;
        bool closed = false;
        if (!ev.next(&type, &payload, pollMs, &closed)) {
            if (closed) return true;
            modeEvents(prev);
            if (tick) tick();
            continue;
        }
        if (type == Ipc::EventShutdown) return true;
        // A client asked to be maximised or restored (carried compositor patch: a `window` event with that change). Sway
        // reports no size change for it, so it is taken from the raw events and handed on once the tree is read.
        QList<QPair<QString, int>> asked;
        auto noteRequest = [&](quint32 ty, const QByteArray &pl) {
            if (ty != Ipc::EventWindow || !pl.contains("_request")) return;
            const QJsonObject o = QJsonDocument::fromJson(pl).object();
            const QString change = o.value(QLatin1String("change")).toString();
            if (change == QLatin1String("maximize_request") || change == QLatin1String("unmaximize_request"))
                asked.append({change == QLatin1String("maximize_request") ? QStringLiteral("maximise-request") : QStringLiteral("restore-request"),
                              o.value(QLatin1String("container")).toObject().value(QLatin1String("id")).toInt()});
        };
        noteRequest(type, payload);
        // Take everything that is already waiting, then look once.
        while (ev.next(&type, &payload, 0, &closed)) {
            if (type == Ipc::EventShutdown) return true;
            noteRequest(type, payload);
        }
        Tree now;
        QString e;
        if (!c.list(&now, &e)) continue;
        for (const WindowEvent &w : diffWindows(prev, now)) sink(w);
        for (const auto &r : std::as_const(asked))
            if (const Window *w = now.find(r.second)) { WindowEvent e; e.kind = r.first; e.window = *w; sink(e); }
        prev = now;
        modeEvents(prev);
        if (tick) tick();
    }
    return true;
}

namespace {
// A window we placed, watched for a few seconds: toolkits restore their own size after the first map.
struct Watch {
    QRect applied;      // where we put it
    QRect seen;         // its rectangle at the last look
    qint64 until = 0;
    int fixes = 0;
};
constexpr int kWatchMs = 4500;
constexpr int kMaxFixes = 5;
}  // namespace

bool runModeDaemon(const QString &socketPath, const std::function<bool()> &stop, QString *error) {
    SwayTransport tx(socketPath);
    WindowController ctl(&tx);
    QMap<int, Watch> watching;
    QMap<int, QRect> fitted;   // maximised windows: the usable area they were last fitted to
    QMap<int, int> fitTries;
    qint64 lastFullCheck = 0;
    auto watch = [&](int id, const QRect &applied) {
        Watch w;
        w.applied = applied;
        w.seen = applied;
        w.until = QDateTime::currentMSecsSinceEpoch() + kWatchMs;
        watching.insert(id, w);
    };
    auto tick = [&] {
        const qint64 now = QDateTime::currentMSecsSinceEpoch();
        const bool fullDue = now - lastFullCheck >= 700;
        if (watching.isEmpty() && !fullDue) return;
        Tree t;
        if (!ctl.list(&t, nullptr)) return;
        for (auto it = watching.begin(); it != watching.end();) {
            const Window *w = t.find(it.key());
            // Only while it stays a floating window we placed: tiled, minimised or full screen ends the watch.
            if (!w || now > it->until || it->fixes >= kMaxFixes || !w->floating || w->minimised || w->fullscreen) { it = watching.erase(it); continue; }
            const Workspace *ws = t.workspace(w->workspace);
            if (w->floating && !w->minimised && !w->fullscreen && !w->fullSize && w->rect.isValid() && ws && ws->rect.isValid()
                && w->rect.size() != it->seen.size()) {
                // The client resized itself since we looked: its top left is where we put it for the old size.
                const QRect fix = refitSelfResized(ws->rect, w->rect, it->applied);
                it->seen = w->rect;
                if (fix != w->rect) {
                    tx.runCommand(Plans::sel(w->id) + QStringLiteral("resize set %1 %2").arg(fix.width()).arg(fix.height()), nullptr);
                    tx.runCommand(Plans::sel(w->id) + QStringLiteral("move absolute position %1 %2").arg(fix.x()).arg(fix.y()), nullptr);
                    it->applied = fix;
                    it->seen = fix;
                    ++it->fixes;
                }
            }
            ++it;
        }
        if (fullDue) {
            lastFullCheck = now;
            // A maximised window follows its workspace's usable area: the bar or the dock changed size, or the output did.
            for (auto it = fitted.begin(); it != fitted.end();) {
                const Window *w = t.find(it.key());
                if (!w || !w->fullSize) it = fitted.erase(it); else ++it;
            }
            for (const Window &w : t.windows) {
                if (!w.fullSize || !w.floating || w.fullscreen || w.minimised) continue;
                const Workspace *ws = t.workspace(w.workspace);
                if (!ws || !ws->rect.isValid()) continue;
                if (!fitted.contains(w.id)) { fitted.insert(w.id, ws->rect); fitTries.remove(w.id); }
                // Full size follows the usable area: it changed (bar or dock resized), or the window left it (the client
                // resized itself, or it was dragged). A client that cannot be that size is tried three times, not forever.
                const bool areaChanged = fitted.value(w.id) != ws->rect;
                const bool displaced = w.rect.x() != ws->rect.x() || w.rect.width() != ws->rect.width();
                if (!areaChanged && !displaced) { fitTries.remove(w.id); continue; }
                if (areaChanged) fitTries.remove(w.id);
                if (fitTries[w.id]++ >= 3) continue;
                fitted.insert(w.id, ws->rect);
                ctl.maximise(QString::number(w.id), nullptr);
            }
        }
    };
    return followWindows(socketPath, [&](const WindowEvent &e) {
        if (e.kind == QLatin1String("minimise") && !e.window.taosMinimised) {
            // Parked by someone else (set_minimized, a panel): add our marks from what we saw a moment ago.
            for (const QString &cmd : Plans::adoptMinimised(e.before, e.window, QDateTime::currentMSecsSinceEpoch()).commands)
                if (!tx.runCommand(cmd, nullptr)) break;
            return;
        }
        if (e.kind == QLatin1String("restore") && !e.window.marks.isEmpty()) {
            for (const QString &cmd : Plans::clearMinimiseMarks(e.window).commands)
                if (!tx.runCommand(cmd, nullptr)) break;
            return;
        }
        if (e.kind == QLatin1String("close")) {
            // Remember where the app's window was, so the next one opens there again (if it still fits).
            PlacementMemory mem;
            mem.read(PlacementMemory::path(), nullptr);
            if (mem.remember(e.window)) {
                QString err;
                if (!mem.write(PlacementMemory::path(), &err)) fprintf(stderr, "taos-window: %s\n", qPrintable(err));
            }
            return;
        }
        if (e.kind == QLatin1String("maximise-request") || e.kind == QLatin1String("restore-request")) {
            // The app's own button, a double click on its title bar, or "I was maximised" when it started. Only a floating
            // window: a tiled one already fills its place. Asking for what it already is does nothing.
            // (read again: a window that asked at map time was floated by the `new` handling a moment ago)
            Tree now;
            if (!ctl.list(&now, nullptr)) return;
            const Window *cur = now.find(e.window.id);
            if (!cur || !cur->floating || cur->minimised || cur->fullscreen) return;
            if (e.kind == QLatin1String("maximise-request")) { if (!cur->fullSize) ctl.maximise(QString::number(cur->id), nullptr); }
            else if (cur->fullSize) ctl.restore(QString::number(cur->id), nullptr);
            return;
        }
        if (e.kind != QLatin1String("new")) return;
        WindowController c(&tx);
        Tree t;
        if (!c.list(&t, nullptr)) return;
        const Window *w = t.find(e.window.id);
        DesktopModes modes;
        Modes::read(Modes::path(), &modes);
        if (!w) return;
        if (w->floating) {
            if (w->appId.startsWith(QLatin1String("my.taos.")) && modes.modeFor(w->workspace) == QLatin1String("tiling")) {
                tx.runCommand(Plans::sel(w->id) + QStringLiteral("floating disable"), nullptr);   // the rule floats them everywhere; this workspace tiles
                return;
            }
            // A window that opened floating (a taOS app sway floated at map time, or any app's own dialog or tool window)
            // keeps the size it asked for, within 90 % of the free area (bar and dock excluded), fully on screen,
            // where this app's last window was, else centred and cascaded.
            PlacementMemory mem;
            mem.read(PlacementMemory::path(), nullptr);
            const QRect placed = placeNewWindow(t, *w, modes, w->rect.size(), &mem);
            if (placed.isValid() && placed != w->rect) {
                tx.runCommand(Plans::sel(w->id) + QStringLiteral("resize set %1 %2").arg(placed.width()).arg(placed.height()), nullptr);
                tx.runCommand(Plans::sel(w->id) + QStringLiteral("move absolute position %1 %2").arg(placed.x()).arg(placed.y()), nullptr);
                c.settleGeometry(w->id, placed);
            }
            watch(w->id, placed.isValid() ? placed : w->rect);
            return;
        }
        const QRect want = newWindowGeometry(t, *w, modes);
        if (!want.isValid()) return;
        for (const QString &cmd : newWindowCommands(t, *w, modes))
            if (!tx.runCommand(cmd, nullptr)) return;
        c.settleGeometry(w->id, want);
        watch(w->id, want);
    }, stop, error, 150, tick);
}

}  // namespace TaosWin
