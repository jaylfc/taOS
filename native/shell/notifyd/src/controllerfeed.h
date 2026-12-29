// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// The controller's own notifications on the toast surface, with the person's session (the shared desktop session
// file the native apps use, read afresh on every connect and watched: see controllersession.cpp):
//   * /api/events/stream (SSE): notification.added rows. Decisions get Approve and Deny when they are approve_deny
//     and may be answered from here (session-only kinds and other types open the Decisions app instead); everything
//     else is shown with its source. This computer's own rows (source os:*), the stream's replay of what came
//     before it connected, and repeats (by event id) are not shown.
//   * /ws/chat: an unread_tick on a direct conversation the person takes part in, with an agent, shows its newest message with an inline reply,
//     posted back with POST /api/chat/messages.
// A decision's toast has no time limit and is marked a question. It goes away, on every surface of this computer, when
// the decision is closed anywhere: decision.answered, decision.withdrawn and notification.archived on the same stream,
// and, since a stream can miss one, a read of each known decision whenever the stream opens again (controllerclose.cpp).
// Its bell row is then marked read.
// Controller items are live entries of the presenter hub that never reach the buffer or the forwarder (the
// controller has them already). They close only when the controller has taken the answer; a refused answer brings
// the toast back saying why.
#include <QFileSystemWatcher>
#include <QHash>
#include <QJsonArray>
#include <QJsonObject>
#include <QObject>
#include <QSet>
#include <QTimer>
#include <functional>
#include <memory>
#include <optional>

#include "controllerhttp.h"

namespace Taos::Notifyd {

class PresenterHub;
class SseStream;
class WsClient;

class ControllerFeed : public QObject
{
    Q_OBJECT
public:
    struct Options
    {
        QString runtimeDir;            ///< where taos/session lives ($XDG_RUNTIME_DIR)
        int reconnectMinMs = 1000;     ///< first retry after a lost or refused connection, doubling
        int reconnectMaxMs = 60000;
        int requestTimeoutMs = 15000;
        /// Starts an app (program, args). Default: taos::launchApp-like detached start.
        std::function<bool(const QString &, const QStringList &)> launcher;
    };
    ControllerFeed(PresenterHub *hub, const Options &o, QObject *parent = nullptr);
    ~ControllerFeed() override;
    void start();
    bool streaming() const { return m_streaming; }
    bool chatting() const { return m_chatting; }

Q_SIGNALS:
    void streamingChanged(bool on);
    void chattingChanged(bool on);

private:
    struct Item
    {
        enum Kind { Plain, Decision, OpenOnly, Dm } kind = Plain;
        QString decisionId, channelId;
        QJsonObject json; ///< as shown (the body is restored when an answer is retried)
        QStringList openArgs; ///< for an OpenOnly row without a decision: what Decisions is told to show
        qint64 rowId = 0;     ///< the controller's notification row
    };
    void onFrame(const QJsonObject &frame);
    void onNotification(const QJsonObject &row);
    void connectChat();
    void onChat(const QJsonObject &frame);
    void onTick(const QString &channelId, bool mention, bool refreshed);
    void fetchNewest(const QString &channelId);
    void refreshChannels(const std::function<void()> &then);
    void showDm(const QString &channelId, const QJsonObject &message);
    void watchSession();
    void rewatch();
    /// Applies a change of the session file. True when there was one.
    bool sessionChanged();
    /// `done`, dropped when the session it was asked under is gone.
    ControllerHttp::Done guarded(ControllerHttp::Done done);
    /// Runs `then` once it is known who is signed in (never when that cannot be told).
    void withPerson(const std::function<void()> &then);
    void disconnectAll();
    void connectAll();
    /// Takes down every toast and everything remembered about the account.
    void forgetAccount();
    void launch(const Item &item);
    void onAction(quint32 id, const QString &key);
    void onReply(quint32 id, const QString &text);
    void failed(quint32 id, const QString &why);
    void done(quint32 id);
    /// The controller's reply to an answer. A 409 is read again: somebody else may have been first.
    void answered(quint32 id, const QString &decisionId, int status, const QByteArray &body);
    void onClosing(const QString &type, const QJsonObject &payload);
    void closeDecision(const QString &decisionId);
    void closeItem(quint32 id);
    void markRead(const QString &decisionId);
    void reconcile();
    /// The questions open before this connection (controlleropen.cpp).
    void fetchOpen();
    void showOpen(const QJsonArray &items, const QHash<QString, QList<QJsonObject>> &rows);
    QJsonObject rowFor(const QJsonObject &decision) const;
    quint32 show(const Item &item, quint32 replaces = 0);
    QString location() const;
    void setStreaming(bool on);
    void setChatting(bool on);

    PresenterHub *m_hub;
    Options m_o;
    std::unique_ptr<ControllerHttp> m_http;
    std::unique_ptr<SseStream> m_sse;
    std::unique_ptr<WsClient> m_ws;
    QHash<quint32, Item> m_items;
    QHash<QString, quint32> m_byChannel;     ///< one toast per conversation: a new message replaces it
    QHash<QString, quint32> m_byDecision;    ///< one toast per decision, however many rows announce it
    QHash<QString, QList<qint64>> m_bellRows; ///< per decision shown here: its unread bell rows
    QSet<QString> m_offered;                 ///< decisions raised here once: a fetch does not raise them again
    bool m_unfetched = false;                ///< the open questions could not be read
    QSet<QString> m_closed;                  ///< decisions closed anywhere (bounded), so a late row shows nothing
    QList<QString> m_closedOrder;
    QTimer m_recheck;                        ///< a decision that could not be read is asked again
    QSet<quint32> m_pending;                 ///< answers on their way: kept even if the toast is dismissed meanwhile,
                                             ///< so a refusal can still bring it back
    void forget(quint32 id);
    QHash<QString, QJsonObject> m_channels;  ///< the person's channels, by id (refreshed on an unknown one)
    QHash<QString, QString> m_lastMessage;   ///< per conversation: the message last shown (a repeated tick is not)
    QTimer m_chatRetry;
    int m_chatBackoff = 0;
    QSet<QString> m_seen;                    ///< event ids shown (bounded), so a reconnect's replay is not
    QList<QString> m_seenOrder;
    double m_newsSince = 0;                  ///< controller time: events stamped before it are the stream's replay
    double m_lostAt = 0;                     ///< local time the stream was last lost (0: never connected)
    quint32 m_nextId = 0x40000000;           ///< far from the freedesktop ids taos-notifyd hands out
    bool m_streaming = false, m_chatting = false;
    Taos::Shell::Credentials m_session;      ///< the one connected with
    std::optional<QString> m_person;         ///< whose toasts these are (empty: an install without ids)
    quint64 m_epoch = 0;                     ///< bumped on every change of session
    bool m_verifying = false;                ///< a new session, not yet known to be the same person's
    QList<std::pair<quint32, QString>> m_held; ///< refusals that arrived meanwhile
    QFileSystemWatcher m_watch;
    QTimer m_settle;
};

} // namespace Taos::Notifyd
