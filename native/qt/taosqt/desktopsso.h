// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QByteArray>
#include <QFileSystemWatcher>
#include <QObject>
#include <QString>
#include <QTimer>
#include <QUrl>

#include "taosqt/desktopsession.h"

namespace Taos {

/// Desktop single sign-on, client side. Asks the controller's local unix socket for the session of the
/// Linux account this process runs as (the controller reads our uid from the kernel; we say nothing about
/// who we are), stores it as the desktop session ($XDG_RUNTIME_DIR/taos/session, 0600), and renews it
/// before it expires. Never overwrites a session someone else put there (a password sign-in), never signs a
/// person back in after a sign-out (logout revokes it at the controller and removes the file). When the socket is absent or the account is not linked it does nothing: the shared
/// sign-in form is the fallback. On a paired worker node (no local controller) the socket is served by the
/// node sign-in service and its answer names the hub the session belongs to (`base_url`); that is stored.
class TAOSQT_EXPORT DesktopSso : public QObject
{
    Q_OBJECT
public:
    /// Pending: a paired worker node is waiting for the hub owner's approval of this account;
    /// Refused: the hub said no for good (approval denied, approved by the wrong person, or this person
    /// turned sign-in from this machine off); Unpaired: the node is not (or no longer) paired with a hub.
    /// None of them stores a session.
    enum Result { Issued, Unlinked, NoSocket, Failed, SignedOut, NotOurs, Pending, Unpaired, Refused };
    Q_ENUM(Result)
    static QString defaultSocketPath();

    DesktopSso(const QString &socketPath, const QUrl &baseUrl, DesktopSessionTokenSource *store, const QString &kind = QStringLiteral("desktop"),
               QObject *parent = nullptr);
    /// The controller keeps one live session per (uid, kind): the desktop service is "desktop", a by-hand
    /// `taos-session acquire` (an ssh login, say) is "cli", so one never revokes the other.
    /// One request now. Emits finished().
    void acquire();
    /// Wait mode (a phone): a missing socket or an unpaired node is asked again, with growing pauses and at
    /// once when the socket appears. Set before run().
    void setWait(bool wait) { m_wait = wait; }
    /// Acquire, then keep the session current until stop().
    void run();
    /// Stop renewing. Does not sign out: that is `taos-session logout`.
    void stop();
    int renewMs() const { return m_renewMs; }

Q_SIGNALS:
    void finished(Taos::DesktopSso::Result result);

private:
    void tick();
    void waitAgain();
    void stopWaiting();
    void watchSocket();
    QByteArray request(const QByteArray &line, bool *reached);

    QString m_socket;
    QUrl m_base;
    DesktopSessionTokenSource *m_store;
    QByteArray m_ours;
    QString m_kind;
    QTimer m_timer;
    bool m_wait = false;
    bool m_asking = false;
    int m_pause = 0;              // which of the growing pauses comes next
    QTimer m_retry;               // runs only while it waits
    QFileSystemWatcher m_watcher; // the socket's folder, or its parent while there is no such folder
    int m_renewMs = 0;
    qint64 m_dueAt = 0;
};

} // namespace Taos
