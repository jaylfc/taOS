// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QtTest>
#include <QAbstractItemModel>
#include <QDBusConnection>
#include <QFile>
#include <QSignalSpy>
#include <QTcpServer>
#include <QTcpSocket>
#include <QTemporaryDir>
#include <sys/resource.h>

#include "dockcontroller.h"
#include "dockmetrics.h"

using namespace Qt::StringLiterals;

class DockMetricsTest : public QObject {
    Q_OBJECT
private slots:
    // The disk opens the file manager, not Activity; so does Downloads, and a text editor that claims folders never does.
    void diskAndDownloadsOpenTheFileManager() {
        QTemporaryDir tmp;
        const QString apps = tmp.path() + u"/data/applications"_s;
        QVERIFY(QDir().mkpath(apps));
        auto put = [](const QString &p, const QByteArray &b) { QFile f(p); QVERIFY(f.open(QIODevice::WriteOnly)); f.write(b); };
        put(apps + u"/kate.desktop"_s, "[Desktop Entry]\nType=Application\nName=Kate\nExec=kate %U\nCategories=Utility;TextEditor;\n");
        put(apps + u"/thunar.desktop"_s, "[Desktop Entry]\nType=Application\nName=Thunar\nExec=thunar %U\nCategories=System;FileManager;\n");
        put(apps + u"/mimeinfo.cache"_s, "[MIME Cache]\ninode/directory=kate.desktop;thunar.desktop;\n");
        const QByteArray data = qgetenv("XDG_DATA_DIRS"), home = qgetenv("XDG_DATA_HOME"), conf = qgetenv("XDG_CONFIG_HOME");
        qputenv("XDG_DATA_DIRS", QFile::encodeName(tmp.path() + u"/data"_s));
        qputenv("XDG_DATA_HOME", QFile::encodeName(tmp.path() + u"/home"_s));
        qputenv("XDG_CONFIG_HOME", QFile::encodeName(tmp.path() + u"/config"_s));
        auto back = qScopeGuard([&] {
            auto set = [](const char *k, const QByteArray &v) { if (v.isNull()) qunsetenv(k); else qputenv(k, v); };
            set("XDG_DATA_DIRS", data); set("XDG_DATA_HOME", home); set("XDG_CONFIG_HOME", conf);
        });
        DockController::Options o;
        o.configPath = tmp.path() + u"/dock.json"_s;
        o.modePath = tmp.path() + u"/desktop.json"_s;
        o.appDirs = {apps};
        o.watch = false;
        o.engine = u"sway"_s;
        o.swaySocket = tmp.path() + u"/none"_s;
        QStringList ran;
        auto record = [&ran](const QString &p, const QStringList &a) { ran << (QStringList{p} + a).join(u' '); };
        {
            DockController dock(o);
            dock.setLauncherForTests(record);
            dock.runSystemItem(u"disk"_s);
            QCOMPARE(ran, QStringList{u"thunar"_s});
            dock.runSystemItem(u"downloads"_s);
            QCOMPARE(ran.last(), u"thunar "_s + QStandardPaths::writableLocation(QStandardPaths::DownloadLocation));
        }
        put(apps + u"/my.taos.files.desktop"_s, "[Desktop Entry]\nType=Application\nName=Files\nExec=taos-files\n");
        DockController dock(o);
        dock.setLauncherForTests(record);
        dock.runSystemItem(u"disk"_s);
        QCOMPARE(ran.last(), u"taos-files"_s);   // ours first
    }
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

        // Second relayout at 1280 with nothing changed gives ZERO modelReset signals.
        QSignalSpy resetSpy(dock.model(), &QAbstractItemModel::modelReset);
        emit m.availabilityChanged();
        QCOMPARE(resetSpy.count(), 0);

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
        // Fails closed via LockWatch: locked by default until unlocked.
        QVERIFY(m.locked());
        QCOMPARE(m.controllerPollIntervalMs(), 15000);
        QVERIFY(!m.active());
        QVERIFY(!m.timerRunning());

        // Visible while still locked -> timer stays stopped.
        m.setVisible(true);
        QVERIFY(!m.active());
        QVERIFY(!m.timerRunning());

        // Unlocked while visible -> timer starts.
        m.setLocked(false);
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

    void agentsCappedAtTenSquaresWorkingFirst() {
        DockMetrics m(QDBusConnection(u"metrics-cap-none"_s));
        m.setDisableControllerPoll(true);

        // 25 agents: 12 working, 13 idle -> at most 10 squares (all working), working count still 12.
        QVariantList mixed25;
        for (int i = 0; i < 25; ++i) mixed25.append(i % 2 == 1);  // 12 true, 13 false
        m.setTestAgents(true, 12, mixed25);
        QCOMPARE(m.agentsWorking(), 12);
        QCOMPARE(m.agentStates().size(), 10);
        for (const QVariant &v : m.agentStates()) QCOMPARE(v.toBool(), true);

        // 15 agents: 3 working, 12 idle -> 10 squares, first 3 working, last 7 idle.
        QVariantList mixed15;
        for (int i = 0; i < 15; ++i) mixed15.append(i == 4 || i == 9 || i == 14);
        m.setTestAgents(true, 3, mixed15);
        QCOMPARE(m.agentsWorking(), 3);
        QCOMPARE(m.agentStates().size(), 10);
        for (int i = 0; i < 3; ++i) QCOMPARE(m.agentStates()[i].toBool(), true);
        for (int i = 3; i < 10; ++i) QCOMPARE(m.agentStates()[i].toBool(), false);
    }

    void workingEndpoint404AndNoRequestStacking() {
        QTemporaryDir tmp;
        QVERIFY(tmp.isValid());

        QTcpServer srv;
        QVERIFY(srv.listen(QHostAddress::LocalHost, 0));
        QStringList paths;
        int mode = 0;  // 0 = 200 ok, 1 = hold open, 2 = 404
        QList<QTcpSocket *> held;
        QObject::connect(&srv, &QTcpServer::newConnection, &srv, [&] {
            while (QTcpSocket *s = srv.nextPendingConnection()) {
                QObject::connect(s, &QTcpSocket::readyRead, s, [s, &paths, &mode, &held] {
                    const QByteArray req = s->readAll();
                    const QByteArray firstLine = req.split('\n').value(0).trimmed();
                    const QString path = QString::fromUtf8(firstLine.split(' ').value(1));
                    if (path == u"/api/ai-limits"_s) {   // its own poll, tested in test_dockailimits
                        s->write("HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\nConnection: close\r\n\r\n");
                        s->disconnectFromHost();
                        return;
                    }
                    if (!path.isEmpty()) paths << path;
                    if (mode == 1) {
                        held << s;
                        return;
                    }
                    if (mode == 2) {
                        s->write("HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\nConnection: close\r\n\r\n");
                        s->disconnectFromHost();
                        return;
                    }
                    const QByteArray body = R"({"agents":[{"name":"a","mood":"idle"},{"name":"b","mood":"working"},{"name":"c","mood":"needs_you"}],"working":1})";
                    s->write("HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: "
                             + QByteArray::number(body.size()) + "\r\nConnection: close\r\n\r\n" + body);
                    s->disconnectFromHost();
                });
            }
        });

        QDir().mkpath(tmp.path() + u"/taos"_s);
        {
            QFile f(tmp.path() + u"/taos/session"_s);
            QVERIFY(f.open(QIODevice::WriteOnly));
            f.write(QStringLiteral("{\"base_url\":\"http://127.0.0.1:%1\",\"user_agent\":\"taos-test\",\"session\":\"test-tok\"}")
                        .arg(srv.serverPort()).toUtf8());
            f.close();
            QVERIFY(f.setPermissions(QFileDevice::ReadOwner | QFileDevice::WriteOwner));
        }

        DockMetrics m(QDBusConnection(u"metrics-http-none"_s));
        m.setRuntimeDir(tmp.path());
        m.setLocked(false);
        m.setVisible(true);  // triggers immediate fetch of /api/agents/working

        QTRY_VERIFY_WITH_TIMEOUT(m.agentsAvailable(), 3000);
        QCOMPARE(m.agentsWorking(), 1);
        QCOMPARE(m.agentStates(), (QVariantList{true, false, false}));  // working square first
        QVERIFY(!m.limitsAvailable());
        QCOMPARE(paths, QStringList{u"/api/agents/working"_s});

        // Slow controller: second pollController() while first is in flight must NOT stack another request.
        mode = 1;
        paths.clear();
        m.pollController();
        QVERIFY(m.agentsRequestInFlight());
        m.pollController();
        QTRY_COMPARE_WITH_TIMEOUT(paths.size(), 1, 2000);
        QTest::qWait(50);
        QCOMPARE(paths.size(), 1);
        for (QTcpSocket *s : held) {
            s->write("HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\nConnection: close\r\n\r\n");
            s->disconnectFromHost();
        }
        held.clear();
        QTRY_VERIFY_WITH_TIMEOUT(!m.agentsAvailable(), 3000);
        QVERIFY(!m.agentsRequestInFlight());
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

            // Switch off disk via DockSettings (same path as right-click menu and the Customise screen).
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
