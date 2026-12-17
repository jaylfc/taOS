// SPDX-License-Identifier: AGPL-3.0-or-later
#include "desktopmenu.h"

#include <QFileInfo>
#include <QJsonObject>

#include "fileops.h"
#include "mimeapps.h"

namespace {
QJsonObject action(const QString &id, const QString &text, const QString &icon, const QString &shortcut = QString()) {
    QJsonObject o{{QStringLiteral("kind"), QStringLiteral("action")}, {QStringLiteral("id"), id}, {QStringLiteral("text"), text},
                  {QStringLiteral("icon"), icon}, {QStringLiteral("enabled"), true}};
    if (!shortcut.isEmpty()) o.insert(QStringLiteral("shortcut"), shortcut);
    return o;
}
QJsonObject separator() { return QJsonObject{{QStringLiteral("kind"), QStringLiteral("separator")}}; }
QJsonObject radio(const QString &id, const QString &text, bool checked) {
    return QJsonObject{{QStringLiteral("kind"), QStringLiteral("radio")}, {QStringLiteral("id"), id}, {QStringLiteral("text"), text},
                       {QStringLiteral("checked"), checked}, {QStringLiteral("enabled"), true}};
}
QJsonObject check(const QString &id, const QString &text, const QString &icon, bool checked) {
    return QJsonObject{{QStringLiteral("kind"), QStringLiteral("check")}, {QStringLiteral("id"), id}, {QStringLiteral("text"), text},
                       {QStringLiteral("icon"), icon}, {QStringLiteral("checked"), checked}, {QStringLiteral("style"), QStringLiteral("switch")},
                       {QStringLiteral("keepOpen"), true}, {QStringLiteral("enabled"), true}};
}
QJsonObject submenu(const QString &id, const QString &text, const QString &icon, const QJsonArray &rows, const QString &detail = QString()) {
    QJsonObject o{{QStringLiteral("kind"), QStringLiteral("submenu")}, {QStringLiteral("id"), id}, {QStringLiteral("text"), text},
                  {QStringLiteral("icon"), icon}, {QStringLiteral("rows"), rows}, {QStringLiteral("enabled"), !rows.isEmpty()}};
    if (!detail.isEmpty()) o.insert(QStringLiteral("detail"), detail);
    return o;
}
QJsonObject disabled(QJsonObject o, const QString &reason) {
    o.insert(QStringLiteral("enabled"), false);
    o.insert(QStringLiteral("reason"), reason);
    return o;
}
QJsonObject danger(QJsonObject o, bool confirm) {
    o.insert(QStringLiteral("danger"), true);
    if (confirm) o.insert(QStringLiteral("confirm"), QStringLiteral("inline"));
    return o;
}

QString sortName(const QString &s) {
    if (s == u"kind") return QObject::tr("Kind");
    if (s == u"date") return QObject::tr("Date modified");
    if (s == u"none") return QObject::tr("None");
    return QObject::tr("Name");
}
QString sizeName(const QString &s) {
    if (s == u"small") return QObject::tr("Small");
    if (s == u"large") return QObject::tr("Large");
    return QObject::tr("Medium");
}

QJsonArray backgroundRows(const IconSettings &s, int pasteCount) {
    QJsonArray r;
    r << action(QStringLiteral("desktop.new-folder"), QObject::tr("New folder"), QStringLiteral("folder-new"), QStringLiteral("Ctrl+Shift+N"));
    QJsonObject paste = action(QStringLiteral("desktop.paste"),
                               pasteCount > 1 ? QObject::tr("Paste %n items", nullptr, pasteCount) : QObject::tr("Paste"),
                               QStringLiteral("edit-paste"), QStringLiteral("Ctrl+V"));
    r << (pasteCount > 0 ? paste : disabled(paste, QObject::tr("The clipboard has no files")));
    r << separator();
    QJsonArray sort;
    for (const QString &k : {QStringLiteral("name"), QStringLiteral("kind"), QStringLiteral("date"), QStringLiteral("none")})
        sort << radio(QStringLiteral("desktop.arrange:") + k, sortName(k), s.sort == k);
    sort << separator() << check(QStringLiteral("desktop.keep-arranged"), QObject::tr("Keep arranged"), QString(), s.keepArranged);
    r << submenu(QStringLiteral("desktop.arrange"), QObject::tr("Arrange by"), QStringLiteral("view-sort-ascending"), sort, sortName(s.sort));
    QJsonArray sizes;
    for (const QString &k : {QStringLiteral("small"), QStringLiteral("medium"), QStringLiteral("large")})
        sizes << radio(QStringLiteral("desktop.icon-size:") + k, sizeName(k), s.iconSize == k);
    r << submenu(QStringLiteral("desktop.icon-size"), QObject::tr("Icon size"), QStringLiteral("view-grid"), sizes, sizeName(s.iconSize));
    r << check(QStringLiteral("desktop.show-icons"), QObject::tr("Show desktop icons"), QStringLiteral("view-reveal"), s.show);
    r << separator();
    r << action(QStringLiteral("desktop.wallpaper"), QObject::tr("Change wallpaper"), QStringLiteral("preferences-desktop-wallpaper"));
    r << action(QStringLiteral("desktop.display"), QObject::tr("Display settings"), QStringLiteral("preferences-desktop-display"));
    return r;
}

QJsonArray openWithRows(const DesktopItem &it) {
    QJsonArray r;
    for (const MimeApp &a : MimeApps::forType(it.mime)) {
        QJsonObject row = action(QStringLiteral("file.open-with:") + a.id, a.name, a.icon);
        if (a.isDefault) row.insert(QStringLiteral("detail"), QObject::tr("Default"));
        r << row;
        if (r.size() >= 12) break;
    }
    return r;
}

QJsonArray itemRows(const QVector<const DesktopItem *> &sel) {
    QJsonArray r;
    const DesktopItem &first = *sel.first();
    const int n = sel.size();
    if (n == 1 && first.kind == u"trash") {
        r << action(QStringLiteral("file.open"), QObject::tr("Open"), QStringLiteral("document-open"), QStringLiteral("Enter"));
        r << separator();
        QJsonObject empty = danger(action(QStringLiteral("trash.empty"), QObject::tr("Empty Trash"), QStringLiteral("user-trash")), true);
        r << (first.size > 0 ? empty : disabled(empty, QObject::tr("The Trash is already empty")));
        return r;
    }
    bool hasSpecial = false;
    for (const DesktopItem *i : sel) hasSpecial = hasSpecial || i->kind == u"home" || i->kind == u"trash";
    QJsonObject open = action(QStringLiteral("file.open"), n > 1 ? QObject::tr("Open %n items", nullptr, n) : QObject::tr("Open"),
                              QStringLiteral("document-open"), QStringLiteral("Enter"));
    // Opening is a file's real primary action, so it is the header row (rich-menu spec, section 5), with the app.
    if (n == 1) {
        open.insert(QStringLiteral("kind"), QStringLiteral("header"));
        if (first.kind == u"file") {
            const QVector<MimeApp> apps = MimeApps::forType(first.mime);
            if (!apps.isEmpty()) open.insert(QStringLiteral("detail"), apps.first().name);
        } else if (first.kind == u"launcher") open.insert(QStringLiteral("detail"), first.name);
    }
    r << open;
    if (n == 1 && first.kind == u"file") {
        const QJsonArray apps = openWithRows(first);
        r << (apps.isEmpty() ? disabled(submenu(QStringLiteral("file.open-with"), QObject::tr("Open with"), QStringLiteral("open-menu"), apps),
                                        QObject::tr("No app for this kind of file"))
                             : submenu(QStringLiteral("file.open-with"), QObject::tr("Open with"), QStringLiteral("open-menu"), apps));
    }
    r << separator();
    if (!hasSpecial) {
        if (n == 1) r << action(QStringLiteral("file.rename"), QObject::tr("Rename"), QStringLiteral("document-edit"), QStringLiteral("F2"));
        r << action(QStringLiteral("file.copy"), QObject::tr("Copy"), QStringLiteral("edit-copy"), QStringLiteral("Ctrl+C"));
        r << danger(action(QStringLiteral("file.trash"), n > 1 ? QObject::tr("Move %n items to Trash", nullptr, n) : QObject::tr("Move to Trash"),
                           QStringLiteral("user-trash"), QStringLiteral("Delete")), false);
        r << separator();
    }
    if (n == 1) r << action(QStringLiteral("file.properties"), QObject::tr("Properties"), QStringLiteral("document-properties"), QStringLiteral("Alt+Enter"));
    while (!r.isEmpty() && r.last().toObject().value(QStringLiteral("kind")).toString() == u"separator") r.removeLast();
    return r;
}

QStringList pathsOf(const QVector<const DesktopItem *> &sel) {
    QStringList p;
    for (const DesktopItem *i : sel) p << i->path;
    return p;
}
}  // namespace

QJsonArray DesktopMenu::rows(const QVector<DesktopItem> &all, const QStringList &selected, const IconSettings &s, int pasteCount) {
    QVector<const DesktopItem *> sel;
    for (const QString &k : selected) {
        const int i = DesktopItems::find(all, k);
        if (i >= 0) sel << &all.at(i);
    }
    return sel.isEmpty() ? backgroundRows(s, pasteCount) : itemRows(sel);
}

DesktopMenu::Result DesktopMenu::run(const QString &id, const QStringList &keys, const QVector<DesktopItem> &all,
                                     LiveIconSettings *settings, const QStringList &pastePaths) {
    Result res;
    QVector<const DesktopItem *> sel;
    for (const QString &k : keys) {
        const int i = DesktopItems::find(all, k);
        if (i < 0) { res.ok = false; res.error = QObject::tr("Nothing on the desktop is called \"%1\".").arg(k); return res; }
        sel << &all.at(i);
    }
    const QString verb = id.section(u':', 0, 0), arg = id.section(u':', 1);
    auto fail = [&](const QString &e) { res.ok = false; res.error = e; return res; };
    auto setting = [&](const std::function<void(IconSettings *)> &f) {
        QString e;
        if (!settings->update(f, &e)) return fail(QObject::tr("The desktop settings could not be saved: %1").arg(e));
        return res;
    };
    auto needOne = [&]() { return sel.isEmpty() ? fail(QObject::tr("Choose an item first.")) : res; };

    if (verb == u"desktop.new-folder") {
        QString created, e;
        if (!FileOps::newFolder(DesktopItems::desktopDir(), arg, &created, &e)) return fail(e);
        res.created = QStringLiteral("file:") + QFileInfo(created).fileName();
        return res;
    }
    if (verb == u"desktop.paste") {
        if (pastePaths.isEmpty()) { res.ui = QStringLiteral("paste"); return res; }
        QString e;
        if (!FileOps::copyInto(pastePaths, DesktopItems::desktopDir(), &e)) return fail(e);
        return res;
    }
    if (verb == u"desktop.arrange") {
        if (!QStringList{QStringLiteral("name"), QStringLiteral("kind"), QStringLiteral("date"), QStringLiteral("none")}.contains(arg))
            return fail(QObject::tr("Arrange by name, kind, date or none."));
        return setting([&](IconSettings *s) { s->sort = arg; if (arg != u"none") s->positions.clear(); });
    }
    if (verb == u"desktop.keep-arranged") return setting([](IconSettings *s) { s->keepArranged = !s->keepArranged; if (s->keepArranged) s->positions.clear(); });
    if (verb == u"desktop.icon-size") {
        if (!QStringList{QStringLiteral("small"), QStringLiteral("medium"), QStringLiteral("large")}.contains(arg))
            return fail(QObject::tr("Icon size is small, medium or large."));
        return setting([&](IconSettings *s) { s->iconSize = arg; });
    }
    if (verb == u"desktop.show-icons") return setting([](IconSettings *s) { s->show = !s->show; });
    if (verb == u"desktop.wallpaper" || verb == u"desktop.display") {
        QString e;
        const QString section = verb == u"desktop.display" ? QStringLiteral("display") : QStringLiteral("appearance");
        if (!FileOps::runApp(QStringLiteral("taos-settings"), {QStringLiteral("--section"), section}, &e)) return fail(e);
        return res;
    }
    if (verb == u"file.open") {
        if (sel.isEmpty()) return needOne();
        for (const DesktopItem *i : sel) { QString e; if (!FileOps::open(*i, &e)) return fail(e); }
        return res;
    }
    if (verb == u"file.open-with") {
        if (sel.isEmpty()) return needOne();
        QString e;
        if (!FileOps::openWith(arg, pathsOf(sel), &e)) return fail(e);
        return res;
    }
    if (verb == u"file.trash") {
        if (sel.isEmpty()) return needOne();
        for (const DesktopItem *i : sel) {
            if (i->kind == u"home" || i->kind == u"trash") return fail(QObject::tr("%1 cannot be moved to the Trash.").arg(i->name));
            QString e;
            if (!FileOps::trash(i->path, &e)) return fail(e);
        }
        return res;
    }
    if (verb == u"trash.empty") {
        QString e;
        if (!FileOps::emptyTrash(&e)) return fail(e);
        return res;
    }
    if (verb == u"file.rename" || verb == u"file.properties") {
        if (sel.size() != 1) return fail(QObject::tr("Choose one item."));
        res.ui = verb.mid(5) + u':' + sel.first()->key;
        return res;
    }
    if (verb == u"file.copy") { if (sel.isEmpty()) return needOne(); res.ui = QStringLiteral("copy"); return res; }
    return fail(QObject::tr("Unknown action \"%1\".").arg(id));
}
