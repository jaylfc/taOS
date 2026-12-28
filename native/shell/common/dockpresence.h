// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QDBusConnection>
#include <QDBusServiceWatcher>
#include <QObject>
#include <QStringList>
#include <QTimer>

// Session D-Bus presence contract between taos-dock and taos-bar:
// taos-dock publishes the outputs where the floating dock is currently shown
// (including autohide, excluding taskbar mode). taos-bar hides its network,
// sound and battery items on those outputs, and brings them back after a short
// grace period if taos-dock crashes or stops.
namespace DockPresence {
inline constexpr const char *kService = "my.taos.DockPresence";
inline constexpr const char *kPath = "/my/taos/DockPresence";
inline constexpr const char *kInterface = "my.taos.DockPresence";
inline QString outputKey(const QString &name) { return name.isEmpty() ? QStringLiteral("default") : name; }
}  // namespace DockPresence

class DockPresenceServer : public QObject {
    Q_OBJECT
    Q_CLASSINFO("D-Bus Interface", "my.taos.DockPresence")
public:
    explicit DockPresenceServer(const QDBusConnection &bus, QObject *parent = nullptr);
    ~DockPresenceServer() override;

    bool start();
    void stop();
    void setActiveOutputs(const QStringList &outputs);
    void setPillOutputs(const QStringList &outputs);

public slots:
    QStringList ActiveOutputs() const { return m_outputs; }
    QStringList PillOutputs() const { return m_pillOutputs; }

signals:
    void OutputsChanged(const QStringList &outputs);
    void PillOutputsChanged(const QStringList &outputs);

private:
    QDBusConnection m_bus;
    QStringList m_outputs;
    QStringList m_pillOutputs;
    bool m_registered = false;
};

class DockPresenceClient : public QObject {
    Q_OBJECT
    Q_PROPERTY(QStringList activeOutputs READ activeOutputs NOTIFY changed)
    Q_PROPERTY(QStringList pillOutputs READ pillOutputs NOTIFY changed)
public:
    explicit DockPresenceClient(const QDBusConnection &bus, int vanishGraceMs = 2000, QObject *parent = nullptr);

    void start();
    QStringList activeOutputs() const { return m_outputs; }
    QStringList pillOutputs() const { return m_pillOutputs; }
    Q_INVOKABLE bool presentOn(const QString &output) const;
    Q_INVOKABLE bool pillPresentOn(const QString &output) const;

signals:
    void changed();

private slots:
    void onOutputsChanged(const QStringList &outputs);
    void onPillOutputsChanged(const QStringList &outputs);
    void onServiceRegistered();
    void onServiceUnregistered();

private:
    void queryOutputs();
    void applyOutputs(const QStringList &outputs);
    void applyPillOutputs(const QStringList &outputs);

    QDBusConnection m_bus;
    QDBusServiceWatcher m_watcher;
    QTimer m_graceTimer;
    QStringList m_outputs;
    QStringList m_pillOutputs;
};
