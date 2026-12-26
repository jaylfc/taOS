// SPDX-License-Identifier: AGPL-3.0-or-later
// The person's agents on the running picture: what SaverAccess read goes to the Host, and the lock state of
// the desktop decides what may be read. Fails closed: until KWin says that the desktop is not locked, it is.
#pragma once
#include "lockwatch.h"
#include "saveraccess.h"
#include <QObject>

class Host;

class Live : public QObject {
    Q_OBJECT
public:
    // `lockedPicture` is --locked: that picture stays locked, whatever KWin says.
    Live(Host *host, bool lockedPicture, QObject *parent = nullptr);
    void start();
    // The node sign-in socket: $TAOS_DESKTOP_SSO_SOCKET, else the installed one (the DesktopSso rule).
    static QString socketPath();
    // The desktop's own sign-in, "" without a runtime folder.
    static QString sessionPath();

private:
    void play(const QByteArray &feed, const QString &level);
    void nothing();
    void lockChanged();
    bool locked() const { return m_lockedPicture || m_watch.locked(); }

    Host *m_host;
    const bool m_lockedPicture;
    Taos::Pairing::LockWatch m_watch;
    saver::SaverAccess m_access;
};
