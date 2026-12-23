// SPDX-License-Identifier: AGPL-3.0-or-later
// The chat half of the controller feed: /ws/chat ticks to DM toasts with an inline reply.
#include "controllerfeed.h"

#include <QDateTime>
#include <QJsonArray>
#include <QJsonDocument>
#include <QUrl>

#include "controllerhttp.h"
#include "presenter.h"
#include "wsclient.h"

using namespace Qt::StringLiterals;

namespace Taos::Notifyd {

namespace {
QString seg(const QString &s) { return QString::fromLatin1(QUrl::toPercentEncoding(s)); }
QString cut(const QString &s, int n) { return s.size() > n ? s.left(n - 1) + QChar(0x2026) : s; }
bool ok(int status) { return status >= 200 && status < 300; }

// Whether the person takes part: a member, or the recorded owner. An install without ids has the one "user" member.
bool takesPart(const QJsonObject &channel, const QString &person)
{
    const QJsonArray members = channel[u"members"_s].toArray();
    if (person.isEmpty())
        return members.contains(u"user"_s);
    return members.contains(person) || channel[u"settings"_s][u"owner_user_id"_s].toString() == person;
}
} // namespace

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
    // The headers the native client (taos-client) opens it with: the session, its User-Agent, and the origin.
    QUrl origin(c.baseUrl);
    origin.setPath(QString());
    m_ws->open(url, {{"Cookie", "taos_session=" + c.session.toUtf8()}, {"User-Agent", c.userAgent.toUtf8()},
                     {"Origin", origin.toString(QUrl::RemoveQuery | QUrl::RemoveFragment | QUrl::StripTrailingSlash).toUtf8()}});
}

void ControllerFeed::refreshChannels(const std::function<void()> &then)
{
    m_http->get(u"/api/chat/channels"_s, guarded([this, then](int status, const QByteArray &body) {
        if (ok(status)) {
            m_channels.clear();
            const QJsonDocument d = QJsonDocument::fromJson(body);
            const QJsonArray list = d.isArray() ? d.array() : d.object()[u"channels"_s].toArray();
            for (const QJsonValue &ch : list)
                m_channels.insert(ch[u"id"_s].toString(), ch.toObject());
        }
        then();
    }));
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
    if (!m_person) {
        withPerson([this, channelId, mention] { onTick(channelId, mention, false); });
        return;
    }
    const QJsonObject ch = m_channels.value(channelId);
    // A direct conversation of the person's with an agent; not agents talking among themselves.
    if (ch[u"type"_s].toString() != u"dm"_s || ch[u"settings"_s].toObject()[u"kind"_s].toString() == u"a2a"_s)
        return;
    if (!takesPart(ch, *m_person))
        return; // nothing of it is asked for
    // The person's own setting for this conversation: muted shows nothing, mentions only an @-mention of them.
    m_http->get(u"/api/chat/channels/"_s + seg(channelId) + u"/notification-level"_s, guarded([this, channelId, mention](int status, const QByteArray &body) {
        const QString level = ok(status) ? QJsonDocument::fromJson(body).object()[u"level"_s].toString() : u"all"_s;
        if (level == u"muted"_s || (level == u"mentions"_s && !mention))
            return;
        fetchNewest(channelId);
    }));
}

void ControllerFeed::fetchNewest(const QString &channelId)
{
    m_http->get(u"/api/chat/channels/"_s + seg(channelId) + u"/messages?limit=1"_s, guarded([this, channelId](int status, const QByteArray &body) {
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
    }));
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

} // namespace Taos::Notifyd
