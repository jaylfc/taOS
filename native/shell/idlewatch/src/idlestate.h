// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// The idle state of the session, tracked through the ext-idle-notify-v1 protocol.
// The daemon owns a real wl_display + ext_idle_notifier_v1; this header is the
// Qt-facing surface (idle / not-idle transitions) the model and the service read.
#include <QObject>

namespace Taos::IdleWatch {

class IdleState : public QObject
{
    Q_OBJECT
public:
    enum class State { Unknown, Awake, Idle };
    explicit IdleState(QObject *parent = nullptr);

    /// Start tracking on the given display. `waylandDisplay` is the wl_display pointer
    /// (void* to avoid pulling wayland-client.h into this header). Returns false when
    /// the compositor does not offer ext_idle_notifier_v1 (then the state stays Unknown
    /// and the blocker list is the only signal).
    bool start(void *waylandDisplay, quint32 idleHintMs, quint32 idleWarningMs);
    void stop();

    State state() const { return m_state; }
    bool screenStaysOn() const { return m_state == State::Awake; }
    QString stateName() const;

    /// Called by the Wayland listener when the compositor reports a transition.
    void setFromNotifier(bool isIdle);

Q_SIGNALS:
    void stateChanged();

private:
    State m_state = State::Unknown;
    void *m_notifier = nullptr;   // ext_idle_notifier_v1* (bound by the connection layer)
};

}  // namespace Taos::IdleWatch
