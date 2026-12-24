// SPDX-License-Identifier: AGPL-3.0-or-later
#include "controllerfeed.h"

#include <QDateTime>
#include <QJsonArray>
#include <QJsonDocument>
#include <QUrl>

#include "applaunch.h"
#include "approvalkeys.h"
#include "decisionstarget.h"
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
    return Taos::approvesKey(value) ? u"primary"_s : Taos::refusesKey(value) ? u"danger"_s : QString();
}
// The longest text a toast is given. A decision whose question does not fit in it whole gets no buttons.
constexpr int kToastBody = 600;
// The bell row's message carries only the start of the question ("<who> needs a decision: <first 120>"), with no mark
// of the cut: what comes before the question, then the question whole.
QString wholeQuestion(const QString &message, const QString &question)
{
    const int at = int(message.indexOf(question.left(40)));
    return at > 0 ? message.left(at) + question : question;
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
        if (sessionChanged())
            return; // a retry read a newer file before the watcher did: connect again as that change says
        // What is news: on the first connection, what happens from now on; after a lost one, what happened since
        // it was lost (missed while away, shown now). Both on the controller's clock, which stamps the events.
        const double offset = serverNow > 0 ? serverNow - nowS() : 0;
        m_newsSince = (m_lostAt > 0 ? qMax(m_lostAt, nowS() - kMaxGapS) : nowS()) + offset - kReplaySlackS;
        setStreaming(true);
        withPerson([] {});
    });
    connect(m_sse.get(), &SseStream::closed, this, [this] {
        if (m_streaming)
            m_lostAt = nowS();
        setStreaming(false);
    });
    connect(m_sse.get(), &SseStream::frame, this, &ControllerFeed::onFrame);
    connect(m_hub, &PresenterHub::externalAction, this, &ControllerFeed::onAction);
    connect(m_hub, &PresenterHub::externalReply, this, &ControllerFeed::onReply);
    connect(m_hub, &PresenterHub::hidden, this, [this](quint32 id, quint32) {
        if (!m_pending.contains(id))
            forget(id);
    });
    m_ws = std::make_unique<WsClient>();
    connect(m_ws.get(), &WsClient::opened, this, [this] {
        if (sessionChanged())
            return;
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
        if (!sessionChanged())
            onChat(QJsonDocument::fromJson(text.toUtf8()).object());
    });
    watchSession();
    m_session = m_http->credentials();
    if (!m_session.valid())
        m_session = {};
    connectAll();
}

void ControllerFeed::forget(quint32 id)
{
    const Item it = m_items.take(id);
    if (!it.channelId.isEmpty() && m_byChannel.value(it.channelId) == id)
        m_byChannel.remove(it.channelId);
    if (!it.decisionId.isEmpty() && m_byDecision.value(it.decisionId) == id)
        m_byDecision.remove(it.decisionId);
}

// ---- the event stream -----------------------------------------------------------------------------------------

void ControllerFeed::onFrame(const QJsonObject &frame)
{
    if (sessionChanged() || frame[u"type"_s].toString() != u"notification.added"_s)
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
        {u"body"_s, cut(row[u"message"_s].toString(), kToastBody)},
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
        QVariantMap target;
        Item item{Item::Plain, {}, {}, json, {}};
        // A row that is answered in Decisions (a pairing request, an access request) opens it there, not the list.
        if (taos::decisionsTarget(source, data, &target)) {
            item.kind = Item::OpenOnly;
            item.openArgs = taos::decisionsArgs(target);
            item.json[u"app"_s] = u"Decisions"_s;
            item.json[u"desktop_entry"_s] = u"my.taos.decisions"_s;
        } else {
            item.json[u"desktop_entry"_s] = u"my.taos.notifications"_s;
        }
        show(item);
        return;
    }
    json[u"app"_s] = u"Decisions"_s;
    json[u"app_key"_s] = u"decisions"_s;
    json[u"desktop_entry"_s] = u"my.taos.decisions"_s;
    // Only a decision that is still pending, of a kind a toast may answer, gets buttons; it is read first.
    const QString message = row[u"message"_s].toString();
    m_http->get(u"/api/decisions/"_s + seg(decisionId),
                guarded([this, json, data, decisionId, message](int status, const QByteArray &body) {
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
                // Nobody may approve what they cannot read: the toast gets the whole question or no buttons.
                const QString question = d[u"question"_s].toString();
                const QString whole = question.isEmpty() ? message : wholeQuestion(message, question);
                item.json[u"body"_s] = cut(whole, kToastBody);
                if (whole.size() <= kToastBody) {
                    item.kind = Item::Decision;
                    item.json[u"actions"_s] = buttons;
                    item.json[u"inline_reply"_s] = true;
                    item.json[u"reply_placeholder"_s] = tr("Add a note");
                }
            }
        }
        // Every path that shows it comes here, buttons or not (not readable now, offline or an error: no buttons, a
        // click opens the Decisions app). One decision is one toast: a second row replaces the first.
        m_byDecision.insert(decisionId, show(item, m_byDecision.value(decisionId)));
    }));
}

// ---- answers --------------------------------------------------------------------------------------------------

void ControllerFeed::launch(const Item &item)
{
    switch (item.kind) {
    case Item::Decision:
    case Item::OpenOnly:
        m_o.launcher(u"taos-decisions"_s,
                     item.decisionId.isEmpty() ? item.openArgs : taos::decisionsArgs({{u"item"_s, item.decisionId}}));
        break;
    case Item::Dm: m_o.launcher(u"taos-messages"_s, {u"--channel"_s, item.channelId}); break;
    case Item::Plain: m_o.launcher(u"taos-notifications"_s, {}); break;
    }
}

void ControllerFeed::onAction(quint32 id, const QString &key)
{
    sessionChanged(); // an answer only goes out for the person the toast was shown to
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
    if (m_verifying) {
        failed(id, tr("Your sign-in changed. Try again."));
        return;
    }
    m_pending.insert(id);
    m_http->postJson(u"/api/decisions/"_s + seg(it->decisionId) + u"/answer"_s, {{u"value"_s, key}},
                     [this, id](int status, const QByteArray &body) {
        sessionChanged(); // of another account by now: the item is gone and neither call shows anything
        m_pending.remove(id);
        if (ok(status))
            done(id);
        else
            failed(id, tr("Could not send your answer (%1). Try again, or open Decisions.").arg(ControllerHttp::reason(status, body)));
    });
}

void ControllerFeed::onReply(quint32 id, const QString &text)
{
    sessionChanged();
    const auto it = m_items.constFind(id);
    if (it == m_items.constEnd())
        return;
    if (it->kind == Item::Dm) {
        if (m_verifying) {
            failed(id, tr("Your sign-in changed. Try again."));
            return;
        }
        const QJsonObject msg{{u"channel_id"_s, it->channelId}, {u"author_id"_s, u"user"_s}, {u"author_type"_s, u"user"_s},
                              {u"content"_s, text}, {u"content_type"_s, u"text"_s}};
        m_pending.insert(id);
        m_http->postJson(u"/api/chat/messages"_s, msg, [this, id](int status, const QByteArray &body) {
            sessionChanged();
            m_pending.remove(id);
            if (ok(status))
                done(id);
            else
                failed(id, tr("Could not send your reply (%1). Try again, or open Messages.").arg(ControllerHttp::reason(status, body)));
        });
        return;
    }
    if (it->kind != Item::Decision)
        return;
    if (m_verifying) {
        failed(id, tr("Your sign-in changed. Try again."));
        return;
    }
    const QJsonObject reply = QJsonDocument::fromJson(text.toUtf8()).object();
    const QString value = reply[u"value"_s].toString();
    const QString note = reply[u"note"_s].toString().trimmed();
    if (value.isEmpty())
        return; // text alone is never taken as a yes
    bool offered = false;
    for (const QJsonValue &a : it->json[u"actions"_s].toArray())
        if (a[u"key"_s].toString() == value) { offered = true; break; }
    if (!offered)
        return;
    QJsonObject payload{{u"value"_s, value}};
    if (!note.isEmpty())
        payload[u"note"_s] = note;
    m_pending.insert(id);
    m_http->postJson(u"/api/decisions/"_s + seg(it->decisionId) + u"/answer"_s, payload,
                     [this, id](int status, const QByteArray &body) {
        sessionChanged();
        m_pending.remove(id);
        if (ok(status))
            done(id);
        else
            failed(id, tr("Could not send your answer (%1). Try again, or open Decisions.").arg(ControllerHttp::reason(status, body)));
    });
}

void ControllerFeed::done(quint32 id)
{
    if (m_hub->isLive(id))
        m_hub->closeExternal(id, 2); // hidden() forgets it
    else
        forget(id);                  // dismissed while the answer was on its way
}

void ControllerFeed::failed(quint32 id, const QString &why)
{
    if (m_verifying) { // shown once it is known to be the same person, dropped otherwise
        m_held.append({id, why});
        return;
    }
    const auto it = m_items.constFind(id);
    if (it == m_items.constEnd())
        return;
    QJsonObject json = it->json; // the toast as first shown, with the reason under it (never stacked up)
    json[u"body"_s] = json[u"body"_s].toString() + u"\n\n"_s + why;
    json[u"error"_s] = why;
    m_hub->showExternal(id, json);
}

quint32 ControllerFeed::show(const Item &item, quint32 replaces)
{
    const quint32 id = replaces && m_hub->isLive(replaces) ? replaces : m_nextId++;
    Item it = item;
    it.json[u"id"_s] = qint64(id);
    it.json[u"location"_s] = location();
    it.json[u"expire_ms"_s] = -1;
    it.json[u"awaits_answer"_s] = true; // taos-toasts keeps it quiet, its clock stopped, until it is closed or back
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
