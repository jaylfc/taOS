// SPDX-License-Identifier: AGPL-3.0-or-later
// The dock's sections through the real controller and command line: an old dock.json opens to the picture it always had,
// one order over all islands, add/remove/move/reset, and what a newer version wrote is kept.
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QSignalSpy>
#include <QTemporaryDir>
#include <QtTest>

#include "dockcli.h"
#include "dockcontroller.h"
#include "dockmetrics.h"

namespace {
QByteArray bytesOf(const QString &p) { QFile f(p); return f.open(QIODevice::ReadOnly) ? f.readAll() : QByteArray(); }
void put(const QString &p, const QByteArray &b) { QFile f(p); QVERIFY(f.open(QIODevice::WriteOnly)); f.write(b); }

struct Rig {
    QTemporaryDir d;
    std::unique_ptr<DockMetrics> metrics;
    std::unique_ptr<DockController> dock;
    QString file() const { return d.path() + QStringLiteral("/dock.json"); }
    void start(const QByteArray &json = {}, QSize out = QSize(3840, 1200)) {
        if (!json.isEmpty()) put(file(), json);
        DockController::Options o;
        o.configPath = file();
        o.modePath = d.path() + QStringLiteral("/desktop.json");
        o.appDirs = {QStringLiteral(TAOS_DOCK_FIXTURES "/applications")};
        o.watch = false;
        o.swaySocket = d.path() + QStringLiteral("/none");
        o.engine = QStringLiteral("sway");
        dock = std::make_unique<DockController>(o);
        dock->setLauncherForTests([this](const QString &p, const QStringList &) { spawned << p; });
        dock->setOutputSize(out);
        metrics = std::make_unique<DockMetrics>(QDBusConnection(QStringLiteral("test-none")));
        metrics->setDisableControllerPoll(true);
        metrics->setTestAgents(true, 3, {true, true, false});
        metrics->setTestCpu(true, 41, {32, 38, 30});
        metrics->setTestMemory(true, 62, QStringLiteral("19.8 GB"));
        metrics->setTestLimits(true, 71, 38);
        metrics->setTestDisk(true, QStringLiteral("1.2 TB"));
        dock->attachMetrics(metrics.get());
    }
    QStringList spawned;
    QStringList islands() const {
        QStringList l;
        for (const QVariant &z : dock->zoneRects()) l << z.toMap().value(QStringLiteral("zone")).toString();
        return l;
    }
    QStringList zoneKeys() const {   // the non-application items, in order
        QStringList l;
        for (const DockItem &i : dock->model()->items()) if (i.kind != DockItem::App && i.kind != DockItem::Minimised) l << i.key;
        return l;
    }
    bool call(const char *method, const QVariant &a = {}, const QVariant &b = {}) {
        if (a.isValid() && b.isValid())
            return QMetaObject::invokeMethod(dock.get(), method, Q_ARG(QString, a.toString()), Q_ARG(int, b.toInt()));
        if (a.isValid()) return QMetaObject::invokeMethod(dock.get(), method, Q_ARG(QString, a.toString()));
        return QMetaObject::invokeMethod(dock.get(), method);
    }
    QStringList ids(const char *property) const {
        QStringList l;
        for (const QVariant &v : dock->property(property).toList()) l << v.toMap().value(QStringLiteral("id")).toString();
        return l;
    }
    QJsonObject json() const { return QJsonDocument::fromJson(bytesOf(file())).object(); }
    QStringList stored() const {
        QStringList l;
        for (const QJsonValue &v : json().value(QStringLiteral("sections")).toArray()) l << v.toString();
        return l;
    }
    int cli(const QStringList &a, QString *out = nullptr, QString *err = nullptr) {
        QString o, e;
        const int rc = DockCli::run(a, file(), &o, &e, {QStringLiteral(TAOS_DOCK_FIXTURES "/applications")});
        if (out) *out = o;
        if (err) *err = e;
        dock->settings()->reload();
        return rc;
    }
};
}  // namespace

class DockSectionsTest : public QObject {
    Q_OBJECT
private slots:
    void oldFilesOpenToTheSamePicture_data() {
        QTest::addColumn<QByteArray>("json");
        QTest::addColumn<QString>("islands");
        QTest::addColumn<QString>("items");
        QTest::newRow("no file") << QByteArray() << QStringLiteral("apps metric:agents metric:cpu metric:memory system pill metric:limits metric:disk") << QStringLiteral("apps:apps metrics:agents metrics:cpu metrics:memory system:status system:pill metrics:limits metrics:disk");
        QTest::newRow("reordered") << QByteArray(R"({"zones":[{"id":"system","show":true,"items":["status","pill"]},{"id":"pinned"},{"id":"open"},{"id":"custom","items":["clock"]}],"statusMigrated":true,"appsFirstMigrated":true,"pillMigrated":true})") << QStringLiteral("metric:agents metric:cpu metric:memory system pill metric:limits metric:disk apps custom") << QStringLiteral("metrics:agents metrics:cpu metrics:memory system:status system:pill metrics:limits metrics:disk apps:apps custom:clock");
        QTest::newRow("hidden zones") << QByteArray(R"({"zones":[{"id":"pinned","show":false},{"id":"open"},{"id":"system","show":false},{"id":"custom","items":["downloads"]}],"statusMigrated":true,"appsFirstMigrated":true,"pillMigrated":true})") << QStringLiteral("apps custom") << QStringLiteral("apps:apps custom:downloads");
        QTest::newRow("many items") << QByteArray(R"({"zones":[{"id":"pinned"},{"id":"open"},{"id":"system","items":["apps","search","overview","notifications","status","pill"]},{"id":"custom","items":["downloads","clock"]}],"statusMigrated":true,"appsFirstMigrated":true,"pillMigrated":true,"hiddenMetrics":["cpu"]})") << QStringLiteral("apps metric:agents metric:memory system pill metric:limits metric:disk custom") << QStringLiteral("metrics:agents metrics:memory system:apps system:search system:overview system:status system:pill metrics:limits metrics:disk custom:downloads custom:clock");
        QTest::newRow("before the migrations") << QByteArray(R"({"zones":[{"id":"system","items":["search"]},{"id":"pinned"},{"id":"open"},{"id":"custom","items":["downloads"]}]})") << QStringLiteral("apps metric:agents metric:cpu metric:memory system pill metric:limits metric:disk custom") << QStringLiteral("apps:apps metrics:agents metrics:cpu metrics:memory system:search system:status system:pill metrics:limits metrics:disk custom:downloads");
    }
    void oldFilesOpenToTheSamePicture() {
        QFETCH(QByteArray, json);
        QFETCH(QString, islands);
        QFETCH(QString, items);
        Rig r;
        r.start(json);
        QCOMPARE(r.islands().join(' '), islands);
        QCOMPARE(r.zoneKeys().join(' '), items);
        const QByteArray before = bytesOf(r.file());
        r.dock->settings()->reload();
        // opening and closing the customise screen changes nothing
        r.call("beginEdit");
        r.call("endEdit");
        QCOMPARE(bytesOf(r.file()), before);
        QCOMPARE(r.islands().join(' '), islands);
    }

    void theCommandLineListsMovesAddsAndRemoves() {
        Rig r;
        r.start();
        QString out, err;
        QCOMPARE(r.cli({"sections"}, &out, &err), 0);
        QCOMPARE(out.split('\n', Qt::SkipEmptyParts).value(0).section('\t', 0, 0), QStringLiteral("apps"));
        QVERIFY(out.contains("status\ton"));
        QVERIFY(out.contains("clock\toff"));
        QCOMPARE(r.cli({"section", "move", "disk", "0"}, &out, &err), 0);
        QCOMPARE(r.islands().value(0), QStringLiteral("metric:disk"));
        QCOMPARE(r.stored().value(0), QStringLiteral("disk"));
        QCOMPARE(r.cli({"section", "add", "clock", "1"}, &out, &err), 0);
        QCOMPARE(r.islands().value(1), QStringLiteral("clock"));
        QCOMPARE(r.cli({"section", "remove", "cpu"}, &out, &err), 0);
        QVERIFY(!r.islands().contains("metric:cpu"));
        // the launcher and the pins cannot go
        QVERIFY(r.cli({"section", "remove", "apps"}, &out, &err) != 0);
        QVERIFY2(err.contains("pinned"), qPrintable(err));
        QVERIFY(r.cli({"section", "add", "weather"}, &out, &err) != 0);
        QVERIFY(r.cli({"section", "move", "cpu", "0"}, &out, &err) != 0);   // not in the dock
        QCOMPARE(r.cli({"sections", "--json"}, &out, &err), 0);
        const QJsonArray a = QJsonDocument::fromJson(out.toUtf8()).object().value("sections").toArray();
        QCOMPARE(a.at(0).toObject().value("id").toString(), QStringLiteral("disk"));
    }
    void anItemAloneKeepsItsKeyAndTheOldCommandsStillWork() {
        Rig r;
        r.start();
        QCOMPARE(r.cli({"section", "move", "status", "0"}), 0);
        QVERIFY(r.dock->model()->rowForKey("system:status") == 0);
        QCOMPARE(r.cli({"zone", "add", "custom", "downloads"}), 0);
        QVERIFY(r.islands().contains("downloads"));
        QCOMPARE(r.cli({"zone", "remove", "system", "status"}), 0);
        QVERIFY(r.dock->model()->rowForKey("system:status") < 0);
        QVERIFY(r.dock->settings()->setMetricShown("disk", false));
        QVERIFY(!r.islands().contains("metric:disk"));
        // moving a zone moves its sections
        QCOMPARE(r.cli({"set", "zones", "custom pinned open system"}), 0);
        QCOMPARE(r.islands().value(0), QStringLiteral("downloads"));
    }
    void resetCanBeUndoneAndNeverTouchesThePins() {
        Rig r;
        r.start(R"({"position":"left","size":40,"pinned":["foot"],"sections":["clock","apps"],"zones":[{"id":"custom","items":["clock"]}],"statusMigrated":true,"appsFirstMigrated":true,"pillMigrated":true})");
        const QByteArray before = bytesOf(r.file());
        QCOMPARE(r.cli({"section", "reset"}), 0);
        QCOMPARE(r.dock->settings()->position(), QStringLiteral("bottom"));
        QVERIFY(!r.islands().contains("clock"));
        QCOMPARE(r.json().value("pinned").toArray().at(0).toString(), QStringLiteral("foot"));
        QCOMPARE(r.cli({"section", "undo"}), 0);
        QCOMPARE(r.dock->settings()->position(), QStringLiteral("left"));
        QCOMPARE(r.islands().value(0), QStringLiteral("clock"));
        QCOMPARE(r.json().value("size").toInt(), 40);
        QVERIFY(r.cli({"section", "undo"}) != 0);   // nothing more to undo
    }
    void whatANewerVersionWroteIsKept() {
        Rig r;
        r.start(R"({"sections":["apps","hologram","disk"],"futureKey":{"a":1},"hiddenMetrics":["quantum"],"zones":[{"id":"system","items":["status","teleport"]}],"statusMigrated":true,"appsFirstMigrated":true,"pillMigrated":true})");
        QVERIFY(!r.islands().contains("hologram"));
        QCOMPARE(r.cli({"section", "move", "disk", "0"}), 0);
        QCOMPARE(r.cli({"set", "size", "30"}), 0);
        QVERIFY(r.stored().contains("hologram"));
        QCOMPARE(r.json().value("futureKey").toObject().value("a").toInt(), 1);
        QVERIFY(r.json().value("hiddenMetrics").toArray().contains(QJsonValue("quantum")));
        QVERIFY(bytesOf(r.file()).contains("teleport"));
    }

    void editModeShowsEverySectionAndStartsNothing() {
        Rig r;
        r.start(R"({"hiddenMetrics":["cpu"]})", QSize(1024, 700));
        r.metrics->setTestDisk(false, QString());   // nothing to show
        QVERIFY(!r.islands().contains("metric:disk"));
        QVERIFY(r.call("beginEdit"));
        QVERIFY(r.dock->property("editing").toBool());
        QVERIFY(r.ids("editSections").contains("disk"));
        QVERIFY(r.ids("editSections").contains("memory"));
        QVERIFY(r.ids("editAvailable").contains("cpu"));
        QVERIFY(!r.ids("editAvailable").contains("apps"));
        const int launcher = r.dock->model()->rowForKey("apps:apps");
        QVERIFY(launcher >= 0);
        r.dock->activate(launcher);
        QVERIFY(r.spawned.isEmpty());
        QVERIFY(r.call("endEdit"));
        r.dock->activate(launcher);
        QCOMPARE(r.spawned.size(), 1);
    }
    void aDragPreviewsAndWritesOnce() {
        Rig r;
        r.start();
        QVERIFY(r.call("beginEdit"));
        QSignalSpy resets(r.dock->model(), &QAbstractItemModel::modelReset);
        QVERIFY(r.call("editDrag", "disk", 1));
        QCOMPARE(r.ids("editSections").value(1), QStringLiteral("disk"));
        QVERIFY(bytesOf(r.file()).isEmpty());
        QCOMPARE(resets.count(), 0);   // moved, not rebuilt: the item under the pointer stays
        QVERIFY(r.call("editDrop"));
        QCOMPARE(r.stored().value(1), QStringLiteral("disk"));
        // dragged back and cancelled: nothing
        const QByteArray before = bytesOf(r.file());
        QVERIFY(r.call("editDrag", "disk", 3));
        QVERIFY(r.call("editCancel"));
        QCOMPARE(bytesOf(r.file()), before);
        QCOMPARE(r.ids("editSections").value(1), QStringLiteral("disk"));
        // dragged in from the list, then dropped outside: nothing
        QVERIFY(r.call("editDrag", "clock", 1));
        QVERIFY(r.ids("editSections").contains("clock"));
        QVERIFY(r.call("editCancel"));
        QVERIFY(!r.ids("editSections").contains("clock"));
    }
    void theCustomiseWordOpensTheScreen() {   // what Settings and `taos-dock customise` send
        Rig r;
        r.start();
        QSignalSpy asked(r.dock.get(), SIGNAL(settingsRequested()));
        r.dock->handleCommand(QStringLiteral("customise"));
        QVERIFY(r.dock->editing());
        QCOMPARE(asked.count(), 1);
    }
    void windowsOpeningDoNotRebuildWhileEditing() {
        Rig r;
        r.start();
        QVERIFY(r.call("beginEdit"));
        QSignalSpy resets(r.dock->model(), &QAbstractItemModel::modelReset);
        WindowInfo w;
        w.id = 9; w.appId = QStringLiteral("foot"); w.title = QStringLiteral("t");
        const int rows = r.dock->model()->rowCount();
        r.dock->model()->setWindows({w, WindowInfo{}});
        QCOMPARE(resets.count(), 0);
        QCOMPARE(r.dock->model()->rowCount(), rows);
        QVERIFY(r.call("endEdit"));
        QVERIFY(r.dock->model()->rowCount() >= rows);
    }
    void resetFromTheScreenAsksNothingHereAndUndoes() {
        Rig r;
        r.start(R"({"position":"left"})");
        QVERIFY(r.call("beginEdit"));
        QVERIFY(r.call("editReset"));
        QCOMPARE(r.dock->settings()->position(), QStringLiteral("bottom"));
        QVERIFY(r.dock->property("canUndoReset").toBool());
        QVERIFY(r.call("editUndo"));
        QCOMPARE(r.dock->settings()->position(), QStringLiteral("left"));
    }
};

QTEST_MAIN(DockSectionsTest)
#include "test_docksections.moc"
