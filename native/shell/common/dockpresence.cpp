// SPDX-License-Identifier: AGPL-3.0-or-later
#include "dockpresence.h"

#include <QDBusMessage>
#include <QDBusPendingCall>
#include <QDBusPendingCallWatcher>
#include <QDBusReply>

DockPresenceServer::DockPresenceServer(const QDBusConnection &bus, QObject *parent)
    : QObject(parent), m_bus(bus) {}

DockPresenceServer::~DockPresenceServer() {
    stop();
}

bool DockPresenceServer::start() {
    if (m_registered) return true;
    if (!m_bus.isConnected()) return false;
    if (!m_bus.registerObject(QString::fromLatin1(DockPresence::kPath), this,
                              QDBusConnection::ExportAllSlots | QDBusConnection::ExportAllSignals)) {
        return false;
    }
    if (!m_bus.registerService(QString::fromLatin1(DockPresence::kService))) {
        m_bus.unregisterObject(QString::fromLatin1(DockPresence::kPath));
        return false;
    }
    m_registered = true;
    if (!m_outputs.isEmpty()) {
        emit OutputsChanged(m_outputs);
    }
    if (!m_pillOutputs.isEmpty()) {
        emit PillOutputsChanged(m_pillOutputs);
    }
    return true;
}

void DockPresenceServer::stop() {
    if (!m_registered) return;
    m_registered = false;
    m_bus.unregisterService(QString::fromLatin1(DockPresence::kService));
    m_bus.unregisterObject(QString::fromLatin1(DockPresence::kPath));
}

void DockPresenceServer::setActiveOutputs(const QStringList &outputs) {
    QStringList sorted = outputs;
    sorted.removeDuplicates();
    sorted.sort();
    if (m_outputs == sorted) return;
    m_outputs = sorted;
    if (m_registered) {
        emit OutputsChanged(m_outputs);
    }
}

void DockPresenceServer::setPillOutputs(const QStringList &outputs) {
    QStringList sorted = outputs;
    sorted.removeDuplicates();
    sorted.sort();
    if (m_pillOutputs == sorted) return;
    m_pillOutputs = sorted;
    if (m_registered) {
        emit PillOutputsChanged(m_pillOutputs);
    }
}

DockPresenceClient::DockPresenceClient(const QDBusConnection &bus, int vanishGraceMs, QObject *parent)
    : QObject(parent),
      m_bus(bus),
      m_watcher(QString::fromLatin1(DockPresence::kService), bus,
                QDBusServiceWatcher::WatchForRegistration | QDBusServiceWatcher::WatchForUnregistration, this) {
    m_graceTimer.setSingleShot(true);
    m_graceTimer.setInterval(qMax(0, vanishGraceMs));
    connect(&m_graceTimer, &QTimer::timeout, this, [this]() {
        applyOutputs({});
        applyPillOutputs({});
    });
    connect(&m_watcher, &QDBusServiceWatcher::serviceRegistered, this, &DockPresenceClient::onServiceRegistered);
    connect(&m_watcher, &QDBusServiceWatcher::serviceUnregistered, this, &DockPresenceClient::onServiceUnregistered);
}

void DockPresenceClient::start() {
    if (!m_bus.isConnected()) return;
    m_bus.connect(QString::fromLatin1(DockPresence::kService),
                  QString::fromLatin1(DockPresence::kPath),
                  QString::fromLatin1(DockPresence::kInterface),
                  QStringLiteral("OutputsChanged"),
                  this, SLOT(onOutputsChanged(QStringList)));
    m_bus.connect(QString::fromLatin1(DockPresence::kService),
                  QString::fromLatin1(DockPresence::kPath),
                  QString::fromLatin1(DockPresence::kInterface),
                  QStringLiteral("PillOutputsChanged"),
                  this, SLOT(onPillOutputsChanged(QStringList)));
    queryOutputs();
}

bool DockPresenceClient::presentOn(const QString &output) const {
    return !output.isEmpty() && m_outputs.contains(output);
}

bool DockPresenceClient::pillPresentOn(const QString &output) const {
    return !output.isEmpty() && m_pillOutputs.contains(output);
}

void DockPresenceClient::onOutputsChanged(const QStringList &outputs) {
    m_graceTimer.stop();
    applyOutputs(outputs);
}

void DockPresenceClient::onPillOutputsChanged(const QStringList &outputs) {
    m_graceTimer.stop();
    applyPillOutputs(outputs);
}

void DockPresenceClient::onServiceRegistered() {
    m_graceTimer.stop();
    queryOutputs();
}

void DockPresenceClient::onServiceUnregistered() {
    if (m_outputs.isEmpty() && m_pillOutputs.isEmpty()) return;
    if (m_graceTimer.interval() == 0) {
        applyOutputs({});
        applyPillOutputs({});
    } else {
        m_graceTimer.start();
    }
}

void DockPresenceClient::queryOutputs() {
    QDBusMessage msg = QDBusMessage::createMethodCall(
        QString::fromLatin1(DockPresence::kService),
        QString::fromLatin1(DockPresence::kPath),
        QString::fromLatin1(DockPresence::kInterface),
        QStringLiteral("ActiveOutputs"));
    auto *w = new QDBusPendingCallWatcher(m_bus.asyncCall(msg), this);
    connect(w, &QDBusPendingCallWatcher::finished, this, [this, w]() {
        w->deleteLater();
        QDBusReply<QStringList> reply = w->reply();
        if (reply.isValid()) {
            m_graceTimer.stop();
            applyOutputs(reply.value());
        }
    });
    QDBusMessage pmsg = QDBusMessage::createMethodCall(
        QString::fromLatin1(DockPresence::kService),
        QString::fromLatin1(DockPresence::kPath),
        QString::fromLatin1(DockPresence::kInterface),
        QStringLiteral("PillOutputs"));
    auto *pw = new QDBusPendingCallWatcher(m_bus.asyncCall(pmsg), this);
    connect(pw, &QDBusPendingCallWatcher::finished, this, [this, pw]() {
        pw->deleteLater();
        QDBusReply<QStringList> reply = pw->reply();
        if (reply.isValid()) {
            m_graceTimer.stop();
            applyPillOutputs(reply.value());
        }
    });
}

void DockPresenceClient::applyOutputs(const QStringList &outputs) {
    QStringList sorted = outputs;
    sorted.removeDuplicates();
    sorted.sort();
    if (m_outputs == sorted) return;
    m_outputs = sorted;
    emit changed();
}

void DockPresenceClient::applyPillOutputs(const QStringList &outputs) {
    QStringList sorted = outputs;
    sorted.removeDuplicates();
    sorted.sort();
    if (m_pillOutputs == sorted) return;
    m_pillOutputs = sorted;
    emit changed();
}
