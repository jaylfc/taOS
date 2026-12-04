// SPDX-License-Identifier: AGPL-3.0-or-later
// taos-bluetooth, run as a program against a scripted BlueZ on a private bus: list, connect,
// disconnect and pair (with and without --yes, and with a stranger asking at the same time).
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QProcess>
#include <QtTest>

#include "fakebluez.h"

class TestBtCli : public QObject {
    Q_OBJECT
    PrivateBus bus;
    std::unique_ptr<FakeBluez> bz;
    int n = 0;

    void makeBluez() {
        auto c = bus.connect(QStringLiteral("bz%1").arg(n));
        bz.reset(new FakeBluez(c));
        QVERIFY(c.registerService(BZ));
    }
    QProcess *run(const QString &bin, const QStringList &args) {
        auto *p = new QProcess(this);
        QProcessEnvironment env = QProcessEnvironment::systemEnvironment();
        env.insert(QStringLiteral("DBUS_SESSION_BUS_ADDRESS"), bus.address());
        env.insert(QStringLiteral("DBUS_SYSTEM_BUS_ADDRESS"), bus.address());
        env.insert(QStringLiteral("QT_QPA_PLATFORM"), QStringLiteral("offscreen"));
        p->setProcessEnvironment(env);
        p->start(bin, args);
        return p;
    }
    // Runs a command to the end while this process keeps serving the fake.
    int finish(QProcess *p, QByteArray *out, QByteArray *errOut = nullptr) {
        QElapsedTimer t; t.start();
        while (p->state() != QProcess::NotRunning && t.elapsed() < 20000) QTest::qWait(20);
        *out = p->readAllStandardOutput();
        if (errOut) *errOut = p->readAllStandardError();
        return p->state() == QProcess::NotRunning ? p->exitCode() : -1;
    }

private slots:
    void initTestCase() { QVERIFY2(bus.start(), "dbus-daemon"); }
    void init() { ++n; }
    void cleanup() {
        if (bz) bz->bus().unregisterService(BZ);
        bz.reset();
    }

    void bluetoothCliListConnectDisconnect() {
        makeBluez();
        bz->addDevice("01", "Keyboard", true, false);
        bz->addDevice("02", "Headphones", true, false, -50, 70);
        bz->setKind("02", "audio-headphones", {UUID_A2DP_SINK});
        QByteArray out, err;
        QCOMPARE(finish(run(QStringLiteral(TAOS_BLUETOOTH_BIN), {"list"}), &out, &err), 0);
        QVERIFY2(out.contains("AA:BB:CC:00:00:02") && out.contains("Headphones") && out.contains("not connected"), out.constData());
        QCOMPARE(finish(run(QStringLiteral(TAOS_BLUETOOTH_BIN), {"connect", "headphones"}), &out, &err), 0);
        QVERIFY(bz->objs[HCI + "/dev_02"][DV]["Connected"].toBool());
        QCOMPARE(finish(run(QStringLiteral(TAOS_BLUETOOTH_BIN), {"list", "--json"}), &out, &err), 0);
        const QJsonDocument j = QJsonDocument::fromJson(out);
        QVERIFY2(j.isArray(), out.constData());
        bool seen = false;
        for (const auto &v : j.array()) {
            const QJsonObject o = v.toObject();
            if (o.value("address").toString() == "AA:BB:CC:00:00:02") {
                seen = true;
                QVERIFY(o.value("connected").toBool());
                QVERIFY(o.value("audio").toBool());
                QCOMPARE(o.value("battery").toInt(), 70);
            }
        }
        QVERIFY(seen);
        QCOMPARE(finish(run(QStringLiteral(TAOS_BLUETOOTH_BIN), {"disconnect", "AA:BB:CC:00:00:02"}), &out, &err), 0);
        QVERIFY(!bz->objs[HCI + "/dev_02"][DV]["Connected"].toBool());
        QVERIFY(finish(run(QStringLiteral(TAOS_BLUETOOTH_BIN), {"connect", "Nothing Here"}), &out, &err) != 0);
        QVERIFY2(err.contains("No Bluetooth device"), err.constData());
    }
    void bluetoothCliPair() {
        makeBluez();
        bz->addDevice("05", "Earbuds", false, false, -50);
        QByteArray out, err;
        // Without --yes and with no terminal to ask on, a code is never accepted blindly.
        int rc = finish(run(QStringLiteral(TAOS_BLUETOOTH_BIN), {"pair", "Earbuds"}), &out, &err);
        QVERIFY(rc != 0);
        QVERIFY2((out + err).contains("123 456"), (out + err).constData());
        QVERIFY(!bz->objs[HCI + "/dev_05"][DV]["Paired"].toBool());
        // While the agent is up, another device asks too: it is refused even with --yes.
        bz->addDevice("06", "Stranger", false, false, -40);
        bz->strayFrom = HCI + "/dev_06";
        rc = finish(run(QStringLiteral(TAOS_BLUETOOTH_BIN), {"pair", "Earbuds", "--yes"}), &out, &err);
        QVERIFY2(rc == 0, (out + err).constData());
        QTRY_COMPARE(bz->strayAnswer, QStringLiteral("rejected"));
        QVERIFY2(err.contains("Refused a pairing request from Stranger"), err.constData());
        QVERIFY2(out.contains("123 456"), out.constData());  // the code was shown before --yes accepted it
        QVERIFY(bz->objs[HCI + "/dev_05"][DV]["Paired"].toBool());
        QVERIFY(bz->objs[HCI + "/dev_05"][DV]["Connected"].toBool());
        QVERIFY(bz->called(AM + ".UnregisterAgent"));  // the agent does not outlive the command
    }
};
QTEST_MAIN(TestBtCli)
#include "test_btcli.moc"
