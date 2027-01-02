// SPDX-License-Identifier: AGPL-3.0-or-later
// Messages S4: receipts (newest own only, active guard, post-OK dedup), directory
// machine subtitle (never host IP), pins error/retry, unpin by ID, and author names.
#include "chatengine.h"

#include <QDateTime>
#include <QJsonArray>
#include <QJsonObject>

using namespace Qt::StringLiterals;

namespace Taos::Messages {

namespace {
QString channelApiPath(const QString &channelId)
{
    return u"/api/chat/channels/"_s + QString::fromLatin1(QUrl::toPercentEncoding(channelId));
}

QString messageApiPath(const QString &messageId)
{
    return u"/api/chat/messages/"_s + QString::fromLatin1(QUrl::toPercentEncoding(messageId));
}

double receiptTimeSeconds(const QJsonValue &v)
{
    if (v.isDouble() && v.toDouble() > 0)
        return v.toDouble();
    if (v.isString()) {
        const QDateTime dt = QDateTime::fromString(v.toString(), Qt::ISODateWithMs);
        if (dt.isValid())
            return double(dt.toMSecsSinceEpoch()) / 1000.0;
        const QDateTime dt2 = QDateTime::fromString(v.toString(), Qt::ISODate);
        if (dt2.isValid())
            return double(dt2.toMSecsSinceEpoch()) / 1000.0;
    }
    return 0;
}

std::pair<QString, double> receiptFromObject(const QJsonObject &o)
{
    const double seenAt = receiptTimeSeconds(o.value(u"seen_at"_s));
    if (seenAt > 0)
        return {u"seen"_s, seenAt};
    const double delivAt = receiptTimeSeconds(o.value(u"delivered_at"_s));
    if (delivAt > 0)
        return {u"delivered"_s, delivAt};
    return {{}, 0};
}
} // namespace

void ChatEngine::fetchAgentDirectory()
{
    if (!client())
        return;
    client()->http(u"GET"_s, u"/api/agents/directory"_s)->then(this, [this](const Taos::Result &r) {
        if (!r.ok())
            return; // Older 404 controllers: show only model in header.
        QHash<QString, QString> machines;
        const QJsonArray arr = r.value.toObject().value(u"agents"_s).toArray();
        for (const QJsonValue &v : arr) {
            const QJsonObject o = v.toObject();
            const QString name = o.value(u"name"_s).toString();
            const QString mach = o.value(u"machine"_s).toString().trimmed();
            if (!name.isEmpty() && !mach.isEmpty())
                machines.insert(name, mach);
        }
        if (machines == m_agentMachines)
            return;
        m_agentMachines = machines;
        for (AgentInfo &a : m_agents)
            a.machine = m_agentMachines.value(a.name);
        Q_EMIT selectedInfoChanged();
    });
}

QString ChatEngine::selectedSubtitle() const
{
    if (selectedIsAgent()) {
        const QString slug = selectedAgent();
        for (const AgentInfo &a : m_agents) {
            if (a.name == slug) {
                QStringList parts;
                if (!a.model.isEmpty())
                    parts << a.model;
                const QString mach = m_agentMachines.value(slug, a.machine);
                if (!mach.isEmpty())
                    parts << mach;
                return parts.join(u" \u00b7 "_s);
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

void ChatEngine::handleReceiptFrame(const QJsonObject &f)
{
    const QString msgId = f.value(u"message_id"_s).toString();
    if (msgId.isEmpty())
        return;
    const QString readerType = f.value(u"reader_type"_s).toString();
    const QString agentId = f.value(u"agent_id"_s).toString();
    if (readerType == u"user"_s && !m_userId.isEmpty() && agentId == m_userId)
        return;
    const auto [state, at] = receiptFromObject(f);
    if (!state.isEmpty())
        m_messageModel.setReceipt(msgId, state, at);
}

void ChatEngine::fetchReceipts(const QString &channelId)
{
    if (channelId.isEmpty() || channelId != m_selected || !client())
        return;
    const int row = m_messageModel.latestOwnRow();
    if (row < 0)
        return;
    const Msg &m = m_messageModel.msgs().at(row);
    if (m.receipt == u"seen"_s)
        return;
    if (m.receipt.isEmpty())
        m_messageModel.setReceipt(m.id, u"sent"_s);
    const int seq = m_openSeq;
    const QString msgId = m.id;
    client()->http(u"GET"_s, messageApiPath(msgId) + u"/receipts"_s)
        ->then(this, [this, seq, msgId](const Taos::Result &r) {
            if (seq != m_openSeq || !r.ok())
                return;
            QString best;
            double bestAt = 0;
            const QJsonArray arr = r.value.toObject().value(u"receipts"_s).toArray();
            for (const QJsonValue &v : arr) {
                const QJsonObject o = v.toObject();
                if (o.value(u"reader_type"_s).toString() == u"user"_s && !m_userId.isEmpty()
                    && o.value(u"agent_id"_s).toString() == m_userId)
                    continue;
                const auto [st, at] = receiptFromObject(o);
                if (st == u"seen"_s) {
                    best = u"seen"_s;
                    bestAt = at;
                    break;
                }
                if (st == u"delivered"_s) {
                    best = u"delivered"_s;
                    if (at > bestAt)
                        bestAt = at;
                }
            }
            if (!best.isEmpty())
                m_messageModel.setReceipt(msgId, best, bestAt);
        });
}

void ChatEngine::markLatestIncomingSeen()
{
    if (!m_active || m_selected.isEmpty() || !client())
        return;
    const auto &msgs = m_messageModel.msgs();
    for (int i = int(msgs.size()) - 1; i >= 0; --i) {
        const Msg &m = msgs[i];
        if (m.own || m.deleted || m.id.isEmpty() || !m.localId.isEmpty())
            continue;
        if (m_receiptSeenSent.contains(m.id) || m_receiptSeenInFlight.contains(m.id))
            return;
        const QString msgId = m.id;
        m_receiptSeenInFlight.insert(msgId);
        client()->http(u"PATCH"_s, u"/api/chat/receipts"_s, {}, QJsonObject{{u"message_id"_s, msgId}})
            ->then(this, [this, msgId](const Taos::Result &r) {
                m_receiptSeenInFlight.remove(msgId);
                if (r.ok())
                    m_receiptSeenSent.insert(msgId);
            });
        return;
    }
}

void ChatEngine::loadChannelPins(const QString &channelId)
{
    if (channelId.isEmpty() || !client())
        return;
    const int seq = m_openSeq;
    m_pinsLoading = true;
    m_pinsError.clear();
    Q_EMIT channelPinsChanged();
    client()->http(u"GET"_s, channelApiPath(channelId) + u"/pins"_s)
        ->then(this, [this, seq](const Taos::Result &r) {
            if (seq != m_openSeq)
                return;
            m_pinsLoading = false;
            if (!r.ok()) {
                m_pinsError = r.error.userMessage().isEmpty()
                    ? tr("Could not load pinned messages.") : r.error.userMessage();
                Q_EMIT channelPinsChanged();
                return;
            }
            m_pinsError.clear();
            QVariantList out;
            const QJsonArray pins = r.value.toObject().value(u"pins"_s).toArray();
            for (const QJsonValue &v : pins) {
                const QJsonObject o = v.toObject();
                const QString id = o.value(u"message_id"_s).toString(o.value(u"id"_s).toString());
                const QString author = o.value(u"author_id"_s).toString(o.value(u"author"_s).toString());
                const QString content = o.value(u"content"_s).toString();
                if (id.isEmpty())
                    continue;
                QString authorName = u"Unknown"_s;
                if (!author.isEmpty()) {
                    if ((!m_userId.isEmpty() && author == m_userId) || author == u"user"_s)
                        authorName = u"You"_s;
                    else
                        authorName = agentDisplayName(author);
                }
                out << QVariantMap{
                    {u"id"_s, id},
                    {u"authorId"_s, author},
                    {u"authorName"_s, authorName},
                    {u"content"_s, content},
                    {u"createdAt"_s, o.value(u"created_at"_s).toDouble()},
                };
            }
            m_channelPins = out;
            Q_EMIT channelPinsChanged();
        });
}

void ChatEngine::unpinById(const QString &channelId, const QString &messageId)
{
    if (channelId.isEmpty() || messageId.isEmpty() || !client())
        return;
    const int seq = m_openSeq;
    client()->http(u"DELETE"_s, messageApiPath(messageId) + u"/pin"_s)
        ->then(this, [this, seq, channelId, messageId](const Taos::Result &r) {
            if (seq != m_openSeq)
                return;
            if (!r.ok()) {
                m_pinsError = r.error.userMessage().isEmpty()
                    ? tr("Could not unpin message.") : r.error.userMessage();
                Q_EMIT channelPinsChanged();
                return;
            }
            m_messageModel.setPinned(messageId, false);
            loadChannelPins(channelId);
        });
}

} // namespace Taos::Messages
