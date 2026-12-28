// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QtTest>
#include <QDBusConnection>
#include <QTemporaryDir>
#include <sys/resource.h>

#include "dockcontroller.h"
#include "dockmetrics.h"

using namespace Qt::StringLiterals;

class DockMetricsTest : public QObject {
    Q_OBJECT
private slots:
    void missingSourceHidesIsland() {
        QTemporaryDir tmp;
        QVERIFY(tmp.isValid());
        DockController::Options o;
        o.configPath = tmp.path() + u"/dock.json"_s;
        o.modePath = tmp.path() + u"/desktop.json"_s;
        o.appDirs = {QStringLiteral(TAOS_DOCK_FIXTURES "/applications")};
        o.watch = false;
        o.engine = u"sway"_s;
        o.swaySocket = tmp.path() + u"/none"_s;
        DockController dock(o);
        dock.setOutputSize(QSize(1920, 1080));

        DockMetrics m(QDBusConnection(u"metrics-test-none"_s));
        m.setDisableControllerPoll(true);
        dock.attachMetrics(&m);

        // No sources available -> zero measuring islands.
        QVERIFY(dock.visibleMetrics().isEmpty());
        QCOMPARE(dock.model()->rowForKey(u"metrics:cpu"_s), -1);
        QCOMPARE(dock.model()->rowForKey(u"metrics:limits"_s), -1);

        // Provide only cpu and disk -> only those two appear; missing sources stay hidden.
        m.setTestCpu(true, 41, {30, 41});
        m.setTestDisk(true, u"1.2 TB"_s);
        QCOMPARE(dock.visibleMetrics(), (QStringList{u"cpu"_s, u"disk"_s}));
        QVERIFY(dock.model()->rowForKey(u"metrics:cpu"_s) >= 0);
        QVERIFY(dock.model()->rowForKey(u"metrics:disk"_s) >= 0);
        QCOMPARE(dock.model()->rowForKey(u"metrics:agents"_s), -1);
        QCOMPARE(dock.model()->rowForKey(u"metrics:memory"_s), -1);
        QCOMPARE(dock.model()->rowForKey(u"metrics:limits"_s), -1);
    }

    void foldOrderAt1920_1440_1280() {
        QTemporaryDir tmp;
        QVERIFY(tmp.isValid());
        DockController::Options o;
        o.configPath = tmp.path() + u"/dock.json"_s;
        o.modePath = tmp.path() + u"/desktop.json"_s;
        o.appDirs = {QStringLiteral(TAOS_DOCK_FIXTURES "/applications")};
        o.watch = false;
        o.engine = u"sway"_s;
        o.swaySocket = tmp.path() + u"/none"_s;
        DockController dock(o);
        dock.setStatusIndicators(true, true);

        // Populate enough pinned/open windows to fit all 5 islands at 1920 and fold across 1440 -> 1280 -> 880.
        QVector<WindowInfo> wins;
        for (int i = 1; i <= 5; ++i) {
            WindowInfo w;
            w.id = i;
            w.appId = QStringLiteral("app-%1").arg(i);
            w.title = QStringLiteral("App %1").arg(i);
            w.workspace = u"1"_s;
            w.floating = true;
            wins << w;
        }
        dock.model()->setWindows(wins);

        DockMetrics m(QDBusConnection(u"metrics-fold-none"_s));
        m.setDisableControllerPoll(true);
        m.setTestAgents(true, 3, {true, true, false, true, false, true, false});
        m.setTestCpu(true, 41, {32, 38, 41});
        m.setTestMemory(true, 62, u"19.8 GB"_s);
        m.setTestLimits(true, 71, 38);
        m.setTestDisk(true, u"1.2 TB"_s);
        dock.attachMetrics(&m);

        // At 1920x1080: all 5 measuring islands fit, agents is full (not compact).
        dock.setOutputSize(QSize(1920, 1080));
        QCOMPARE(dock.visibleMetrics(), (QStringList{u"agents"_s, u"cpu"_s, u"memory"_s, u"limits"_s, u"disk"_s}));
        QVERIFY(!dock.agentsCompact());
        QVERIFY(dock.model()->rowForKey(u"system:status"_s) >= 0);
        QVERIFY(dock.model()->rowForKey(u"system:pill"_s) >= 0);

        // At 1440x900: folds in strict section 6 order (disk first, then cpu, memory, limits, agents compact).
        dock.setOutputSize(QSize(1440, 900));
        const QStringList at1440 = dock.visibleMetrics();
        // If disk folded, verify no later island folded before disk.
        if (!at1440.contains(u"cpu"_s)) QVERIFY(!at1440.contains(u"disk"_s));
        if (!at1440.contains(u"memory"_s)) QVERIFY(!at1440.contains(u"cpu"_s));
        if (!at1440.contains(u"limits"_s)) QVERIFY(!at1440.contains(u"memory"_s));
        QVERIFY(dock.model()->rowForKey(u"system:status"_s) >= 0);
        QVERIFY(dock.model()->rowForKey(u"system:pill"_s) >= 0);

        // At 1280x720: fewer islands than 1920, strict prefix of fold order, status and pill NEVER fold.
        dock.setOutputSize(QSize(1280, 720));
        const QStringList at1280 = dock.visibleMetrics();
        QVERIFY(at1280.size() < 5);
        QVERIFY(!at1280.contains(u"disk"_s));
        if (!at1280.contains(u"memory"_s)) QVERIFY(!at1280.contains(u"cpu"_s));
        if (!at1280.contains(u"limits"_s)) QVERIFY(!at1280.contains(u"memory"_s));
        QVERIFY(dock.model()->rowForKey(u"system:status"_s) >= 0);
        QVERIFY(dock.model()->rowForKey(u"system:pill"_s) >= 0);

        // Very narrow (880 px): all 4 metrics folded and agents compacted to icon-only; status & pill still present.
        dock.setOutputSize(QSize(880, 720));
        QCOMPARE(dock.visibleMetrics(), QStringList{u"agents"_s});
        QVERIFY(dock.agentsCompact());
        QVERIFY(dock.model()->rowForKey(u"system:status"_s) >= 0);
        QVERIFY(dock.model()->rowForKey(u"system:pill"_s) >= 0);
    }

    void noTimerWhileHiddenOrLocked() {
        DockMetrics m(QDBusConnection(u"metrics-timer-none"_s));
        m.setRuntimeDir(u"/nonexistent-taos-runtime"_s);
        QVERIFY(!m.active());
        QVERIFY(!m.timerRunning());

        // Visible + unlocked -> timer starts.
        m.setVisible(true);
        QVERIFY(m.active());
        QVERIFY(m.timerRunning());

        // Screen locked -> timer stops immediately.
        m.setLocked(true);
        QVERIFY(!m.active());
        QVERIFY(!m.timerRunning());

        // Unlocked again while visible -> timer resumes.
        m.setLocked(false);
        QVERIFY(m.active());
        QVERIFY(m.timerRunning());

        // Dock hidden -> timer stops immediately.
        m.setVisible(false);
        QVERIFY(!m.active());
        QVERIFY(!m.timerRunning());
    }

    void toggleOffSurvivesRestartAndClickOpensApp() {
        QTemporaryDir tmp;
        QVERIFY(tmp.isValid());
        const QString cfgPath = tmp.path() + u"/dock.json"_s;

        DockController::Options o;
        o.configPath = cfgPath;
        o.modePath = tmp.path() + u"/desktop.json"_s;
        o.appDirs = {QStringLiteral(TAOS_DOCK_FIXTURES "/applications")};
        o.watch = false;
        o.engine = u"sway"_s;
        o.swaySocket = tmp.path() + u"/none"_s;

        {
            DockController dock(o);
            dock.setOutputSize(QSize(1920, 1080));
            DockMetrics m(QDBusConnection(u"metrics-persist-1"_s));
            m.setDisableControllerPoll(true);
            m.setTestCpu(true, 25, {20, 25});
            m.setTestDisk(true, u"500 GB"_s);
            dock.attachMetrics(&m);
            QCOMPARE(dock.visibleMetrics(), (QStringList{u"cpu"_s, u"disk"_s}));

            // Switch off disk via DockSettings (same path as right-click menu and DockSettings.qml).
            QVERIFY(dock.settings()->setMetricShown(u"disk"_s, false));
            QCOMPARE(dock.visibleMetrics(), QStringList{u"cpu"_s});

            // Click on cpu island launches Activity (my.taos.dashboard).
            QStringList launched;
            dock.setLauncherForTests([&](const QString &prog, const QStringList &) { launched << prog; });
            const int cpuRow = dock.model()->rowForKey(u"metrics:cpu"_s);
            QVERIFY(cpuRow >= 0);
            dock.activate(cpuRow);
            QVERIFY(!launched.isEmpty());
        }

        // Restart: new DockController reading the same dock.json keeps disk switched off.
        {
            DockController dock2(o);
            dock2.setOutputSize(QSize(1920, 1080));
            DockMetrics m2(QDBusConnection(u"metrics-persist-2"_s));
            m2.setDisableControllerPoll(true);
            m2.setTestCpu(true, 25, {20, 25});
            m2.setTestDisk(true, u"500 GB"_s);
            dock2.attachMetrics(&m2);
            QCOMPARE(dock2.visibleMetrics(), QStringList{u"cpu"_s});
            QCOMPARE(dock2.settings()->metricsShown().value(u"disk"_s).toBool(), false);
            QCOMPARE(dock2.settings()->metricsShown().value(u"cpu"_s).toBool(), true);
        }
    }
};

QTEST_MAIN(DockMetricsTest)
#include "test_dockmetrics.moc"
