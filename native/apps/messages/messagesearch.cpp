// SPDX-License-Identifier: AGPL-3.0-or-later
// Messages S3: in-conversation search (GET /api/chat/search?q=&channel_id=),
// jump-to-message with older-page loading, and highlight state.
#include "chatengine.h"

#include <QDateTime>
#include <QUrl>

using namespace Qt::StringLiterals;

namespace Taos::Messages {

namespace {
QString formatHitTime(double epochSec)
{
    if (epochSec <= 0)
        return {};
    const QDateTime dt = QDateTime::fromSecsSinceEpoch(qint64(epochSec)).toLocalTime();
    const QDate today = QDate::currentDate();
    if (dt.date() == today)
        return dt.toString(u"HH:mm"_s);
    if (dt.date().year() == today.year())
        return dt.toString(u"d MMM, HH:mm"_s);
    return dt.toString(u"d MMM yyyy"_s);
}
} // namespace

void ChatEngine::setSearchOpen(bool open)
{
    if (open)
        openSearch();
    else
        closeSearch();
}

void ChatEngine::openSearch()
{
    if (m_selected.isEmpty())
        return;
    if (m_pendingJumpId.isEmpty() && !m_jumpNotice.isEmpty()) {
        m_jumpNoticeTimer.stop();
        m_jumpNotice.clear();
        Q_EMIT highlightedMessageChanged();
    }
    if (m_searchOpen)
        return;
    m_searchOpen = true;
    Q_EMIT searchChanged();
}

void ChatEngine::closeSearch()
{
    const bool hadJump = !m_pendingJumpId.isEmpty() || !m_jumpNotice.isEmpty();
    if (hadJump) {
        m_jumpNoticeTimer.stop();
        m_pendingJumpId.clear();
        m_pendingJumpChannel.clear();
        m_jumpNotice.clear();
        Q_EMIT highlightedMessageChanged();
    }
    if (!m_searchOpen && m_searchQuery.isEmpty() && m_searchResults.isEmpty()
        && m_searchError.isEmpty() && !m_searchLoading)
        return;
    m_searchOpen = false;
    m_searchQuery.clear();
    m_searchLoading = false;
    m_searchError.clear();
    m_searchResults.clear();
    ++m_searchSeq;
    Q_EMIT searchChanged();
}

void ChatEngine::setSearchQuery(const QString &query)
{
    runSearch(query);
}

void ChatEngine::runSearch(const QString &query)
{
    const QString trimmed = query.trimmed();
    m_searchQuery = query;
    ++m_searchSeq;
    if (!m_pendingJumpId.isEmpty() || !m_jumpNotice.isEmpty()) {
        m_pendingJumpId.clear();
        m_pendingJumpChannel.clear();
        m_jumpNotice.clear();
        Q_EMIT highlightedMessageChanged();
    }
    if (m_selected.isEmpty() || trimmed.size() < 2) {
        m_searchLoading = false;
        m_searchError.clear();
        m_searchResults.clear();
        Q_EMIT searchChanged();
        return;
    }

    m_searchLoading = true;
    m_searchError.clear();
    Q_EMIT searchChanged();

    const int openSeq = m_openSeq;
    const int searchSeq = m_searchSeq;
    const QString channel = m_selected;

    const QJsonObject queryObj{
        {u"q"_s, trimmed},
        {u"channel_id"_s, channel},
        {u"limit"_s, u"50"_s},
    };

    client()->http(u"GET"_s, u"/api/chat/search"_s, queryObj)->then(this, [this, openSeq, searchSeq, channel](const Taos::Result &r) {
        if (openSeq != m_openSeq || searchSeq != m_searchSeq || channel != m_selected)
            return;
        m_searchLoading = false;
        if (!r.ok()) {
            m_searchResults.clear();
            m_searchError = r.error.userMessage();
            Q_EMIT searchChanged();
            return;
        }
        QVariantList hits;
        const QJsonArray arr = r.value.toObject().value(u"results"_s).toArray();
        for (const QJsonValue &v : arr) {
            const QJsonObject o = v.toObject();
            const QString id = o.value(u"id"_s).toString();
            if (id.isEmpty())
                continue;
            const QString authorId = o.value(u"author_id"_s).toString(
                o.value(u"sender_id"_s).toString());
            const QString authorType = o.value(u"author_type"_s).toString();
            QString author = o.value(u"sender_name"_s).toString(
                o.value(u"author_name"_s).toString(o.value(u"author"_s).toString()));
            if (author.isEmpty()) {
                if (!m_userId.isEmpty() && authorId == m_userId)
                    author = u"You"_s;
                else if (authorType == u"agent"_s && !authorId.isEmpty())
                    author = agentDisplayName(authorId);
                else
                    author = authorId;
            }
            if (author.isEmpty())
                author = u"Unknown"_s;
            const double ts = o.value(u"created_at"_s).toDouble();
            hits.append(QVariantMap{
                {u"id"_s, id},
                {u"channelId"_s, o.value(u"channel_id"_s).toString(channel)},
                {u"author"_s, author},
                {u"preview"_s, plainPreview(o.value(u"content"_s).toString())},
                {u"createdAt"_s, ts},
                {u"timeText"_s, formatHitTime(ts)},
            });
        }
        m_searchResults = hits;
        m_searchError.clear();
        Q_EMIT searchChanged();
    });
}

void ChatEngine::jumpToMessage(const QString &messageId)
{
    if (messageId.isEmpty() || m_selected.isEmpty())
        return;
    const int row = m_messageModel.indexOfId(messageId);
    if (row >= 0) {
        m_pendingJumpId.clear();
        m_pendingJumpChannel.clear();
        m_jumpNotice.clear();
        m_highlightedMessageId = messageId;
        m_highlightTimer.start();
        Q_EMIT highlightedMessageChanged();
        Q_EMIT jumpRequested(row);
        return;
    }
    if (m_pageShown && !m_hasOlder) {
        m_pendingJumpId.clear();
        m_pendingJumpChannel.clear();
        m_jumpNotice = tr("Could not reach this message");
        m_jumpNoticeTimer.start();
        Q_EMIT highlightedMessageChanged();
        return;
    }
    m_jumpNoticeTimer.stop();
    m_pendingJumpId = messageId;
    m_pendingJumpChannel = m_selected;
    m_jumpNotice = tr("Loading older messages...");
    Q_EMIT highlightedMessageChanged();
    if (m_pageShown && m_hasOlder && !m_loadingOlder)
        loadOlder();
}

void ChatEngine::resolvePendingJump(bool loadOk)
{
    if (m_pendingJumpId.isEmpty() || m_selected.isEmpty())
        return;
    if (!m_pendingJumpChannel.isEmpty() && m_pendingJumpChannel != m_selected) {
        m_pendingJumpId.clear();
        m_pendingJumpChannel.clear();
        m_jumpNotice.clear();
        Q_EMIT highlightedMessageChanged();
        return;
    }
    const int row = m_messageModel.indexOfId(m_pendingJumpId);
    if (row >= 0) {
        const QString target = m_pendingJumpId;
        m_pendingJumpId.clear();
        m_pendingJumpChannel.clear();
        m_jumpNotice.clear();
        m_highlightedMessageId = target;
        m_highlightTimer.start();
        Q_EMIT highlightedMessageChanged();
        Q_EMIT jumpRequested(row);
        return;
    }
    if (loadOk && m_hasOlder && !m_loadingOlder) {
        m_pendingJumpChannel = m_selected;
        m_jumpNotice = tr("Loading older messages...");
        Q_EMIT highlightedMessageChanged();
        loadOlder();
        return;
    }
    m_pendingJumpId.clear();
    m_pendingJumpChannel.clear();
    m_jumpNotice = tr("Could not reach this message");
    m_jumpNoticeTimer.start();
    Q_EMIT highlightedMessageChanged();
}

void ChatEngine::clearHighlight()
{
    if (m_highlightedMessageId.isEmpty())
        return;
    m_highlightTimer.stop();
    m_highlightedMessageId.clear();
    Q_EMIT highlightedMessageChanged();
}

void ChatEngine::resetSearchState(bool keepPendingJump)
{
    const bool searchDirty = m_searchOpen || !m_searchQuery.isEmpty()
                             || m_searchLoading || !m_searchError.isEmpty()
                             || !m_searchResults.isEmpty();
    m_searchOpen = false;
    m_searchQuery.clear();
    m_searchLoading = false;
    m_searchError.clear();
    m_searchResults.clear();
    ++m_searchSeq;
    if (searchDirty)
        Q_EMIT searchChanged();

    const bool hlDirty = !m_highlightedMessageId.isEmpty()
                         || (!keepPendingJump && (!m_pendingJumpId.isEmpty() || !m_jumpNotice.isEmpty()));
    m_highlightTimer.stop();
    m_highlightedMessageId.clear();
    if (!keepPendingJump) {
        m_pendingJumpId.clear();
        m_pendingJumpChannel.clear();
        m_jumpNotice.clear();
    }
    if (hlDirty)
        Q_EMIT highlightedMessageChanged();
}

} // namespace Taos::Messages
