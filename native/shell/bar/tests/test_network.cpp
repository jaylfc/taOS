// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QtTest>
#include "network.h"

static void mk(const QString &root, const QString &iface, const QString &oper, bool wireless, bool physical = true,
               const QString &carrier = QString()) {
    const QString base = root + "/sys/class/net/" + iface;
    QDir().mkpath(base);
    if (physical) QDir().mkpath(base + "/device");
    if (wireless) QDir().mkpath(base + "/wireless");
    QFile f(base + "/operstate");
    f.open(QIODevice::WriteOnly);
    f.write(oper.toUtf8() + "\n");
    if (!carrier.isEmpty()) {
        QFile c(base + "/carrier");
        c.open(QIODevice::WriteOnly);
        c.write(carrier.toUtf8() + "\n");
    }
}

class TestNetwork : public QObject {
    Q_OBJECT
private slots:
    void emptyTreeIsOffline() {
        QTemporaryDir d;
        QCOMPARE(Network::read(d.path()).kind, Network::Offline);
    }
    void wiredUp() {
        QTemporaryDir d;
        mk(d.path(), "lo", "unknown", false, false);
        mk(d.path(), "enp3s0", "up", false);
        const auto s = Network::read(d.path());
        QCOMPARE(s.kind, Network::Wired);
        QCOMPARE(s.iface, QStringLiteral("enp3s0"));
    }
    void wifiByWirelessDir() {
        QTemporaryDir d;
        mk(d.path(), "wlan0", "up", true);
        QCOMPARE(Network::read(d.path()).kind, Network::Wifi);
    }
    void wifiByProcNetWireless() {
        QTemporaryDir d;
        mk(d.path(), "wlp2s0", "up", false);
        QDir().mkpath(d.path() + "/proc/net");
        QFile f(d.path() + "/proc/net/wireless");
        f.open(QIODevice::WriteOnly);
        f.write("Inter-| sta-|   Quality        |   Discarded packets\n face | tus | link level noise |  nwid\n wlp2s0: 0000   60.  -50.  -256.  0 0 0 0 0 0\n");
        f.close();
        QCOMPARE(Network::read(d.path()).kind, Network::Wifi);
    }
    void downIsOffline() {
        QTemporaryDir d;
        mk(d.path(), "enp3s0", "down", false);
        mk(d.path(), "wlan0", "dormant", true);
        QCOMPARE(Network::read(d.path()).kind, Network::Offline);
    }
    void wiredPreferredOverWifi() {
        QTemporaryDir d;
        mk(d.path(), "wlan0", "up", true);
        mk(d.path(), "eth0", "up", false);
        QCOMPARE(Network::read(d.path()).kind, Network::Wired);
    }
    void virtualLinksIgnored() {
        QTemporaryDir d;
        mk(d.path(), "docker0", "up", false, false);
        mk(d.path(), "veth1234", "up", false, false);
        QCOMPARE(Network::read(d.path()).kind, Network::Offline);
    }
    void unknownOperstateNeedsCarrier() {
        QTemporaryDir d;
        mk(d.path(), "eth0", "unknown", false, true, "0");
        QCOMPARE(Network::read(d.path()).kind, Network::Offline);
        mk(d.path(), "eth0", "unknown", false, true, "1");
        QCOMPARE(Network::read(d.path()).kind, Network::Wired);
    }
    void ethernetCableUnplugged() {
        QTemporaryDir d;
        mk(d.path(), "enp3s0", "down", false);
        const auto e = Network::readEthernet(d.path());
        QVERIFY(e.present);
        QCOMPARE(e.text, QStringLiteral("Cable unplugged"));
    }
    void ethernetConnectedWithSpeed() {
        QTemporaryDir d;
        mk(d.path(), "enp3s0", "up", false);
        QFile f(d.path() + "/sys/class/net/enp3s0/speed");
        f.open(QIODevice::WriteOnly);
        f.write("1000\n");
        f.close();
        QCOMPARE(Network::readEthernet(d.path()).text, QStringLiteral("Connected, 1 Gbit/s"));
    }
    void noEthernetHardware() {
        QTemporaryDir d;
        mk(d.path(), "wlan0", "up", true);
        QVERIFY(!Network::readEthernet(d.path()).present);
    }
    void kindNames() {
        QCOMPARE(Network::kindName(Network::Wired), QStringLiteral("wired"));
        QCOMPARE(Network::kindName(Network::Wifi), QStringLiteral("wifi"));
        QCOMPARE(Network::kindName(Network::Offline), QStringLiteral("offline"));
    }
    void adapterWithoutServiceSaysNotSetUp() {
        QTemporaryDir d;
        mk(d.path(), "wlo1", "down", true);
        QVERIFY(Network::hasWirelessAdapter(d.path()));
        QCOMPARE(Network::offlineWifiMessage(d.path()),
                 QStringLiteral("Wi-Fi is not set up on this computer yet. Run the taOS update to finish it."));
    }
    void noAdapterSaysSo() {
        QTemporaryDir d;
        mk(d.path(), "enp6s0", "up", false);
        QVERIFY(!Network::hasWirelessAdapter(d.path()));
        QCOMPARE(Network::offlineWifiMessage(d.path()),
                 QStringLiteral("This computer has no Wi-Fi adapter"));
    }
};
QTEST_APPLESS_MAIN(TestNetwork)
#include "test_network.moc"
