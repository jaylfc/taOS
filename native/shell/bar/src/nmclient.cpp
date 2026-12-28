// SPDX-License-Identifier: AGPL-3.0-or-later
#include "nmclient.h"

#include <QDBusObjectPath>
#include <QDBusVariant>
#include <QLocale>
#include <QProcess>
#include <QUuid>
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
    connect(&m_watcher, &QDBusServiceWatcher::serviceRegistered, this, [this] { refreshAll(); });
    connect(&m_watcher, &QDBusServiceWatcher::serviceUnregistered, this, [this] { clearAll(); });
}

NmClient::NmClient(const QDBusConnection &bus, QObject *parent)
    : NmClient(bus, QString(), parent) {}

void NmClient::setSysRoot(const QString &root) {
    m_sysRoot = root;
    emit changed();
}

void NmClient::setTakeCableRunner(std::function<QString(const QString &iface, bool *ok)> runner) {
    m_takeCableRunner = std::move(runner);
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
    m_ethDevs.clear();
    m_ethConns.clear();
    m_activeAp.clear();
    m_aps.clear();
    m_known.clear();
    m_wifiOn = false;
    m_wifiHw = true;
    m_wifiState = 0;
    m_ethConfirmPending = false;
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
    if (m_wifiState == StUnmanaged) return QStringLiteral("unmanaged");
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
    if (r == QLatin1String("unmanaged")) return tr("Wi-Fi is managed by another program on this computer");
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

bool NmClient::hasManagedEthernet() const {
    for (auto it = m_ethDevs.cbegin(); it != m_ethDevs.cend(); ++it) {
        if (it.value().state != StUnmanaged) return true;
    }
    return false;
}

bool NmClient::hasUnmanagedEthernet() const {
    for (auto it = m_ethDevs.cbegin(); it != m_ethDevs.cend(); ++it) {
        if (it.value().state == StUnmanaged) return true;
    }
    return false;
}

bool NmClient::hasOtherWorkingConnection() const {
    return m_wifiState == StActivated;
}

QString NmClient::kind() const {
    if (!m_available) return {};
    for (auto it = m_ethDevs.cbegin(); it != m_ethDevs.cend(); ++it) {
        if (it.value().state == StActivated) return QStringLiteral("wired");
    }
    if (hasUnmanagedEthernet() && Network::read(m_sysRoot).kind == Network::Wired)
        return QStringLiteral("wired");
    if (m_wifiState == StActivated) return QStringLiteral("wifi");
    return QStringLiteral("offline");
}

QString NmClient::activeSsid() const {
    if (m_wifiState != StActivated) return {};
    return m_aps.value(m_activeAp).ssid;
}

int NmClient::activeStrength() const {
    if (m_wifiState != StActivated) return 0;
    return m_aps.value(m_activeAp).strength;
}

QString NmClient::ethernetText() const {
    const EthDev *ed = bestEthernet();
    if (!ed) return {};
    if (ed->state == StActivated) {
        if (ed->speed >= 1000) return tr("Connected, %1 Gbit/s").arg(QLocale().toString(ed->speed / 1000.0, 'g', 3));
        if (ed->speed > 0) return tr("Connected, %1 Mbit/s").arg(ed->speed);
        return tr("Connected");
    }
    if (ed->state == StUnmanaged) {
        const Network::Ethernet sysEth = Network::readEthernet(m_sysRoot);
        if (sysEth.present && !sysEth.text.isEmpty()) return sysEth.text;
        if (ed->carrier) {
            if (ed->speed >= 1000) return tr("Connected, %1 Gbit/s").arg(QLocale().toString(ed->speed / 1000.0, 'g', 3));
            if (ed->speed > 0) return tr("Connected, %1 Mbit/s").arg(ed->speed);
            return tr("Connected");
        }
        return tr("Cable unplugged");
    }
    if (ed->state > StDisconnected && ed->state < StActivated) return tr("Connecting");
    if (ed->state == StFailed) return tr("Connection failed");
    if (!ed->carrier) return tr("Cable unplugged");
    return tr("Not connected");
}

bool NmClient::ethernetSwitchEnabled() const {
    return m_available && hasManagedEthernet();
}

bool NmClient::ethernetEnabled() const {
    for (auto it = m_ethDevs.cbegin(); it != m_ethDevs.cend(); ++it) {
        const int st = it.value().state;
        if (st == StActivated || (st > StDisconnected && st < StActivated)) return true;
    }
    return false;
}

bool NmClient::ethernetUnmanaged() const {
    return m_available && hasUnmanagedEthernet() && !hasManagedEthernet();
}

QString NmClient::ethernetUnmanagedInterface() const {
    for (auto it = m_ethDevs.cbegin(); it != m_ethDevs.cend(); ++it) {
        if (it.value().state == StUnmanaged && !it.value().iface.isEmpty()) return it.value().iface;
    }
    return {};
}

QString NmClient::ethernetMessage() const {
    if (ethernetUnmanaged()) return tr("The cable is managed by another program on this computer");
    return {};
}

QString NmClient::ethernetConfirmText() const {
    if (m_ethConfirmPending) return tr("This is your only connection. Turn it off?");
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

void NmClient::setEthernetEnabled(bool on, bool confirmed) {
    if (!ethernetSwitchEnabled()) return;
    if (!on) {
        if (!confirmed && !hasOtherWorkingConnection()) {
            m_ethConfirmPending = true;
            emit changed();
            return;
        }
        m_ethConfirmPending = false;
        clearError();
        // Set autoconnect=false on every wired profile so Ethernet stays off after restart.
        auto isPermErr = [](const QDBusMessage &r) {
            return r.errorName().contains(QLatin1String("PermissionDenied"))
                || r.errorName().contains(QLatin1String("AccessDenied"));
        };
        for (auto it = m_ethConns.begin(); it != m_ethConns.end(); ++it) {
            DBusSettings updated = it.value();
            QVariantMap conn = updated.value(QStringLiteral("connection"));
            conn.insert(QStringLiteral("autoconnect"), false);
            updated.insert(QStringLiteral("connection"), conn);
            call(m_bus, m_service, it.key(), QString::fromLatin1(kConn), QStringLiteral("Update"),
                 {QVariant::fromValue(updated)}, this, [this, isPermErr](const QDBusMessage &r) {
                     if (isError(r)) {
                         setError(isPermErr(r)
                                      ? tr("This account is not allowed to turn Ethernet on or off.")
                                      : tr("Could not turn Ethernet off."));
                         emit changed();
                     }
                 });
        }
        auto announcedOff = QSharedPointer<bool>::create(false);
        for (auto it = m_ethDevs.cbegin(); it != m_ethDevs.cend(); ++it) {
            // Only disconnect managed ports that are actually connecting or connected (state > StDisconnected).
            if (it.value().state <= StDisconnected) continue;
            call(m_bus, m_service, it.key(), QString::fromLatin1(kDevice), QStringLiteral("Disconnect"), {}, this,
                 [this, announcedOff, isPermErr](const QDBusMessage &r) {
                     if (isError(r)) {
                         if (r.errorName().contains(QLatin1String("NotActive"))) return;
                         setError(isPermErr(r)
                                      ? tr("This account is not allowed to turn Ethernet on or off.")
                                      : tr("Could not turn Ethernet off."));
                         emit changed();
                     } else if (!*announcedOff) {
                         *announcedOff = true;
                         announce(tr("Ethernet turned off"));
                     }
                 });
        }
        emit changed();
        return;
    }

    // Turning Ethernet on never asks for confirmation.
    m_ethConfirmPending = false;
    clearError();

    QList<QString> managedPaths;
    for (auto it = m_ethDevs.cbegin(); it != m_ethDevs.cend(); ++it) {
        if (it.value().state != StUnmanaged) managedPaths << it.key();
    }
    if (managedPaths.isEmpty()) return;

    auto announcedOn = QSharedPointer<bool>::create(false);
    if (!m_ethConns.isEmpty()) {
        int activatedCount = 0;
        QStringList skippedIfaces;
        for (auto it = m_ethConns.begin(); it != m_ethConns.end(); ++it) {
            const QString connPath = it.key();
            DBusSettings updated = it.value();
            QVariantMap conn = updated.value(QStringLiteral("connection"));
            const QString wantIface = conn.value(QStringLiteral("interface-name")).toString();
            QString devPath;
            if (!wantIface.isEmpty()) {
                for (const QString &mp : managedPaths) {
                    if (m_ethDevs.value(mp).iface == wantIface) { devPath = mp; break; }
                }
                if (devPath.isEmpty()) {
                    skippedIfaces << wantIface;
                    continue;
                }
            } else {
                devPath = managedPaths.first();
            }
            ++activatedCount;
            conn.insert(QStringLiteral("autoconnect"), true);
            updated.insert(QStringLiteral("connection"), conn);
            call(m_bus, m_service, connPath, QString::fromLatin1(kConn), QStringLiteral("Update"),
                 {QVariant::fromValue(updated)}, this, [this, connPath, devPath, announcedOn](const QDBusMessage &r) {
                     if (isError(r)) {
                         setError(tr("This account is not allowed to turn Ethernet on or off."));
                         emit changed();
                         return;
                     }
                     call(m_bus, m_service, QString::fromLatin1(kRoot), QString::fromLatin1(kNm),
                          QStringLiteral("ActivateConnection"),
                          {QVariant::fromValue(QDBusObjectPath(connPath)),
                           QVariant::fromValue(QDBusObjectPath(devPath)),
                           QVariant::fromValue(QDBusObjectPath(QStringLiteral("/")))},
                          this, [this, announcedOn](const QDBusMessage &ar) {
                              if (isError(ar)) {
                                  setError(tr("Could not turn Ethernet on."));
                                  emit changed();
                              } else if (!*announcedOn) {
                                  *announcedOn = true;
                                  announce(tr("Ethernet turned on"));
                              }
                          });
                 });
        }
        if (!skippedIfaces.isEmpty() && activatedCount == 0) {
            setError(tr("Saved Ethernet profile for %1 does not match any managed port.").arg(skippedIfaces.join(QStringLiteral(", "))));
        }
    } else {
        for (const QString &devPath : managedPaths) {
            const QString iface = m_ethDevs.value(devPath).iface;
            QVariantMap conn{{QStringLiteral("id"), iface.isEmpty() ? QStringLiteral("Wired") : QStringLiteral("taos-cable-") + iface},
                             {QStringLiteral("type"), QStringLiteral("802-3-ethernet")},
                             {QStringLiteral("uuid"), QUuid::createUuid().toString(QUuid::WithoutBraces)},
                             {QStringLiteral("autoconnect"), true}};
            if (!iface.isEmpty()) conn.insert(QStringLiteral("interface-name"), iface);
            DBusSettings s;
            s.insert(QStringLiteral("connection"), conn);
            s.insert(QStringLiteral("802-3-ethernet"), QVariantMap{});
            call(m_bus, m_service, QString::fromLatin1(kRoot), QString::fromLatin1(kNm),
                 QStringLiteral("AddAndActivateConnection"),
                 {QVariant::fromValue(s), QVariant::fromValue(QDBusObjectPath(devPath)),
                  QVariant::fromValue(QDBusObjectPath(QStringLiteral("/")))},
                 this, [this, announcedOn](const QDBusMessage &ar) {
                     if (isError(ar)) {
                         setError(tr("This account is not allowed to turn Ethernet on or off."));
                         emit changed();
                     } else if (!*announcedOn) {
                         *announcedOn = true;
                         announce(tr("Ethernet turned on"));
                     }
                 });
        }
    }
    emit changed();
}

void NmClient::confirmEthernetOff() {
    if (!m_ethConfirmPending) return;
    setEthernetEnabled(false, true);
}

void NmClient::cancelEthernetOff() {
    if (!m_ethConfirmPending) return;
    m_ethConfirmPending = false;
    emit changed();
}

void NmClient::setTakeCableProgram(const QString &program, const QStringList &prefixArgs) {
    m_takeCableProgram = program;
    m_takeCablePrefixArgs = prefixArgs;
}

void NmClient::takeOverEthernet() {
    if (m_ethTakingOver) return;
    const QString iface = ethernetUnmanagedInterface();
    if (iface.isEmpty()) return;
    clearError();
    if (m_takeCableRunner) {
        bool ok = false;
        const QString out = m_takeCableRunner(iface, &ok);
        m_ethActionResult = out;
        if (!ok) setError(out.isEmpty() ? tr("Could not take over %1.").arg(iface) : out);
        else announce(out.isEmpty() ? tr("taOS now manages %1.").arg(iface) : out);
        emit changed();
        return;
    }
    m_ethTakingOver = true;
    m_ethActionResult.clear();
    emit changed();
    auto *proc = new QProcess(this);
    auto finished = QSharedPointer<bool>::create(false);
    connect(proc, &QProcess::errorOccurred, this, [this, proc, iface, finished](QProcess::ProcessError err) {
        if (err != QProcess::FailedToStart || *finished) return;
        *finished = true;
        m_ethTakingOver = false;
        proc->deleteLater();
        m_ethActionResult = tr("Could not ask for permission to manage %1.").arg(iface);
        setError(m_ethActionResult);
        emit changed();
    });
    connect(proc, QOverload<int, QProcess::ExitStatus>::of(&QProcess::finished), this,
            [this, proc, iface, finished](int code, QProcess::ExitStatus status) {
                if (*finished) return;
                *finished = true;
                m_ethTakingOver = false;
                const QString out = QString::fromUtf8(proc->readAllStandardOutput()).trimmed();
                const QString err = QString::fromUtf8(proc->readAllStandardError()).trimmed();
                const QString msg = !out.isEmpty() ? out : err;
                proc->deleteLater();
                if (status == QProcess::NormalExit && code == 0) {
                    m_ethActionResult = msg.isEmpty() ? tr("taOS now manages %1.").arg(iface) : msg;
                    announce(m_ethActionResult);
                } else if (status == QProcess::NormalExit && code == 126) {
                    // User dismissed the permission prompt: not an error.
                    m_ethActionResult.clear();
                    clearError();
                } else if (status == QProcess::NormalExit && code == 127) {
                    m_ethActionResult = tr("This account is not allowed to change network management.");
                    setError(m_ethActionResult);
                } else {
                    m_ethActionResult = msg.isEmpty() ? tr("Could not let taOS manage %1.").arg(iface) : msg;
                    setError(m_ethActionResult);
                }
                emit changed();
            });
    QStringList args = m_takeCablePrefixArgs;
    args << iface;
    proc->start(m_takeCableProgram, args);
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
