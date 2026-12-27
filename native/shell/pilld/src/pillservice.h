// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QDBusAbstractAdaptor>
#include <QDBusConnection>
#include <QDBusContext>
#include <QObject>

#include "pillstore.h"

namespace Taos::Pilld {

constexpr const char *kServiceName = "my.taos.Pilld";
constexpr const char *kObjectPath = "/my/taos/Pilld";
constexpr const char *kInterface = "my.taos.Pilld1";

class PillService : public QObject, public QDBusContext {
    Q_OBJECT
public:
    explicit PillService(PillStore *store, QObject *parent = nullptr);
    bool attach(const QDBusConnection &bus);

    PillStore *store() const { return m_store; }
    QString itemsJson() const { return m_store->toJson(); }
    bool locked() const { return m_store->locked(); }

    void pushVolume(int percent, bool muted);
    void pushBrightness(int percent);
    void pushNotification(quint32 notifyId, const QString &appName, const QString &title,
                          const QString &body, const QStringList &actions, bool isQuestion);
    void closeNotification(quint32 notifyId);
    void pushMedia(const QString &playerId, const QString &title, const QString &artist,
                   const QString &artUrl, bool playing, bool canControl);
    void clearMedia(const QString &playerId);
    void pushTimer(const QString &timerId, const QString &label, qint64 remainingMs, bool ended);
    void clearTimer(const QString &timerId);
    void pushPrivacy(const QString &kind, bool active);
    QString consumeCode(const QString &id);
    void dismiss(const QString &id);
    void invokeAction(quint32 notifyId, const QString &key);
    void reply(quint32 notifyId, const QString &text);

Q_SIGNALS:
    void itemsChanged(const QString &json);
    void lockedChanged(bool locked);

private Q_SLOTS:
    void onNameOwnerChanged(const QString &name, const QString &oldOwner, const QString &newOwner);

private:
    QString currentSender() const;
    void callNotifyd(const QString &method, const QVariantList &args);

    PillStore *m_store;
    QDBusConnection m_bus{QString()};
};

class PillAdaptor : public QDBusAbstractAdaptor {
    Q_OBJECT
    Q_CLASSINFO("D-Bus Interface", "my.taos.Pilld1")
    Q_PROPERTY(QString ItemsJson READ itemsJson)
    Q_PROPERTY(bool Locked READ locked)
public:
    explicit PillAdaptor(PillService *svc);

    QString itemsJson() const { return m_svc->itemsJson(); }
    bool locked() const { return m_svc->locked(); }

public Q_SLOTS:
    QString GetItems() const { return m_svc->itemsJson(); }
    void PushVolume(int percent, bool muted) { m_svc->pushVolume(percent, muted); }
    void PushBrightness(int percent) { m_svc->pushBrightness(percent); }
    void PushNotification(quint32 notifyId, const QString &appName, const QString &title,
                          const QString &body, const QStringList &actions, bool isQuestion) {
        m_svc->pushNotification(notifyId, appName, title, body, actions, isQuestion);
    }
    void CloseNotification(quint32 notifyId) { m_svc->closeNotification(notifyId); }
    void PushMedia(const QString &playerId, const QString &title, const QString &artist,
                   const QString &artUrl, bool playing, bool canControl) {
        m_svc->pushMedia(playerId, title, artist, artUrl, playing, canControl);
    }
    void ClearMedia(const QString &playerId) { m_svc->clearMedia(playerId); }
    void PushTimer(const QString &timerId, const QString &label, qint64 remainingMs, bool ended) {
        m_svc->pushTimer(timerId, label, remainingMs, ended);
    }
    void ClearTimer(const QString &timerId) { m_svc->clearTimer(timerId); }
    void PushPrivacy(const QString &kind, bool active) { m_svc->pushPrivacy(kind, active); }
    QString ConsumeCode(const QString &id) { return m_svc->consumeCode(id); }
    void Dismiss(const QString &id) { m_svc->dismiss(id); }
    void InvokeAction(quint32 notifyId, const QString &key) { m_svc->invokeAction(notifyId, key); }
    void Reply(quint32 notifyId, const QString &text) { m_svc->reply(notifyId, text); }

Q_SIGNALS:
    void ItemsChanged(const QString &json);
    void LockedChanged(bool locked);

private:
    PillService *m_svc;
};

}  // namespace Taos::Pilld
