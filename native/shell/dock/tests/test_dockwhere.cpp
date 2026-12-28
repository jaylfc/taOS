// SPDX-License-Identifier: AGPL-3.0-or-later
// The same app on the computer and in app groups (tsk-kbe3dp): every window the engine lists says where it
// runs, and the dock shows it there. The windows go the real way: the JSON `taos-window list` prints (the
// KWin bridge's shape), read by the dock's own CLI engine, through the controller and the model, and pin,
// unpin and "new window" through the item's own menu.
#include <QFile>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QTemporaryDir>
#include <QtTest>

#include "dockcontroller.h"
#include "taskbarmodel.h"

namespace {
struct Win { int id; QString app; QString location; };
const QString kHost = QStringLiteral("chromium");
const QString kGroup = QStringLiteral("taos-appgroups-chromium");
const QString kWork = QStringLiteral("taos-appgroups-chromium-work");
QByteArray groupEntry(const char *group) {
    return QByteArray("[Desktop Entry]\nType=Application\nName=Chromium\nExec=taos-appgroups run ") + group
         + " %U\nIcon=chromium\nStartupWMClass=chromium\nX-taOS-AppId=chromium\nX-taOS-ContainerApp=chromium\nX-taOS-AppGroup=" + group + "\n";
}
}  // namespace

class DockWhere : public QObject {
    Q_OBJECT
    QScopedPointer<QTemporaryDir> tmp;
    QScopedPointer<DockController> dock;
    QStringList launched;

    QString path(const char *name) const { return tmp->path() + QLatin1Char('/') + QLatin1String(name); }
    void write(const QString &file, const QByteArray &body) {
        QFile f(file);
        QVERIFY(f.open(QIODevice::WriteOnly));
        f.write(body);
    }
    // A fresh dock with these launchers installed and these windows open.
    void open(const QStringList &installed, const QVector<Win> &windows, const QStringList &pinned = {}) {
        dock.reset();
        tmp.reset(new QTemporaryDir);
        launched.clear();
        QVERIFY(QDir(tmp->path()).mkpath(QStringLiteral("applications")));
        for (const QString &id : installed) {
            QByteArray body;
            if (id == kHost) body = "[Desktop Entry]\nType=Application\nName=Chromium\nExec=chromium %U\nIcon=chromium\n";
            else if (id == kGroup) body = groupEntry("internet-apps");
            else if (id == kWork) body = groupEntry("work");
            else body = "[Desktop Entry]\nType=Application\nName=Mail\nExec=taos-webapp run mail\nIcon=mail\n"
                        "StartupWMClass=chrome-mail\nX-taOS-WebApp=mail\n";
            write(tmp->path() + QStringLiteral("/applications/") + id + QStringLiteral(".desktop"), body);
        }
        write(path("dock.json"), QJsonDocument(QJsonObject{{QStringLiteral("pinned"), QJsonArray::fromStringList(pinned)}}).toJson());
        QJsonArray list;
        for (const Win &w : windows) {
            QJsonObject o{{QStringLiteral("id"), w.id}, {QStringLiteral("app_id"), w.app}, {QStringLiteral("title"), QStringLiteral("w")},
                          {QStringLiteral("workspace"), QStringLiteral("1")}, {QStringLiteral("pid"), 100 + w.id}};
            o.insert(QStringLiteral("location"), w.location);
            list.append(o);
        }
        write(path("windows.json"), QJsonDocument(list).toJson(QJsonDocument::Compact));
        const QByteArray dir = tmp->path().toLocal8Bit();
        write(path("taos-window"), "#!/bin/sh\ncase $1 in\nlist) cat " + dir + "/windows.json ;;\nsubscribe) exec sleep 30 ;;\nspaces) echo '[]' ;;\nesac\n");
        QFile(path("taos-window")).setPermissions(QFile::ReadOwner | QFile::WriteOwner | QFile::ExeOwner);
        DockController::Options o;
        o.configPath = path("dock.json");
        o.modePath = path("desktop.json");
        o.appDirs = {tmp->path() + QStringLiteral("/applications")};
        o.watch = false;
        o.engine = QStringLiteral("cli");
        o.cliProgram = path("taos-window");
        dock.reset(new DockController(o));
        dock->setLauncherForTests([this](const QString &prog, const QStringList &args) { launched << (prog + QLatin1Char(' ') + args.join(QLatin1Char(' '))); });
        dock->engine()->start();
        QTRY_COMPARE(dock->engine()->windows().size(), windows.size());
        QTRY_COMPARE(runningWindows(), windows.size());
    }
    int runningWindows() const {
        int n = 0;
        for (const DockItem &it : dock->model()->items()) if (it.kind == DockItem::App) n += it.windows.size();
        return n;
    }
    // "key label windows pinned" of every app item, in dock order.
    QStringList apps() const {
        QStringList out;
        DockModel *m = dock->model();
        for (int i = 0; i < m->items().size(); ++i) {
            const DockItem &it = m->items()[i];
            if (it.kind != DockItem::App) continue;
            const QString label = m->data(m->index(i), DockModel::TooltipDetailRole).toString();
            out << QStringLiteral("%1 [%2] %3").arg(it.key, label).arg(it.windows.size()) + (it.pinned ? QStringLiteral(" pinned") : QString());
        }
        out.sort();
        return out;
    }
    bool choose(const QString &key, const QString &row) {
        dock->openMenu(dock->model()->rowForKey(key), 10, 10);
        const QVariantList rows = dock->menuRows();
        for (int i = 0; i < rows.size(); ++i) {
            const QVariantMap r = rows[i].toMap();
            if (r.value(QStringLiteral("id")).toString() != row) continue;
            if (!r.value(QStringLiteral("enabled")).toBool()) break;
            dock->invokeMenu(i);
            return true;
        }
        dock->closeMenu();
        return false;
    }
    QStringList pinnedOnDisk() const {
        QFile f(path("dock.json"));
        if (!f.open(QIODevice::ReadOnly)) return {};
        QStringList out;
        for (const QJsonValue &v : QJsonDocument::fromJson(f.readAll()).object().value(QStringLiteral("pinned")).toArray()) out << v.toString();
        return out;
    }

private slots:
    void cleanup() { dock.reset(); }

    void bothOpenEachHasItsOwnLabel() {
        open({kHost, kGroup}, {{1, kHost, QStringLiteral("host")}, {2, kHost, QStringLiteral("app-group:internet-apps")}});
        QCOMPARE(apps(), (QStringList{QStringLiteral("chromium [This computer] 1"), QStringLiteral("taos-appgroups-chromium [internet-apps] 1")}));
        // the taskbar says the same, window by window
        TaskbarModel *t = dock->taskbar();
        QStringList tips;
        for (int i = 0; i < t->rowCount(); ++i) tips << t->data(t->index(i), TaskbarModel::TooltipDetailRole).toString();
        QCOMPARE(tips, (QStringList{QStringLiteral("This computer"), QStringLiteral("internet-apps")}));
    }
    void pinningPinsTheCopyThatRuns_data() {
        QTest::addColumn<QString>("key");
        QTest::addColumn<QString>("starts");
        QTest::newRow("on the computer") << kHost << QStringLiteral("chromium ");
        QTest::newRow("in the group") << kGroup << QStringLiteral("taos-appgroups run internet-apps");
    }
    void pinningPinsTheCopyThatRuns() {
        QFETCH(QString, key);
        QFETCH(QString, starts);
        open({kHost, kGroup}, {{1, kHost, QStringLiteral("host")}, {2, kHost, QStringLiteral("app-group:internet-apps")}});
        QVERIFY(choose(key, QStringLiteral("pin")));
        QCOMPARE(pinnedOnDisk(), QStringList{key});
        QVERIFY(choose(key, QStringLiteral("new-window")));
        QCOMPARE(launched, QStringList{starts});
        QVERIFY(choose(key, QStringLiteral("unpin")));
        QCOMPARE(pinnedOnDisk(), QStringList());
    }
    void onlyTheOneOnTheComputerIsOpen() {
        open({kHost, kGroup}, {{1, kHost, QStringLiteral("host")}}, {kGroup});
        QCOMPARE(apps(), (QStringList{QStringLiteral("chromium [This computer] 1"), QStringLiteral("taos-appgroups-chromium [internet-apps] 0 pinned")}));
    }
    void onlyTheGroupOneIsOpen() {
        open({kHost, kGroup}, {{2, kHost, QStringLiteral("app-group:internet-apps")}}, {kHost});
        QCOMPARE(apps(), (QStringList{QStringLiteral("chromium [This computer] 0 pinned"), QStringLiteral("taos-appgroups-chromium [internet-apps] 1")}));
    }
    void anUnknownPlaceIsAsBefore() {
        open({kHost, kGroup}, {{1, kHost, QString()}});
        QCOMPARE(apps(), QStringList{QStringLiteral("taos-appgroups-chromium [internet-apps] 1")});
    }
    void twoGroupsWithTheSameApp() {
        open({kHost, kGroup, kWork}, {{1, kHost, QStringLiteral("app-group:work")}, {2, kHost, QStringLiteral("app-group:internet-apps")}, {3, kHost, QStringLiteral("host")}});
        QCOMPARE(apps(), (QStringList{QStringLiteral("chromium [This computer] 1"), QStringLiteral("taos-appgroups-chromium [internet-apps] 1"),
                                      QStringLiteral("taos-appgroups-chromium-work [work] 1")}));
    }
    // No launcher for this program in the place the window runs: it is never given another place's launcher.
    void aPlaceWithNoLauncherBorrowsNone() {
        open({kGroup}, {{1, kHost, QStringLiteral("host")}, {2, kHost, QStringLiteral("app-group:work")}});
        QCOMPARE(apps(), (QStringList{QStringLiteral("app:chromium|app-group:work [work] 1"), QStringLiteral("app:chromium|host [This computer] 1")}));
        QVERIFY(!choose(QStringLiteral("app:chromium|host"), QStringLiteral("pin")));
        QVERIFY(!choose(QStringLiteral("app:chromium|host"), QStringLiteral("new-window")));
        QCOMPARE(pinnedOnDisk(), QStringList());
    }
    // A web app is a browser window of this computer: its window is a "host" process and still its own.
    void aWebAppOnTheComputerKeepsItsLauncher() {
        open({kHost, QStringLiteral("taos-webapp-mail")}, {{1, QStringLiteral("chrome-mail"), QStringLiteral("host")}});
        QCOMPARE(apps(), QStringList{QStringLiteral("taos-webapp-mail [Web] 1")});
    }
    void toJsonAlwaysIncludesLocationKey() {
        WindowInfo w;
        w.id = 1;
        w.appId = kHost;
        const QJsonArray arr = QJsonDocument::fromJson(WindowJson::toJson({w})).array();
        QCOMPARE(arr.size(), 1);
        const QJsonObject obj = arr.first().toObject();
        QVERIFY(obj.contains(QStringLiteral("location")));
        QCOMPARE(obj.value(QStringLiteral("location")).toString(), QString());
    }
};

QTEST_GUILESS_MAIN(DockWhere)
#include "test_dockwhere.moc"
