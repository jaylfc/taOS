// SPDX-License-Identifier: AGPL-3.0-or-later
#include "menu.h"

#include <QDBusMessage>
#include <QDBusPendingCallWatcher>
#include <QDBusPendingReply>
#include <QProcess>

namespace taos::powermenu {

Menu::Menu(const QDBusConnection &bus, const Options &o, QObject *parent) : QObject(parent), m_bus(bus), m_o(o), m_lock(bus) {
    m_confirm.setSingleShot(true);
    m_confirm.setInterval(o.confirmMs);
    connect(&m_confirm, &QTimer::timeout, this, [this] { m_armed.clear(); emit changed(); });
    connect(&m_lock, &Taos::Pairing::LockWatch::lockedChanged, this, [this](bool locked) {
        if (locked) end(m_state == State::Open ? Done : Locked);
    });
    m_lock.start();
}

void Menu::show() {
    if (m_state != State::Idle) return;
    m_state = State::Asking;
    // The watch above follows the lock but cannot tell "locked" from "no answer yet", so ask once more, with our own
    // limit. The watch asked first on the same connection: when this answer is here, it has its own too.
    const QString name = QStringLiteral("org.freedesktop.ScreenSaver");
    const auto ask = QDBusMessage::createMethodCall(name, QStringLiteral("/org/freedesktop/ScreenSaver"), name, QStringLiteral("GetActive"));
    auto *w = new QDBusPendingCallWatcher(m_bus.asyncCall(ask, m_o.askMs), this);
    connect(w, &QDBusPendingCallWatcher::finished, this, [this, w] {
        w->deleteLater();
        if (m_state != State::Asking) return;   // hidden meanwhile
        const QDBusPendingReply<bool> r = *w;
        if (r.isError() || r.value() || m_lock.locked()) { end(Locked); return; }
        m_state = State::Opening;
        emit showWindow();
    });
}

void Menu::surfaceUp() {
    if (m_state == State::Opening) m_state = State::Open;
}

void Menu::close() { end(Done); }

void Menu::end(int exitCode) {
    if (m_state == State::Idle || m_state == State::Ended) return;
    m_state = State::Ended;
    m_confirm.stop();
    emit hideWindow();
    emit ended(exitCode);
}

void Menu::tap(const QString &action) {
    if (m_state != State::Open || !m_running.isEmpty()) return;
    if (action != QLatin1String("reboot") && action != QLatin1String("poweroff")) return;
    m_failed.clear();
    if (m_armed == action) {
        m_confirm.stop();
        m_armed.clear();
        run(action);
    } else {
        m_armed = action;
        m_confirm.start();
    }
    emit changed();
}

void Menu::run(const QString &action) {
    m_running = action;
    // No parent, and never deleted while it runs: ending the menu must not kill the command it has started.
    auto *p = new QProcess;
    p->setProcessChannelMode(QProcess::ForwardedChannels);
    connect(p, &QProcess::finished, this, [this, p](int code, QProcess::ExitStatus s) {
        p->deleteLater();
        commandEnded(s == QProcess::NormalExit && code == 0);
    });
    connect(p, &QProcess::errorOccurred, this, [this, p](QProcess::ProcessError e) {
        if (e != QProcess::FailedToStart) return;   // everything else also ends in finished()
        p->deleteLater();
        commandEnded(false);
    });
    p->start(m_o.command, { action });
}

void Menu::commandEnded(bool ok) {
    if (ok) { end(Done); return; }
    m_failed = m_running;
    m_running.clear();
    emit changed();
}

}  // namespace taos::powermenu
