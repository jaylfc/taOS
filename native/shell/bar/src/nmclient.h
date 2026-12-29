// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QSet>
#include <QAbstractListModel>
#include <QDBusConnection>
#include <QDBusMessage>
#include <QDBusObjectPath>
#include <QDBusServiceWatcher>
#include <QHash>
#include <QTimer>
#include <QVariantMap>
#include <functional>

#include "dbusutil.h"
#include "external.h"

// One row of the Wi-Fi list: every access point that shares an SSID is folded
// into one network.
struct WifiEntry {
    QString ssid;
    int strength = 0;     // 0..100
    bool secured = false;
    bool supported = true;  // false: needs a sign-in this menu cannot do (802.1X)
    bool active = false;
    bool known = false;   // a saved profile exists
    bool connecting = false;
    QString apPath;       // strongest access point
    int apFlags = 0, apWpa = 0, apRsn = 0;
};

class WifiModel : public QAbstractListModel {
    Q_OBJECT
public:
    enum Roles { SsidRole = Qt::UserRole + 1, StrengthRole, SecuredRole, ActiveRole, KnownRole, ConnectingRole, SupportedRole, DescriptionRole, DetailRole };
    explicit WifiModel(QObject *parent = nullptr) : QAbstractListModel(parent) {}
    int rowCount(const QModelIndex &p = {}) const override { return p.isValid() ? 0 : int(m_rows.size()); }
    QVariant data(const QModelIndex &i, int role) const override;
    QHash<int, QByteArray> roleNames() const override;
    const QList<WifiEntry> &rows() const { return m_rows; }
    void setRows(const QList<WifiEntry> &rows);
    static QString describe(const WifiEntry &e);
    static QString detail(const WifiEntry &e);   // describe() without the name, for a line under the name
    static QString strengthWord(int s);
private:
    static QStringList parts(const WifiEntry &e);
    QList<WifiEntry> m_rows;
};

// NetworkManager over D-Bus: Wi-Fi list and connect flow, Ethernet state and switch.
// Signal driven: nothing runs while nothing changes. `bus` is the system bus
// in the bar and a private bus in the tests.
class NmClient : public QObject {
    Q_OBJECT
    Q_PROPERTY(bool available READ available NOTIFY changed)
    Q_PROPERTY(QString reason READ reason NOTIFY changed)
    Q_PROPERTY(bool switchVisible READ switchVisible NOTIFY changed)
    Q_PROPERTY(bool switchEnabled READ switchEnabled NOTIFY changed)
    Q_PROPERTY(bool wifiEnabled READ wifiEnabled NOTIFY changed)
    Q_PROPERTY(QString wifiMessage READ wifiMessage NOTIFY changed)
    Q_PROPERTY(WifiModel *networks READ networks CONSTANT)
    Q_PROPERTY(QString kind READ kind NOTIFY changed)
    Q_PROPERTY(QString activeSsid READ activeSsid NOTIFY changed)
    Q_PROPERTY(int activeStrength READ activeStrength NOTIFY changed)
    Q_PROPERTY(bool ethernetPresent READ ethernetPresent NOTIFY changed)
    Q_PROPERTY(QString ethernetText READ ethernetText NOTIFY changed)
    // One entry per real cable port: iface, title, text, on, connected. Each has its own working switch.
    Q_PROPERTY(QVariantList ethernetPorts READ ethernetPorts NOTIFY changed)
    Q_PROPERTY(bool ethernetConnected READ ethernetConnected NOTIFY changed)
    Q_PROPERTY(bool wifiExternal READ wifiExternal NOTIFY changed)             // Wi-Fi shown, never switched
    Q_PROPERTY(bool ethernetConfirmPending READ ethernetConfirmPending NOTIFY changed)
    Q_PROPERTY(QString ethernetConfirmText READ ethernetConfirmText NOTIFY changed)
    Q_PROPERTY(QString ethernetConfirmIface READ ethernetConfirmIface NOTIFY changed)
    Q_PROPERTY(QString passwordSsid READ passwordSsid NOTIFY passwordChanged)
    Q_PROPERTY(bool passwordRetry READ passwordRetry NOTIFY passwordChanged)
    Q_PROPERTY(QString errorText READ errorText NOTIFY errorChanged)
    Q_PROPERTY(QString connectingSsid READ connectingSsid NOTIFY changed)
public:
    explicit NmClient(const QDBusConnection &bus, const QString &sysRoot = QString(), QObject *parent = nullptr);
    explicit NmClient(const QDBusConnection &bus, QObject *parent);
    void setSysRoot(const QString &root);
    // For links NetworkManager does not run; the tests put their own answers in.
    void setAddressReader(std::function<QString(const QString &iface)> reader) { m_address = std::move(reader); }
    void setSsidReader(std::function<QString(const QString &iface)> reader) { m_ssid = std::move(reader); }
    using PortRunner = std::function<void(const QString &iface, bool on, std::function<void(bool ok)> done)>;
    void setPortRunner(PortRunner runner) { m_portRunner = std::move(runner); }
    void start();  // subscribe and read the initial state

    bool available() const { return m_available; }
    QString reason() const;
    bool wifiPresent() const { return !m_wifiDev.isEmpty(); }
    bool switchVisible() const { return m_available && wifiPresent() && !wifiExternal(); }
    bool wifiExternal() const;
    bool switchEnabled() const;
    bool wifiEnabled() const { return m_wifiOn; }
    QString wifiMessage() const;
    WifiModel *networks() { return &m_model; }
    QString kind() const;  // "wired", "wifi", "offline"; empty when NetworkManager is absent
    QString activeSsid() const;
    int activeStrength() const;
    bool ethernetPresent() const { return !m_ethDevs.isEmpty(); }
    QString ethernetText() const;
    QVariantList ethernetPorts() const;
    bool ethernetConnected() const;
    bool ethernetConfirmPending() const { return !m_confirmIface.isEmpty(); }
    QString ethernetConfirmIface() const { return m_confirmIface; }
    QString ethernetConfirmText() const;
    QString passwordSsid() const { return m_passwordSsid; }
    bool passwordRetry() const { return m_passwordRetry; }
    QString errorText() const { return m_error; }
    QString connectingSsid() const { return m_attemptSsid; }

    // The menu is open: scan now, and keep scan results fresh while it is.
    Q_INVOKABLE void setActive(bool on);
    Q_INVOKABLE void scan();
    Q_INVOKABLE void setWifiEnabled(bool on);
    // Off stays off after a restart. A port NetworkManager does not run is switched by the root helper.
    Q_INVOKABLE void setPortEnabled(const QString &iface, bool on, bool confirmed = false);
    Q_INVOKABLE void confirmEthernetOff();
    Q_INVOKABLE void cancelEthernetOff();
    Q_INVOKABLE void connectTo(const QString &ssid);                       // saved: activate; open: join; secured: asks for a password
    Q_INVOKABLE void submitPassword(const QString &ssid, const QString &password);
    Q_INVOKABLE void cancelPassword();
    Q_INVOKABLE void connectHidden(const QString &ssid, const QString &password);
    Q_INVOKABLE void forget(const QString &ssid);
    Q_INVOKABLE void disconnectWifi();
    Q_INVOKABLE void clearError();

signals:
    void changed();
    void passwordChanged();
    void errorChanged();
    void announcement(const QString &text);

private slots:
    void onProps(const QDBusMessage &m);
    void onDeviceAdded(const QDBusMessage &m);
    void onDeviceRemoved(const QDBusMessage &m);
    void onApAdded(const QDBusMessage &m);
    void onApRemoved(const QDBusMessage &m);
    void onDeviceState(const QDBusMessage &m);
    void onSettingsChange(const QDBusMessage &m);

private:
    struct Ap { QString path, ssid; int strength = 0, flags = 0, wpa = 0, rsn = 0; };
    struct EthDev { QString path, iface; int state = 0, speed = 0; bool carrier = false; QString mac, profile; };  // profile: the one running
    const EthDev *bestEthernet() const;
    bool isOnlyConnection(const QString &devPath) const;
    bool linkUp(const QString &iface) const;
    bool portOn(const EthDev &d) const;
    bool portConnected(const EthDev &d) const;
    QString portText(const EthDev &d) const;
    QStringList portProfiles(const EthDev &d) const;
    void loadActive(const QString &devPath, const QString &active);
    void setAutoconnect(const QString &conn, bool on, std::function<void()> then = {}, const QString &bindTo = {});
    void portFailed(bool on, const QDBusMessage &reply = QDBusMessage());
    QString externalState() const;
    void watchExternal();
    void refreshAll();
    void clearAll();
    void loadDevice(const QString &path);
    void loadAp(const QString &path);
    void loadKnown();
    void scheduleRebuild();
    void rebuild();
    void fail(QString ssid, uint reason);
    void addAndActivate(const QString &ssid, const QString &password, bool hidden, const Ap *ap);
    // ssid: the network a failed join is about; the error goes when that network is connected.
    void setError(const QString &t, const QString &ssid = QString());
    void announce(const QString &t) { emit announcement(t); }
    QString service() const { return m_service; }

    QDBusConnection m_bus;
    QString m_sysRoot;
    QString m_service = QStringLiteral("org.freedesktop.NetworkManager");
    QDBusServiceWatcher m_watcher;
    bool m_available = false, m_wifiOn = false, m_wifiHw = true, m_active = false;
    QString m_wifiDev, m_wifiIface;
    int m_wifiState = 0;
    QHash<QString, EthDev> m_ethDevs;
    QHash<QString, DBusSettings> m_ethConns;  // conn path -> settings
    QSet<QString> m_addingOff;  // ports being switched off whose first profile NetworkManager has not confirmed
    QString m_confirmIface;
    PortRunner m_portRunner;
    std::function<QString(const QString &)> m_address = External::address;
    std::function<QString(const QString &)> m_ssid = External::ssid;
    QTimer m_externalTimer;   // runs only while a link is run elsewhere: nothing on the bus says when it changes
    QString m_externalSeen;
    QString m_activeAp;
    QHash<QString, Ap> m_aps;
    QHash<QString, QString> m_known;  // ssid -> saved connection path
    WifiModel m_model;
    QTimer m_rebuild;
    QTimer m_scanTimer;
    // The attempt in flight.
    QString m_attemptSsid, m_attemptConn;
    bool m_attemptCreated = false;
    QString m_passwordSsid;
    bool m_passwordRetry = false;
    QString m_error, m_errorSsid;
};
