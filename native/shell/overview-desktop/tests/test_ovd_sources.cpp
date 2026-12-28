// SPDX-License-Identifier: AGPL-3.0-or-later
// The overview desktop's data sources: local figures, GPU discovery with no hardcoding, the controller's
// answers shaped for the board, pools, the widget file and the text summaries agents read.
#include <QDir>
#include <QFile>
#include <QJsonDocument>
#include <QSignalSpy>
#include <QtTest>

#include "appsfeed.h"
#include "boardstate.h"
#include "controllerfeed.h"
#include "gpus.h"
#include "localstats.h"
#include "pools.h"
#include "theme.h"
#include "wallpaper.h"
#include "widgetconfig.h"

static QByteArray fx(const char *name) {
    QFile f(QStringLiteral(OVD_FIXTURES "/") + QLatin1String(name));
    return f.open(QIODevice::ReadOnly) ? f.readAll() : QByteArray();
}
static QVariant fxJson(const char *name) { return QJsonDocument::fromJson(fx(name)).toVariant(); }

class TestOvdSources : public QObject {
    Q_OBJECT
    QTemporaryDir m_tmp;

    // A /sys/class/drm look-alike: cardN/device -> ../../pci/<address>, the way the kernel lays it out.
    void card(const QString &root, int n, const QString &pci, const QString &vendor, const QString &driver,
              const QMap<QString, QString> &devFiles = {}, const QMap<QString, QString> &cardFiles = {}) {
        const QString pciDir = root + QStringLiteral("/pci/") + pci;
        QVERIFY(QDir().mkpath(pciDir));
        QVERIFY(QDir().mkpath(root + QStringLiteral("/drivers/") + driver));
        auto put = [](const QString &p, const QString &v) { QFile f(p); QVERIFY(f.open(QIODevice::WriteOnly)); f.write(v.toUtf8() + "\n"); };
        put(pciDir + QStringLiteral("/vendor"), vendor);
        QVERIFY(QFile::link(QStringLiteral("../drivers/") + driver, pciDir + QStringLiteral("/driver")));
        for (auto it = devFiles.begin(); it != devFiles.end(); ++it) put(pciDir + QLatin1Char('/') + it.key(), it.value());
        const QString c = root + QStringLiteral("/drm/card") + QString::number(n);
        QVERIFY(QDir().mkpath(c));
        QVERIFY(QFile::link(QStringLiteral("../../pci/") + pci, c + QStringLiteral("/device")));
        for (auto it = cardFiles.begin(); it != cardFiles.end(); ++it) put(c + QLatin1Char('/') + it.key(), it.value());
    }

private slots:
    void cpuAndMemory() {
        LocalStats::Cpu a, b;
        int cores = 0;
        QVERIFY(LocalStats::parseCpu(fx("proc-stat-1"), &a, &cores));
        QCOMPARE(cores, 2);
        QVERIFY(LocalStats::parseCpu(fx("proc-stat-2"), &b, nullptr));
        QCOMPARE(100.0 * double(b.busy - a.busy) / double(b.total - a.total), 25.0);
        double used = 0, total = 0;
        QVERIFY(LocalStats::parseMem(fx("meminfo"), &used, &total));
        QCOMPARE(total, 16000000.0 * 1024);
        QCOMPARE(used, 10000000.0 * 1024);   // total minus available, not minus free
        QVERIFY(!LocalStats::parseMem("garbage", &used, &total));
    }

    // Unknown is never shown as zero: a /proc we cannot read gives -1.
    void unreadableProcIsUnknown() {
        LocalStats l;
        l.setProcRoot(m_tmp.path() + QStringLiteral("/nothing"));
        l.tick();
        QCOMPARE(l.cpuPercent(), -1.0);
        QCOMPARE(l.memTotalBytes(), -1.0);
    }

    void mountFilter() {
        QVERIFY(LocalStats::showMount("/dev/mapper/root", "ext4", "/"));
        QVERIFY(LocalStats::showMount("/dev/sda1", "ext4", "/mnt/data1"));
        QVERIFY(!LocalStats::showMount("tmpfs", "tmpfs", "/run"));
        QVERIFY(!LocalStats::showMount("/dev/nvme0n1p1", "vfat", "/boot/efi"));
        QVERIFY(!LocalStats::showMount("/dev/loop3", "squashfs", "/snap/x"));
        QVERIFY(!LocalStats::showMount("/dev/sdb", "ext4", "/var/lib/incus/storage-pools/x"));
    }

    // Mixed GPUs: an Intel iGPU driving the display, two NVIDIA cards, an AMD card; nothing assumed.
    void gpusMixed() {
        const QString root = m_tmp.path() + QStringLiteral("/sys1");
        card(root, 0, "0000:01:00.0", "0x10de", "nvidia");
        card(root, 1, "0000:00:02.0", "0x8086", "i915", {}, {{"gt_act_freq_mhz", "650"}, {"gt_max_freq_mhz", "1300"}});
        card(root, 2, "0000:03:00.0", "0x1002", "amdgpu", {{"gpu_busy_percent", "12"}, {"mem_info_vram_used", "1073741824"}, {"mem_info_vram_total", "8589934592"}});
        QVERIFY(QDir().mkpath(root + "/drm/card1-HDMI-A-1"));
        QFile st(root + "/drm/card1-HDMI-A-1/status");
        QVERIFY(st.open(QIODevice::WriteOnly));
        st.write("connected\n");
        st.close();
        QVERIFY(QDir().mkpath(root + "/drm/renderD128"));   // not a card
        QVector<Gpus::Card> c = Gpus::scan(root + "/drm");
        QCOMPARE(c.size(), 3);
        QCOMPARE(c[0].vendor, QStringLiteral("NVIDIA"));
        QCOMPARE(c[0].pci, QStringLiteral("0000:01:00.0"));
        QCOMPARE(c[0].busy, -1.0);                           // until nvidia-smi answers
        QCOMPARE(c[1].vendor, QStringLiteral("Intel"));
        QVERIFY(c[1].display);
        QCOMPARE(c[1].freqMhz, 650.0);
        QCOMPARE(c[1].busy, -1.0);                           // Intel reports no busy figure: unknown
        QCOMPARE(c[2].vendor, QStringLiteral("AMD"));
        QCOMPARE(c[2].busy, 12.0);
        QCOMPARE(c[2].vramTotal, 8589934592.0);
        Gpus::applyNvidiaSmi("00000000:01:00.0, NVIDIA GeForce RTX 3090, 37, 14336, 24576, 54\n", &c);
        QCOMPARE(c[0].name, QStringLiteral("NVIDIA GeForce RTX 3090"));
        QCOMPARE(c[0].busy, 37.0);
        QCOMPARE(c[0].vramTotal, 24576.0 * 1024 * 1024);
        QCOMPARE(c[0].tempC, 54.0);
    }

    void gpusNone() {
        const QString root = m_tmp.path() + QStringLiteral("/sys0");
        QVERIFY(QDir().mkpath(root + "/drm"));
        QVERIFY(Gpus::scan(root + "/drm").isEmpty());
    }

    void pciNormalise() {
        QCOMPARE(Gpus::normalisePci("00000000:01:00.0"), QStringLiteral("0000:01:00.0"));
        QCOMPARE(Gpus::normalisePci("0000:0A:00.0"), QStringLiteral("0000:0a:00.0"));
    }

    // a paired worker may itself be called "local" or "controller": the name never makes it the controller
    void aWorkerUnderAReservedNameIsAWorker() {
        QHash<QString, QString> gpus;
        const QVariantList older{QVariantMap{{"name", "local"}, {"platform", "linux"}},
                                 QVariantMap{{"name", "controller"}, {"platform", "linux"}}};
        for (const QVariant &v : ControllerFeed::shapeWorkers(older, "studio", 100, &gpus))
            QVERIFY(!v.toMap().value("controller").toBool());
        // a controller that sends the fields but could not tell which machine this is
        const QVariantList untold{QVariantMap{{"name", "local"}, {"device_id", QVariant::fromValue(nullptr)},
                                              {"is_controller", QVariant::fromValue(nullptr)}}};
        const QVariantMap w = ControllerFeed::shapeWorkers(untold, "studio", 100, &gpus,
                                                          {{"device_id", "dl-1"}, {"controller", QVariantMap{{"device_id", "dl-1"}}}})
                                  .first().toMap();
        QVERIFY(!w.value("controller").toBool());
        QVERIFY(!w.value("self").toBool());
        // a null id matches nothing, also on a row that says it is the controller's
        QVERIFY(!ControllerFeed::shapeWorkers(QVariantList{QVariantMap{{"name", "local"}, {"device_id", QVariant::fromValue(nullptr)},
                                                                      {"is_controller", true}}},
                                              "studio", 100, &gpus,
                                              {{"device_id", "dl-1"}, {"controller", QVariantMap{{"device_id", "dl-1"}}}})
                     .first().toMap().value("self").toBool());
        // an agent's device row says itself whether it is on the controller
        QVERIFY(!ControllerFeed::shapeWorkers(QVariantList{QVariantMap{{"name", "local"}, {"local", false}}}, "studio", 100, &gpus)
                     .first().toMap().value("controller").toBool());
    }

    void machinesAreToldApartById() {
        const QVariantMap hearth{{"device_id", "dl-1"}, {"device_name", "hearth"}, {"is_controller", true}};
        QVariantMap local = hearth, twin{{"name", "hearth"}, {"device_id", "worker:hearth:aaaa"}, {"is_controller", false}};
        local.insert("name", "local");
        local.insert("platform", "local");
        const QVariantList rows{local, twin};
        QHash<QString, QString> gpus;
        const auto shown = [&](const QVariantList &list, const QString &host, const QVariantMap &who) {
            QStringList out;
            for (const QVariant &v : ControllerFeed::shapeWorkers(list, host, 100, &gpus, who)) {
                const QVariantMap m = v.toMap();
                out << m.value("name").toString() + (m.value("self").toBool() ? "*" : "");
            }
            return out;
        };
        // on the worker that carries the controller's name
        QCOMPARE(shown(rows, "hearth", {{"device_id", "worker:hearth:aaaa"}, {"controller", hearth}}),
                 (QStringList{"hearth*", "hearth, Controller"}));
        // on the controller
        QCOMPARE(shown(rows, "hearth", {{"device_id", "dl-1"}, {"controller", hearth}}),
                 (QStringList{"hearth, Controller*", "hearth"}));
        // an older controller: names only, and no host name makes a row this computer
        const QVariantList old{QVariantMap{{"name", "local"}, {"platform", "local"}}, QVariantMap{{"name", "studio"}}};
        QCOMPARE(shown(old, "studio", {}), (QStringList{"Controller", "studio"}));
    }

    void feedShapes() {
        QHash<QString, QString> names;
        // signed in on the worker called studio
        const QVariantMap who{{"device_id", "worker:studio:aaaa"},
                              {"controller", QVariantMap{{"device_id", "dl-1"}, {"device_name", "hearth"}}}};
        QVariantList rows = fxJson("workers.json").toList();
        for (QVariant &v : rows) {
            QVariantMap m = v.toMap();
            m.insert("device_id", "worker:" + m.value("name").toString() + ":aaaa");
            m.insert("is_controller", false);
            v = m;
        }
        const QVariantList w = ControllerFeed::shapeWorkers(rows, "studio", 1000000000, &names, who);
        QCOMPARE(w.size(), 3);
        QCOMPARE(w[0].toMap().value("name").toString(), QStringLiteral("studio"));
        QVERIFY(w[0].toMap().value("self").toBool());
        QCOMPARE(w[0].toMap().value("gpus").toInt(), 3);
        QCOMPARE(w[1].toMap().value("gpus").toInt(), 0);       // type "none" is not a card
        QCOMPARE(w[2].toMap().value("online").toBool(), false);
        QCOMPARE(w[2].toMap().value("lastSeenSecs").toDouble(), 7200.0);
        QCOMPARE(names.value("0000:01:00.0"), QStringLiteral("NVIDIA GeForce RTX 3090"));
        const QVariantList a = ControllerFeed::shapeAgents(fxJson("agents.json"));
        QCOMPARE(a.size(), 4);
        QCOMPARE(a[0].toMap().value("status").toString(), QStringLiteral("running"));
        bool pausedShown = false;
        for (const QVariant &v : a) pausedShown |= v.toMap().value("name") == "Scout" && v.toMap().value("status") == "paused";
        QVERIFY(pausedShown);                                   // paused wins over the process state
        const QVariantList d = ControllerFeed::shapeDecisions(fxJson("decisions.json"));
        QCOMPARE(d.size(), 2);                                  // answered ones are not waiting
        QCOMPARE(d[0].toMap().value("id").toString(), QStringLiteral("dec-1"));   // newest first
        int unread = 0;
        const QVariantList n = ControllerFeed::shapeNotifications(fxJson("notifications.json"), &unread);
        QCOMPARE(unread, 2);                                    // the task event is fleet activity, not for the person
        QCOMPARE(n.size(), 2);
        QCOMPARE(n[0].toMap().value("title").toString(), QStringLiteral("Backup is off"));
        QVERIFY(!ControllerFeed::forPerson({{"source", "task.closed"}, {"level", "warning"}}));
        QVERIFY(ControllerFeed::forPerson({{"source", "grant.requested"}, {"level", "info"}}));
        QVERIFY(ControllerFeed::forPerson({{"source", "agent.failed"}, {"level", "error"}}));
        QVERIFY(!ControllerFeed::forPerson({{"source", "agent.finished"}, {"level", "info"}}));
        QVERIFY(!ControllerFeed::forPerson({{"source", "grant.requested"}, {"read", true}}));
    }

    // The controller's stream carries every event (project tasks many a second): only the board's kinds refetch.
    void streamFilter() {
        using R = ControllerFeed::Refetch;
        QCOMPARE(ControllerFeed::refetchFor(QStringLiteral("notification.added")), R::Attention);
        QCOMPARE(ControllerFeed::refetchFor(QStringLiteral("decision.answered")), R::Attention);
        QCOMPARE(ControllerFeed::refetchFor(QStringLiteral("agent.status")), R::All);
        QCOMPARE(ControllerFeed::refetchFor(QStringLiteral("worker.offline")), R::All);
        QCOMPARE(ControllerFeed::refetchFor(QStringLiteral("projects.task.changed")), R::None);
        QCOMPARE(ControllerFeed::refetchFor(QString()), R::None);
    }

    void pools() {
        QVariantList l;
        QVERIFY(Pools::parse(fx("incus-storage.json"), &l));
        QCOMPARE(l.size(), 2);
        QCOMPARE(l[0].toMap().value("usedBy").toInt(), 2);
        QCOMPARE(l[1].toMap().value("state").toString(), QStringLiteral("Unavailable"));
        QVERIFY(!Pools::parse("Error: not allowed", &l));
    }

    void widgetFile() {
        const QString p = m_tmp.path() + QStringLiteral("/cfg/overview.json");
        QCOMPARE(WidgetConfig::visible(p), WidgetConfig::builtins());          // no file: everything
        QVERIFY(WidgetConfig::setVisible(p, "cluster", false));
        QVERIFY(!WidgetConfig::visible(p).contains("cluster"));
        QCOMPARE(WidgetConfig::visible(p).size(), WidgetConfig::builtins().size() - 1);
        QVERIFY(WidgetConfig::setVisible(p, "cluster", true));
        QCOMPARE(WidgetConfig::visible(p), WidgetConfig::builtins());
        QString err;
        QVERIFY(!WidgetConfig::setVisible(p, "nope", false, &err));
        QVERIFY(err.contains("unknown widget"));
    }

    // The agent path: the board file carries every visible widget's words.
    void boardFileForAgents() {
        qputenv("TAOS_OVERVIEW_CONFIG", (m_tmp.path() + "/cfg2/overview.json").toUtf8());
        ControllerFeed feed(m_tmp.path(), "studio");
        QVariantList rows = fxJson("workers.json").toList();
        QVariantMap studio = rows.first().toMap();
        studio.insert("device_id", "worker:studio:aaaa");
        rows.first() = studio;
        feed.adopt(fxJson("agents.json"), rows, fxJson("decisions.json"), fxJson("notifications.json"),
                   fxJson("backup.json"), 1000000000, {{"device_id", "worker:studio:aaaa"}});
        WidgetConfigWatch widgets;
        const QString file = BoardState::filePath(m_tmp.path());
        BoardState b({nullptr, nullptr, &feed, nullptr, nullptr, nullptr, &widgets}, file);
        b.setActive(true);
        QFile f(file);
        QVERIFY(f.open(QIODevice::ReadOnly));
        const QVariantMap o = QJsonDocument::fromJson(f.readAll()).toVariant().toMap();
        QVERIFY(o.value("visible").toBool());
        QMap<QString, QVariantMap> byId;
        for (const QVariant &w : o.value("widgets").toList()) byId.insert(w.toMap().value("id").toString(), w.toMap());
        QCOMPARE(byId.size(), WidgetConfig::builtins().size());
        QCOMPARE(byId["attention"].value("summary").toString(), QStringLiteral("2 decision(s) waiting, 2 alert(s) for you"));
        QCOMPARE(byId["agents"].value("summary").toString(), QStringLiteral("2 of 4 agents running"));
        QCOMPARE(byId["cluster"].value("summary").toString(), QStringLiteral("2 of 3 devices online"));
        QVERIFY(byId["cluster"].value("rows").toStringList().contains("studio (this computer): online"));
        b.setActive(false);
        f.close();
        QVERIFY(f.open(QIODevice::ReadOnly));
        QVERIFY(!QJsonDocument::fromJson(f.readAll()).toVariant().toMap().value("visible").toBool());
        qunsetenv("TAOS_OVERVIEW_CONFIG");
    }

    void appsGrouping() {
        DesktopIndex idx;
        DesktopEntry host; host.id = "org.example.editor"; host.name = "Editor"; host.exec = "editor"; host.startupWMClass = "editor";
        DesktopEntry grp; grp.id = "dev-apps-browser"; grp.name = "Browser"; grp.exec = "browser"; grp.startupWMClass = "browser";
        grp.location = "app-group:dev-apps";
        idx.add(host);
        idx.add(grp);
        WindowInfo a; a.id = 1; a.appId = "editor"; a.focused = true;
        WindowInfo b; b.id = 2; b.appId = "editor";
        WindowInfo c; c.id = 3; c.appId = "browser"; c.location = "app-group:dev-apps";
        const QVariantList g = AppsFeed::group({c, a, b}, idx);
        QCOMPARE(g.size(), 2);
        QCOMPARE(g[0].toMap().value("kind").toString(), QStringLiteral("host"));      // this computer first
        const QVariantMap ed = g[0].toMap().value("apps").toList().first().toMap();
        QCOMPARE(ed.value("name").toString(), QStringLiteral("Editor"));
        QCOMPARE(ed.value("windows").toInt(), 2);
        QVERIFY(ed.value("focused").toBool());
        QCOMPARE(g[1].toMap().value("label").toString(), QStringLiteral("dev-apps"));
    }

    // A window that matches nothing and says no place is not put under "This computer".
    void appsWithAnUnknownPlace() {
        DesktopIndex idx;
        WindowInfo u; u.id = 1; u.appId = "mystery";
        WindowInfo h; h.id = 2; h.appId = "tool"; h.location = "host";
        const QVariantList g = AppsFeed::group({u, h}, idx);
        QCOMPARE(g.size(), 2);
        QCOMPARE(g[0].toMap().value("kind").toString(), QStringLiteral("host"));
        QCOMPARE(g[1].toMap().value("kind").toString(), QStringLiteral("unknown"));
    }

    void wallpaperQueuesRefreshWhileProcessRunning() {
        QTemporaryDir dir;
        QVERIFY(dir.isValid());
        const QString binDir = dir.path() + QStringLiteral("/bin");
        QVERIFY(QDir().mkpath(binDir));
        const QString p1 = dir.path() + QStringLiteral("/pic-1920x1080.png");
        const QString p2 = dir.path() + QStringLiteral("/pic-2560x1440.png");
        {
            QFile f1(p1); QVERIFY(f1.open(QIODevice::WriteOnly)); f1.write("1");
            QFile f2(p2); QVERIFY(f2.open(QIODevice::WriteOnly)); f2.write("2");
        }
        const QString stub = binDir + QStringLiteral("/taos-wallpaper");
        {
            QFile sf(stub);
            QVERIFY(sf.open(QIODevice::WriteOnly));
            sf.write(QStringLiteral("#!/bin/sh\nsleep 0.15\necho \"%1/pic-$5.png\"\n").arg(dir.path()).toUtf8());
            sf.close();
            QVERIFY(sf.setPermissions(QFileDevice::ReadOwner | QFileDevice::WriteOwner | QFileDevice::ExeOwner));
        }
        const QByteArray oldPath = qgetenv("PATH");
        qputenv("PATH", (binDir + QLatin1Char(':') + QString::fromLocal8Bit(oldPath)).toUtf8());
        qunsetenv("TAOS_OVD_WALLPAPER");

        Theme theme;
        Wallpaper wp(&theme);
        // Trigger two quick size changes while the slow stand-in is still running:
        // the second must be queued and run from finished() so we end on pic-2560x1440.png.
        wp.setSize(QSize(1920, 1080));
        wp.setSize(QSize(2560, 1440));
        QTRY_VERIFY_WITH_TIMEOUT(wp.source().endsWith(QStringLiteral("/pic-2560x1440.png")), 4000);

        qputenv("PATH", oldPath);
    }
};

QTEST_GUILESS_MAIN(TestOvdSources)
#include "test_ovd_sources.moc"
