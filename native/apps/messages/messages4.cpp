// SPDX-License-Identifier: AGPL-3.0-or-later
// Messages S4: receipts, live agent activity timing, header metadata (model + machine),
// and pinned messages sheet loader.
#include "chatengine.h"

#include <QDateTime>
#include <QJsonArray>
#include <QJsonObject>

using namespace Qt::StringLiterals;

namespace Taos::Messages {

namespace {
constexpr int kMaxReceiptBatch = 10;

QString channelApiPath(const QString &channelId)
{
    return u"/api/chat/channels/"_s + QString::fromLatin1(QUrl::toPercentEncoding(channelId));
}

QString messageApiPath(const QString &messageId)
{
    return u"/api/chat/messages/"_s + QString::fromLatin1(QUrl::toPercentEncoding(messageId));
}

QString nicePhaseLabel(const QString &phase)
{
    const QString p = phase.trimmed().toLower();
    if (p == u"tool"_s || p == u"tool_call"_s) return u"Using a tool"_s;
    if (p == u"reading"_s) return u"Reading"_s;
    if (p == u"writing"_s) return u"Writing"_s;
    if (p == u"searching"_s) return u"Searching"_s;
    if (p == u"planning"_s) return u"Planning"_s;
    if (p.isEmpty() || p == u"thinking"_s) return u"Thinking"_s;
    return phase.left(1).toUpper() + phase.mid(1);
}

QString receiptStateFromObject(const QJsonObject &o)
{
    const auto hasValue = [](const QJsonValue &v) {
        if (v.isNull() || v.isUndefined()) return false;
        if (v.isString()) return !v.toString().isEmpty();
        if (v.isDouble()) return v.toDouble() > 0;
        return false;
    };
    if (hasValue(o.value(u"seen_at"_s))) return u"seen"_s;
    if (hasValue(o.value(u"delivered_at"_s))) return u"delivered"_s;
    return {};
}
} // namespace

QString ChatEngine::selectedSubtitle() const
{
    if (selectedIsAgent()) {
        const QString slug = selectedAgent();
        for (const AgentInfo &a : m_agents) {
            if (a.name == slug) {
                QStringList parts;
                if (!a.model.isEmpty()) parts << a.model;
                if (!a.machine.isEmpty()) parts << a.machine;
                return parts.join(u", "_s);
            }
        }
    }
    return selectedTopic();
}

QString ChatEngine::selectedNotificationLevel() const
{
    if (m_selected.isEmpty())
        return u"all"_s;
    const QString lvl = m_levels.value(m_selected);
    return lvl.isEmpty() ? u"all"_s : lvl;
}

void ChatEngine::setWorkState(bool working, const QString &phase)
{
    const QString nextPhase = working ? nicePhaseLabel(phase) : QString();
    const qint64 nextStarted = working ? (m_workStartedMs > 0 ? m_workStartedMs : QDateTime::currentMSecsSinceEpoch()) : 0;
    if (working == m_agentWorking && nextPhase == m_workPhaseText && nextStarted == m_workStartedMs)
        return;
    m_agentWorking = working;
    m_workPhaseText = nextPhase;
    m_workStartedMs = nextStarted;
    Q_EMIT workChanged();
}

void ChatEngine::handleReceiptFrame(const QJsonObject &f)
{
    const QString msgId = f.value(u"message_id"_s).toString();
    if (msgId.isEmpty())
        return;
    const QString readerType = f.value(u"reader_type"_s).toString();
    const QString agentId = f.value(u"agent_id"_s).toString();
    if (readerType == u"user"_s && !m_userId.isEmpty() && agentId == m_userId)
        return;
    const QString state = receiptStateFromObject(f);
    if (!state.isEmpty())
        m_messageModel.setReceipt(msgId, state);
}

void ChatEngine::fetchReceipts(const QString &channelId)
{
    if (channelId.isEmpty() || channelId != m_selected || !client())
        return;
    const int seq = m_openSeq;
    const auto &msgs = m_messageModel.msgs();
    int count = 0;
    for (int i = int(msgs.size()) - 1; i >= 0 && count < kMaxReceiptBatch; --i) {
        const Msg &m = msgs[i];
        if (!m.own || m.deleted || m.id.isEmpty() || !m.localId.isEmpty() || m.receipt == u"seen"_s)
            continue;
        if (m.receipt.isEmpty())
            m_messageModel.setReceipt(m.id, u"sent"_s);
        const QString msgId = m.id;
        ++count;
        client()->http(u"GET"_s, messageApiPath(msgId) + u"/receipts"_s)
            ->then(this, [this, seq, msgId](const Taos::Result &r) {
                if (seq != m_openSeq || !r.ok())
                    return;
                QString best;
                const QJsonArray arr = r.value.toObject().value(u"receipts"_s).toArray();
                for (const QJsonValue &v : arr) {
                    const QJsonObject o = v.toObject();
                    if (o.value(u"reader_type"_s).toString() == u"user"_s && !m_userId.isEmpty()
                        && o.value(u"agent_id"_s).toString() == m_userId)
                        continue;
                    const QString st = receiptStateFromObject(o);
                    if (st == u"seen"_s) { best = u"seen"_s; break; }
                    if (st == u"delivered"_s) best = u"delivered"_s;
                }
                if (!best.isEmpty())
                    m_messageModel.setReceipt(msgId, best);
            });
    }
}

void ChatEngine::markLatestIncomingSeen()
{
    if (m_selected.isEmpty() || !client())
        return;
    const auto &msgs = m_messageModel.msgs();
    for (int i = int(msgs.size()) - 1; i >= 0; --i) {
        const Msg &m = msgs[i];
        if (m.own || m.deleted || m.id.isEmpty() || !m.localId.isEmpty())
            continue;
        if (m_receiptSeenSent.contains(m.id))
            return;
        m_receiptSeenSent.insert(m.id);
        client()->http(u"PATCH"_s, u"/api/chat/receipts"_s, {}, QJsonObject{{u"message_id"_s, m.id}});
        return;
    }
}

void ChatEngine::loadChannelPins(const QString &channelId)
{
    if (channelId.isEmpty() || !client())
        return;
    const int seq = m_openSeq;
    m_pinsLoading = true;
    Q_EMIT channelPinsChanged();
    client()->http(u"GET"_s, channelApiPath(channelId) + u"/pins"_s)
        ->then(this, [this, seq](const Taos::Result &r) {
            if (seq != m_openSeq)
                return;
            m_pinsLoading = false;
            QVariantList out;
            if (r.ok()) {
                const QJsonArray pins = r.value.toObject().value(u"pins"_s).toArray();
                for (const QJsonValue &v : pins) {
                    const QJsonObject o = v.toObject();
                    const QString id = o.value(u"message_id"_s).toString(o.value(u"id"_s).toString());
                    const QString author = o.value(u"author_id"_s).toString(o.value(u"author"_s).toString());
                    const QString content = o.value(u"content"_s).toString();
                    if (id.isEmpty())
                        continue;
                    out << QVariantMap{
                        {u"id"_s, id},
                        {u"authorId"_s, author},
                        {u"authorName"_s, author.isEmpty() ? u"Unknown"_s : agentDisplayName(author)},
                        {u"content"_s, content},
                        {u"createdAt"_s, o.value(u"created_at"_s).toDouble()},
                    };
                }
            }
            m_channelPins = out;
            Q_EMIT channelPinsChanged();
        });
}

} // namespace Taos::Messages
