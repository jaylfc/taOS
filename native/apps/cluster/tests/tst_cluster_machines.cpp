// SPDX-License-Identifier: AGPL-3.0-or-later
// Machines, read only: the workers list, on or away, the controller's role,
// and hardware only where the controller actually sent a figure.
#include "apphost.h"
#include "clustermachines.h"

#include <QJsonDocument>

using namespace Qt::StringLiterals;
using namespace Taos::Apps;

class TstClusterMachines : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    AppHost *m_host = nullptr;
    ClusterMachines *m_eng = nullptr;

    int workerGets() const
    {
        return QJsonDocument::fromJson(m_fake->get("/__fake/cluster")).object().value(u"worker_gets"_s).toInt();
    }
    void start(const QJsonObject &extra = {})
    {
        delete m_eng;
        m_eng = nullptr;
        QJsonObject cfg{{u"machines"_s, u"seed"_s}, {u"machines_fail"_s, 0}, {u"machines_delay_ms"_s, 0},
                        {u"machines_object"_s, false}};
        for (auto it = extra.constBegin(); it != extra.constEnd(); ++it)
            cfg.insert(it.key(), it.value());
        m_fake->config(cfg);
        if (!m_host) {
            m_host = new AppHost(m_fake->url(), u"alex"_s, u"hunter2-secret-pw"_s, u"my.taos.cluster"_s);
            QVERIFY(m_host->waitSignedIn());
        }
        QVERIFY(m_host->session().client()->setBaseUrl(m_fake->url().toString()));
        m_eng = new ClusterMachines;
        m_eng->setSession(&m_host->session());
        m_eng->setRunning(true);
    }
    void ready() { QVERIFY(waitFor([this] { return m_eng->loaded() && !m_eng->loading(); })); }
    QVariantMap at(const QString &name) const { return m_eng->machine(name); }
    static QVariantMap sec(const QVariantMap &m, const QString &key) { return m.value(key).toMap(); }

private Q_SLOTS:
    void initTestCase()
    {
        m_fake = new FakeHost;
        QVERIFY(m_fake->ok());
    }
    void cleanupTestCase()
    {
        delete m_eng;
        delete m_host;
        delete m_fake;
    }
    void cleanup()
    {
        delete m_eng;
        m_eng = nullptr;
    }

    // ---- which machine -------------------------------------------------------
    QString shownName(const QString &id) const { return at(id).value(u"name"_s).toString(); }
    void sitting(const QString &controller, const QVariant &here, const QString &sameName = QString())
    {
        QJsonObject extra{{u"sitting"_s, QJsonObject{{u"controller"_s, controller},
                                                     {u"here"_s, QJsonValue::fromVariant(here)}}}};
        if (!sameName.isEmpty())
            extra.insert(u"same_name"_s, sameName);
        start(extra);
        ready();
    }

    void on_a_worker_the_controller_is_named_and_this_computer_is_only_this_one()
    {
        sitting(u"hearth"_s, u"gpu-box"_s);
        QTRY_COMPARE(shownName(u"gpu-box"_s), u"gpu-box, this computer"_s);
        QCOMPARE(shownName(u"local"_s), u"hearth, Controller"_s);
    }

    void on_the_controller_it_is_named_and_marked_this_computer()
    {
        sitting(u"hearth"_s, u""_s);
        QTRY_COMPARE(shownName(u"local"_s), u"hearth, Controller, this computer"_s);
        QCOMPARE(shownName(u"gpu-box"_s), u"gpu-box"_s);
    }

    void a_worker_named_like_the_controller_is_another_machine()
    {
        sitting(u"hearth"_s, u"hearth"_s, u"hearth"_s);
        QTRY_COMPARE(shownName(u"hearth"_s), u"hearth, this computer"_s);
        QCOMPARE(shownName(u"local"_s), u"hearth, Controller"_s);
    }

    void a_rename_shows_while_the_app_is_open()
    {
        sitting(u"hearth"_s, u"gpu-box"_s);
        QTRY_COMPARE(shownName(u"local"_s), u"hearth, Controller"_s);
        m_fake->config({{u"sitting"_s, QJsonObject{{u"controller"_s, u"loft"_s}, {u"here"_s, u"gpu-box"_s}}}});
        m_eng->refresh();
        QTRY_COMPARE(shownName(u"local"_s), u"loft, Controller"_s);
    }

    void an_unreachable_controller_keeps_the_names()
    {
        sitting(u"hearth"_s, u"gpu-box"_s);
        QTRY_COMPARE(shownName(u"gpu-box"_s), u"gpu-box, this computer"_s);
        m_fake->config({{u"machines_fail"_s, 500}});
        m_eng->refresh();
        QTRY_VERIFY(!m_eng->errorText().isEmpty());
        QCOMPARE(shownName(u"local"_s), u"hearth, Controller"_s);
        QCOMPARE(shownName(u"gpu-box"_s), u"gpu-box, this computer"_s);
    }

    void an_old_controller_gives_names_and_never_this_device()
    {
        start();
        ready();
        QCOMPARE(shownName(u"local"_s), u"Controller"_s);
        QCOMPARE(shownName(u"gpu-box"_s), u"gpu-box"_s);
    }

    void the_list_keeps_the_controllers_order_and_reads_the_workers_route()
    {
        const int before = workerGets();
        start();
        ready();
        QVERIFY(workerGets() > before);
        QStringList names, roles, here, hues;
        for (const QVariant &v : m_eng->machines()) {
            const QVariantMap m = v.toMap();
            names << m.value(u"name"_s).toString();
            roles << m.value(u"role"_s).toString();
            here << m.value(u"presenceWords"_s).toString();
            hues << m.value(u"hue"_s).toString();
        }
        QCOMPARE(names, (QStringList{u"Controller"_s, u"gpu-box"_s, u"shed"_s, u"quiet"_s}));
        QCOMPARE(roles, (QStringList{u"Chat and embeddings"_s, u"Pictures and speech"_s, u"Embeddings"_s, u"Worker"_s}));
        QCOMPARE(here, (QStringList{u"On"_s, u"On"_s, u"Away"_s, u"On"_s}));
        QCOMPARE(hues, (QStringList{u"blue"_s, u"teal"_s, u"green"_s, u"orange"_s}));
        QVERIFY(!hues.contains(u"red"_s));
        QVERIFY(at(u"local"_s).value(u"controller"_s).toBool());
        QVERIFY(!at(u"gpu-box"_s).value(u"controller"_s).toBool());
        QVERIFY(at(u"shed"_s).value(u"offline"_s).toBool());
        QVERIFY(!at(u"quiet"_s).value(u"offline"_s).toBool());
        QCOMPARE(at(u"local"_s).value(u"glyph"_s).toString(), u"server"_s);
        QCOMPARE(at(u"local"_s).value(u"presence"_s).toString(), u"on"_s);
        QCOMPARE(at(u"shed"_s).value(u"presence"_s).toString(), u"away"_s);

        m_eng->select(u"local"_s);
        QCOMPARE(m_eng->selectedId(), u"local"_s);
        m_fake->config({{u"machines_delay_ms"_s, 400}});
        QMetaObject::invokeMethod(&m_host->session(), "userChanged");
        QCOMPARE(m_eng->count(), 0);
        QCOMPARE(m_eng->selectedId(), QString());
        QVERIFY(waitFor([this] {
            return m_eng->count() == 4 && at(u"local"_s).value(u"role"_s).toString() == u"Chat and embeddings"_s;
        }));
    }

    void an_away_machine_stays_in_the_list()
    {
        start();
        ready();
        QCOMPARE(at(u"shed"_s).value(u"name"_s).toString(), u"shed"_s);
        QCOMPARE(at(u"shed"_s).value(u"presenceWords"_s).toString(), u"Away"_s);
        QCOMPARE(at(u"shed"_s).value(u"role"_s).toString(), u"Embeddings"_s);
        QVERIFY(at(u"shed"_s).value(u"offline"_s).toBool());
    }

    void processor_memory_storage_and_every_graphics_card()
    {
        start();
        ready();
        const QVariantMap local = at(u"local"_s);
        const QVariantMap cpu = sec(local, u"processor"_s);
        QVERIFY(cpu.value(u"shown"_s).toBool());
        QCOMPARE(cpu.value(u"name"_s).toString(), u"AMD Ryzen 9 7950X"_s);
        QCOMPARE(cpu.value(u"meta"_s).toString(), u"16 cores · x86_64"_s);
        QVERIFY(cpu.value(u"hasUse"_s).toBool());
        QCOMPARE(cpu.value(u"useText"_s).toString(), u"42%"_s);

        const QVariantMap mem = sec(local, u"memory"_s);
        QVERIFY(mem.value(u"shown"_s).toBool());
        QCOMPARE(mem.value(u"text"_s).toString(), u"32 GB of 64 GB"_s);
        QVERIFY(mem.value(u"hasUse"_s).toBool());
        QCOMPARE(mem.value(u"useText"_s).toString(), u"50%"_s);

        const QVariantMap disk = sec(local, u"storage"_s);
        QVERIFY(disk.value(u"shown"_s).toBool());
        QVERIFY2(disk.value(u"text"_s).toString().contains(u"500 GB free of 2000 GB"_s),
                 qPrintable(disk.value(u"text"_s).toString()));
        QVERIFY(disk.value(u"text"_s).toString().contains(u"nvme"_s));
        QVERIFY(disk.value(u"hasUse"_s).toBool());
        QCOMPARE(disk.value(u"useText"_s).toString(), u"75%"_s);

        const QVariantList gpus = local.value(u"graphics"_s).toList();
        QCOMPARE(gpus.size(), 2);
        QCOMPARE(gpus.at(0).toMap().value(u"name"_s).toString(), u"NVIDIA RTX 4090"_s);
        QCOMPARE(gpus.at(0).toMap().value(u"meta"_s).toString(), u"24 GB"_s);
        QVERIFY(gpus.at(0).toMap().value(u"hasUse"_s).toBool());
        QCOMPARE(gpus.at(0).toMap().value(u"useText"_s).toString(), u"61%"_s);
        QCOMPARE(gpus.at(1).toMap().value(u"name"_s).toString(), u"NVIDIA RTX 3060"_s);
        QCOMPARE(gpus.at(1).toMap().value(u"meta"_s).toString(), u"12 GB"_s);
        QVERIFY(!gpus.at(1).toMap().value(u"hasUse"_s).toBool());
        QCOMPARE(gpus.at(1).toMap().value(u"useText"_s).toString(), QString());

        const QVariantMap box = at(u"gpu-box"_s);
        QCOMPARE(sec(box, u"processor"_s).value(u"name"_s).toString(), u"Intel Core i7-12700K"_s);
        QCOMPARE(sec(box, u"processor"_s).value(u"meta"_s).toString(), u"12 cores"_s);
        QCOMPARE(sec(box, u"processor"_s).value(u"useText"_s).toString(), u"15%"_s);
        QCOMPARE(sec(box, u"memory"_s).value(u"text"_s).toString(), u"32 GB"_s);
        QVERIFY(!sec(box, u"memory"_s).value(u"hasUse"_s).toBool());
        QCOMPARE(sec(box, u"storage"_s).value(u"text"_s).toString(), u"512 GB"_s);
        QVERIFY(!sec(box, u"storage"_s).value(u"hasUse"_s).toBool());
        const QVariantList one = box.value(u"graphics"_s).toList();
        QCOMPARE(one.size(), 1);
        QCOMPARE(one.at(0).toMap().value(u"name"_s).toString(), u"NVIDIA RTX 3090"_s);
        QCOMPARE(one.at(0).toMap().value(u"meta"_s).toString(), u"24 GB"_s);
        QCOMPARE(one.at(0).toMap().value(u"useText"_s).toString(), u"33%"_s);
    }

    void a_value_the_controller_does_not_give_is_left_out()
    {
        start();
        ready();
        const QVariantMap shed = at(u"shed"_s);
        QCOMPARE(shed.value(u"name"_s).toString(), u"shed"_s);
        const QVariantMap cpu = sec(shed, u"processor"_s);
        QVERIFY(cpu.value(u"shown"_s).toBool());
        QCOMPARE(cpu.value(u"name"_s).toString(), u"Raspberry Pi"_s);
        QVERIFY(!cpu.value(u"hasUse"_s).toBool());
        QCOMPARE(cpu.value(u"useText"_s).toString(), QString());
        QVERIFY(!sec(shed, u"memory"_s).value(u"shown"_s).toBool());
        QVERIFY(!sec(shed, u"storage"_s).value(u"shown"_s).toBool());
        QVERIFY(shed.value(u"graphics"_s).toList().isEmpty());
        const QString shedBlob = QString::fromUtf8(QJsonDocument::fromVariant(shed).toJson());
        QVERIFY2(!shedBlob.contains(u"0 GB"_s) && !shedBlob.contains(u"0%"_s), qPrintable(shedBlob));

        const QVariantMap quiet = at(u"quiet"_s);
        QCOMPARE(quiet.value(u"role"_s).toString(), u"Worker"_s);
        QCOMPARE(quiet.value(u"presenceWords"_s).toString(), u"On"_s);
        QVERIFY(!sec(quiet, u"processor"_s).value(u"shown"_s).toBool());
        QVERIFY(!sec(quiet, u"memory"_s).value(u"shown"_s).toBool());
        QVERIFY(!sec(quiet, u"storage"_s).value(u"shown"_s).toBool());
        QVERIFY(quiet.value(u"graphics"_s).toList().isEmpty());
        const QString quietBlob = QString::fromUtf8(QJsonDocument::fromVariant(quiet).toJson());
        QVERIFY2(!quietBlob.contains(u"0 GB"_s) && !quietBlob.contains(u"0%"_s), qPrintable(quietBlob));
    }

    void a_controller_with_no_capabilities_and_a_board_use_plain_roles()
    {
        start({{u"machines"_s, u"roles"_s}});
        ready();
        QCOMPARE(at(u"local"_s).value(u"role"_s).toString(), u"Runs the cluster"_s);
        QVERIFY(at(u"local"_s).value(u"controller"_s).toBool());
        QCOMPARE(at(u"local"_s).value(u"presenceWords"_s).toString(), u"On"_s);
        QCOMPARE(at(u"pico"_s).value(u"role"_s).toString(), u"Board"_s);
        QCOMPARE(at(u"pico"_s).value(u"glyph"_s).toString(), u"cpu"_s);
        QCOMPARE(at(u"pico"_s).value(u"presenceWords"_s).toString(), u"Away"_s);
        QVERIFY(at(u"pico"_s).value(u"offline"_s).toBool());
        QCOMPARE(at(u"studio"_s).value(u"role"_s).toString(), u"Chat, embeddings and pictures"_s);
        QCOMPARE(at(u"custom"_s).value(u"role"_s).toString(), u"Chat and MyTool"_s);
    }

    void an_empty_machine_list_is_the_controllers_answer()
    {
        const int before = workerGets();
        start({{u"machines"_s, u"empty"_s}});
        ready();
        QVERIFY(workerGets() > before);
        QCOMPARE(m_eng->count(), 0);
        QCOMPARE(m_eng->errorKind(), QString());
        QCOMPARE(m_eng->errorText(), QString());
    }

    void the_machine_list_stays_loading_until_the_controller_answers()
    {
        start({{u"machines_delay_ms"_s, 400}});
        QVERIFY(m_eng->loading());
        QVERIFY(!m_eng->loaded());
        ready();
        QCOMPARE(m_eng->count(), 4);
    }

    void a_first_machine_load_with_the_controller_away_is_not_an_empty_list()
    {
        if (!m_host) {
            m_host = new AppHost(m_fake->url(), u"alex"_s, u"hunter2-secret-pw"_s, u"my.taos.cluster"_s);
            QVERIFY(m_host->waitSignedIn());
        }
        const QString url = m_host->session().client()->baseUrl();
        QVERIFY(m_host->session().client()->setBaseUrl(u"http://127.0.0.1:1"_s));
        m_eng = new ClusterMachines;
        m_eng->setSession(&m_host->session());
        m_eng->setRunning(true);
        QVERIFY(waitFor([this] { return !m_eng->loading() && m_eng->errorKind() == u"network"_s; }));
        QVERIFY(!m_eng->loaded());
        QCOMPARE(m_eng->count(), 0);
        QVERIFY2(m_eng->errorText().contains(u"reach"_s), qPrintable(m_eng->errorText()));
        QVERIFY(m_host->session().client()->setBaseUrl(url));
    }

    void a_later_failure_keeps_the_machine_list()
    {
        start();
        ready();
        QCOMPARE(m_eng->count(), 4);
        const QString url = m_host->session().client()->baseUrl();
        QVERIFY(m_host->session().client()->setBaseUrl(u"http://127.0.0.1:1"_s));
        m_eng->refresh();
        QVERIFY(waitFor([this] { return m_eng->errorKind() == u"network"_s; }));
        QCOMPARE(m_eng->count(), 4);
        QCOMPARE(at(u"local"_s).value(u"role"_s).toString(), u"Chat and embeddings"_s);
        QVERIFY(m_eng->loaded());
        QVERIFY2(m_eng->errorText().contains(u"reach"_s), qPrintable(m_eng->errorText()));
        QVERIFY(m_host->session().client()->setBaseUrl(url));
    }

    void a_workers_body_that_is_not_a_list_is_not_a_row_of_zeros()
    {
        start({{u"machines_object"_s, true}});
        QVERIFY(waitFor([this] { return m_eng->errorKind() == u"decode"_s; }));
        QVERIFY(!m_eng->loaded());
        QCOMPARE(m_eng->count(), 0);
    }

    void refresh_when_the_window_becomes_active()
    {
        start();
        ready();
        QCOMPARE(at(u"local"_s).value(u"role"_s).toString(), u"Chat and embeddings"_s);
        m_eng->setWindowActive(true);
        m_fake->config({{u"machines"_s, u"roles"_s}});
        m_eng->setWindowActive(false);
        QCOMPARE(at(u"local"_s).value(u"role"_s).toString(), u"Chat and embeddings"_s);
        m_eng->setWindowActive(true);
        QVERIFY(waitFor([this] { return at(u"local"_s).value(u"role"_s).toString() == u"Runs the cluster"_s; }));
    }
};

QTEST_MAIN(TstClusterMachines)
#include "tst_cluster_machines.moc"
