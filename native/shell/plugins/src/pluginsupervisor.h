// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QDBusConnection>
#include <QDBusContext>
#include <QHash>
#include <QObject>
#include <QProcess>
#include <QTimer>

class PluginRegistry;

// Runs plugin engines, one process per plugin, on demand (Ensure), each with its own data folder and the
// bus name it must take. An engine that crashes is started again after 1, 2, 5, then 30 seconds; after
// `maxFails` crashes within `windowMs` the plugin is switched off with a notice. An engine whose plugin
// is switched off or removed is stopped. This lives in `taos-plugins host`, a session component, so a
// bar or Settings restart never takes an engine down with it.
class PluginSupervisor : public QObject {
    Q_OBJECT
public:
    struct Options {
        QList<int> delaysMs{1000, 2000, 5000, 30000};
        int maxFails = 5;
        int windowMs = 300000;
        int stopGraceMs = 3000;
    };
    PluginSupervisor(PluginRegistry *registry, const Options &o, QObject *parent = nullptr);
    ~PluginSupervisor() override;

    // Starts the engine of an enabled plugin unless it runs (or waits to be started again). False and
    // `error` when the plugin is unknown, switched off, or has no engine.
    bool ensure(const QString &id, QString *error = nullptr);
    void stop(const QString &id);
    bool running(const QString &id) const;
    qint64 pid(const QString &id) const;
    QStringList runningIds() const;
    int starts(const QString &id) const { return m_procs.value(id) ? m_procs.value(id)->starts : 0; }

signals:
    void engineChanged(const QString &id, bool running);

private:
    struct Proc {
        QProcess *proc = nullptr;
        QTimer retry;
        QList<qint64> fails;
        int starts = 0;
        bool stopping = false;
        bool restartAfterStop = false;
        QString build;          // the version and manifest time it was started from: a change means "updated in place"
    };
    void start(const QString &id);
    void onFinished(const QString &id, int code, QProcess::ExitStatus st);
    void reconcile();
    QString buildOf(const QString &id) const;

    PluginRegistry *m_reg;
    Options m_o;
    QHash<QString, Proc *> m_procs;
};

// org.taos.Plugins on the session bus: what the faces and taos-plugins ask of the host.
//   Ensure(s id) -> b            start the plugin's engine if it is not running
//   Remove(s id)                 stop its engine, then delete it and its data
//   SetEnabled(s id, b on)
//   Running() -> as
class PluginHostService : public QObject, protected QDBusContext {
    Q_OBJECT
    Q_CLASSINFO("D-Bus Interface", "org.taos.Plugins1")
public:
    PluginHostService(PluginRegistry *reg, PluginSupervisor *sup, QObject *parent = nullptr);
    bool start(const QDBusConnection &bus, QString *error = nullptr);
    static QString service() { return QStringLiteral("org.taos.Plugins"); }
    static QString path() { return QStringLiteral("/org/taos/Plugins"); }
    static QString iface() { return QStringLiteral("org.taos.Plugins1"); }
public slots:
    Q_SCRIPTABLE bool Ensure(const QString &id);
    Q_SCRIPTABLE void Remove(const QString &id);
    Q_SCRIPTABLE void SetEnabled(const QString &id, bool on);
    Q_SCRIPTABLE QStringList Running();
signals:
    Q_SCRIPTABLE void EngineChanged(const QString &id, bool running);
private:
    PluginRegistry *m_reg;
    PluginSupervisor *m_sup;
};
