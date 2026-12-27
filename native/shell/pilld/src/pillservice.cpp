// SPDX-License-Identifier: AGPL-3.0-or-later
#include "pillservice.h"

#include <QDBusMessage>
#include <QDBusPendingCall>

using namespace Qt::StringLiterals;

namespace Taos::Pilld {

PillService::PillService(PillStore *store, QObject *parent) : QObject(parent), m_store(store) {
    connect(m_store, &PillStore::changed, this, [this]() { Q_EMIT itemsChanged(m_store->toJson()); });
    connect(m_store, &PillStore::lockedChanged, this, &PillService::lockedChanged);
}

bool PillService::attach(const QDBusConnection &bus) {
    m_bus = bus;
    new PillAdaptor(this);
    if (!m_bus.registerObject(QLatin1String(kObjectPath), this)) return false;
    if (!m_bus.registerService(QLatin1String(kServiceName))) return false;
    // Remove any items owned by a sender that disconnects from the session bus.
    m_bus.connect(u"org.freedesktop.DBus"_s, u"/org/freedesktop/DBus"_s,
                  u"org.freedesktop.DBus"_s, u"NameOwnerChanged"_s,
                  this, SLOT(onNameOwnerChanged(QString,QString,QString)));
    return true;
}

QString PillService::currentSender() const {
    return calledFromDBus() ? message().service() : QString();
}

void PillService::onNameOwnerChanged(const QString &name, const QString &oldOwner, const QString &newOwner) {
    Q_UNUSED(name);
    if (!oldOwner.isEmpty() && newOwner.isEmpty()) {
        m_store->removeBySender(oldOwner);
    }
}

void PillService::pushVolume(int percent, bool muted) { m_store->pushVolume(percent, muted, currentSender()); }
void PillService::pushBrightness(int percent) { m_store->pushBrightness(percent, currentSender()); }

void PillService::pushNotification(quint32 notifyId, const QString &appName, const QString &title,
                                   const QString &body, const QStringList &actions, bool isQuestion) {
    m_store->ingestNotification(notifyId, appName, title, body, actions, isQuestion, currentSender());
}

void PillService::closeNotification(quint32 notifyId) { m_store->closeNotification(notifyId); }

void PillService::pushMedia(const QString &playerId, const QString &title, const QString &artist,
                            const QString &artUrl, bool playing, bool canControl) {
    m_store->pushMedia(playerId, title, artist, artUrl, playing, canControl, currentSender());
}

void PillService::clearMedia(const QString &playerId) { m_store->clearMedia(playerId); }

void PillService::pushTimer(const QString &timerId, const QString &label, qint64 remainingMs, bool ended) {
    m_store->pushTimer(timerId, label, remainingMs, ended, currentSender());
}

void PillService::clearTimer(const QString &timerId) { m_store->clearTimer(timerId); }
void PillService::pushPrivacy(const QString &kind, bool active) { m_store->pushPrivacy(kind, active, currentSender()); }
QString PillService::consumeCode(const QString &id) { return m_store->consumeCode(id); }

void PillService::dismiss(const QString &id) {
    if (m_store->locked()) return;
    if (id.startsWith(u"notify:"_s)) {
        bool ok = false;
        const quint32 nid = id.mid(7).toUInt(&ok);
        if (ok && nid > 0) {
            m_store->closeNotification(nid);
            callNotifyd(u"Dismiss"_s, {nid, quint32(2)});
            return;
        }
    }
    m_store->remove(id);
}

void PillService::invokeAction(quint32 notifyId, const QString &key) {
    if (m_store->locked()) return;
    callNotifyd(u"InvokeAction"_s, {notifyId, key});
}

void PillService::reply(quint32 notifyId, const QString &text) {
    if (m_store->locked()) return;
    callNotifyd(u"Reply"_s, {notifyId, text});
}

void PillService::callNotifyd(const QString &method, const QVariantList &args) {
    if (!m_bus.isConnected()) return;
    QDBusMessage msg = QDBusMessage::createMethodCall(
        u"org.freedesktop.Notifications"_s,
        u"/my/taos/Notifyd"_s,
        u"my.taos.Notifyd.Presenter1"_s,
        method);
    msg.setArguments(args);
    m_bus.asyncCall(msg);
}

PillAdaptor::PillAdaptor(PillService *svc) : QDBusAbstractAdaptor(svc), m_svc(svc) {
    connect(svc, &PillService::itemsChanged, this, &PillAdaptor::ItemsChanged);
    connect(svc, &PillService::lockedChanged, this, &PillAdaptor::LockedChanged);
}

}  // namespace Taos::Pilld
