// SPDX-License-Identifier: AGPL-3.0-or-later
// The screensaver's one way in to the person's agents. While the desktop is signed in it asks the node's sign-in
// socket for a screensaver key and reads the activity feed with it. The session file is only looked at for the
// hub's address: its token is never used, sent or logged. The key and the texts live in memory only.
#pragma once
#include "saverfeed.h"
#include <QByteArray>
#include <QFileSystemWatcher>
#include <QNetworkAccessManager>
#include <QObject>
#include <QTimer>
#include <QUrl>

class QLocalSocket;
class QNetworkReply;

namespace saver {

// How long things take, in milliseconds. Only the tests use other values.
struct Waits {
    int fetch = 2000;           // from an answer to the next request; the hub allows 2 a second
    int busy = 5000;            // the same after a request that brought nothing
    int answer = 5000;          // how long the socket and the hub may take
    int keep = 60000;           // how old the last answer may get on the screen
    int retryFirst = 30000;     // until the key is asked for again, doubled every time
    int retryMax = 300000;
    int look = 30000;           // the session file is looked at anew, whatever the watcher said
};

class SaverAccess : public QObject {
    Q_OBJECT
public:
    // `socketPath`: the node sign-in socket. `sessionPath`: the desktop's session file. `locked`: until setLocked().
    SaverAccess(const QString &socketPath, const QString &sessionPath, bool locked, QObject *parent = nullptr);
    void setWaits(const Waits &waits) { m_waits = waits; }

    void start();
    // Everything that was read is gone when this returns.
    void stop();
    // The lock state the feed is asked with. A change drops everything that was read under the other one before this
    // returns, answers on their way included, then asks anew with a new lock value.
    void setLocked(bool locked);

    // The last answer, both empty when there is none or it was dropped.
    QByteArray feed() const { return m_level.isEmpty() ? QByteArray() : m_feed.feed(); }
    QString level() const { return m_level; }

Q_SIGNALS:
    // The feed and the level of one answer.
    void feedReady(const QByteArray &feed, const QString &level);
    // What was read must leave the screen: signed out, refused, locked, too old or stopped.
    void keyDropped();

private:
    void look();
    QString sessionBase() const;
    void askKey();
    void askEnded(const QByteArray &line);
    void askLater();
    void fetch();
    void fetched(QNetworkReply *reply, bool refused, qint64 sent);
    bool take(const QByteArray &body, qint64 sent);
    void dropText();
    void dropAll();

    const QString m_socketPath;
    const QString m_sessionPath;
    Waits m_waits;
    bool m_running = false;
    bool m_locked;
    QByteArray m_lock;          // 32 hex characters while locked, new at every turn to locked
    QString m_base;             // the hub's address in the session file, "" while signed out
    QByteArray m_key;
    int m_retry = 0;            // the next wait before the key is asked for, 0 = the first
    qint64 m_after = 0;
    SaverFeed m_feed;
    QString m_level;
    QLocalSocket *m_socket = nullptr;       // the one question for a key on its way
    QNetworkReply *m_reply = nullptr;       // the one request for the feed on its way
    QFileSystemWatcher m_watcher;
    QNetworkAccessManager m_net;
    QTimer m_lookTimer, m_askTimer, m_fetchTimer, m_oldTimer;
};

} // namespace saver
