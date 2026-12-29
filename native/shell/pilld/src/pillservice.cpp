// SPDX-License-Identifier: AGPL-3.0-or-later
#include "pillservice.h"

#include <QDBusConnectionInterface>
#include <QDBusError>
#include <QDBusMessage>
#include <QDBusPendingCall>
#include <QDBusPendingCallWatcher>

#include "mprissource.h"
#include "pilltimer.h"

#include "shellcaller.h"

using namespace Qt::StringLiterals;

namespace Taos::Pilld {

PillService::PillService(PillStore *store, QObject *parent)
    : QObject(parent), m_store(store), m_trustedDirs(Taos::ShellCaller::defaultTrustedDirs()) {
    connect(m_store, &PillStore::changed, this, [this]() {
        const QString json = m_store->toJson();
        toFaces(u"ItemsChanged"_s, {json});
        Q_EMIT itemsChanged(json);
    });
    connect(m_store, &PillStore::lockedChanged, this, [this](bool locked) {
        toFaces(u"LockedChanged"_s, {locked});
        Q_EMIT lockedChanged(locked);
    });
}

bool PillService::attach(const QDBusConnection &bus) {
    m_bus = bus;
    new PillAdaptor(this);
    // Connect NameOwnerChanged BEFORE registering the service name so no disconnect is missed.
    m_bus.connect(u"org.freedesktop.DBus"_s, u"/org/freedesktop/DBus"_s,
                  u"org.freedesktop.DBus"_s, u"NameOwnerChanged"_s,
                  this, SLOT(onNameOwnerChanged(QString,QString,QString)));
    if (!m_bus.registerObject(QLatin1String(kObjectPath), this)) return false;
    if (!m_bus.registerService(QLatin1String(kServiceName))) return false;
    return true;
}

QString PillService::currentSender() const {
    return calledFromDBus() ? message().service() : QString();
}

bool PillService::requireFace() {
    if (!calledFromDBus()) return true;
    if (m_faces.contains(message().service())) return true;
    sendErrorReply(QDBusError::AccessDenied, u"only registered pill faces may read or answer pill items"_s);
    return false;
}

bool PillService::requireNotifyd() {
    if (!calledFromDBus()) return true;
    const QString who = message().service();
    const QString owner = m_bus.interface() ? m_bus.interface()->serviceOwner(u"org.freedesktop.Notifications"_s).value() : QString();
    if (!owner.isEmpty() && who == owner) return true;
    sendErrorReply(QDBusError::AccessDenied, u"only org.freedesktop.Notifications may push or close notifications"_s);
    return false;
}

void PillService::toFaces(const QString &signal, const QVariantList &args) {
    if (!m_bus.isConnected() || m_faces.isEmpty()) return;
    for (const QString &face : std::as_const(m_faces)) {
        QDBusMessage m = QDBusMessage::createTargetedSignal(
            face, QLatin1String(kObjectPath), QLatin1String(kInterface), signal);
        m.setArguments(args);
        m_bus.send(m);
    }
}

void PillService::onNameOwnerChanged(const QString &name, const QString &oldOwner, const QString &newOwner) {
    // Act only when a unique connection itself disconnects (not when a process releases a well-known name).
    if (name == oldOwner && !oldOwner.isEmpty() && newOwner.isEmpty()) {
        m_faces.remove(oldOwner);
        m_privacyCallers.remove(oldOwner);
        m_store->removeBySender(oldOwner);
    }
}

QString PillService::registerFace() {
    if (calledFromDBus()) {
        const QString who = message().service();
        if (!Taos::ShellCaller::isTrustedCaller(m_bus, who, m_trustedDirs)) {
            sendErrorReply(QDBusError::AccessDenied, u"caller is not a trusted taOS shell component"_s);
            return {};
        }
        m_faces.insert(who);
    }
    return m_store->toJson();
}

QString PillService::getItems() {
    if (!requireFace()) return {};
    return m_store->toJson();
}

bool PillService::isLocked() { return requireFace() ? m_store->locked() : true; }

void PillService::pushVolume(int percent, bool muted) { m_store->pushVolume(percent, muted, currentSender()); }
void PillService::pushBrightness(int percent) { m_store->pushBrightness(percent, currentSender()); }

void PillService::pushNotification(quint32 notifyId, const QString &appName, const QString &title,
                                   const QString &body, const QStringList &actions, bool isQuestion,
                                   const QString &appKey, const QString &urgency) {
    if (!requireNotifyd()) return;
    m_store->ingestNotification(notifyId, appName, title, body, actions, isQuestion, currentSender(), appKey, urgency);
}

void PillService::closeNotification(quint32 notifyId) {
    if (!requireNotifyd()) return;
    m_store->closeNotification(notifyId);
}

void PillService::expireNotification(quint32 notifyId) {
    if (!requireNotifyd()) return;
    m_store->expireNotification(notifyId);
}

void PillService::pushMedia(const QString &playerId, const QString &title, const QString &artist,
                            const QString &artUrl, bool playing, bool canControl) {
    m_store->pushMedia(playerId, title, artist, artUrl, playing, canControl, currentSender());
}

void PillService::clearMedia(const QString &playerId) { m_store->clearMedia(playerId); }

void PillService::pushTimer(const QString &timerId, const QString &label, qint64 remainingMs, bool ended) {
    m_store->pushTimer(timerId, label, remainingMs, ended, currentSender());
}

void PillService::clearTimer(const QString &timerId) { m_store->clearTimer(timerId); }
void PillService::pushPrivacy(const QString &kind, bool active) {
    if (calledFromDBus()) {
        const QString who = message().service();
        if (!m_privacyCallers.contains(who)) {
            if (!Taos::ShellCaller::isTrustedCaller(m_bus, who, m_trustedDirs)) {
                sendErrorReply(QDBusError::AccessDenied, u"only trusted taOS shell components may update privacy indicators"_s);
                return;
            }
            m_privacyCallers.insert(who);
        }
    }
    m_store->pushPrivacy(kind, active, currentSender());
}

QString PillService::peekCode(const QString &id) {
    if (!requireFace()) return {};
    return m_store->peekCode(id);
}

QString PillService::consumeCode(const QString &id) {
    if (!requireFace()) return {};
    return m_store->consumeCode(id);
}

void PillService::dismiss(const QString &id) {
    if (!requireFace()) return;
    if (m_store->locked()) return;
    if (id.startsWith(u"notify:"_s)) {
        bool ok = false;
        const quint32 nid = id.mid(7).toUInt(&ok);
        if (ok && nid > 0) {
            if (!m_bus.isConnected()) {
                m_store->closeNotification(nid);
                return;
            }
            // Keep the item if notifyd refuses; remove only on accepted reply (notifyd also sends CloseNotification).
            callNotifyd(u"Dismiss"_s, {nid, quint32(2)}, [this, nid](bool accepted) {
                if (accepted) m_store->closeNotification(nid);
            });
            return;
        }
    }
    if (id == QLatin1String(kTimerItemId)) {
        cancelTimer();
        return;
    }
    m_store->remove(id);
}

void PillService::mediaControl(const QString &id, const QString &action) {
    if (requireFace() && m_mpris) m_mpris->control(id, action);
}

void PillService::mediaSeek(const QString &id, qlonglong positionMs, uint track) {
    if (requireFace() && m_mpris && !m_store->locked()) m_mpris->seek(id, positionMs, track);
}

void PillService::refreshMedia(const QString &id) {
    if (requireFace() && m_mpris) m_mpris->refresh(id);
}

void PillService::startTimer(int seconds, const QString &kind) {
    if (requireFace() && m_timer && !m_store->locked()) m_timer->startTimer(seconds, kind);
}

void PillService::pauseTimer() {
    if (requireFace() && m_timer && !m_store->locked()) m_timer->pause();
}

void PillService::resumeTimer() {
    if (requireFace() && m_timer && !m_store->locked()) m_timer->resume();
}

void PillService::cancelTimer() {
    if (requireFace() && m_timer && !m_store->locked()) m_timer->cancel();
}

void PillService::invokeAction(quint32 notifyId, const QString &key) {
    if (!requireFace()) return;
    if (m_store->locked()) return;
    callNotifyd(u"InvokeAction"_s, {notifyId, key});
}

void PillService::reply(quint32 notifyId, const QString &text) {
    if (!requireFace()) return;
    if (m_store->locked()) return;
    callNotifyd(u"Reply"_s, {notifyId, text});
}

void PillService::callNotifyd(const QString &method, const QVariantList &args, std::function<void(bool)> onDone) {
    if (!m_bus.isConnected()) {
        if (onDone) onDone(false);
        return;
    }
    QDBusMessage msg = QDBusMessage::createMethodCall(
        u"org.freedesktop.Notifications"_s,
        u"/my/taos/Notifyd"_s,
        u"my.taos.Notifyd.Presenter1"_s,
        method);
    msg.setArguments(args);
    auto *w = new QDBusPendingCallWatcher(m_bus.asyncCall(msg), this);
    connect(w, &QDBusPendingCallWatcher::finished, this, [w, onDone = std::move(onDone)]() {
        const bool ok = !w->isError();
        w->deleteLater();
        if (onDone) onDone(ok);
    });
}

PillAdaptor::PillAdaptor(PillService *svc) : QDBusAbstractAdaptor(svc), m_svc(svc) {}

}  // namespace Taos::Pilld
