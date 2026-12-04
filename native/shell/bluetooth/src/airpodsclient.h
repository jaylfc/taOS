// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QDBusConnection>
#include <QDBusServiceWatcher>
#include <QObject>
#include <QStringList>
#include <QVariantMap>

// The face side of the AirPods engine (org.taos.AirPods on the session bus): what the bar's sound
// menu and Settings show, and the settings they change. Asynchronous throughout.
class AirPodsClient : public QObject {
    Q_OBJECT
    Q_PROPERTY(bool available READ available NOTIFY changed)   // the engine is running
    Q_PROPERTY(bool present READ present NOTIFY changed)       // a pair of AirPods is connected
    Q_PROPERTY(QString phase READ phase NOTIFY changed)        // connecting, starting, ready, failed
    Q_PROPERTY(QString id READ id NOTIFY changed)              // opaque, stable while connected
    Q_PROPERTY(QString name READ name NOTIFY changed)
    Q_PROPERTY(QString modelName READ modelName NOTIFY changed)
    Q_PROPERTY(bool headset READ headset NOTIFY changed)       // one battery (AirPods Max)
    Q_PROPERTY(int left READ left NOTIFY changed)              // percent, -1 unknown
    Q_PROPERTY(int right READ right NOTIFY changed)
    Q_PROPERTY(int caseLevel READ caseLevel NOTIFY changed)
    Q_PROPERTY(int headsetLevel READ headsetLevel NOTIFY changed)
    Q_PROPERTY(bool leftCharging READ leftCharging NOTIFY changed)
    Q_PROPERTY(bool rightCharging READ rightCharging NOTIFY changed)
    Q_PROPERTY(bool caseCharging READ caseCharging NOTIFY changed)
    Q_PROPERTY(bool headsetCharging READ headsetCharging NOTIFY changed)
    Q_PROPERTY(QStringList modes READ modes NOTIFY changed)    // the noise control modes this model has
    Q_PROPERTY(QString mode READ mode NOTIFY changed)          // "" while unknown
    Q_PROPERTY(QString pendingMode READ pendingMode NOTIFY changed)
    Q_PROPERTY(bool conversationSupported READ conversationSupported NOTIFY changed)
    Q_PROPERTY(bool conversation READ conversation NOTIFY changed)
    Q_PROPERTY(QString earLeft READ earLeft NOTIFY changed)    // in-ear, out, case, unknown
    Q_PROPERTY(QString earRight READ earRight NOTIFY changed)
    Q_PROPERTY(bool autoPause READ autoPause NOTIFY changed)
    Q_PROPERTY(QString errorText READ errorText NOTIFY errorChanged)
public:
    // `bus` null-named: state only through applyState (screens, tests without an engine).
    explicit AirPodsClient(const QDBusConnection &bus, QObject *parent = nullptr);
    void start();
    // Takes a state map as the engine sends it.
    void applyState(const QVariantMap &s);

    bool available() const { return m_available; }
    bool present() const { return b("present"); }
    QString phase() const { return str("phase"); }
    QString id() const { return str("id"); }
    QString name() const { return str("name"); }
    QString modelName() const { return str("modelName"); }
    bool headset() const { return b("headset"); }
    int left() const { return num("left"); }
    int right() const { return num("right"); }
    int caseLevel() const { return num("case"); }
    int headsetLevel() const { return num("headsetLevel"); }
    bool leftCharging() const { return b("leftCharging"); }
    bool rightCharging() const { return b("rightCharging"); }
    bool caseCharging() const { return b("caseCharging"); }
    bool headsetCharging() const { return b("headsetCharging"); }
    QStringList modes() const { return m_s.value(QStringLiteral("modes")).toStringList(); }
    QString mode() const { return str("mode"); }
    QString pendingMode() const { return str("pendingMode"); }
    bool conversationSupported() const { return b("conversationSupported"); }
    bool conversation() const { return b("conversation"); }
    QString earLeft() const { return str("earLeft"); }
    QString earRight() const { return str("earRight"); }
    bool autoPause() const { return b("autoPause"); }
    QString errorText() const { return m_error; }

    Q_INVOKABLE void setMode(const QString &mode);
    Q_INVOKABLE void setConversation(bool on);
    Q_INVOKABLE void setAutoPause(bool on);
    Q_INVOKABLE void rename(const QString &name);
    Q_INVOKABLE void retry();  // try the AirPods link again after it gave up
    Q_INVOKABLE void clearError();
    Q_INVOKABLE static QString modeLabel(const QString &mode);
    // "82%, charging" / "unknown": for screen readers.
    Q_INVOKABLE static QString batteryWords(int level, bool charging);

signals:
    void changed();
    void errorChanged();
    void announcement(const QString &text);

private slots:
    void onStateChanged(const QVariantMap &s);

private:
    void fetch();
    void callEngine(const QString &method, const QVariant &arg, const QString &okText);
    void setError(const QString &e);
    bool b(const char *k) const { return m_s.value(QLatin1String(k)).toBool(); }
    int num(const char *k) const { return m_s.value(QLatin1String(k), -1).toInt(); }
    QString str(const char *k) const { return m_s.value(QLatin1String(k)).toString(); }

    QDBusConnection m_bus;
    QDBusServiceWatcher m_watcher;
    bool m_available = false;
    QVariantMap m_s;
    QString m_error;
};
