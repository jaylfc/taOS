// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QDBusAbstractAdaptor>
#include <QDBusConnection>
#include <QDBusContext>
#include <QObject>
#include <QSet>
#include <QStringList>

#include "pillstore.h"

namespace Taos::Pilld {

class MprisSource;
class PillTimer;

constexpr const char *kServiceName = "my.taos.Pilld";
constexpr const char *kObjectPath = "/my/taos/Pilld";
constexpr const char *kInterface = "my.taos.Pilld1";

class PillService : public QObject, public QDBusContext {
    Q_OBJECT
public:
    explicit PillService(PillStore *store, QObject *parent = nullptr);
    bool attach(const QDBusConnection &bus);

    // Override trusted executable directories (tests). Default: /opt/taos/shell/bin + self dir.
    void setTrustedDirs(const QStringList &dirs) { m_trustedDirs = dirs; }

    // The player follower and the timer whose controls faces reach through this service (both optional).
    void setSources(MprisSource *mpris, PillTimer *timer) { m_mpris = mpris; m_timer = timer; }
    PillStore *store() const { return m_store; }
    QString itemsJson() const { return m_store->toJson(); }
    bool locked() const { return m_store->locked(); }

    QString registerFace();
    QString getItems();
    // For a face that registers while the screen is already locked (or after a restart of either side).
    bool isLocked();
    void pushVolume(int percent, bool muted);
    void pushBrightness(int percent);
    void pushNotification(quint32 notifyId, const QString &appName, const QString &title,
                          const QString &body, const QStringList &actions, bool isQuestion,
                          const QString &appKey = QString(), const QString &urgency = QStringLiteral("normal"));
    void closeNotification(quint32 notifyId);
    void expireNotification(quint32 notifyId);
    void pushMedia(const QString &playerId, const QString &title, const QString &artist,
                   const QString &artUrl, bool playing, bool canControl);
    void clearMedia(const QString &playerId);
    void pushTimer(const QString &timerId, const QString &label, qint64 remainingMs, bool ended);
    void clearTimer(const QString &timerId);
    void pushPrivacy(const QString &kind, bool active);
    QString peekCode(const QString &id);  // faces only: copy first, consume once the clipboard has it
    QString consumeCode(const QString &id);
    void dismiss(const QString &id);
    void invokeAction(quint32 notifyId, const QString &key);
    void reply(quint32 notifyId, const QString &text);
    // Faces only. Play, pause and skip also work on a locked screen; seeking and the timer do not.
    void mediaControl(const QString &id, const QString &action);
    void mediaSeek(const QString &id, qlonglong positionMs, uint track);
    void refreshMedia(const QString &id);
    void startTimer(int seconds, const QString &kind);
    void pauseTimer();
    void resumeTimer();
    void cancelTimer();

Q_SIGNALS:
    // In-process observation signals (tests); on D-Bus, signals are sent ONLY as targeted signals to registered faces.
    void itemsChanged(const QString &json);
    void lockedChanged(bool locked);

private Q_SLOTS:
    void onNameOwnerChanged(const QString &name, const QString &oldOwner, const QString &newOwner);

private:
    QString currentSender() const;
    bool requireFace();
    bool requireNotifyd();
    void toFaces(const QString &signal, const QVariantList &args);
    void callNotifyd(const QString &method, const QVariantList &args,
                     std::function<void(bool ok)> onDone = {});

    PillStore *m_store;
    QDBusConnection m_bus{QString()};
    QSet<QString> m_faces;
    QSet<QString> m_privacyCallers;
    QStringList m_trustedDirs;
    MprisSource *m_mpris = nullptr;
    PillTimer *m_timer = nullptr;
};

class PillAdaptor : public QDBusAbstractAdaptor {
    Q_OBJECT
    Q_CLASSINFO("D-Bus Interface", "my.taos.Pilld1")
public:
    explicit PillAdaptor(PillService *svc);

public Q_SLOTS:
    QString RegisterFace() { return m_svc->registerFace(); }
    QString GetItems() { return m_svc->getItems(); }
    bool IsLocked() { return m_svc->isLocked(); }
    void PushVolume(int percent, bool muted) { m_svc->pushVolume(percent, muted); }
    void PushBrightness(int percent) { m_svc->pushBrightness(percent); }
    void PushNotification(quint32 notifyId, const QString &appName, const QString &title,
                          const QString &body, const QStringList &actions, bool isQuestion,
                          const QString &appKey, const QString &urgency) {
        m_svc->pushNotification(notifyId, appName, title, body, actions, isQuestion, appKey, urgency);
    }
    void CloseNotification(quint32 notifyId) { m_svc->closeNotification(notifyId); }
    void ExpireNotification(quint32 notifyId) { m_svc->expireNotification(notifyId); }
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
    QString PeekCode(const QString &id) { return m_svc->peekCode(id); }
    QString ConsumeCode(const QString &id) { return m_svc->consumeCode(id); }
    void Dismiss(const QString &id) { m_svc->dismiss(id); }
    void InvokeAction(quint32 notifyId, const QString &key) { m_svc->invokeAction(notifyId, key); }
    void Reply(quint32 notifyId, const QString &text) { m_svc->reply(notifyId, text); }
    void MediaControl(const QString &id, const QString &action) { m_svc->mediaControl(id, action); }
    void MediaSeek(const QString &id, qlonglong positionMs, uint track) {
        m_svc->mediaSeek(id, positionMs, track);
    }
    void RefreshMedia(const QString &id) { m_svc->refreshMedia(id); }
    void StartTimer(int seconds, const QString &kind) { m_svc->startTimer(seconds, kind); }
    void PauseTimer() { m_svc->pauseTimer(); }
    void ResumeTimer() { m_svc->resumeTimer(); }
    void CancelTimer() { m_svc->cancelTimer(); }

private:
    PillService *m_svc;
};

}  // namespace Taos::Pilld
