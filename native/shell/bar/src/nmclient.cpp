// SPDX-License-Identifier: AGPL-3.0-or-later
#include "nmclient.h"

#include <QDBusObjectPath>
#include <QDBusVariant>
#include <QLocale>
#include <QUuid>
#include <QProcess>
#include <QFile>
#include <algorithm>

#include "dbusutil.h"
#include "network.h"

using namespace dbusutil;

namespace {
const char *kNm = "org.freedesktop.NetworkManager";
const char *kRoot = "/org/freedesktop/NetworkManager";
const char *kDevice = "org.freedesktop.NetworkManager.Device";
const char *kWireless = "org.freedesktop.NetworkManager.Device.Wireless";
const char *kWired = "org.freedesktop.NetworkManager.Device.Wired";
const char *kAp = "org.freedesktop.NetworkManager.AccessPoint";
const char *kSettings = "/org/freedesktop/NetworkManager/Settings";
const char *kSettingsIface = "org.freedesktop.NetworkManager.Settings";
const char *kConn = "org.freedesktop.NetworkManager.Settings.Connection";

enum { DevEthernet = 1, DevWifi = 2 };
enum { StUnmanaged = 10, StUnavailable = 20, StDisconnected = 30, StPrepare = 40, StSecondaries = 90, StActivated = 100, StFailed = 120 };
enum { KeyPsk = 0x100, KeyEap = 0x200, KeySae = 0x400 };

QString q(const QString &ssid) { return QStringLiteral("“") + ssid + QStringLiteral("”"); }
bool authReason(uint r) { return r >= 7 && r <= 11; }
}  // namespace

// ---- client --------------------------------------------------------------

NmClient::NmClient(const QDBusConnection &bus, const QString &sysRoot, QObject *parent)
    : QObject(parent), m_bus(bus), m_sysRoot(sysRoot), m_watcher(m_service, bus, QDBusServiceWatcher::WatchForOwnerChange) {
    registerTypes();
    m_rebuild.setSingleShot(true);
    m_rebuild.setInterval(60);
    connect(&m_rebuild, &QTimer::timeout, this, &NmClient::rebuild);
    m_scanTimer.setInterval(20000);
    m_scanTimer.setTimerType(Qt::VeryCoarseTimer);
    connect(&m_scanTimer, &QTimer::timeout, this, &NmClient::scan);
    m_externalTimer.setInterval(5000);
    m_externalTimer.setTimerType(Qt::VeryCoarseTimer);
    connect(&m_externalTimer, &QTimer::timeout, this, [this] {
        if (const QString now = externalState(); now != m_externalSeen) {
            m_externalSeen = now;
            emit changed();
        }
    });
    m_portRunner = [this](const QString &iface, bool on, std::function<void(bool)> done) {
        auto *p = new QProcess(this);
        connect(p, &QProcess::finished, this, [p, done](int code, QProcess::ExitStatus status) {
            p->deleteLater();
            done(status == QProcess::NormalExit && code == 0);
        });
        connect(p, &QProcess::errorOccurred, this, [p, done](QProcess::ProcessError e) {
            if (e != QProcess::FailedToStart) return;
            p->deleteLater();
            done(false);
        });
        p->start(QStringLiteral("pkexec"), {QStringLiteral("/usr/sbin/taos-network"),
                                            on ? QStringLiteral("port-on") : QStringLiteral("port-off"), iface});
    };
    connect(&m_watcher, &QDBusServiceWatcher::serviceRegistered, this, [this] { refreshAll(); });
    connect(&m_watcher, &QDBusServiceWatcher::serviceUnregistered, this, [this] { clearAll(); });
}

NmClient::NmClient(const QDBusConnection &bus, QObject *parent)
    : NmClient(bus, QString(), parent) {}

void NmClient::setSysRoot(const QString &root) {
    m_sysRoot = root;
    emit changed();
}

void NmClient::start() {
    const QString svc = m_service;
    const QString P = QStringLiteral("org.freedesktop.DBus.Properties");
    m_bus.connect(svc, QString(), P, QStringLiteral("PropertiesChanged"), this, SLOT(onProps(QDBusMessage)));
    m_bus.connect(svc, QString::fromLatin1(kRoot), QString::fromLatin1(kNm), QStringLiteral("DeviceAdded"), this,
                  SLOT(onDeviceAdded(QDBusMessage)));
    m_bus.connect(svc, QString::fromLatin1(kRoot), QString::fromLatin1(kNm), QStringLiteral("DeviceRemoved"), this,
                  SLOT(onDeviceRemoved(QDBusMessage)));
    m_bus.connect(svc, QString(), QString::fromLatin1(kWireless), QStringLiteral("AccessPointAdded"), this,
                  SLOT(onApAdded(QDBusMessage)));
    m_bus.connect(svc, QString(), QString::fromLatin1(kWireless), QStringLiteral("AccessPointRemoved"), this,
                  SLOT(onApRemoved(QDBusMessage)));
    m_bus.connect(svc, QString(), QString::fromLatin1(kDevice), QStringLiteral("StateChanged"), this,
                  SLOT(onDeviceState(QDBusMessage)));
    m_bus.connect(svc, QString::fromLatin1(kSettings), QString::fromLatin1(kSettingsIface), QStringLiteral("NewConnection"),
                  this, SLOT(onSettingsChange(QDBusMessage)));
    m_bus.connect(svc, QString::fromLatin1(kSettings), QString::fromLatin1(kSettingsIface),
                  QStringLiteral("ConnectionRemoved"), this, SLOT(onSettingsChange(QDBusMessage)));
    call(m_bus, QStringLiteral("org.freedesktop.DBus"), QStringLiteral("/org/freedesktop/DBus"),
         QStringLiteral("org.freedesktop.DBus"), QStringLiteral("NameHasOwner"), {svc}, this,
         [this](const QDBusMessage &r) {
             if (!isError(r) && r.arguments().value(0).toBool()) refreshAll();
             else emit changed();
         });
}

void NmClient::clearAll() {
    m_available = false;
    m_wifiDev.clear();
    m_externalTimer.stop();
    m_ethDevs.clear();
    m_ethConns.clear();
    m_activeAp.clear();
    m_aps.clear();
    m_known.clear();
    m_wifiOn = false;
    m_wifiHw = true;
    m_wifiState = 0;
    m_confirmIface.clear();
    m_attemptSsid.clear();
    m_model.setRows({});
    emit changed();
}

void NmClient::refreshAll() {
    m_available = true;
    getAll(m_bus, m_service, QString::fromLatin1(kRoot), QString::fromLatin1(kNm), this, [this](const QVariantMap &p, bool ok) {
        if (!ok) return;
        m_wifiOn = p.value(QStringLiteral("WirelessEnabled")).toBool();
        m_wifiHw = p.value(QStringLiteral("WirelessHardwareEnabled"), true).toBool();
        scheduleRebuild();
    });
    call(m_bus, m_service, QString::fromLatin1(kRoot), QString::fromLatin1(kNm), QStringLiteral("GetDevices"), {}, this,
         [this](const QDBusMessage &r) {
             if (isError(r)) return;
             for (const QString &d : toPaths(r.arguments().value(0))) loadDevice(d);
         });
    loadKnown();
    scheduleRebuild();
}

void NmClient::loadDevice(const QString &path) {
    getAll(m_bus, m_service, path, QString::fromLatin1(kDevice), this, [this, path](const QVariantMap &p, bool ok) {
        if (!ok) return;
        const int type = p.value(QStringLiteral("DeviceType")).toInt();
        const int state = p.value(QStringLiteral("State")).toInt();
        const QString iface = p.value(QStringLiteral("Interface")).toString();
        if (type == DevWifi && m_wifiDev.isEmpty()) {
            m_wifiDev = path;
            m_wifiIface = iface;
            m_wifiState = state;
            getAll(m_bus, m_service, path, QString::fromLatin1(kWireless), this, [this](const QVariantMap &w, bool ok2) {
                if (!ok2) return;
                m_activeAp = toPaths(w.value(QStringLiteral("ActiveAccessPoint"))).value(0);
                if (m_activeAp == QLatin1String("/")) m_activeAp.clear();
                scheduleRebuild();
            });
            call(m_bus, m_service, path, QString::fromLatin1(kWireless), QStringLiteral("GetAllAccessPoints"), {}, this,
                 [this](const QDBusMessage &r) {
                     if (isError(r)) return;
                     for (const QString &a : toPaths(r.arguments().value(0))) loadAp(a);
                 });
        } else if (type == DevEthernet) {
            EthDev &ed = m_ethDevs[path];
            ed.path = path;
            ed.iface = iface;
            ed.state = state;
            ed.mac = p.value(QStringLiteral("HwAddress")).toString();
            loadActive(path, p.value(QStringLiteral("ActiveConnection")).value<QDBusObjectPath>().path());
            getAll(m_bus, m_service, path, QString::fromLatin1(kWired), this, [this, path](const QVariantMap &w, bool ok2) {
                if (!ok2 || !m_ethDevs.contains(path)) return;
                EthDev &e = m_ethDevs[path];
                e.speed = w.value(QStringLiteral("Speed")).toInt();
                e.carrier = w.value(QStringLiteral("Carrier")).toBool();
                scheduleRebuild();
            });
        }
        scheduleRebuild();
    });
}

void NmClient::loadActive(const QString &devPath, const QString &active) {
    if (active.isEmpty() || active == QLatin1String("/")) {
        if (m_ethDevs.contains(devPath)) m_ethDevs[devPath].profile.clear();
        return;
    }
    getAll(m_bus, m_service, active, QStringLiteral("org.freedesktop.NetworkManager.Connection.Active"), this,
           [this, devPath](const QVariantMap &p, bool ok) {
               if (!ok || !m_ethDevs.contains(devPath)) return;
               m_ethDevs[devPath].profile = p.value(QStringLiteral("Connection")).value<QDBusObjectPath>().path();
               scheduleRebuild();
           });
}

static void fillAp(const QVariantMap &p, QString *ssid, int *strength, int *flags, int *wpa, int *rsn) {
    if (p.contains(QStringLiteral("Ssid"))) *ssid = QString::fromUtf8(toBytes(p.value(QStringLiteral("Ssid"))));
    if (p.contains(QStringLiteral("Strength"))) *strength = p.value(QStringLiteral("Strength")).toInt();
    if (p.contains(QStringLiteral("Flags"))) *flags = p.value(QStringLiteral("Flags")).toInt();
    if (p.contains(QStringLiteral("WpaFlags"))) *wpa = p.value(QStringLiteral("WpaFlags")).toInt();
    if (p.contains(QStringLiteral("RsnFlags"))) *rsn = p.value(QStringLiteral("RsnFlags")).toInt();
}

void NmClient::loadAp(const QString &path) {
    getAll(m_bus, m_service, path, QString::fromLatin1(kAp), this, [this, path](const QVariantMap &p, bool ok) {
        if (!ok) return;
        Ap a;
        a.path = path;
        fillAp(p, &a.ssid, &a.strength, &a.flags, &a.wpa, &a.rsn);
        m_aps.insert(path, a);
        scheduleRebuild();
    });
}

void NmClient::loadKnown() {
    call(m_bus, m_service, QString::fromLatin1(kSettings), QString::fromLatin1(kSettingsIface),
         QStringLiteral("ListConnections"), {}, this, [this](const QDBusMessage &r) {
             if (isError(r)) return;
             const QStringList paths = toPaths(r.arguments().value(0));
             auto accWifi = QSharedPointer<QHash<QString, QString>>::create();
             auto accEth = QSharedPointer<QHash<QString, DBusSettings>>::create();
             auto left = QSharedPointer<int>::create(int(paths.size()));
             if (paths.isEmpty()) {
                 m_known.clear();
                 m_ethConns.clear();
                 scheduleRebuild();
                 return;
             }
             for (const QString &c : paths) {
                 call(m_bus, m_service, c, QString::fromLatin1(kConn), QStringLiteral("GetSettings"), {}, this,
                      [this, c, accWifi, accEth, left](const QDBusMessage &g) {
                          if (!isError(g)) {
                              const DBusSettings s = toSettings(g.arguments().value(0));
                              const QString type = s.value(QStringLiteral("connection")).value(QStringLiteral("type")).toString();
                              if (type == QLatin1String("802-11-wireless")) {
                                  const QVariantMap w = s.value(QStringLiteral("802-11-wireless"));
                                  const QString ssid = QString::fromUtf8(toBytes(w.value(QStringLiteral("ssid"))));
                                  if (!ssid.isEmpty()) accWifi->insert(ssid, c);
                              } else if (type == QLatin1String("802-3-ethernet")) {
                                  accEth->insert(c, s);
                              }
                          }
                          if (--*left == 0) {
                              m_known = *accWifi;
                              m_ethConns = *accEth;
                              scheduleRebuild();
                          }
                      });
             }
         });
}

void NmClient::onSettingsChange(const QDBusMessage &) { loadKnown(); }

void NmClient::onDeviceAdded(const QDBusMessage &m) {
    loadDevice(toPaths(m.arguments().value(0)).value(0));
}

void NmClient::onDeviceRemoved(const QDBusMessage &m) {
    const QString p = toPaths(m.arguments().value(0)).value(0);
    if (p == m_wifiDev) { m_wifiDev.clear(); m_aps.clear(); m_activeAp.clear(); m_wifiState = 0; }
    m_ethDevs.remove(p);
    scheduleRebuild();
}

void NmClient::onApAdded(const QDBusMessage &m) {
    if (m.path() != m_wifiDev) return;
    loadAp(toPaths(m.arguments().value(0)).value(0));
}

void NmClient::onApRemoved(const QDBusMessage &m) {
    if (m.path() != m_wifiDev) return;
    m_aps.remove(toPaths(m.arguments().value(0)).value(0));
    scheduleRebuild();
}

void NmClient::onProps(const QDBusMessage &m) {
    const QList<QVariant> a = m.arguments();
    if (a.size() < 2) return;
    const QString iface = a.at(0).toString();
    const QVariantMap p = toMap(a.at(1));
    const QString path = m.path();
    if (path == QLatin1String(kRoot)) {
        if (p.contains(QStringLiteral("WirelessEnabled"))) m_wifiOn = p.value(QStringLiteral("WirelessEnabled")).toBool();
        if (p.contains(QStringLiteral("WirelessHardwareEnabled")))
            m_wifiHw = p.value(QStringLiteral("WirelessHardwareEnabled")).toBool();
        if (!m_wifiOn) { m_aps.clear(); m_activeAp.clear(); }
        else if (m_active) scan();
    } else if (path == m_wifiDev) {
        if (p.contains(QStringLiteral("State"))) m_wifiState = p.value(QStringLiteral("State")).toInt();
        if (iface == QLatin1String(kWireless) && p.contains(QStringLiteral("ActiveAccessPoint"))) {
            m_activeAp = toPaths(p.value(QStringLiteral("ActiveAccessPoint"))).value(0);
            if (m_activeAp == QLatin1String("/")) m_activeAp.clear();
        }
    } else if (m_ethDevs.contains(path)) {
        EthDev &ed = m_ethDevs[path];
        if (p.contains(QStringLiteral("State"))) ed.state = p.value(QStringLiteral("State")).toInt();
        if (p.contains(QStringLiteral("Interface"))) ed.iface = p.value(QStringLiteral("Interface")).toString();
        if (p.contains(QStringLiteral("Speed"))) ed.speed = p.value(QStringLiteral("Speed")).toInt();
        if (p.contains(QStringLiteral("Carrier"))) ed.carrier = p.value(QStringLiteral("Carrier")).toBool();
        if (p.contains(QStringLiteral("HwAddress"))) ed.mac = p.value(QStringLiteral("HwAddress")).toString();
        if (p.contains(QStringLiteral("ActiveConnection")))
            loadActive(path, p.value(QStringLiteral("ActiveConnection")).value<QDBusObjectPath>().path());
    } else if (m_aps.contains(path)) {
        Ap &ap = m_aps[path];
        fillAp(p, &ap.ssid, &ap.strength, &ap.flags, &ap.wpa, &ap.rsn);
    } else {
        return;
    }
    scheduleRebuild();
}

void NmClient::onDeviceState(const QDBusMessage &m) {
    const QList<QVariant> a = m.arguments();
    if (a.size() < 3) return;
    const uint ns = a.at(0).toUInt(), os = a.at(1).toUInt(), reason = a.at(2).toUInt();
    if (m.path() == m_wifiDev) {
        m_wifiState = int(ns);
        if (!m_attemptSsid.isEmpty()) {
            if (ns == StActivated) {
                const QString s = m_attemptSsid;
                m_attemptSsid.clear(); m_attemptConn.clear(); m_attemptCreated = false;
                m_error.clear();
                emit errorChanged();
                announce(tr("Connected to %1").arg(q(s)));
            } else if (ns == StFailed || (ns == StDisconnected && os >= StPrepare && os <= StSecondaries)) {
                fail(m_attemptSsid, reason);
            }
        }
        scheduleRebuild();
        return;
    }
    if (m_ethDevs.contains(m.path())) {
        m_ethDevs[m.path()].state = int(ns);
        scheduleRebuild();
    }
}

void NmClient::fail(QString ssid, uint reason) {
    QString text;
    bool reprompt = false;
    if (authReason(reason)) {
        text = tr("The password for %1 was not accepted.").arg(q(ssid));
        reprompt = true;
    } else if (reason == 53) {
        text = tr("%1 is out of range.").arg(q(ssid));
    } else if (reason == 5 || reason == 6) {
        text = tr("Joined %1 but could not get an address from it.").arg(q(ssid));
    } else {
        text = tr("Could not connect to %1.").arg(q(ssid));
    }
    // A profile that just failed to authenticate is no use; drop it so the next try asks again.
    const QString conn = m_attemptConn.isEmpty() ? m_known.value(ssid) : m_attemptConn;
    if (!conn.isEmpty() && (reprompt || m_attemptCreated))
        call(m_bus, m_service, conn, QString::fromLatin1(kConn), QStringLiteral("Delete"), {}, this, [this](const QDBusMessage &) { loadKnown(); });
    m_attemptSsid.clear(); m_attemptConn.clear(); m_attemptCreated = false;
    setError(text, ssid);
    if (reprompt) {
        m_passwordSsid = ssid;
        m_passwordRetry = true;
        emit passwordChanged();
    }
}

void NmClient::setError(const QString &t, const QString &ssid) {
    m_error = t;
    m_errorSsid = ssid;
    emit errorChanged();
    if (!t.isEmpty()) announce(t);
    scheduleRebuild();
}

void NmClient::clearError() {
    m_errorSsid.clear();
    if (m_error.isEmpty()) return;
    m_error.clear();
    emit errorChanged();
}

// ---- derived state -------------------------------------------------------

QString NmClient::reason() const {
    if (!m_available)
        return Network::hasWirelessAdapter(m_sysRoot) ? QStringLiteral("service_missing") : QStringLiteral("no_adapter");
    if (!wifiPresent()) return QStringLiteral("no_adapter");
    if (m_wifiState == StUnmanaged) return QStringLiteral("external");
    if (!m_wifiHw) return QStringLiteral("hardware_off");
    if (!m_wifiOn) return QStringLiteral("off");
    return QStringLiteral("ok");
}

bool NmClient::switchEnabled() const {
    return m_available && wifiPresent() && m_wifiHw && m_wifiState != StUnmanaged;
}

QString NmClient::wifiMessage() const {
    const QString r = reason();
    if (r == QLatin1String("service_missing"))
        return tr("Wi-Fi is not set up on this computer yet. Run the taOS update to finish it.");
    if (r == QLatin1String("no_adapter")) return tr("This computer has no Wi-Fi adapter");
    if (r == QLatin1String("external")) {
        const QString ssid = activeSsid();
        return ssid.isEmpty() ? tr("Not connected") : tr("Connected to %1").arg(ssid);
    }
    if (r == QLatin1String("hardware_off")) return tr("Wi-Fi is turned off by a switch on this computer");
    if (r == QLatin1String("off")) return tr("Wi-Fi is off");
    return {};
}

const NmClient::EthDev *NmClient::bestEthernet() const {
    const EthDev *best = nullptr;
    auto rank = [](const EthDev &d) {
        if (d.state == StActivated) return 5;
        if (d.state > StDisconnected && d.state < StActivated) return 4;
        if (d.state == StUnmanaged && d.carrier) return 3;
        if (d.carrier) return 2;
        if (d.state == StUnmanaged) return 1;
        return 0;
    };
    for (auto it = m_ethDevs.cbegin(); it != m_ethDevs.cend(); ++it) {
        if (!best || rank(it.value()) > rank(*best)) best = &it.value();
    }
    return best;
}

bool NmClient::isOnlyConnection(const QString &devPath) const {
    if (!portConnected(m_ethDevs.value(devPath))) return false;
    if (m_wifiState == StActivated || (wifiExternal() && !activeSsid().isEmpty())) return false;
    for (auto it = m_ethDevs.cbegin(); it != m_ethDevs.cend(); ++it) {
        if (it.key() != devPath && portConnected(it.value())) return false;
    }
    return true;
}

QString NmClient::kind() const {
    if (!m_available) return {};
    for (auto it = m_ethDevs.cbegin(); it != m_ethDevs.cend(); ++it) {
        if (it.value().state == StActivated) return QStringLiteral("wired");
    }
    for (auto it = m_ethDevs.cbegin(); it != m_ethDevs.cend(); ++it) {
        if (it.value().state == StUnmanaged && Network::read(m_sysRoot).kind == Network::Wired)
            return QStringLiteral("wired");
    }
    if (m_wifiState == StActivated || (wifiExternal() && !activeSsid().isEmpty())) return QStringLiteral("wifi");
    return QStringLiteral("offline");
}

bool NmClient::wifiExternal() const { return m_available && wifiPresent() && m_wifiState == StUnmanaged; }

QString NmClient::activeSsid() const {
    if (wifiExternal()) return m_ssid(m_wifiIface);
    if (m_wifiState != StActivated) return {};
    return m_aps.value(m_activeAp).ssid;
}

int NmClient::activeStrength() const {
    if (wifiExternal()) return External::strength(m_sysRoot, m_wifiIface);
    if (m_wifiState != StActivated) return 0;
    return m_aps.value(m_activeAp).strength;
}

QString NmClient::portText(const EthDev &d) const {
    if (!portOn(d)) return tr("Off");
    if (d.state == StActivated) {
        const QString address = m_address(d.iface);
        if (!address.isEmpty()) return tr("Connected, %1").arg(address);
        if (d.speed >= 1000) return tr("Connected, %1 Gbit/s").arg(QLocale().toString(d.speed / 1000.0, 'g', 3));
        if (d.speed > 0) return tr("Connected, %1 Mbit/s").arg(d.speed);
        return tr("Connected");
    }
    if (d.state == StUnmanaged) {
        // Run elsewhere: the address says it works. Plugged in without one is not connected.
        const QString address = m_address(d.iface);
        if (!address.isEmpty()) return tr("Connected, %1").arg(address);
        return d.carrier ? tr("Not connected") : tr("Cable unplugged");
    }
    if (d.state > StDisconnected && d.state < StActivated) return tr("Connecting");
    if (d.state == StFailed) return tr("Connection failed");
    if (!d.carrier) return tr("Cable unplugged");
    return tr("Not connected");
}

QString NmClient::ethernetText() const {
    const EthDev *ed = bestEthernet();
    return ed ? portText(*ed) : QString();
}

bool NmClient::ethernetConnected() const {
    const EthDev *ed = bestEthernet();
    return ed && portConnected(*ed);
}

bool NmClient::linkUp(const QString &iface) const {
    QFile f(m_sysRoot + QStringLiteral("/sys/class/net/") + iface + QStringLiteral("/flags"));
    if (!f.open(QIODevice::ReadOnly)) return true;
    return f.readAll().trimmed().toUInt(nullptr, 16) & 1u;  // IFF_UP
}

bool NmClient::portConnected(const EthDev &d) const {
    return d.state == StActivated || (d.state == StUnmanaged && !m_address(d.iface).isEmpty());
}

bool NmClient::portOn(const EthDev &d) const {
    if (d.state == StUnmanaged) return linkUp(d.iface);
    if (d.state > StDisconnected) return true;
    // not connected (no cable, or no address yet): off only when every profile of this port says not to connect
    if (m_addingOff.contains(d.iface)) return false;
    const QStringList profiles = portProfiles(d);
    for (const QString &c : profiles) {
        if (m_ethConns.value(c).value(QStringLiteral("connection")).value(QStringLiteral("autoconnect"), true).toBool())
            return true;
    }
    return profiles.isEmpty();
}

// The profiles of this port: bound to it by name or hardware address, and one bound to nothing when it is
// the only port or this port is running it.
QStringList NmClient::portProfiles(const EthDev &d) const {
    const QByteArray mac = QByteArray::fromHex(d.mac.toLatin1().replace(':', ""));
    QStringList own, loose;
    for (auto it = m_ethConns.cbegin(); it != m_ethConns.cend(); ++it) {
        const QString name = it.value().value(QStringLiteral("connection")).value(QStringLiteral("interface-name")).toString();
        const QByteArray bound = toBytes(it.value().value(QStringLiteral("802-3-ethernet")).value(QStringLiteral("mac-address")));
        if (!name.isEmpty() ? name == d.iface : (!bound.isEmpty() && bound == mac)) own << it.key();
        else if (name.isEmpty() && bound.isEmpty() && (m_ethDevs.size() == 1 || it.key() == d.profile)) loose << it.key();
    }
    own.sort();
    loose.sort();
    return own + loose;
}

QVariantList NmClient::ethernetPorts() const {
    if (!m_available) return {};
    QMap<QString, QString> byIface;  // sorted, so "Ethernet 1" stays the same port
    for (auto it = m_ethDevs.cbegin(); it != m_ethDevs.cend(); ++it) byIface.insert(it.value().iface, it.key());
    QVariantList out;
    for (auto it = byIface.cbegin(); it != byIface.cend(); ++it) {
        const EthDev d = m_ethDevs.value(it.value());
        out << QVariantMap{
            {QStringLiteral("iface"), d.iface},
            {QStringLiteral("title"), byIface.size() == 1 ? tr("Ethernet") : tr("Ethernet %1").arg(out.size() + 1)},
            {QStringLiteral("text"), portText(d)},
            {QStringLiteral("on"), portOn(d)},
            {QStringLiteral("connected"), portConnected(d)}};
    }
    return out;
}

QString NmClient::externalState() const {
    QStringList seen;
    for (auto it = m_ethDevs.cbegin(); it != m_ethDevs.cend(); ++it) {
        if (it.value().state == StUnmanaged) seen << portText(it.value());
    }
    if (wifiExternal()) seen << wifiMessage();
    return seen.join(QLatin1Char('\n'));
}

void NmClient::watchExternal() {
    bool any = wifiExternal();
    for (auto it = m_ethDevs.cbegin(); it != m_ethDevs.cend(); ++it) any = any || it.value().state == StUnmanaged;
    if (any && !m_externalTimer.isActive()) {
        m_externalSeen = externalState();
        m_externalTimer.start();
    } else if (!any) {
        m_externalTimer.stop();
    }
}

QString NmClient::ethernetConfirmText() const {
    if (ethernetConfirmPending()) return tr("This is your only connection. Turn it off?");
    return {};
}

void NmClient::scheduleRebuild() {
    if (!m_rebuild.isActive()) m_rebuild.start();
}

void NmClient::rebuild() {
    QHash<QString, WifiEntry> by;
    const bool wifiUp = m_available && m_wifiOn && m_wifiHw && m_wifiState != StUnmanaged && !m_wifiDev.isEmpty();
    if (wifiUp) {
        for (const Ap &ap : std::as_const(m_aps)) {
            if (ap.ssid.isEmpty()) continue;
            WifiEntry &e = by[ap.ssid];
            e.ssid = ap.ssid;
            if (ap.strength >= e.strength) { e.strength = ap.strength; e.apPath = ap.path; e.apFlags = ap.flags; e.apWpa = ap.wpa; e.apRsn = ap.rsn; }
            if ((ap.flags & 1) || ap.wpa || ap.rsn) e.secured = true;
            if ((ap.rsn | ap.wpa) & KeyEap && !((ap.rsn | ap.wpa) & (KeyPsk | KeySae))) e.supported = false;
        }
    }
    const QString act = activeSsid();
    for (auto it = by.begin(); it != by.end(); ++it) {
        it->active = it.key() == act;
        it->known = m_known.contains(it.key());
        it->connecting = it.key() == m_attemptSsid
                         || (it.key() == m_aps.value(m_activeAp).ssid && m_wifiState > StDisconnected && m_wifiState < StActivated);
    }
    QList<WifiEntry> rows = by.values();
    std::sort(rows.begin(), rows.end(), [](const WifiEntry &a, const WifiEntry &b) {
        if (a.active != b.active) return a.active;
        // Ten point buckets: a flickering signal does not reshuffle the list under the pointer.
        const int ba = a.strength / 10, bb = b.strength / 10;
        if (ba != bb) return ba > bb;
        return a.ssid.compare(b.ssid, Qt::CaseInsensitive) < 0;
    });
    m_model.setRows(rows);
    if (!m_errorSsid.isEmpty() && act == m_errorSsid) clearError();  // NetworkManager joined it after all
    watchExternal();
    emit changed();
}

// ---- actions -------------------------------------------------------------

void NmClient::setActive(bool on) {
    m_active = on;
    if (on) {
        scan();
        m_scanTimer.start();
    } else {
        m_scanTimer.stop();
    }
}

void NmClient::scan() {
    if (m_wifiDev.isEmpty() || !m_wifiOn || !m_wifiHw || m_wifiState == StUnmanaged) return;
    call(m_bus, m_service, m_wifiDev, QString::fromLatin1(kWireless), QStringLiteral("RequestScan"),
         {QVariant(QVariantMap())}, this);  // errors (rate limited, busy) are not worth showing
}

void NmClient::setWifiEnabled(bool on) {
    if (!switchEnabled()) return;
    dbusutil::setProperty(m_bus, m_service, QString::fromLatin1(kRoot), QString::fromLatin1(kNm), QStringLiteral("WirelessEnabled"), on,
                this, [this, on](const QDBusMessage &r) {
                    if (isError(r)) {
                        setError(tr("This account is not allowed to turn Wi-Fi on or off."));
                        return;
                    }
                    m_wifiOn = on;
                    if (!on) { m_aps.clear(); m_activeAp.clear(); }
                    scheduleRebuild();
                    announce(on ? tr("Wi-Fi turned on") : tr("Wi-Fi turned off"));
                });
}

void NmClient::portFailed(bool on, const QDBusMessage &reply) {
    const bool refused = reply.errorName().contains(QLatin1String("PermissionDenied"))
                         || reply.errorName().contains(QLatin1String("AccessDenied"));
    setError(refused ? tr("This account is not allowed to turn Ethernet on or off.")
             : on    ? tr("Could not turn Ethernet on.")
                     : tr("Could not turn Ethernet off."));
    emit changed();
}

void NmClient::setAutoconnect(const QString &conn, bool on, std::function<void()> then, const QString &bindTo) {
    const DBusSettings before = m_ethConns.value(conn);
    DBusSettings updated = before;
    QVariantMap c = updated.value(QStringLiteral("connection"));
    c.insert(QStringLiteral("autoconnect"), on);
    if (!bindTo.isEmpty()) c.insert(QStringLiteral("interface-name"), bindTo);
    updated.insert(QStringLiteral("connection"), c);
    // Shown at once: NetworkManager may drop the link before it has answered about the profile.
    m_ethConns.insert(conn, updated);
    call(m_bus, m_service, conn, QString::fromLatin1(kConn), QStringLiteral("Update"), {QVariant::fromValue(updated)}, this,
         [this, conn, before, on, then](const QDBusMessage &r) {
             if (isError(r)) { m_ethConns.insert(conn, before); portFailed(on, r); return; }
             scheduleRebuild();
             if (then) then();
         });
}

void NmClient::setPortEnabled(const QString &iface, bool on, bool confirmed) {
    QString devPath;
    for (auto it = m_ethDevs.cbegin(); it != m_ethDevs.cend(); ++it) {
        if (it.value().iface == iface) devPath = it.key();
    }
    if (!m_available || devPath.isEmpty()) return;
    const EthDev d = m_ethDevs.value(devPath);
    if (!on && !confirmed && isOnlyConnection(devPath)) {
        m_confirmIface = iface;
        emit changed();
        return;
    }
    m_confirmIface.clear();
    clearError();
    const QString said = on ? tr("Ethernet turned on") : tr("Ethernet turned off");

    if (d.state == StUnmanaged) {
        m_portRunner(iface, on, [this, on, said](bool ok) {
            if (!ok) { portFailed(on); return; }
            announce(said);
            scheduleRebuild();
        });
        emit changed();
        return;
    }

    const QStringList profiles = portProfiles(d);
    const auto newProfile = [iface](bool autoconnect) {
        DBusSettings s;
        s.insert(QStringLiteral("connection"), QVariantMap{{QStringLiteral("id"), QStringLiteral("taos-cable-") + iface},
                                                          {QStringLiteral("type"), QStringLiteral("802-3-ethernet")},
                                                          {QStringLiteral("uuid"), QUuid::createUuid().toString(QUuid::WithoutBraces)},
                                                          {QStringLiteral("interface-name"), iface},
                                                          {QStringLiteral("autoconnect"), autoconnect}});
        s.insert(QStringLiteral("802-3-ethernet"), QVariantMap{});
        return s;
    };

    if (!on) {
        // With several ports, a profile bound to nothing would start on whichever comes first: bind it to the port
        // that runs it now, so switching this one off leaves the others as they are.
        if (m_ethDevs.size() > 1) {
            for (auto it = m_ethDevs.cbegin(); it != m_ethDevs.cend(); ++it) {
                const DBusSettings running = m_ethConns.value(it.value().profile);
                if (it.key() == devPath || running.isEmpty()) continue;
                const QVariantMap c = running.value(QStringLiteral("connection"));
                if (c.value(QStringLiteral("interface-name")).toString().isEmpty()
                    && toBytes(running.value(QStringLiteral("802-3-ethernet")).value(QStringLiteral("mac-address"))).isEmpty())
                    setAutoconnect(it.value().profile, c.value(QStringLiteral("autoconnect"), true).toBool(), {}, it.value().iface);
            }
        }
        const bool pin = m_ethDevs.size() > 1;
        for (const QString &c : profiles) {
            const bool nameless = m_ethConns.value(c).value(QStringLiteral("connection")).value(QStringLiteral("interface-name")).toString().isEmpty();
            setAutoconnect(c, false, {}, pin && nameless && c == d.profile ? iface : QString());
        }
        // A port without a profile of its own would be started again by NetworkManager at the next start.
        if (profiles.isEmpty()) {
            m_addingOff.insert(iface);
            const DBusSettings off = newProfile(false);
            call(m_bus, m_service, QString::fromLatin1(kSettings), QString::fromLatin1(kSettingsIface),
                 QStringLiteral("AddConnection"), {QVariant::fromValue(off)}, this,
                 [this, iface, off](const QDBusMessage &r) {
                     m_addingOff.remove(iface);
                     if (isError(r)) { portFailed(false, r); return; }
                     m_ethConns.insert(r.arguments().value(0).value<QDBusObjectPath>().path(), off);
                     loadKnown();
                 });
        }
        if (d.state > StDisconnected) {
            call(m_bus, m_service, devPath, QString::fromLatin1(kDevice), QStringLiteral("Disconnect"), {}, this,
                 [this, said](const QDBusMessage &r) {
                     if (!isError(r)) announce(said);
                     else if (!r.errorName().contains(QLatin1String("NotActive"))) portFailed(false, r);
                 });
        } else {
            announce(said);
        }
        emit changed();
        return;
    }

    const auto activated = [this, said](const QDBusMessage &r) {
        if (isError(r)) portFailed(true, r);
        else announce(said);
    };
    const QVariant device = QVariant::fromValue(QDBusObjectPath(devPath));
    const QVariant none = QVariant::fromValue(QDBusObjectPath(QStringLiteral("/")));
    if (profiles.isEmpty()) {
        call(m_bus, m_service, QString::fromLatin1(kRoot), QString::fromLatin1(kNm), QStringLiteral("AddAndActivateConnection"),
             {QVariant::fromValue(newProfile(true)), device, none}, this, activated);
    } else {
        const QString first = profiles.first();
        for (const QString &c : profiles.mid(1)) setAutoconnect(c, true);
        setAutoconnect(first, true, [this, d, first, device, none, activated, said] {
            if (!d.carrier) { announce(said); return; }  // it connects when a cable is put in
            call(m_bus, m_service, QString::fromLatin1(kRoot), QString::fromLatin1(kNm), QStringLiteral("ActivateConnection"),
                 {QVariant::fromValue(QDBusObjectPath(first)), device, none}, this, activated);
        });
    }
    emit changed();
}

void NmClient::confirmEthernetOff() {
    if (m_confirmIface.isEmpty()) return;
    setPortEnabled(QString(m_confirmIface), false, true);
}

void NmClient::cancelEthernetOff() {
    if (m_confirmIface.isEmpty()) return;
    m_confirmIface.clear();
    emit changed();
}

void NmClient::connectTo(const QString &ssid) {
    for (const WifiEntry &e : m_model.rows()) {
        if (e.ssid != ssid) continue;
        if (e.active || e.connecting) return;
        clearError();
        if (!e.supported) {
            setError(tr("%1 needs a work or school sign-in, which this menu cannot do yet.").arg(q(ssid)), ssid);
            return;
        }
        if (e.known) {
            m_attemptSsid = ssid;
            m_attemptCreated = false;
            m_attemptConn = m_known.value(ssid);
            announce(tr("Connecting to %1").arg(q(ssid)));
            call(m_bus, m_service, QString::fromLatin1(kRoot), QString::fromLatin1(kNm), QStringLiteral("ActivateConnection"),
                 {QVariant::fromValue(QDBusObjectPath(m_attemptConn)), QVariant::fromValue(QDBusObjectPath(m_wifiDev)),
                  QVariant::fromValue(QDBusObjectPath(e.apPath))},
                 this, [this, ssid](const QDBusMessage &r) {
                     if (isError(r)) { m_attemptSsid.clear(); setError(tr("Could not connect to %1.").arg(q(ssid)), ssid); }
                     scheduleRebuild();
                 });
            scheduleRebuild();
        } else if (!e.secured) {
            addAndActivate(ssid, QString(), false, nullptr);
        } else {
            m_passwordSsid = ssid;
            m_passwordRetry = false;
            emit passwordChanged();
        }
        return;
    }
}

void NmClient::cancelPassword() {
    if (m_passwordSsid.isEmpty()) return;
    m_passwordSsid.clear();
    m_passwordRetry = false;
    emit passwordChanged();
}

void NmClient::submitPassword(const QString &ssid, const QString &password) {
    cancelPassword();
    addAndActivate(ssid, password, false, nullptr);
}

void NmClient::connectHidden(const QString &ssid, const QString &password) {
    if (ssid.isEmpty()) return;
    addAndActivate(ssid, password, true, nullptr);
}

void NmClient::addAndActivate(const QString &ssid, const QString &password, bool hidden, const Ap *) {
    // Find what the scan knows about the network to pick the right key type.
    WifiEntry e;
    e.secured = !password.isEmpty();
    for (const WifiEntry &r : m_model.rows())
        if (r.ssid == ssid) e = r;
    QVariantMap conn{{QStringLiteral("id"), ssid},
                     {QStringLiteral("type"), QStringLiteral("802-11-wireless")},
                     {QStringLiteral("uuid"), QUuid::createUuid().toString(QUuid::WithoutBraces)},
                     {QStringLiteral("autoconnect"), true}};
    QVariantMap wifi{{QStringLiteral("ssid"), ssid.toUtf8()}, {QStringLiteral("mode"), QStringLiteral("infrastructure")}};
    if (hidden) wifi.insert(QStringLiteral("hidden"), true);
    DBusSettings s;
    s.insert(QStringLiteral("connection"), conn);
    if (!password.isEmpty()) {
        QVariantMap sec;
        const int keys = e.apWpa | e.apRsn;
        if (!keys && (e.apFlags & 1) && !hidden) {
            sec.insert(QStringLiteral("key-mgmt"), QStringLiteral("none"));
            sec.insert(QStringLiteral("wep-key0"), password);
            sec.insert(QStringLiteral("wep-key-type"), 2u);
        } else {
            const bool saeOnly = (keys & KeySae) && !(keys & KeyPsk);
            sec.insert(QStringLiteral("key-mgmt"), saeOnly ? QStringLiteral("sae") : QStringLiteral("wpa-psk"));
            sec.insert(QStringLiteral("psk"), password);
        }
        wifi.insert(QStringLiteral("security"), QStringLiteral("802-11-wireless-security"));
        s.insert(QStringLiteral("802-11-wireless-security"), sec);
    }
    s.insert(QStringLiteral("802-11-wireless"), wifi);

    m_attemptSsid = ssid;
    m_attemptCreated = true;
    m_attemptConn.clear();
    clearError();
    announce(tr("Connecting to %1").arg(q(ssid)));
    scheduleRebuild();
    const QString ap = e.apPath.isEmpty() ? QStringLiteral("/") : e.apPath;
    call(m_bus, m_service, QString::fromLatin1(kRoot), QString::fromLatin1(kNm),
         QStringLiteral("AddAndActivateConnection"),
         {QVariant::fromValue(s), QVariant::fromValue(QDBusObjectPath(m_wifiDev)), QVariant::fromValue(QDBusObjectPath(ap))},
         this, [this, ssid](const QDBusMessage &r) {
             if (isError(r)) {
                 m_attemptSsid.clear();
                 m_attemptCreated = false;
                 if (r.errorName().contains(QLatin1String("PermissionDenied")) || r.errorName().contains(QLatin1String("AccessDenied")))
                     setError(tr("This account is not allowed to join Wi-Fi networks on this computer."), ssid);
                 else
                     setError(tr("Could not connect to %1.").arg(q(ssid)), ssid);
                 return;
             }
             m_attemptConn = toPaths(r.arguments().value(0)).value(0);
         });
}

void NmClient::forget(const QString &ssid) {
    const QString c = m_known.value(ssid);
    if (c.isEmpty()) return;
    call(m_bus, m_service, c, QString::fromLatin1(kConn), QStringLiteral("Delete"), {}, this,
         [this, ssid](const QDBusMessage &r) {
             if (isError(r)) setError(tr("This account is not allowed to forget %1.").arg(q(ssid)));
             else announce(tr("Forgot %1").arg(q(ssid)));
             loadKnown();
         });
}

void NmClient::disconnectWifi() {
    if (m_wifiDev.isEmpty()) return;
    call(m_bus, m_service, m_wifiDev, QString::fromLatin1(kDevice), QStringLiteral("Disconnect"), {}, this,
         [this](const QDBusMessage &r) {
             if (!isError(r)) announce(tr("Disconnected from Wi-Fi"));
         });
}
