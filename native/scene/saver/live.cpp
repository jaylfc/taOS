// SPDX-License-Identifier: AGPL-3.0-or-later
#include "live.h"
#include "host.h"
#include <QTimer>

namespace {
// How long an open picture waits for KWin to say that it is not locked before it asks as a locked one. It
// saves a key and an answer that would be thrown away a moment later.
constexpr int LockAnswerMs = 1000;
}

QString Live::socketPath() {
    const QString set = qEnvironmentVariable("TAOS_DESKTOP_SSO_SOCKET");
    return set.isEmpty() ? QStringLiteral("/run/taos-sso/desktop-sso.sock") : set;
}

QString Live::sessionPath() {
    const QString runtime = qEnvironmentVariable("XDG_RUNTIME_DIR");
    return runtime.isEmpty() ? QString() : runtime + QStringLiteral("/taos/session");
}

Live::Live(Host *host, bool lockedPicture, QObject *parent)
    : QObject(parent), m_host(host), m_lockedPicture(lockedPicture), m_watch(QDBusConnection::sessionBus()),
      m_access(socketPath(), sessionPath(), lockedPicture) {
    connect(&m_access, &saver::SaverAccess::feedReady, this, &Live::play);
    connect(&m_access, &saver::SaverAccess::keyDropped, this, &Live::nothing);
    connect(&m_watch, &Taos::Pairing::LockWatch::lockedChanged, this, &Live::lockChanged);
}

void Live::start() {
    if (sessionPath().isEmpty()) return;   // no runtime folder, no sign-in: the picture without agents
    lockChanged();
    m_watch.start();
    if (m_lockedPicture) m_access.start();
    else QTimer::singleShot(LockAnswerMs, &m_access, &saver::SaverAccess::start);
}

// The feed and its level come from one answer. The feed first: its text is what that level allows.
void Live::play(const QByteArray &feed, const QString &level) {
    m_host->setFeed(feed);
    Scene::Show show = m_host->show();
    show.readable = show.whileLocked = level;   // the hub chose it for the lock state it was asked with
    m_host->setShow(show);
}

void Live::nothing() {
    m_host->setFeed({});
    Scene::Show show = m_host->show();
    show.readable = show.whileLocked = QStringLiteral("none");
    m_host->setShow(show);
}

// What was read under the other lock state goes first, then the state changes, then it is asked again.
void Live::lockChanged() {
    nothing();
    Scene::Show show = m_host->show();
    show.locked = locked();
    m_host->setShow(show);
    m_access.setLocked(locked());
    if (!locked()) m_access.start();
}
