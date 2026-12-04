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
    QList<QPair<QString, int>> asked;   // client requests not yet handed on: kept when the tree cannot be read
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
        auto noteRequest = [&](quint32 ty, const QByteArray &pl) {
            if (ty != Ipc::EventWindow || !pl.contains("_request")) return;
            const QJsonObject o = QJsonDocument::fromJson(pl).object();
            const QString change = o.value(QLatin1String("change")).toString();
            if (change == QLatin1String("maximize_request") || change == QLatin1String("unmaximize_request")) {
                const int id = o.value(QLatin1String("container")).toObject().value(QLatin1String("id")).toInt();
                // A client that alternates the two quickly (a held button, a loop): only its last request counts, once.
                for (int i = asked.size() - 1; i >= 0; --i) if (asked.at(i).second == id) asked.removeAt(i);
                asked.append({change == QLatin1String("maximize_request") ? QStringLiteral("maximise-request") : QStringLiteral("restore-request"), id});
            }
        };
        noteRequest(type, payload);
        // Take everything that is already waiting, then look once.
        while (ev.next(&type, &payload, 0, &closed)) {
            if (type == Ipc::EventShutdown) return true;
            noteRequest(type, payload);
        }
        Tree now;
        QString e;
        if (!c.list(&now, &e)) continue;   // (the requests in `asked` wait for the next look)
        for (const WindowEvent &w : diffWindows(prev, now)) sink(w);
        for (const auto &r : std::as_const(asked))
            if (const Window *w = now.find(r.second)) { WindowEvent e; e.kind = r.first; e.window = *w; sink(e); }
        asked.clear();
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
    qint64 born = 0;
    int fixes = 0;
};
// A maximised window: the area it was fitted to, and how long it has not matched it.
struct FullState {
    QRect area;
    qint64 lastAct = 0;
    int off = 0;
};
constexpr int kWatchMs = 3000;
constexpr int kMaxFixes = 2;
constexpr int kFullPollMs = 700;
constexpr int kSettleMs = 2000;   // after we maximised a window: sway and the client need this long to agree

// The rectangle of a window in full size: the usable area, less the sway title bar on top when it has one (and a pixel or
// two of border).
bool fillsArea(const QRect &r, const QRect &area) {
    return r.isValid() && qAbs(r.x() - area.x()) <= 2 && qAbs(r.width() - area.width()) <= 4 && qAbs(r.bottom() - area.bottom()) <= 4
           && r.y() >= area.y() - 2 && r.y() - area.y() <= 80;
}
// The size of one: sway moves a floating window along when its workspace changes size, so after the usable area changed only
// the size says whether the window was full.
bool fillsSize(const QRect &r, const QRect &area) {
    return r.isValid() && qAbs(r.width() - area.width()) <= 4 && r.height() <= area.height() + 4 && area.height() - r.height() <= 80;
}
}  // namespace

bool runModeDaemon(const QString &socketPath, const std::function<bool()> &stop, QString *error) {
    SwayTransport tx(socketPath);
    WindowController ctl(&tx);
    QMap<int, Watch> watching;
    QMap<int, FullState> fulls;
    bool scanFull = true;      // look for maximised windows: on at start and whenever a window's state changes
    qint64 lastFullCheck = 0;
    auto watch = [&](int id, const QRect &applied) {
        Watch w;
        w.applied = applied;
        w.seen = applied;
        w.born = QDateTime::currentMSecsSinceEpoch();
        w.until = w.born + kWatchMs;
        watching.insert(id, w);
    };
    // A dialog (another window of the same process is open), a popup-like tool window and an X11 window are not watched: only
    // the main window of an app is the one that restores its own size.
    auto watchable = [](const Tree &t, const Window &w) {
        if (w.xwayland) return false;
        for (const Window &o : t.windows)
            if (o.id != w.id && !o.minimised && w.pid > 0 && o.pid == w.pid) return false;
        return true;
    };
    auto visible = [](const Tree &t, const Window &w) {   // a window on a workspace that is not shown is left alone until it is
        const Workspace *ws = t.workspace(w.workspace);
        return ws && ws->visible && ws->rect.isValid();
    };
    auto tick = [&] {
        const qint64 now = QDateTime::currentMSecsSinceEpoch();
        const bool fullDue = scanFull && now - lastFullCheck >= kFullPollMs;
        if (watching.isEmpty() && !fullDue) return;
        Tree t;
        if (!ctl.list(&t, nullptr)) return;   // sway could not be read just now: all the state stays for the next look
        for (auto it = watching.begin(); it != watching.end();) {
            const Window *w = t.find(it.key());
            // A window on a workspace that is not shown is not touched; its watch waits (for up to two minutes) until it is.
            if (w && w->floating && !visible(t, *w) && now - it->born < 120000) { it->until = now + kWatchMs; ++it; continue; }
            // Only while it stays a floating window we placed: tiled, minimised, full screen, maximised or an X11 window end it.
            if (!w || now > it->until || it->fixes >= kMaxFixes || !w->floating || w->minimised || w->fullscreen || w->fullSize || w->xwayland) {
                it = watching.erase(it);
                continue;
            }
            const Workspace *ws = t.workspace(w->workspace);
            if (w->rect.topLeft() != it->seen.topLeft() && w->rect.topLeft() != it->applied.topLeft()) {
                it = watching.erase(it);       // moved by a person or another tool: not a toolkit restoring its size
                continue;
            }
            if (w->rect.size() != it->seen.size()) {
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
            bool any = false;
            for (auto it = fulls.begin(); it != fulls.end();) {
                const Window *w = t.find(it.key());
                if (!w || !w->fullSize) it = fulls.erase(it); else ++it;
            }
            for (const Window &w : t.windows) {
                if (!w.fullSize || !w.floating || w.fullscreen || w.minimised || w.xwayland) continue;
                any = true;
                if (!visible(t, w)) continue;
                const QRect area = t.workspace(w.workspace)->rect;
                auto it = fulls.find(w.id);
                if (it == fulls.end()) { fulls.insert(w.id, FullState{area, now, 0}); continue; }
                const bool matches = fillsArea(w.rect, it->area);
                if (area != it->area) {
                    // The bar or the dock changed size (or the output): a window that was full follows; one that was not is left.
                    if (fillsSize(w.rect, it->area)) ctl.maximise(QString::number(w.id), nullptr);
                    else for (const QString &cmd : Plans::forgetFull(w).commands) tx.runCommand(cmd, nullptr);
                    it->area = area;
                    it->lastAct = now;
                    it->off = 0;
                } else if (matches) {
                    it->off = 0;
                } else if (now - it->lastAct >= kSettleMs && ++it->off >= 2) {
                    // Somebody moved or resized it on purpose (the person, the keyboard, a tool) or the app did: that is the
                    // end of maximised, not a reason to snap it back.
                    for (const QString &cmd : Plans::forgetFull(w).commands) tx.runCommand(cmd, nullptr);
                    fulls.erase(it);
                }
            }
            scanFull = any;   // nothing maximised: nothing to poll until a window's state changes
        }
    };
    return followWindows(socketPath, [&](const WindowEvent &e) {
        if (e.kind == QLatin1String("minimise") && !e.window.taosMinimised) {
            // Parked by someone else (set_minimized, a panel): add our marks from what we saw a moment ago.
            for (const QString &cmd : Plans::adoptMinimised(e.before, e.window, QDateTime::currentMSecsSinceEpoch()).commands)
                if (!tx.runCommand(cmd, nullptr)) break;
            return;
        }
        if (e.kind == QLatin1String("state")) scanFull = true;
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
            if (watchable(t, *w)) watch(w->id, placed.isValid() ? placed : w->rect);
            return;
        }
        const QRect want = newWindowGeometry(t, *w, modes);
        if (!want.isValid()) return;
        for (const QString &cmd : newWindowCommands(t, *w, modes))
            if (!tx.runCommand(cmd, nullptr)) return;
        c.settleGeometry(w->id, want);
        if (watchable(t, *w)) watch(w->id, want);
    }, stop, error, 150, tick);
}

}  // namespace TaosWin
