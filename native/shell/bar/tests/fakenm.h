// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// A scriptable NetworkManager for tests and demos (subset of the real interfaces).
#include <QDBusObjectPath>
#include <QtTest>

#include "fakebus.h"

namespace fakenm {
const QString NM = QStringLiteral("org.freedesktop.NetworkManager");
const QString ROOT = QStringLiteral("/org/freedesktop/NetworkManager");
const QString DEV = NM + QStringLiteral(".Device");
const QString WL = DEV + QStringLiteral(".Wireless");
const QString WD = DEV + QStringLiteral(".Wired");
const QString APIF = NM + QStringLiteral(".AccessPoint");
const QString WIFIDEV = ROOT + QStringLiteral("/Devices/2");
const QString ETHDEV = ROOT + QStringLiteral("/Devices/1");
const QString SETTINGS = ROOT + QStringLiteral("/Settings");
const QString SECRET = QStringLiteral("hunter22-secret");

QVariant paths(const QStringList &l) {
    QList<QDBusObjectPath> out;
    for (const QString &p : l) out << QDBusObjectPath(p);
    return QVariant::fromValue(out);
}
}  // namespace fakenm
using namespace fakenm;

class FakeNm : public FakeTree {
public:
    int apSeq = 0;
    int connSeq = 0;
    int ethSeq = 0;
    QStringList devices;
    bool denyAdd = false;
    bool denyEthernet = false;
    DBusSettings lastAdd;

    explicit FakeNm(const QDBusConnection &bus) : FakeTree(bus) {
        objs[ROOT][NM] = {{"WirelessEnabled", true}, {"WirelessHardwareEnabled", true}, {"State", 70u}};
        objs[SETTINGS][NM + ".Settings"] = {};
        methods[NM + ".GetDevices"] = [this](const QDBusMessage &m) { reply(m, {paths(devices)}); };
        methods[WL + ".GetAllAccessPoints"] = [this](const QDBusMessage &m) {
            QStringList l;
            for (auto it = objs.cbegin(); it != objs.cend(); ++it)
                if (it.value().contains(APIF)) l << it.key();
            reply(m, {paths(l)});
        };
        methods[WL + ".RequestScan"] = [this](const QDBusMessage &m) { reply(m); };
        methods[NM + ".Settings.ListConnections"] = [this](const QDBusMessage &m) {
            QStringList l;
            for (auto it = objs.cbegin(); it != objs.cend(); ++it)
                if (it.value().contains(NM + ".Settings.Connection")) l << it.key();
            reply(m, {paths(l)});
        };
        methods[NM + ".Settings.AddConnection"] = [this](const QDBusMessage &m) {
            if (denyEthernet) { error(m, NM + ".PermissionDenied"); return; }
            const QString conn = SETTINGS + "/" + QString::number(100 + ++connSeq);
            objs[conn][NM + ".Settings.Connection"] = {};
            connSettings[conn] = dbusutil::toSettings(m.arguments().value(0));
            reply(m, {opath(conn)});
            emitSignal(SETTINGS, NM + ".Settings", "NewConnection", {opath(conn)});
        };
        methods[NM + ".Settings.Connection.GetSettings"] = [this](const QDBusMessage &m) {
            reply(m, {QVariant::fromValue(connSettings.value(m.path()))});
        };
        methods[NM + ".Settings.Connection.Update"] = [this](const QDBusMessage &m) {
            const DBusSettings s = dbusutil::toSettings(m.arguments().value(0));
            if (denyEthernet && s.value("connection").value("type").toString() == QLatin1String("802-3-ethernet")) {
                error(m, NM + ".PermissionDenied");
                return;
            }
            connSettings[m.path()] = s;
            reply(m);
        };
        methods[NM + ".Settings.Connection.Delete"] = [this](const QDBusMessage &m) {
            objs.remove(m.path());
            connSettings.remove(m.path());
            emitSignal(SETTINGS, NM + ".Settings", "ConnectionRemoved", {opath(m.path())});
            reply(m);
        };
        methods[NM + ".AddAndActivateConnection"] = [this](const QDBusMessage &m) {
            if (denyAdd) { error(m, NM + ".PermissionDenied"); return; }
            lastAdd = dbusutil::toSettings(m.arguments().value(0));
            const QString devPath = m.arguments().value(1).value<QDBusObjectPath>().path();
            if (denyEthernet && lastAdd.value("connection").value("type").toString() == QLatin1String("802-3-ethernet")) {
                error(m, NM + ".PermissionDenied");
                return;
            }
            const QString conn = SETTINGS + "/" + QString::number(100 + ++connSeq);
            objs[conn][NM + ".Settings.Connection"] = {};
            connSettings[conn] = lastAdd;
            reply(m, {opath(conn), opath(ROOT + "/ActiveConnection/1")});
            if (lastAdd.value("connection").value("type").toString() == QLatin1String("802-3-ethernet")) {
                const QString target = devPath.isEmpty() ? ETHDEV : devPath;
                QTimer::singleShot(0, this, [this, target] {
                    emitSignal(target, DEV, "StateChanged", {100u, 40u, 0u});
                    setProp(target, DEV, "State", 100u);
                });
                return;
            }
            const QString psk = lastAdd.value("802-11-wireless-security").value("psk").toString();
            const bool secured = lastAdd.contains("802-11-wireless-security");
            QTimer::singleShot(0, this, [this, psk, secured] {
                const bool ok = !secured || psk == SECRET;
                emitSignal(WIFIDEV, DEV, "StateChanged", {ok ? 100u : 120u, 40u, ok ? 0u : 7u});
                setProp(WIFIDEV, DEV, "State", ok ? 100u : 120u);
            });
        };
        methods[NM + ".ActivateConnection"] = [this](const QDBusMessage &m) {
            const QString connPath = m.arguments().value(0).value<QDBusObjectPath>().path();
            const QString devPath = m.arguments().value(1).value<QDBusObjectPath>().path();
            const bool isEth = connSettings.value(connPath).value("connection").value("type").toString() == QLatin1String("802-3-ethernet");
            if (denyEthernet && isEth) {
                error(m, NM + ".PermissionDenied");
                return;
            }
            reply(m, {opath(ROOT + "/ActiveConnection/2")});
            const QString target = (!devPath.isEmpty() && devPath != QLatin1String("/")) ? devPath : (isEth ? ETHDEV : WIFIDEV);
            QTimer::singleShot(0, this, [this, target] {
                emitSignal(target, DEV, "StateChanged", {100u, 40u, 0u});
                setProp(target, DEV, "State", 100u);
            });
        };
        methods[DEV + ".Disconnect"] = [this](const QDBusMessage &m) {
            const QString devPath = m.path();
            const bool isEth = objs.value(devPath).value(DEV).value("DeviceType").toUInt() == 1u;
            const uint st = objs.value(devPath).value(DEV).value("State").toUInt();
            if (denyEthernet && isEth) {
                error(m, NM + ".PermissionDenied");
                return;
            }
            if (st <= 30u) {
                error(m, NM + ".Device.NotActive");
                return;
            }
            reply(m);
            QTimer::singleShot(0, this, [this, devPath] {
                emitSignal(devPath, DEV, "StateChanged", {30u, 100u, 0u});
                setProp(devPath, DEV, "State", 30u);
            });
        };
    }
    QMap<QString, DBusSettings> connSettings;
    // The profile a port is running now, as Device.ActiveConnection -> Connection.Active.Connection.
    void setActive(const QString &dev, const QString &conn) {
        const QString active = ROOT + "/ActiveConnection/" + QString::number(50 + ++connSeq);
        objs[active][NM + ".Connection.Active"] = {{"Connection", opath(conn)}};
        objs[dev][DEV]["ActiveConnection"] = opath(active);
    }

    void addWifi(uint state = 30) {
        devices << WIFIDEV;
        objs[WIFIDEV][DEV] = {{"DeviceType", 2u}, {"Interface", "wlan0"}, {"State", state}};
        objs[WIFIDEV][WL] = {{"ActiveAccessPoint", opath("/")}};
    }
    QString addEthernet(uint state, bool carrier, uint speed, const QString &iface = QStringLiteral("enp3s0")) {
        const QString p = (++ethSeq == 1) ? ETHDEV : (ROOT + "/Devices/" + QString::number(10 + ethSeq));
        devices << p;
        objs[p][DEV] = {{"DeviceType", 1u}, {"Interface", iface}, {"State", state}};
        objs[p][WD] = {{"Speed", speed}, {"Carrier", carrier}};
        return p;
    }
    void removeDevice(const QString &path) {
        devices.removeAll(path);
        objs.remove(path);
        emitSignal(ROOT, NM, "DeviceRemoved", {opath(path)});
    }
    QString addAp(const QString &ssid, int strength, bool secured) {
        const QString p = ROOT + "/AccessPoint/" + QString::number(++apSeq);
        objs[p][APIF] = {{"Ssid", ssid.toUtf8()}, {"Strength", uchar(strength)}, {"Flags", secured ? 1u : 0u},
                         {"WpaFlags", 0u}, {"RsnFlags", secured ? 0x100u : 0u}};
        return p;
    }
    void addSaved(const QString &ssid) {
        const QString conn = SETTINGS + "/" + QString::number(++connSeq);
        objs[conn][NM + ".Settings.Connection"] = {};
        DBusSettings s;
        s["connection"] = {{"type", "802-11-wireless"}, {"id", ssid}};
        s["802-11-wireless"] = {{"ssid", ssid.toUtf8()}};
        connSettings[conn] = s;
    }
    QString addSavedEthernet(const QString &id, const QString &iface, bool autoconnect) {
        const QString conn = SETTINGS + "/" + QString::number(++connSeq);
        objs[conn][NM + ".Settings.Connection"] = {};
        DBusSettings s;
        s["connection"] = {{"type", "802-3-ethernet"}, {"id", id}, {"interface-name", iface}, {"autoconnect", autoconnect}};
        s["802-3-ethernet"] = {};
        connSettings[conn] = s;
        return conn;
    }
};

