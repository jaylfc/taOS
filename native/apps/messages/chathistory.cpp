// SPDX-License-Identifier: AGPL-3.0-or-later
// ChatEngine: loading a conversation's messages and paging back through its history.
#include "chatengine.h"

#include <QJsonArray>
#include <QJsonObject>
#include <QSet>

using namespace Qt::StringLiterals;

namespace Taos::Messages {

void ChatEngine::fetchMessages()
{
    const int seq = m_openSeq;
    const int fetch = ++m_fetchSeq;
    const QString id = m_selected;
    m_messagesLoading = true;
    m_arrived.clear(); // what came before this request is in its answer
    m_changes.clear();
    m_messagesError.clear();
    Q_EMIT messagesStateChanged();
    client()->call(u"chat.messages"_s, {{u"channel_id"_s, id}, {u"limit"_s, 50}})
        ->then(this, [this, seq, fetch, id](const Taos::Result &r) {
            if (seq != m_openSeq || fetch != m_fetchSeq)
                return;
            m_messagesLoading = false;
            if (!r.ok()) {
                m_messagesError = r.error.userMessage();
                Q_EMIT messagesStateChanged();
                return;
            }
            const QJsonArray arr = r.value.toArray();
            QList<Msg> msgs;
            for (const QJsonValue &v : arr)
                msgs.append(MessageModel::fromJson(v.toObject(), m_userId));
            keepNewer(msgs);
            // keep optimistic rows that are still in flight
            QList<Msg> locals;
            for (const Msg &m : m_messageModel.msgs())
                if (!m.localId.isEmpty())
                    locals.append(m);
            // Older pages already shown stay only when this newest page reaches
            // back to them: its oldest message is on screen, and is not one that
            // arrived after the socket dropped (markGap). Otherwise there may be
            // a hole, so the page replaces them and paging starts again from here.
            QList<Msg> older;
            const bool gap = m_gapOpen == seq && m_gapAt > 0;
            const bool joins = !msgs.isEmpty() && m_messageModel.indexOfId(msgs.first().id) >= 0
                && (!gap || msgs.first().createdAt <= m_gapAt);
            if (joins) {
                QSet<QString> fresh;
                for (const Msg &m : std::as_const(msgs))
                    fresh.insert(m.id);
                // `<=`: a row with the same time as the page's oldest may be outside the page
                for (const Msg &m : m_messageModel.msgs())
                    if (m.localId.isEmpty() && m.createdAt <= msgs.first().createdAt && !fresh.contains(m.id))
                        older.append(m);
            }
            // Fetched over a live socket, nothing is missing. Without one, the
            // history is only known to be whole up to this page.
            m_gapAt = m_live || msgs.isEmpty() ? 0 : msgs.last().createdAt;
            m_gapOpen = seq;
            // What arrived while the page was on its way and is not in it: the rows on
            // screen go on top. Taken after m_gapAt, which only the page may set.
            QSet<QString> have;
            for (const Msg &m : std::as_const(older))
                have.insert(m.id);
            for (const Msg &m : std::as_const(msgs))
                have.insert(m.id);
            const double from = msgs.isEmpty() ? 0 : msgs.first().createdAt;
            for (const QString &arrived : std::as_const(m_arrived)) {
                const int row = m_messageModel.indexOfId(arrived);
                if (row < 0 || have.contains(arrived) || m_messageModel.msgs().at(row).createdAt < from)
                    continue;
                msgs.append(m_messageModel.msgs().at(row));
                have.insert(arrived);
            }
            // the "New" line was counted at the open: what arrived since is below it too
            int unread = m_unreadAtOpen;
            if (unread > 0)
                for (const QString &arrived : QSet<QString>(m_arrived.begin(), m_arrived.end()))
                    unread += have.contains(arrived);
            if (joins) {
                m_messageModel.merge(older + msgs, locals); // the reader keeps their place
            } else {
                m_messageModel.setAll(msgs, unread);
                for (const Msg &l : std::as_const(locals))
                    m_messageModel.add(l);
            }
            // edits, states, deletes and reactions that the page was read too early for
            for (const QJsonObject &f : std::as_const(m_changes))
                applyChange(f);
            m_arrived.clear();
            m_changes.clear();
            m_pageShown = true;
            m_unreadAtOpen = 0;
            if (older.isEmpty())
                m_hasOlder = arr.size() >= 50;
            Q_EMIT messagesStateChanged();
            Q_EMIT conversationLoaded();
            resolvePendingJump();
            markRead();
            fetchReceipts(id);
            markLatestIncomingSeen();
        });
}

void ChatEngine::noteArrival(const QString &id)
{
    if (m_messagesLoading && !id.isEmpty())
        m_arrived.append(id);
}

void ChatEngine::noteChange(const QJsonObject &f)
{
    const QString type = f.value(u"type"_s).toString();
    if (m_messagesLoading
        && (type == u"message_edit"_s || type == u"message_state"_s || type == u"message_delete"_s
            || type == u"reaction_update"_s))
        m_changes.append(f);
}

// Each of these sets a value, so applying one the page already holds changes nothing.
void ChatEngine::applyChange(const QJsonObject &f)
{
    const QString type = f.value(u"type"_s).toString();
    const QString id = f.value(u"message_id"_s).toString();
    if (type == u"message_edit"_s)
        m_messageModel.applyEdit(id, f);
    else if (type == u"message_state"_s)
        m_messageModel.setState(id, f.value(u"state"_s).toString());
    else if (type == u"message_delete"_s)
        m_messageModel.markDeleted(id, f.value(u"deleted_at"_s).toDouble());
    else if (type == u"reaction_update"_s)
        m_messageModel.setReactions(id, f.value(u"reactions"_s));
}

// The controller stores a streamed answer's text only when it is finished, so a page
// read in mid-answer has less than the row on screen. Deltas are not sent twice.
void ChatEngine::keepNewer(QList<Msg> &page) const
{
    for (Msg &m : page) {
        if (m.state != u"streaming"_s && m.state != u"pending"_s)
            continue;
        const int row = m_messageModel.indexOfId(m.id);
        if (row < 0)
            continue;
        const Msg &shown = m_messageModel.msgs().at(row);
        if (shown.content.size() <= m.content.size() || !shown.content.startsWith(m.content))
            continue;
        m.content = shown.content;
        m.state = shown.state;
        m.parts = shown.parts;
        m.isLong = shown.isLong;
    }
}

void ChatEngine::resync()
{
    if (m_selected.isEmpty() || m_awaitUnread)
        return; // the first page is not asked for yet: it will be, after this
    if (m_pageShown) {
        reloadMessages(); // also an empty conversation
        return;
    }
    // The drop came before the first page: the count taken at the open lacks what was
    // missed. Take it again, then the page; the request on its way is dropped.
    ++m_fetchSeq;
    m_messagesLoading = true;
    m_awaitUnread = true;
    Q_EMIT messagesStateChanged();
}

void ChatEngine::markGap()
{
    if (m_gapOpen == m_openSeq && m_gapAt > 0)
        return; // the first drop since the last whole page is the one that counts
    m_gapOpen = m_openSeq;
    m_gapAt = 0;
    for (const Msg &m : m_messageModel.msgs())
        if (m.localId.isEmpty())
            m_gapAt = m.createdAt;
}

void ChatEngine::reloadMessages()
{
    if (m_selected.isEmpty())
        return;
    // Not a new conversation: a page or a send in flight still belongs here. A first
    // page not applied yet still owes its "New" line, so the count stays.
    fetchMessages();
}

void ChatEngine::loadOlder()
{
    if (m_loadingOlder || !m_hasOlder || m_selected.isEmpty())
        return;
    const double before = m_messageModel.oldestServerTime();
    if (before <= 0)
        return;
    m_loadingOlder = true;
    Q_EMIT messagesStateChanged();
    const int seq = m_openSeq;
    client()->call(u"chat.messages"_s, {{u"channel_id"_s, m_selected}, {u"limit"_s, 50}, {u"before"_s, before}})
        ->then(this, [this, seq, before](const Taos::Result &r) {
            if (seq != m_openSeq)
                return;
            m_loadingOlder = false;
            bool loadOk = false;
            // a reload that replaced the history makes this page stale
            if (r.ok() && m_messageModel.oldestServerTime() == before) {
                const QJsonArray arr = r.value.toArray();
                QList<Msg> msgs;
                for (const QJsonValue &v : arr)
                    msgs.append(MessageModel::fromJson(v.toObject(), m_userId));
                m_hasOlder = arr.size() >= 50;
                const int had = m_messageModel.count();
                m_messageModel.prepend(msgs);
                loadOk = m_messageModel.count() > had;
                Q_EMIT olderLoaded(m_messageModel.count() - had);
            }
            Q_EMIT messagesStateChanged();
            resolvePendingJump(loadOk);
        });
}

} // namespace Taos::Messages
