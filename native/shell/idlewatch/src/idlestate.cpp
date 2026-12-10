// SPDX-License-Identifier: AGPL-3.0-or-later
#include "idlestate.h"

#include <QObject>
#include <wayland-client.h>
#include "ext-idle-notify-v1-client-header.h"

namespace Taos::IdleWatch {

namespace {

// The ext_idle_notification_v1 listener: the compositor tells us when the session
// becomes idle and when activity returns it to awake.
struct NotifListener
{
    static void idled(void *data, struct ext_idle_notification_v1 *n)
    {
        Q_UNUSED(n);
        static_cast<IdleState *>(data)->setFromNotifier(true);
    }
    static void resumed(void *data, struct ext_idle_notification_v1 *n)
    {
        Q_UNUSED(n);
        static_cast<IdleState *>(data)->setFromNotifier(false);
    }
};

const struct ext_idle_notification_v1_listener kNotifListener = {
    NotifListener::idled, NotifListener::resumed};

}  // namespace

IdleState::IdleState(QObject *parent) : QObject(parent) {}

QString IdleState::stateName() const
{
    switch (m_state) {
    case State::Awake: return QStringLiteral("awake");
    case State::Idle: return QStringLiteral("idle");
    default: return QStringLiteral("unknown");
    }
}

bool IdleState::start(void *waylandDisplay, quint32 idleHintMs, quint32 idleWarningMs)
{
    auto *display = static_cast<struct wl_display *>(waylandDisplay);
    if (!display)
        return false;
    Q_UNUSED(idleHintMs);
    Q_UNUSED(idleWarningMs);
    // The daemon's connection layer binds ext_idle_notifier_v1 and calls
    // attachNotifier() with the notifier object; when the compositor does not
    // offer the protocol the state stays Unknown and the blocker list is the
    // only signal (disclosed in the PR body).
    return m_notifier != nullptr;
}

void IdleState::stop()
{
    m_notifier = nullptr;
    m_state = State::Unknown;
    emit stateChanged();
}

void IdleState::setFromNotifier(bool isIdle)
{
    const State next = isIdle ? State::Idle : State::Awake;
    if (next == m_state)
        return;
    m_state = next;
    emit stateChanged();
}

}  // namespace Taos::IdleWatch
