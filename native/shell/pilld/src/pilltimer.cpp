// SPDX-License-Identifier: AGPL-3.0-or-later
#include "pilltimer.h"

#include <QDBusMessage>
#include <QDBusPendingCall>
#include <QDBusPendingCallWatcher>
#include <QDBusPendingReply>
#include <QDBusServiceWatcher>
#include <QDateTime>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QJsonDocument>
#include <QJsonObject>
#include <QSaveFile>
#include <QStandardPaths>

#include "pillstore.h"

using namespace Qt::StringLiterals;

namespace Taos::Pilld {

namespace {
constexpr auto kNotifications = "org.freedesktop.Notifications";
// QTimer stands still while the machine is suspended: wake at least this often to compare the wall clock.
constexpr qint64 kMaxSleepMs = 30000;

QDBusMessage notificationsCall(const QString &method) {
    return QDBusMessage::createMethodCall(QLatin1String(kNotifications), u"/org/freedesktop/Notifications"_s,
                                          QLatin1String(kNotifications), method);
}
}  // namespace

PillTimer::PillTimer(PillStore *store, const QString &path, QObject *parent)
    : QObject(parent), m_store(store), m_path(path),
      m_clock([] { return QDateTime::currentMSecsSinceEpoch(); }) {
    m_wake.setSingleShot(true);
    connect(&m_wake, &QTimer::timeout, this, &PillTimer::apply);
}

QString PillTimer::defaultPath() {
    return QStandardPaths::writableLocation(QStandardPaths::GenericStateLocation) + u"/taos/pill-timer.json"_s;
}

void PillTimer::start(const QDBusConnection &bus) {
    m_bus = bus;
    // The notification daemon may start after us: announce a finished timer once it is there.
    auto *watcher = new QDBusServiceWatcher(QLatin1String(kNotifications), m_bus,
                                            QDBusServiceWatcher::WatchForRegistration, this);
    connect(watcher, &QDBusServiceWatcher::serviceRegistered, this, [this] { notify(); });
    load();
    apply();
}

void PillTimer::load() {
    QFile f(m_path);
    if (m_path.isEmpty() || !f.open(QIODevice::ReadOnly)) return;
    const QJsonObject o = QJsonDocument::fromJson(f.read(4096)).object();
    const QString state = o.value(u"state"_s).toString();
    m_focus = o.value(u"kind"_s).toString() == u"focus"_s;
    m_deadlineMs = o.value(u"deadlineMs"_s).toInteger();
    m_remainingMs = qBound<qint64>(0, o.value(u"remainingMs"_s).toInteger(), kMaxTimerSeconds * 1000LL);
    m_notified = o.value(u"notified"_s).toBool();
    m_notificationId = quint32(o.value(u"notificationId"_s).toInteger());
    m_state = state == u"running"_s ? State::Running
            : state == u"paused"_s ? State::Paused
            : state == u"ended"_s  ? State::Ended : State::None;
}

void PillTimer::save() {
    if (m_path.isEmpty()) return;
    if (m_state == State::None) {
        QFile::remove(m_path);
        return;
    }
    QDir().mkpath(QFileInfo(m_path).absolutePath());
    QSaveFile f(m_path);
    if (!f.open(QIODevice::WriteOnly)) {
        qWarning("taos-pilld: cannot save the timer");
        return;
    }
    f.setPermissions(QFile::ReadOwner | QFile::WriteOwner);
    const QJsonObject o{
        {u"state"_s, m_state == State::Running ? u"running"_s : m_state == State::Paused ? u"paused"_s : u"ended"_s},
        {u"kind"_s, m_focus ? u"focus"_s : u"timer"_s},
        {u"deadlineMs"_s, m_deadlineMs},
        {u"remainingMs"_s, m_remainingMs},
        {u"notified"_s, m_notified},
        {u"notificationId"_s, qint64(m_notificationId)},
    };
    f.write(QJsonDocument(o).toJson(QJsonDocument::Compact));
    if (!f.commit()) qWarning("taos-pilld: cannot save the timer");
}

void PillTimer::apply() {
    m_wake.stop();
    if (m_state == State::None) {
        m_store->remove(QLatin1String(kTimerItemId));
        return;
    }
    const qint64 left = m_state == State::Running ? m_deadlineMs - m_clock() : 0;
    if (m_state == State::Running && left <= 0) {
        m_state = State::Ended;
        save();
    }
    PillItem item;
    item.id = QLatin1String(kTimerItemId);
    item.kind = m_state == State::Ended ? PillKind::TimerEnd : PillKind::Timer;
    item.title = m_focus ? tr("Focus") : tr("Timer");
    item.paused = m_state == State::Paused;
    item.timerEnded = m_state == State::Ended;
    if (m_state == State::Running) {
        item.remainingMs = left;
        item.endsAtMs = m_deadlineMs;
        m_wake.start(int(qMin(left, kMaxSleepMs)));
    } else if (m_state == State::Paused) {
        item.remainingMs = m_remainingMs;
    }
    // A wake-up that only re-arms the sleep changes nothing a face shows.
    const PillItem shown = m_store->item(item.id);
    if (!(shown.id == item.id && shown.kind == item.kind && shown.paused == item.paused
          && shown.endsAtMs == item.endsAtMs && item.endsAtMs != 0))
        m_store->update(std::move(item));
    if (m_state == State::Ended) notify();
}

void PillTimer::notify() {
    if (m_state != State::Ended || m_notified || m_notifying || !m_bus.isConnected()) return;
    QDBusMessage m = notificationsCall(u"Notify"_s);
    m.setArguments({tr("Timer"), quint32(0), u"my.taos.Pilld"_s,
                    m_focus ? tr("Focus time is over") : tr("Timer done"), QString(), QStringList(),
                    QVariantMap(), -1});
    m_notifying = true;
    const quint64 generation = m_generation;
    auto *w = new QDBusPendingCallWatcher(m_bus.asyncCall(m), this);
    connect(w, &QDBusPendingCallWatcher::finished, this, [this, generation](QDBusPendingCallWatcher *call) {
        call->deleteLater();
        m_notifying = false;
        const QDBusPendingReply<quint32> reply = *call;
        if (reply.isError() || generation != m_generation) return;  // retried when the daemon appears
        m_notified = true;
        m_notificationId = reply.value();
        save();
    });
}

bool PillTimer::startTimer(int seconds, const QString &kind) {
    if (seconds <= 0 || seconds > kMaxTimerSeconds || (kind != u"timer"_s && kind != u"focus"_s)) return false;
    cancel();
    m_state = State::Running;
    m_focus = kind == u"focus"_s;
    m_deadlineMs = m_clock() + seconds * 1000LL;
    save();
    apply();
    return true;
}

bool PillTimer::pause() {
    if (m_state != State::Running || m_deadlineMs <= m_clock()) return false;
    m_remainingMs = m_deadlineMs - m_clock();
    m_state = State::Paused;
    save();
    apply();
    return true;
}

bool PillTimer::resume() {
    if (m_state != State::Paused) return false;
    m_deadlineMs = m_clock() + m_remainingMs;
    m_state = State::Running;
    save();
    apply();
    return true;
}

bool PillTimer::cancel() {
    if (m_state == State::None) return false;
    if (m_notificationId != 0 && m_bus.isConnected()) {
        QDBusMessage m = notificationsCall(u"CloseNotification"_s);
        m.setArguments({m_notificationId});
        m_bus.asyncCall(m);
    }
    ++m_generation;
    m_state = State::None;
    m_notified = false;
    m_notificationId = 0;
    m_deadlineMs = m_remainingMs = 0;
    save();
    apply();
    return true;
}

}  // namespace Taos::Pilld
