// SPDX-License-Identifier: AGPL-3.0-or-later
// What the PC measures of itself, from invented /proc and /sys files with sums that can be checked by hand.
#include "readings.h"
#include <QDir>
#include <QFile>
#include <QJsonDocument>
#include <QSignalSpy>
#include <QTemporaryDir>
#include <QTest>

class TestReadings : public QObject {
    Q_OBJECT
    std::unique_ptr<QTemporaryDir> m_dir;

    void write(const QString &path, const QByteArray &text) {
        const QString full = m_dir->filePath(path);
        QVERIFY(QDir().mkpath(QFileInfo(full).path()));
        QFile file(full);
        QVERIFY(file.open(QIODevice::WriteOnly));
        file.write(text);
    }
    void drive(const QString &name, quint64 in, quint64 out, bool real = true) {
        write("sys/block/" + name + "/stat", "10 0 " + QByteArray::number(in) + " 5 10 0 " + QByteArray::number(out) + " 5 0 0 0\n");
        if (real) QVERIFY(QDir().mkpath(m_dir->filePath("sys/block/" + name + "/device")));
    }
    void net(const QString &name, quint64 in, quint64 out, bool real = true) {
        write("sys/class/net/" + name + "/statistics/rx_bytes", QByteArray::number(in) + "\n");
        write("sys/class/net/" + name + "/statistics/tx_bytes", QByteArray::number(out) + "\n");
        if (real) QVERIFY(QDir().mkpath(m_dir->filePath("sys/class/net/" + name + "/device")));
    }
    void nvidia(const QString &address, const QByteArray &model, const QByteArray &status, const QByteArray &slept) {
        write("proc/driver/nvidia/gpus/" + address + "/information", "Model: \t\t " + model + "\nIRQ: 1\n");
        write("sys/bus/pci/devices/" + address + "/power/runtime_status", status + "\n");
        write("sys/bus/pci/devices/" + address + "/power/runtime_suspended_time", slept + "\n");
    }
    static QList<QJsonObject> orbs(const QByteArray &json, const QString &kind) {
        QList<QJsonObject> out;
        const QJsonArray machines = QJsonDocument::fromJson(json).object()["machines"].toArray();
        if (machines.size() != 1 || !machines[0].toObject()["own"].toBool()) return out;
        for (const QJsonValue &orb : machines[0].toObject()["orbs"].toArray())
            if (orb.toObject()["kind"].toString() == kind) out.append(orb.toObject());
        return out;
    }

private slots:
    void init() { m_dir = std::make_unique<QTemporaryDir>(); QVERIFY(m_dir->isValid()); }

    void nothingThereIsNothingShown() {
        saver::Sampler sampler(m_dir->path());
        for (const double at : {0.0, 1.0}) {
            const QJsonArray machines = QJsonDocument::fromJson(sampler.look(at)).object()["machines"].toArray();
            QCOMPARE(machines.size(), 1);
            QVERIFY(machines[0].toObject()["orbs"].toArray().isEmpty());
        }
    }

    // Two cores with two threads each: 0 and 2, 1 and 3. Waiting for a drive is not work.
    void processorByCores() {
        for (int i = 0; i < 4; ++i)
            write(QString("sys/devices/system/cpu/cpu%1/topology/core_cpus_list").arg(i), i % 2 ? "1,3\n" : "0,2\n");
        write("proc/stat", "cpu  0 0 0 0 0 0 0 0 0 0\ncpu0 0 0 0 0 0 0 0 0 0 0\ncpu1 0 0 0 0 0 0 0 0 0 0\n"
                           "cpu2 0 0 0 0 0 0 0 0 0 0\ncpu3 0 0 0 0 0 0 0 0 0 0\nintr 5\n");
        saver::Sampler sampler(m_dir->path());
        QVERIFY(orbs(sampler.look(0), "cpu").isEmpty());
        write("proc/stat", "cpu  80 10 10 200 100 0 0 0 80 0\ncpu0 70 10 10 10 0 0 0 0 70 0\ncpu1 10 0 0 40 50 0 0 0 0 0\n"
                           "cpu2 0 0 0 100 0 0 0 0 0 0\ncpu3 0 0 0 50 50 0 0 0 0 0\nintr 5\n");
        const QList<QJsonObject> found = orbs(sampler.look(1), "cpu");
        QCOMPARE(found.size(), 1);
        QCOMPARE(found[0]["value"].toDouble(), 0.25);
        const QJsonArray cores = found[0]["cores"].toArray();
        QCOMPARE(cores.size(), 2);
        QCOMPARE(cores[0].toDouble(), 0.9);
        QCOMPARE(cores[1].toDouble(), 0.1);
    }

    // What the kernel can give back at once is free memory.
    void memory() {
        write("proc/meminfo", "MemTotal:  1000 kB\nMemFree:  100 kB\nMemAvailable:  600 kB\n");
        saver::Sampler sampler(m_dir->path());
        const QList<QJsonObject> found = orbs(sampler.look(0), "ram");
        QCOMPARE(found.size(), 1);
        QCOMPARE(found[0]["value"].toDouble(), 0.4);
    }

    // Only whole drives with hardware behind them, over the time that really passed.
    void drivesAndNetwork() {
        drive("sda", 1000, 1000);
        drive("dm-0", 1000, 1000, false);
        net("eth0", 5000, 5000);
        net("br0", 5000, 5000, false);
        saver::Sampler sampler(m_dir->path());
        const QByteArray first = sampler.look(10);
        QVERIFY(orbs(first, "disk").isEmpty() && orbs(first, "net").isEmpty());
        drive("sda", 3000, 2000);
        drive("dm-0", 90000, 90000, false);
        drive("sdb", 70000, 70000);   // new: only a start
        net("eth0", 6000, 9000);
        net("br0", 90000, 90000, false);
        const QByteArray second = sampler.look(12);
        QCOMPARE(orbs(second, "disk").value(0)["rate"].toDouble(), 3000 * 512 / 2.0);
        QCOMPARE(orbs(second, "net").value(0)["rate"].toDouble(), 2500.0);
        // Taken out and put in again it counts from 0: never less than nothing.
        drive("sda", 0, 0);
        QCOMPARE(orbs(sampler.look(13), "disk").value(0)["rate"].toDouble(), 0.0);
    }

    void graphicsCards() {
        nvidia("0000:01:00.0", "NVIDIA GeForce RTX 3090", "active", "0");
        nvidia("0000:02:00.0", "NVIDIA RTX A2000", "active", "0");
        write("sys/class/drm/card0/device/gpu_busy_percent", "37\n");
        write("sys/class/drm/card0-DP-1/device/gpu_busy_percent", "37\n");
        QList<QByteArray> asked;
        int let = 0;
        saver::Sampler sampler(m_dir->path(), [&asked](const QByteArray &a) -> std::optional<int> {
            asked.append(a);
            return a.startsWith("0000:01") ? 85 : 20;
        }, [&let] { ++let; });
        const QList<QJsonObject> found = orbs(sampler.look(0), "gpu");
        QCOMPARE(found.size(), 3);
        QCOMPARE(found[0]["name"].toString(), "RTX 3090");
        QCOMPARE(found[0]["value"].toDouble(), 0.85);
        QCOMPARE(found[1]["name"].toString(), "RTX A2000");
        QCOMPARE(found[1]["value"].toDouble(), 0.2);
        QCOMPARE(found[2]["value"].toDouble(), 0.37);
        QVERIFY(!found[2].contains("name"));
        sampler.look(1);
        QCOMPARE(asked.size(), 4);   // cards that never sleep: every time
        QCOMPARE(let, 0);
    }

    // A sleeping card is shown dark and is not asked; one that slept before is asked seldom and let go each time.
    void aSleepingCardSleepsOn() {
        nvidia("0000:01:00.0", "NVIDIA GeForce RTX 3060", "suspended", "900");
        int asked = 0, let = 0;
        saver::Sampler sampler(m_dir->path(), [&asked](const QByteArray &) -> std::optional<int> { ++asked; return 50; },
                               [&let] { ++let; });
        const QList<QJsonObject> found = orbs(sampler.look(0), "gpu");
        QCOMPARE(found.size(), 1);
        QCOMPARE(found[0]["value"].toDouble(), 0.0);
        QCOMPARE(asked, 0);
        nvidia("0000:01:00.0", "NVIDIA GeForce RTX 3060", "active", "900");
        for (int second = 1; second <= 15; ++second) {
            QCOMPARE(orbs(sampler.look(second), "gpu").value(0)["value"].toDouble(), 0.5);
            QCOMPARE(asked, 1);
        }
        sampler.look(16);
        QCOMPARE(asked, 2);
        QCOMPARE(let, 17);
    }

    void aCardWithoutAnAnswerIsLeftOut() {
        nvidia("0000:01:00.0", "NVIDIA GeForce RTX 3060", "active", "0");
        saver::Sampler sampler(m_dir->path(), [](const QByteArray &) { return std::optional<int>(); });
        QVERIFY(orbs(sampler.look(0), "gpu").isEmpty());
    }

    // One card misses an answer: the other one is still itself.
    void aCardKeepsItsNumber() {
        nvidia("0000:01:00.0", "NVIDIA GeForce RTX 3090", "active", "0");
        nvidia("0000:02:00.0", "NVIDIA GeForce RTX 3060", "active", "0");
        bool answers = true;
        saver::Sampler sampler(m_dir->path(), [&answers](const QByteArray &a) -> std::optional<int> {
            if (!answers && a.startsWith("0000:01")) return {};
            return 50;
        });
        const QList<QJsonObject> both = orbs(sampler.look(0), "gpu");
        QCOMPARE(both.size(), 2);
        answers = false;
        const QList<QJsonObject> one = orbs(sampler.look(1), "gpu");
        QCOMPARE(one.size(), 1);
        QCOMPARE(one[0]["id"].toString(), both[1]["id"].toString());
        QVERIFY(both[0]["id"].toString() != both[1]["id"].toString());
    }

    // The real machine, in the thread: whatever runs this test has memory and, from the second look on, a processor.
    void thisMachine() {
        saver::Readings readings;
        QSignalSpy told(&readings, &saver::Readings::measured);
        readings.start();
        QTRY_VERIFY_WITH_TIMEOUT(told.size() >= 2, 10000);
        QCOMPARE(orbs(told[0][0].toByteArray(), "ram").size(), 1);
        const QList<QJsonObject> cpu = orbs(told[1][0].toByteArray(), "cpu");
        QCOMPARE(cpu.size(), 1);
        QVERIFY(!cpu[0]["cores"].toArray().isEmpty());
        // Each NVIDIA card of this machine: the real library must know it. A container can see the list of the cards
        // without having them.
        const QDir cards("/proc/driver/nvidia/gpus");
        const qsizetype real = QFile::exists("/dev/nvidiactl") ? cards.entryList(QDir::Dirs | QDir::NoDotAndDotDot).size() : 0;
        QVERIFY2(orbs(told[1][0].toByteArray(), "gpu").size() >= real, told[1][0].toByteArray().constData());
        qInfo("%s", told[1][0].toByteArray().constData());
    }
};

QTEST_GUILESS_MAIN(TestReadings)
#include "tst_readings.moc"
