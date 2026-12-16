// SPDX-License-Identifier: AGPL-3.0-or-later
#include "controllerfeed.h"

#include <QDateTime>
#include <QJsonArray>
#include <QJsonDocument>
#include <QUrl>

#include "applaunch.h"
#include "controllerhttp.h"
#include "presenter.h"
#include "ssestream.h"
#include "wsclient.h"

using namespace Qt::StringLiterals;

namespace Taos::Notifyd {

namespace {
// Answered only from the Decisions app, never from a toast (mirrors SESSION_ONLY_KINDS in routes/decisions.py).
const QStringList kSessionOnlyKinds = {u"memory_store_convert"_s, u"node_signin_link"_s};
constexpr double kReplaySlackS = 5;      // events stamped this close before the cut still count
constexpr double kMaxGapS = 15 * 60;     // after a long gap (a suspend), only its last quarter hour is shown
double nowS() { return QDateTime::currentMSecsSinceEpoch() / 1000.0; }
constexpr int kMaxSeen = 512;
constexpr int kMaxButtons = 3;

QString seg(const QString &s) { return QString::fromLatin1(QUrl::toPercentEncoding(s)); }
QString cut(const QString &s, int n) { return s.size() > n ? s.left(n - 1) + QChar(0x2026) : s; }
QString styleFor(const QString &value)
{
    static const QStringList yes = {u"approve"_s, u"allow"_s, u"accept"_s, u"yes"_s};
    static const QStringList no = {u"deny"_s, u"reject"_s, u"decline"_s, u"block"_s, u"no"_s};
    const QString v = value.toLower();
    return yes.contains(v) ? u"primary"_s : no.contains(v) ? u"danger"_s : QString();
}
bool ok(int status) { return status >= 200 && status < 300; }
} // namespace

ControllerFeed::ControllerFeed(PresenterHub *hub, const Options &o, QObject *parent) : QObject(parent), m_hub(hub), m_o(o)
{
    if (!m_o.launcher)
        m_o.launcher = [](const QString &program, const QStringList &args) { return taos::launchApp(program, args); };
    m_chatBackoff = m_o.reconnectMinMs;
    m_chatRetry.setSingleShot(true);
    connect(&m_chatRetry, &QTimer::timeout, this, &ControllerFeed::connectChat);
}

ControllerFeed::~ControllerFeed() = default;

void ControllerFeed::start()
{
    m_http = std::make_unique<ControllerHttp>(m_o.runtimeDir, m_o.requestTimeoutMs);
    m_sse = std::make_unique<SseStream>(m_http.get(), u"/api/events/stream"_s, m_o.reconnectMinMs, m_o.reconnectMaxMs);
    connect(m_sse.get(), &SseStream::opened, this, [this](double serverNow) {
        // What is news: on the first connection, what happens from now on; after a lost one, what happened since
        // it was lost (missed while away, shown now). Both on the controller's clock, which stamps the events.
        const double offset = serverNow > 0 ? serverNow - nowS() : 0;
        m_newsSince = (m_lostAt > 0 ? qMax(m_lostAt, nowS() - kMaxGapS) : nowS()) + offset - kReplaySlackS;
        setStreaming(true);
    });
    connect(m_sse.get(), &SseStream::closed, this, [this] {
        m_lostAt = nowS();
        setStreaming(false);
    });
    connect(m_sse.get(), &SseStream::frame, this, &ControllerFeed::onFrame);
    connect(m_hub, &PresenterHub::externalAction, this, &ControllerFeed::onAction);
    connect(m_hub, &PresenterHub::externalReply, this, &ControllerFeed::onReply);
    connect(m_hub, &PresenterHub::hidden, this, [this](quint32 id, quint32) {
        const Item it = m_items.take(id);
        if (!it.channelId.isEmpty() && m_byChannel.value(it.channelId) == id)
            m_byChannel.remove(it.channelId);
    });
    m_ws = std::make_unique<WsClient>();
    connect(m_ws.get(), &WsClient::opened, this, [this] {
        m_chatBackoff = m_o.reconnectMinMs;
        refreshChannels([this] { setChatting(true); });
    });
    connect(m_ws.get(), &WsClient::closed, this, [this](const QString &why) {
        if (m_chatting)
            fprintf(stderr, "taos-notifyd: chat socket lost (%s)\n", qPrintable(why));
        setChatting(false);
        m_chatRetry.start(m_chatBackoff);
        m_chatBackoff = qMin(m_chatBackoff * 2, m_o.reconnectMaxMs);
    });
    connect(m_ws.get(), &WsClient::textReceived, this, [this](const QString &text) {
        onChat(QJsonDocument::fromJson(text.toUtf8()).object());
    });
    m_sse->start();
    connectChat();
}

// ---- the event stream -----------------------------------------------------------------------------------------

void ControllerFeed::onFrame(const QJsonObject &frame)
{
    if (frame[u"type"_s].toString() != u"notification.added"_s)
        return;
    const QJsonObject row = frame[u"payload"_s].toObject();
    QString key = frame[u"id"_s].toString();
    if (key.isEmpty())
        key = u"n:"_s + QString::number(row[u"id"_s].toInteger());
    if (m_seen.contains(key))
        return; // a reconnect's replay of one already shown
    m_seen.insert(key);
    m_seenOrder.append(key);
    while (m_seenOrder.size() > kMaxSeen)
        m_seen.remove(m_seenOrder.takeFirst());
    const double ts = frame[u"ts"_s].toDouble();
    if (ts > 0 && ts < m_newsSince)
        return; // from before this connection: the stream's replay, not news
    onNotification(row);
}

void ControllerFeed::onNotification(const QJsonObject &row)
{
    const QString source = row[u"source"_s].toString();
    if (source.startsWith(u"os:"_s))
        return; // this computer's own notification, echoed back: already shown when it was raised
    const QJsonObject data = row[u"data"_s].toObject();
    const QString level = row[u"level"_s].toString();
    QJsonObject json{
        {u"summary"_s, cut(row[u"title"_s].toString(), 200)},
        {u"body"_s, cut(row[u"message"_s].toString(), 600)},
        {u"urgency"_s, level == u"error"_s || level == u"critical"_s ? u"critical"_s : u"normal"_s},
        {u"actions"_s, QJsonArray()},
        {u"has_default"_s, true},
        {u"posted_at"_s, qint64(row[u"timestamp"_s].toDouble(QDateTime::currentSecsSinceEpoch()))},
    };
    const QString decisionId = data[u"decision_id"_s].toString();
    if (source != u"decisions"_s || data[u"kind"_s].toString() != u"decision"_s || decisionId.isEmpty()) {
        const QString app = source.isEmpty() ? u"taOS"_s : source.left(1).toUpper() + source.mid(1);
        json[u"app"_s] = app;
        json[u"app_key"_s] = source.isEmpty() ? u"taos"_s : source.toLower();
        json[u"desktop_entry"_s] = u"my.taos.notifications"_s;
        show(Item{Item::Plain, {}, {}, json});
        return;
    }
    json[u"app"_s] = u"Decisions"_s;
    json[u"app_key"_s] = u"decisions"_s;
    json[u"desktop_entry"_s] = u"my.taos.decisions"_s;
    // Only a decision that is still pending, of a kind a toast may answer, gets buttons; it is read first.
    m_http->get(u"/api/decisions/"_s + seg(decisionId), [this, json, data, decisionId](int status, const QByteArray &body) {
        Item item{Item::OpenOnly, decisionId, {}, json};
        if (status == 404)
            return; // gone, or not this person's
        if (ok(status)) {
            const QJsonObject d = QJsonDocument::fromJson(body).object();
            if (d[u"status"_s].toString() != u"pending"_s)
                return; // answered elsewhere already
            const QString kind = d[u"metadata"_s].toObject()[u"kind"_s].toString();
            if (d[u"type"_s].toString() == u"approve_deny"_s && !kSessionOnlyKinds.contains(kind)) {
                QJsonArray options = d[u"options"_s].toArray();
                if (options.isEmpty())
                    options = data[u"options"_s].toArray();
                if (options.isEmpty())
                    options = {QJsonObject{{u"label"_s, tr("Approve")}, {u"value"_s, u"approve"_s}},
                               QJsonObject{{u"label"_s, tr("Deny")}, {u"value"_s, u"deny"_s}}};
                QJsonArray buttons;
                for (const QJsonValue &o : std::as_const(options)) {
                    const QString value = o[u"value"_s].toString(o[u"label"_s].toString());
                    if (value.isEmpty() || buttons.size() >= kMaxButtons)
                        continue;
                    buttons.append(QJsonObject{{u"key"_s, value}, {u"label"_s, cut(o[u"label"_s].toString(value), 40)},
                                               {u"style"_s, styleFor(value)}});
                }
                item.kind = Item::Decision;
                item.json[u"actions"_s] = buttons;
            }
        }
        // Not readable now (offline, an error): shown without buttons; a click opens the Decisions app.
        show(item);
    });
}

// ---- the chat socket ------------------------------------------------------------------------------------------

void ControllerFeed::connectChat()
{
    const Credentials c = m_http->credentials();
    if (!c.valid()) {
        m_chatRetry.start(m_chatBackoff);
        m_chatBackoff = qMin(m_chatBackoff * 2, m_o.reconnectMaxMs);
        return;
    }
    QUrl url(c.baseUrl);
    url.setScheme(url.scheme() == u"https"_s ? u"wss"_s : u"ws"_s);
    url.setPath(url.path().chopped(url.path().endsWith(u'/') ? 1 : 0) + u"/ws/chat"_s);
    m_ws->open(url, {{"Cookie", "taos_session=" + c.session.toUtf8()}, {"User-Agent", c.userAgent.toUtf8()}});
}

void ControllerFeed::refreshChannels(const std::function<void()> &then)
{
    m_http->get(u"/api/chat/channels"_s, [this, then](int status, const QByteArray &body) {
        if (ok(status)) {
            m_channels.clear();
            const QJsonDocument d = QJsonDocument::fromJson(body);
            const QJsonArray list = d.isArray() ? d.array() : d.object()[u"channels"_s].toArray();
            for (const QJsonValue &ch : list)
                m_channels.insert(ch[u"id"_s].toString(), ch.toObject());
        }
        then();
    });
}

void ControllerFeed::onChat(const QJsonObject &frame)
{
    if (frame[u"type"_s].toString() == u"unread_tick"_s)
        onTick(frame[u"channel_id"_s].toString(), frame[u"mention"_s].toBool(), false);
}

void ControllerFeed::onTick(const QString &channelId, bool mention, bool refreshed)
{
    if (channelId.isEmpty())
        return;
    if (!m_channels.contains(channelId)) {
        if (!refreshed) // a conversation that began after the list was read
            refreshChannels([this, channelId, mention] { onTick(channelId, mention, true); });
        return;
    }
    const QJsonObject ch = m_channels.value(channelId);
    // A direct conversation of the person's with an agent; not agents talking among themselves.
    if (ch[u"type"_s].toString() != u"dm"_s || ch[u"settings"_s].toObject()[u"kind"_s].toString() == u"a2a"_s)
        return;
    // The person's own setting for this conversation: muted shows nothing, mentions only an @-mention of them.
    m_http->get(u"/api/chat/channels/"_s + seg(channelId) + u"/notification-level"_s, [this, channelId, mention](int status, const QByteArray &body) {
        const QString level = ok(status) ? QJsonDocument::fromJson(body).object()[u"level"_s].toString() : u"all"_s;
        if (level == u"muted"_s || (level == u"mentions"_s && !mention))
            return;
        fetchNewest(channelId);
    });
}

void ControllerFeed::fetchNewest(const QString &channelId)
{
    m_http->get(u"/api/chat/channels/"_s + seg(channelId) + u"/messages?limit=1"_s, [this, channelId](int status, const QByteArray &body) {
        if (!ok(status))
            return;
        const QJsonArray list = QJsonDocument::fromJson(body).object()[u"messages"_s].toArray();
        if (list.isEmpty())
            return;
        const QJsonObject m = list.last().toObject();
        if (m[u"author_type"_s].toString() == u"user"_s || m[u"author_id"_s].toString() == u"user"_s)
            return; // the person's own words
        const QString mid = m[u"id"_s].toString();
        if (!mid.isEmpty() && m_lastMessage.value(channelId) == mid)
            return;
        m_lastMessage.insert(channelId, mid);
        showDm(channelId, m);
    });
}

void ControllerFeed::showDm(const QString &channelId, const QJsonObject &message)
{
    // The conversation's name is the agent's display name (the controller names a DM after it); the id otherwise.
    QString who = m_channels.value(channelId)[u"name"_s].toString().simplified();
    if (who.isEmpty())
        who = message[u"author_id"_s].toString();
    const QJsonObject json{
        {u"app"_s, u"taOStalk"_s},
        {u"app_key"_s, u"taostalk"_s},
        {u"desktop_entry"_s, u"my.taos.messages"_s},
        {u"summary"_s, cut(who, 120)},
        {u"body"_s, cut(message[u"content"_s].toString(), 600)},
        {u"urgency"_s, u"normal"_s},
        {u"actions"_s, QJsonArray()},
        {u"has_default"_s, true},
        {u"inline_reply"_s, true},
        {u"reply_placeholder"_s, tr("Reply to %1").arg(cut(who, 60))},
        {u"posted_at"_s, QDateTime::currentSecsSinceEpoch()},
    };
    m_byChannel.insert(channelId, show(Item{Item::Dm, {}, channelId, json}, m_byChannel.value(channelId)));
}

// ---- answers --------------------------------------------------------------------------------------------------

void ControllerFeed::launch(const Item &item)
{
    switch (item.kind) {
    case Item::Decision:
    case Item::OpenOnly: m_o.launcher(u"taos-decisions"_s, {}); break;
    case Item::Dm: m_o.launcher(u"taos-messages"_s, {u"--channel"_s, item.channelId}); break;
    case Item::Plain: m_o.launcher(u"taos-notifications"_s, {}); break;
    }
}

void ControllerFeed::onAction(quint32 id, const QString &key)
{
    const auto it = m_items.constFind(id);
    if (it == m_items.constEnd())
        return;
    if (key == u"default"_s) {
        launch(*it);
        m_hub->closeExternal(id, 2);
        return;
    }
    if (it->kind != Item::Decision)
        return;
    m_http->postJson(u"/api/decisions/"_s + seg(it->decisionId) + u"/answer"_s, {{u"value"_s, key}},
                     [this, id](int status, const QByteArray &body) {
        if (ok(status))
            m_hub->closeExternal(id, 2);
        else
            failed(id, tr("Could not send your answer (%1). Try again, or open Decisions.").arg(ControllerHttp::reason(status, body)));
    });
}

void ControllerFeed::onReply(quint32 id, const QString &text)
{
    const auto it = m_items.constFind(id);
    if (it == m_items.constEnd() || it->kind != Item::Dm)
        return;
    const QJsonObject msg{{u"channel_id"_s, it->channelId}, {u"author_id"_s, u"user"_s}, {u"author_type"_s, u"user"_s},
                          {u"content"_s, text}, {u"content_type"_s, u"text"_s}};
    m_http->postJson(u"/api/chat/messages"_s, msg, [this, id](int status, const QByteArray &body) {
        if (ok(status))
            m_hub->closeExternal(id, 2);
        else
            failed(id, tr("Could not send your reply (%1). Try again, or open Messages.").arg(ControllerHttp::reason(status, body)));
    });
}

void ControllerFeed::failed(quint32 id, const QString &why)
{
    const auto it = m_items.constFind(id);
    if (it == m_items.constEnd())
        return;
    QJsonObject json = it->json; // the toast as first shown, with the reason under it (never stacked up)
    json[u"body"_s] = json[u"body"_s].toString() + u"\n\n"_s + why;
    m_hub->showExternal(id, json);
}

quint32 ControllerFeed::show(const Item &item, quint32 replaces)
{
    const quint32 id = replaces && m_hub->isLive(replaces) ? replaces : m_nextId++;
    Item it = item;
    it.json[u"id"_s] = qint64(id);
    it.json[u"location"_s] = location();
    it.json[u"expire_ms"_s] = -1;
    m_items.insert(id, it);
    m_hub->showExternal(id, it.json);
    return id;
}

QString ControllerFeed::location() const { return tr("taOS controller"); }

void ControllerFeed::setStreaming(bool on)
{
    if (on != m_streaming) {
        m_streaming = on;
        Q_EMIT streamingChanged(on);
    }
}

void ControllerFeed::setChatting(bool on)
{
    if (on != m_chatting) {
        m_chatting = on;
        Q_EMIT chattingChanged(on);
    }
}

} // namespace Taos::Notifyd
