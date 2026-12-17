// SPDX-License-Identifier: AGPL-3.0-or-later
#include "desktopcli.h"
#include "desktopview.h"

#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>

#include "desktopipc.h"
#include "desktopitems.h"
#include "desktopmenu.h"
#include "fileops.h"
#include "iconsettings.h"

namespace {
const QStringList kCommands{
    QStringLiteral("list"), QStringLiteral("open"), QStringLiteral("arrange"), QStringLiteral("show"), QStringLiteral("hide"),
    QStringLiteral("toggle"), QStringLiteral("enable"), QStringLiteral("disable"), QStringLiteral("status"), QStringLiteral("get"),
    QStringLiteral("set"), QStringLiteral("rename"), QStringLiteral("trash"), QStringLiteral("new-folder"), QStringLiteral("menu"),
    QStringLiteral("run"), QStringLiteral("select"), QStringLiteral("menu-open"), QStringLiteral("rename-begin"), QStringLiteral("properties")};

QJsonObject itemJson(const DesktopItem &it, const IconSettings &s) {
    QJsonObject o{{QStringLiteral("key"), it.key}, {QStringLiteral("kind"), it.kind}, {QStringLiteral("name"), it.name},
                  {QStringLiteral("path"), it.path}, {QStringLiteral("description"), it.description}, {QStringLiteral("mime"), it.mime}};
    QJsonObject cells;
    for (auto o2 = s.positions.begin(); o2 != s.positions.end(); ++o2)
        if (o2.value().contains(it.key)) cells.insert(o2.key(), QJsonArray{o2.value().value(it.key).x(), o2.value().value(it.key).y()});
    if (!cells.isEmpty()) o.insert(QStringLiteral("cells"), cells);
    return o;
}

// Runs one menu row the way the UI would, explaining the command to use for the rows that need the screen.
int runRow(LiveIconSettings &live, const QString &id, const QStringList &items, QString *out, QString *err) {
    const QVector<DesktopItem> all = DesktopItems::scan(live.get());
    const DesktopMenu::Result r = DesktopMenu::run(id, items, all, &live);
    if (!r.ok) { *err = r.error + u'\n'; return 1; }
    if (r.ui.startsWith(u"rename:")) { *err = QStringLiteral("use: taos-desktop-icons rename <item> <new name> (or rename-begin <item> on screen)\n"); return 2; }
    if (r.ui.startsWith(u"properties:")) { *err = QStringLiteral("use: taos-desktop-icons list --json (or properties <item> on screen)\n"); return 2; }
    if (r.ui == u"copy" || r.ui == u"paste") { *err = QStringLiteral("the clipboard belongs to the screen: use the desktop's menu\n"); return 2; }
    if (!r.created.isEmpty()) *out += r.created + u'\n';
    return 0;
}

int screen(const QString &line, QString *out, QString *err) {
    QString reply;
    if (!DesktopIpc::send(line, &reply)) { *err = reply + u'\n'; return 1; }
    *out += reply + u'\n';
    return 0;
}
}  // namespace

bool DesktopCli::isCommand(const QString &word) { return kCommands.contains(word); }

QString DesktopCli::usage() {
    return QStringLiteral(
        "usage: taos-desktop-icons [run]                 the desktop (a shell component)\n"
        "       taos-desktop-icons list [--json]          what is on the desktop\n"
        "       taos-desktop-icons open <item>...         open items (by name, file name, key or path)\n"
        "       taos-desktop-icons arrange <name|kind|date|none>\n"
        "       taos-desktop-icons show | hide | toggle   the icons (the desktop still answers right-click)\n"
        "       taos-desktop-icons enable | disable       the whole desktop surface (the Overview desktop uses this)\n"
        "       taos-desktop-icons status                 settings and whether a desktop is running\n"
        "       taos-desktop-icons get [key] | set <key> <value>\n"
        "       taos-desktop-icons rename <item> <new name> | trash <item>... | new-folder [name]\n"
        "       taos-desktop-icons menu [item...] [--json] the menu rows; run <row-id> [item...] runs one\n"
        "       taos-desktop-icons select <item> | menu-open [item] | rename-begin <item> | properties <item>\n"
        "                                                 (on the running desktop)\n"
        "keys: enabled show iconSize (small|medium|large) sort (name|kind|date|none) keepArranged click (double|single)\n"
        "      start (top-right|top-left) labels (shadow|plate) showHome showTrash\n"
        "Settings: ~/.config/taos/desktop-icons.json; a running desktop follows changes at once.\n");
}

int DesktopCli::run(const QStringList &argsIn, QString *out, QString *err) {
    QStringList args = argsIn;
    const bool json = args.removeAll(QStringLiteral("--json")) > 0;
    const QString cmd = args.value(0);
    const QStringList rest = args.mid(1);
    LiveIconSettings live(QString(), false);
    auto set = [&](const std::function<void(IconSettings *)> &f) {
        QString e;
        if (!live.update(f, &e)) { *err = QStringLiteral("could not save the settings: ") + e + u'\n'; return 1; }
        return 0;
    };
    if (cmd == u"list") {
        const QVector<DesktopItem> items = DesktopItems::scan(live.get());
        if (json) {
            QJsonArray a;
            for (const DesktopItem &it : items) a << itemJson(it, live.get());
            *out += QString::fromUtf8(QJsonDocument(a).toJson(QJsonDocument::Indented));
        } else
            for (const DesktopItem &it : items) *out += QStringLiteral("%1\t%2\t%3\n").arg(it.kind, it.name, it.path);
        return 0;
    }
    if (cmd == u"open" || cmd == u"trash") {
        if (rest.isEmpty()) { *err = QStringLiteral("name at least one item\n"); return 2; }
        return runRow(live, cmd == u"open" ? QStringLiteral("file.open") : QStringLiteral("file.trash"), rest, out, err);
    }
    if (cmd == u"arrange") {
        if (rest.size() != 1) { *err = QStringLiteral("usage: arrange <name|kind|date|none>\n"); return 2; }
        return runRow(live, QStringLiteral("desktop.arrange:") + rest.first(), {}, out, err);
    }
    if (cmd == u"show" || cmd == u"hide" || cmd == u"toggle")
        return set([&](IconSettings *s) { s->show = cmd == u"toggle" ? !s->show : cmd == u"show"; });
    if (cmd == u"enable" || cmd == u"disable") return set([&](IconSettings *s) { s->enabled = cmd == u"enable"; });
    if (cmd == u"status") {
        QString reply, state;
        const bool running = DesktopIpc::send(QStringLiteral("ping"), &reply);
        if (running) DesktopIpc::send(QStringLiteral("state"), &state);
        const QString viewPath = DesktopViewFile::path();
        *out += QStringLiteral("enabled: %1\nshow: %2\nrunning: %3\nsettings: %4\ndesktop folder: %5\ndesktop view: %6 (%7)\n")
                    .arg(live.get().enabled ? u"true" : u"false", live.get().show ? u"true" : u"false",
                         running ? u"yes" : u"no", live.path(), DesktopItems::desktopDir(),
                         DesktopViewFile::read(viewPath), viewPath);
        if (running) *out += QStringLiteral("on screen: %1\n").arg(state);
        return 0;
    }
    if (cmd == u"get") {
        const QStringList keys = rest.isEmpty() ? IconSettingsFile::keys() : rest;
        for (const QString &k : keys) {
            bool ok = false;
            const QString v = IconSettingsFile::getKey(live.get(), k, &ok);
            if (!ok) { *err = QStringLiteral("unknown key '%1'\n").arg(k); return 2; }
            *out += rest.isEmpty() ? QStringLiteral("%1=%2\n").arg(k, v) : v + u'\n';
        }
        return 0;
    }
    if (cmd == u"set") {
        if (rest.size() != 2) { *err = QStringLiteral("usage: set <key> <value>\n"); return 2; }
        IconSettings probe = live.get();
        QString e;
        if (!IconSettingsFile::setKey(&probe, rest.at(0), rest.at(1), &e)) { *err = e + u'\n'; return 2; }
        return set([&](IconSettings *s) { IconSettingsFile::setKey(s, rest.at(0), rest.at(1)); });
    }
    if (cmd == u"rename") {
        if (rest.size() != 2) { *err = QStringLiteral("usage: rename <item> <new name>\n"); return 2; }
        const QVector<DesktopItem> items = DesktopItems::scan(live.get());
        const int i = DesktopItems::find(items, rest.at(0));
        if (i < 0) { *err = QStringLiteral("nothing on the desktop is called \"%1\"\n").arg(rest.at(0)); return 1; }
        if (items.at(i).kind == u"home" || items.at(i).kind == u"trash") { *err = items.at(i).name + QStringLiteral(" cannot be renamed\n"); return 1; }
        QString newPath, e;
        if (!FileOps::rename(items.at(i).path, rest.at(1), &newPath, &e)) { *err = e + u'\n'; return 1; }
        *out += newPath + u'\n';
        return 0;
    }
    if (cmd == u"new-folder") return runRow(live, QStringLiteral("desktop.new-folder") + (rest.isEmpty() ? QString() : u':' + rest.join(u' ')), {}, out, err);
    if (cmd == u"menu") {
        const QJsonArray rows = DesktopMenu::rows(DesktopItems::scan(live.get()), rest, live.get(), 0);
        if (json) { *out += QString::fromUtf8(QJsonDocument(rows).toJson(QJsonDocument::Indented)); return 0; }
        std::function<void(const QJsonArray &, int)> print = [&](const QJsonArray &a, int depth) {
            for (const QJsonValue &v : a) {
                const QJsonObject o = v.toObject();
                const QString pad(depth * 2, u' ');
                if (o.value(QStringLiteral("kind")).toString() == u"separator") { *out += pad + QStringLiteral("--\n"); continue; }
                *out += pad + o.value(QStringLiteral("id")).toString() + u'\t' + o.value(QStringLiteral("text")).toString();
                if (!o.value(QStringLiteral("enabled")).toBool(true)) *out += QStringLiteral("\t(unavailable: ") + o.value(QStringLiteral("reason")).toString() + u')';
                *out += u'\n';
                print(o.value(QStringLiteral("rows")).toArray(), depth + 1);
            }
        };
        print(rows, 0);
        return 0;
    }
    if (cmd == u"run") {
        if (rest.isEmpty()) { *err = QStringLiteral("usage: run <row-id> [item...]\n"); return 2; }
        return runRow(live, rest.first(), rest.mid(1), out, err);
    }
    // One item per call; its words may arrive unquoted ("rename-begin Project notes.md").
    if (cmd == u"select" || cmd == u"rename-begin" || cmd == u"properties") {
        if (rest.isEmpty()) { *err = QStringLiteral("usage: %1 <item>\n").arg(cmd); return 2; }
        return screen((cmd == u"rename-begin" ? QStringLiteral("rename") : cmd) + u' ' + rest.join(u' '), out, err);
    }
    if (cmd == u"menu-open") return screen(QStringLiteral("menu ") + (rest.isEmpty() ? QStringLiteral("-") : rest.join(u' ')), out, err);
    *err = usage();
    return 2;
}
