// SPDX-License-Identifier: AGPL-3.0-or-later
// ChatEngine: loading a conversation's messages and paging back through its history.
#include "chatengine.h"

#include <QJsonArray>
#include <QJsonObject>

using namespace Qt::StringLiterals;

namespace Taos::Messages {

void ChatEngine::fetchMessages()
{
    const int seq = m_openSeq;
    const QString id = m_selected;
    m_messagesLoading = true;
    m_messagesError.clear();
    Q_EMIT messagesStateChanged();
    client()->call(u"chat.messages"_s, {{u"channel_id"_s, id}, {u"limit"_s, 50}})
        ->then(this, [this, seq, id](const Taos::Result &r) {
            if (seq != m_openSeq)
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
            m_messageModel.setAll(msgs, m_unreadAtOpen);
            for (const Msg &l : std::as_const(locals))
                m_messageModel.add(l);
            m_unreadAtOpen = 0;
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
    const int seq = ++m_openSeq;
    Q_UNUSED(seq)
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
        ->then(this, [this, seq](const Taos::Result &r) {
            if (seq != m_openSeq)
                return;
            m_loadingOlder = false;
            if (r.ok()) {
                const QJsonArray arr = r.value.toArray();
                QList<Msg> msgs;
                for (const QJsonValue &v : arr)
                    msgs.append(MessageModel::fromJson(v.toObject(), m_userId));
                m_hasOlder = arr.size() >= 50;
                const int before = m_messageModel.count();
                m_messageModel.prepend(msgs);
                Q_EMIT olderLoaded(m_messageModel.count() - before);
            }
            Q_EMIT messagesStateChanged();
        });
}

} // namespace Taos::Messages
