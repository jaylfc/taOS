// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QHash>
#include <QObject>
#include <QSet>
#include <QTimer>

#include "pillitem.h"

class ToastSettings;

namespace Taos::Pilld {

// Owns the single ordered list of pill items, expiry timers, and fail-closed lock gate.
class PillStore : public QObject {
    Q_OBJECT
public:
    explicit PillStore(QObject *parent = nullptr);

    bool locked() const { return m_locked; }
    void setLocked(bool locked);
    // Live Do Not Disturb and muted-app filter (same ToastSettings + decide() rule as taos-toasts).
    void setToastSettings(ToastSettings *settings);

    // Override TTLs for deterministic unit tests (0 = keep defaults).
    void setVolumeTtlMs(int ms) { m_volumeTtlMs = ms; }
    void setCodeTtlMs(int ms) { m_codeTtlMs = ms; }

    void upsert(PillItem item);
    // For sources that re-read their state: silent when nothing shown differs, and a player keeps its place
    // unless what it plays (or whether it plays) changed.
    void update(PillItem item);
    PillItem item(const QString &id) const { return m_items.value(id); }
    bool remove(const QString &id);
    int removeBySender(const QString &sender);

    void pushVolume(int percent, bool muted, const QString &sender = QString());
    void pushBrightness(int percent, const QString &sender = QString());
    void ingestNotification(quint32 notifyId, const QString &appName, const QString &title,
                            const QString &body, const QStringList &actions, bool isQuestion,
                            const QString &sender = QString(), const QString &appKey = QString(),
                            const QString &urgency = QStringLiteral("normal"));
    void closeNotification(quint32 notifyId);
    void expireNotification(quint32 notifyId);  // the pop-up's time ran out: the login code stays for its own time
    void pushMedia(const QString &playerId, const QString &title, const QString &artist,
                   const QString &artUrl, bool playing, bool canControl, const QString &sender = QString());
    void clearMedia(const QString &playerId);
    void pushTimer(const QString &timerId, const QString &label, qint64 remainingMs, bool ended,
                   const QString &sender = QString());
    void clearTimer(const QString &timerId);
    void pushPrivacy(const QString &kind, bool active, const QString &sender = QString());

    // Returns the login code once (empty if locked, missing, or expired) and deletes it immediately.
    QString consumeCode(const QString &id);
    QString peekCode(const QString &id) const;  // read without consuming; nothing while locked

    QList<PillItem> orderedItems() const;
    QString toJson() const;

Q_SIGNALS:
    void changed();
    void lockedChanged(bool locked);

private:
    void cancelTimer(const QString &id);
    void scheduleExpiry(const QString &id, int ttlMs);

    bool m_locked = true;  // fail closed until LockWatch proves unlocked
    ToastSettings *m_toastSettings = nullptr;
    int m_volumeTtlMs = kVolumeBrightnessTtlMs;
    int m_codeTtlMs = kLoginCodeTtlMs;
    qint64 m_seq = 0;
    QHash<QString, PillItem> m_items;
    QHash<QString, QTimer *> m_timers;
    QHash<QString, QSet<QString>> m_privacySenders;
};

}  // namespace Taos::Pilld
