// SPDX-License-Identifier: AGPL-3.0-or-later
// The screensaver's one way in to the person's agents (commit 2). It asks the node sign-in socket for a
// screensaver key while the desktop's own sign-in is the person's, then reads the activity feed over http with
// that key. It does no nested event loop: the picture must not stall. The session token is never used, sent or
// logged; the key lives in memory only.
#pragma once
#include "saverfeed.h"
#include <QJsonObject>
#include <QNetworkAccessManager>
#include <QObject>
#include <QTimer>
#include <functional>

class QLocalSocket;

namespace saver {

// What the screensaver needs from the desktop's lock state, so the tests need no live KWin.
using LockSource = std::function<bool()>;

class SaverAccess : public QObject {
    Q_OBJECT
public:
    // `socketPath` is the node sign-in socket (the DesktopSso::defaultSocketPath() rule). `baseUrl` is the
    // session file's base_url, checked against the key answer's. `lockedAtStart` is the --locked flag.
    SaverAccess(const QString &socketPath, const QString &sessionPath, bool lockedAtStart, QObject *parent = nullptr);

    // The lock state the feed is read with (commit 2 item 5): started with --locked, or the lock source says
    // locked. It fails closed: with no source, --locked alone decides.
    void setLockSource(LockSource source);
    bool locked() const;

    // Start watching the session file and asking for a key. Stops when the session is gone.
    void start();
    // Stop: drop the key, the feed and all text at once.
    void stop();

    // The feed and the level of the last answer (commit 2 item 6). Emitted together, never apart.
    QByteArray feed() const;
    QString level() const;

    // The session file's base_url, for the check against the key answer's base_url (commit 2 item 3).
    QString sessionBaseUrl() const;

Q_SIGNALS:
    // The feed and the level of one answer, set together.
    void feedReady(const QByteArray &feed, const QString &level);
    // The key was dropped (the session went, or the answer refused it): the feed and all text go with it.
    void keyDropped();

private:
    void sessionChanged();
    void askKey();
    void scheduleRetry();
    void keyAnswered(const QByteArray &line);
    void fetchActivity();
    void activityAnswered();

    QString m_socketPath;
    QString m_sessionPath;
    bool m_lockedAtStart;
    LockSource m_lockSource;
    QString m_key;          // in memory only (commit 2 item 9)
    QString m_keyPath;      // the answer's `path`, checked to be exactly the activity address
    QString m_baseUrl;      // the session file's base_url
    QString m_boot;
    qint64 m_after = 0;
    QString m_lock;         // the random lock value, new for every start with --locked
    QTimer m_keyTimer;      // asks for a new key at half of expires_in (commit 2 item 4)
    QTimer m_fetchTimer;    // reads the feed every 2 s while it plays (commit 2 item 4)
    QTimer m_retryTimer;    // the key ask's backoff (commit 2 item 2)
    int m_retryWait = 30;   // 30 s, then 60 s, at most every 5 min (commit 2 item 2)
    QNetworkAccessManager m_net;
    SaverFeed m_feed;
    QString m_level;
    bool m_haveFeed = false;
    bool m_running = false;
};

} // namespace saver