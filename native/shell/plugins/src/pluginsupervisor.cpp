// SPDX-License-Identifier: AGPL-3.0-or-later
#include "pluginsupervisor.h"

#include <QDateTime>
#include <QPointer>
#include <QDir>
#include <QFileInfo>

#include "pluginregistry.h"

PluginSupervisor::PluginSupervisor(PluginRegistry *registry, const Options &o, QObject *parent)
    : QObject(parent), m_reg(registry), m_o(o) {
    connect(m_reg, &PluginRegistry::changed, this, &PluginSupervisor::reconcile);
    connect(m_reg, &PluginRegistry::aboutToRemove, this, [this](const QString &id) {
        // The engine is gone (asked, then killed after the grace time) before any of its files are deleted.
        Proc *p = m_procs.value(id);
        if (!p) return;
        p->retry.stop();
        p->stopping = true;
        p->restartAfterStop = false;
        if (!p->proc || p->proc->state() == QProcess::NotRunning) return;
        p->proc->terminate();
        if (!p->proc->waitForFinished(m_o.stopGraceMs)) {
            p->proc->kill();
            p->proc->waitForFinished(2000);
        }
    });
}

PluginSupervisor::~PluginSupervisor() {
    for (const QString &id : m_procs.keys()) {
        Proc *p = m_procs.value(id);
        p->stopping = true;
        if (p->proc && p->proc->state() != QProcess::NotRunning) {
            p->proc->terminate();
            if (!p->proc->waitForFinished(m_o.stopGraceMs)) p->proc->kill();
            p->proc->waitForFinished(1000);
        }
        delete p->proc;
        delete p;
    }
}

bool PluginSupervisor::running(const QString &id) const {
    const Proc *p = m_procs.value(id);
    return p && p->proc && p->proc->state() != QProcess::NotRunning;
}

qint64 PluginSupervisor::pid(const QString &id) const {
    const Proc *p = m_procs.value(id);
    return p && p->proc ? p->proc->processId() : 0;
}

QStringList PluginSupervisor::runningIds() const {
    QStringList out;
    for (auto it = m_procs.cbegin(); it != m_procs.cend(); ++it)
        if (running(it.key())) out << it.key();
    return out;
}

bool PluginSupervisor::ensure(const QString &id, QString *error) {
    const PluginRegistry::Entry *e = m_reg->find(id);
    if (!e || !e->enabled) {  // installed or switched on a moment ago by another process: read the files now
        m_reg->reload();
        e = m_reg->find(id);
    }
    auto fail = [&](const QString &w) { if (error) *error = w; return false; };
    if (!e) return fail(tr("%1 is not installed.").arg(id));
    if (!e->enabled) return fail(e->notice.isEmpty() ? tr("%1 is switched off.").arg(e->manifest.name) : e->notice);
    if (e->manifest.engineExec.isEmpty()) return fail(tr("%1 has no engine.").arg(e->manifest.name));
    Proc *p = m_procs.value(id);
    if (p && (running(id) || p->retry.isActive())) return true;
    start(id);
    return true;
}

void PluginSupervisor::start(const QString &id) {
    const PluginRegistry::Entry *e = m_reg->find(id);
    if (!e || !e->enabled) return;
    Proc *&p = m_procs[id];
    if (!p) {
        p = new Proc;
        p->retry.setSingleShot(true);
        connect(&p->retry, &QTimer::timeout, this, [this, id] { start(id); });
    }
    if (p->proc && p->proc->state() != QProcess::NotRunning) return;
    delete p->proc;
    p->stopping = false;
    p->proc = new QProcess(this);
    const QString data = m_reg->dataDir(id);
    QDir().mkpath(data);
    QProcessEnvironment env = QProcessEnvironment::systemEnvironment();
    env.insert(QStringLiteral("TAOS_PLUGIN_ID"), id);
    env.insert(QStringLiteral("TAOS_PLUGIN_DIR"), e->dir);
    env.insert(QStringLiteral("TAOS_PLUGIN_DATA"), data);
    env.insert(QStringLiteral("TAOS_PLUGIN_BUS_NAME"), PluginApi::engineBusName(id));
    p->proc->setProcessEnvironment(env);
    p->proc->setWorkingDirectory(data);
    p->proc->setProcessChannelMode(QProcess::ForwardedChannels);
    connect(p->proc, &QProcess::finished, this, [this, id](int code, QProcess::ExitStatus st) { onFinished(id, code, st); });
    connect(p->proc, &QProcess::errorOccurred, this, [this, id](QProcess::ProcessError err) {
        if (err == QProcess::FailedToStart) onFinished(id, 127, QProcess::CrashExit);
    });
    ++p->starts;
    p->build = buildOf(id);
    p->proc->start(e->dir + QLatin1Char('/') + e->manifest.engineExec, e->manifest.engineArgs);
    emit engineChanged(id, true);
}

void PluginSupervisor::onFinished(const QString &id, int code, QProcess::ExitStatus st) {
    Proc *p = m_procs.value(id);
    if (!p) return;
    emit engineChanged(id, false);
    if (p->stopping) {
        if (p->restartAfterStop) {  // updated in place: start the new copy
            p->restartAfterStop = false;
            start(id);
        }
        return;
    }
    if (st == QProcess::NormalExit && code == 0) return;  // it ended by itself: started again on the next Ensure
    const qint64 now = QDateTime::currentMSecsSinceEpoch();
    p->fails << now;
    while (!p->fails.isEmpty() && now - p->fails.first() > m_o.windowMs) p->fails.removeFirst();
    const PluginRegistry::Entry *e = m_reg->find(id);
    const QString name = e ? e->manifest.name : id;
    if (p->fails.size() >= m_o.maxFails) {
        p->fails.clear();
        m_reg->disableWithNotice(id, tr("%1 kept stopping and was switched off. Its data is kept; switch it on again in Settings, or remove it.").arg(name));
        return;
    }
    const int delay = m_o.delaysMs.value(qMin(p->fails.size() - 1, int(m_o.delaysMs.size()) - 1), 30000);
    p->retry.start(delay);
}

void PluginSupervisor::stop(const QString &id) {
    Proc *p = m_procs.value(id);
    if (!p) return;
    p->retry.stop();
    p->stopping = true;
    if (!p->proc || p->proc->state() == QProcess::NotRunning) return;
    p->proc->terminate();
    QPointer<QProcess> proc = p->proc;
    QTimer::singleShot(m_o.stopGraceMs, this, [proc] {
        if (proc && proc->state() != QProcess::NotRunning) proc->kill();
    });
}

QString PluginSupervisor::buildOf(const QString &id) const {
    const PluginRegistry::Entry *e = m_reg->find(id);
    if (!e) return {};
    return e->manifest.version + QLatin1Char('@') + QString::number(QFileInfo(e->dir + QStringLiteral("/manifest.json")).lastModified().toMSecsSinceEpoch());
}

void PluginSupervisor::reconcile() {
    for (const QString &id : m_procs.keys()) {
        const PluginRegistry::Entry *e = m_reg->find(id);
        if (!e || !e->enabled) {
            stop(id);
        } else if (running(id) && buildOf(id) != m_procs.value(id)->build) {
            m_procs.value(id)->restartAfterStop = true;  // a new copy was installed over the running one
            stop(id);
        }
    }
}

// ---- the host's D-Bus face ----------------------------------------------

PluginHostService::PluginHostService(PluginRegistry *reg, PluginSupervisor *sup, QObject *parent)
    : QObject(parent), m_reg(reg), m_sup(sup) {
    connect(sup, &PluginSupervisor::engineChanged, this, &PluginHostService::EngineChanged);
}

bool PluginHostService::start(const QDBusConnection &bus, QString *error) {
    QDBusConnection b = bus;
    if (!b.registerObject(path(), this, QDBusConnection::ExportScriptableSlots | QDBusConnection::ExportScriptableSignals)) {
        if (error) *error = tr("Could not offer %1.").arg(path());
        return false;
    }
    if (!b.registerService(service())) {
        b.unregisterObject(path());
        if (error) *error = tr("The plugin host is already running.");
        return false;
    }
    return true;
}

bool PluginHostService::Ensure(const QString &id) {
    QString err;
    if (m_sup->ensure(id, &err)) return true;
    if (calledFromDBus()) sendErrorReply(QStringLiteral("org.taos.Plugins.Error.Refused"), err);
    return false;
}

void PluginHostService::Remove(const QString &id) {
    QString err;
    if (!m_reg->remove(id, &err) && calledFromDBus()) sendErrorReply(QStringLiteral("org.taos.Plugins.Error.Failed"), err);
}

void PluginHostService::SetEnabled(const QString &id, bool on) {
    QString err;
    if (!m_reg->setEnabled(id, on, &err) && calledFromDBus()) sendErrorReply(QStringLiteral("org.taos.Plugins.Error.Failed"), err);
}

QStringList PluginHostService::Running() { return m_sup->runningIds(); }
