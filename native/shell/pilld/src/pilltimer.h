// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QDBusConnection>
#include <QObject>
#include <QString>
#include <QTimer>
#include <functional>

namespace Taos::Pilld {
class PillStore;

constexpr const char *kTimerItemId = "own-timer";  // PushTimer ids are "timer:..." and cannot reach it
constexpr int kMaxTimerSeconds = 24 * 60 * 60;

// The person's one timer. The deadline is wall-clock time in a private file, so it survives a restart of
// taos-pilld; its end shows in the pill and is announced as exactly one notification.
class PillTimer : public QObject {
    Q_OBJECT
public:
    PillTimer(PillStore *store, const QString &path, QObject *parent = nullptr);
    static QString defaultPath();
    void setClock(std::function<qint64()> clock) { m_clock = std::move(clock); }
    void start(const QDBusConnection &bus);

    bool startTimer(int seconds, const QString &kind);  // kind: "timer" or "focus"
    bool pause();
    bool resume();
    bool cancel();

private:
    enum class State { None, Running, Paused, Ended };
    void load();
    void save();
    void apply();    // item, wake-up and (when ended) the notification
    void notify();

    PillStore *m_store;
    QString m_path;
    QDBusConnection m_bus{QString()};
    std::function<qint64()> m_clock;
    QTimer m_wake;
    State m_state = State::None;
    bool m_focus = false;
    qint64 m_deadlineMs = 0;   // Running
    qint64 m_remainingMs = 0;  // Paused
    bool m_notified = false;
    bool m_notifying = false;
    quint32 m_notificationId = 0;
    quint64 m_generation = 0;
};

}  // namespace Taos::Pilld
