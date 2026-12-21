// SPDX-License-Identifier: AGPL-3.0-or-later
// ChatEngine: loading a conversation's messages and paging back through its history.
#include "chatengine.h"

#include <QJsonArray>
#include <QJsonObject>
#include <algorithm>

using namespace Qt::StringLiterals;

namespace Taos::Messages {

void ChatEngine::fetchMessages()
{
    const int seq = m_openSeq;
    const int fetch = ++m_fetchSeq;
    const QString id = m_selected;
    m_messagesLoading = true;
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
            // keep optimistic rows that are still in flight
            QList<Msg> locals;
            for (const Msg &m : m_messageModel.msgs())
                if (!m.localId.isEmpty())
                    locals.append(m);
            // Older pages already shown stay, as long as this newest page still
            // joins on to them. With more than a page missed there would be a
            // hole, so it replaces them and paging starts again from here.
            QList<Msg> older;
            const bool joins = std::any_of(msgs.cbegin(), msgs.cend(),
                                           [this](const Msg &m) { return m_messageModel.indexOfId(m.id) >= 0; });
            if (joins) {
                for (const Msg &m : m_messageModel.msgs())
                    if (m.localId.isEmpty() && m.createdAt < msgs.first().createdAt)
                        older.append(m);
            }
            m_messageModel.setAll(older + msgs, m_unreadAtOpen);
            for (const Msg &l : std::as_const(locals))
                m_messageModel.add(l);
            m_unreadAtOpen = 0;
            if (older.isEmpty())
                m_hasOlder = arr.size() >= 50;
            Q_EMIT messagesStateChanged();
            Q_EMIT conversationLoaded();
            markRead();
        });
}

void ChatEngine::reloadMessages()
{
    if (m_selected.isEmpty())
        return;
    // Not a new conversation: a page or a send in flight still belongs here.
    m_unreadAtOpen = 0;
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
            // a reload that replaced the history makes this page stale
            if (r.ok() && m_messageModel.oldestServerTime() == before) {
                const QJsonArray arr = r.value.toArray();
                QList<Msg> msgs;
                for (const QJsonValue &v : arr)
                    msgs.append(MessageModel::fromJson(v.toObject(), m_userId));
                m_hasOlder = arr.size() >= 50;
                const int had = m_messageModel.count();
                m_messageModel.prepend(msgs);
                Q_EMIT olderLoaded(m_messageModel.count() - had);
            }
            Q_EMIT messagesStateChanged();
        });
}

} // namespace Taos::Messages
