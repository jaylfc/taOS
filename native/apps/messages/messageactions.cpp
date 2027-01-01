// SPDX-License-Identifier: AGPL-3.0-or-later
// Messages S2: per-message actions -- reactions, reply, edit, delete (soft-delete tombstone),
// pin/unpin, and mark unread from here.
#include "chatengine.h"

#include <QDateTime>
#include <QRegularExpression>
#include <QUrl>

using namespace Qt::StringLiterals;

namespace Taos::Messages {

namespace {
QString messagePath(const QString &id)
{
    return u"/api/chat/messages/"_s + QString::fromLatin1(QUrl::toPercentEncoding(id));
}

QString channelPath(const QString &id)
{
    return u"/api/chat/channels/"_s + QString::fromLatin1(QUrl::toPercentEncoding(id));
}

QString plainPreview(const QString &raw)
{
    QString s = raw;
    // Strip markdown links [label](url) -> label, code fences/backticks, emphasis, headings, list markers.
    static const QRegularExpression linkRe(uR"(\[([^\]]+)\]\([^)]+\))"_s);
    static const QRegularExpression fenceRe(uR"(```[^\n]*)"_s);
    static const QRegularExpression linePrefixRe(uR"((^|\n)\s*(#{1,6}\s+|[-*+]\s+|\d+\.\s+|>\s*))"_s);
    static const QRegularExpression emphasisRe(uR"(\*\*|__|~~|`)"_s);
    s.replace(linkRe, u"\\1"_s);
    s.replace(fenceRe, u" "_s);
    s.replace(linePrefixRe, u" "_s);
    s.replace(emphasisRe, QString());
    return s.simplified();
}
} // namespace

void ChatEngine::setMessageActionError(const QString &msg)
{
    if (m_messageActionError == msg)
        return;
    m_messageActionError = msg;
    Q_EMIT messageActionErrorChanged();
}

void ChatEngine::clearMessageActionError()
{
    setMessageActionError(QString());
}

void ChatEngine::startReply(const QString &messageId)
{
    const int row = m_messageModel.indexOfId(messageId);
    if (row < 0)
        return;
    const Msg &m = m_messageModel.msgs()[row];
    if (m.deleted || !m.localId.isEmpty())
        return;
    cancelEdit();
    m_replyToId = m.id;
    m_replyToAuthor = m_messageModel.data(m_messageModel.index(row), MessageModel::AuthorNameRole).toString();
    m_replyToPreview = plainPreview(m.content);
    Q_EMIT replyChanged();
}

void ChatEngine::cancelReply()
{
    if (m_replyToId.isEmpty() && m_replyToAuthor.isEmpty() && m_replyToPreview.isEmpty())
        return;
    m_replyToId.clear();
    m_replyToAuthor.clear();
    m_replyToPreview.clear();
    Q_EMIT replyChanged();
}

void ChatEngine::startEdit(const QString &messageId)
{
    const int row = m_messageModel.indexOfId(messageId);
    if (row < 0)
        return;
    const Msg &m = m_messageModel.msgs()[row];
    if (!m.own || m.deleted || !m.localId.isEmpty())
        return;
    cancelReply();
    m_editingId = m.id;
    m_editingOriginal = m.content;
    setMessageActionError(QString());
    Q_EMIT editingChanged();
}

void ChatEngine::cancelEdit()
{
    if (m_editingId.isEmpty() && m_editingOriginal.isEmpty())
        return;
    m_editingId.clear();
    m_editingOriginal.clear();
    Q_EMIT editingChanged();
}

void ChatEngine::submitEdit(const QString &newContent)
{
    const QString id = m_editingId;
    const QString trimmed = newContent.trimmed();
    if (id.isEmpty() || trimmed.isEmpty())
        return;
    if (trimmed == m_editingOriginal.trimmed()) {
        cancelEdit();
        return;
    }
    const int seq = m_openSeq;
    setMessageActionError(QString());
    client()->http(u"PATCH"_s, messagePath(id), {}, QJsonObject{{u"content"_s, trimmed}})
        ->then(this, [this, id, trimmed, seq](const Taos::Result &r) {
            if (seq != m_openSeq)
                return;
            if (!r.ok()) {
                const QString msg = r.error.userMessage();
                setMessageActionError(msg);
                Q_EMIT messageActionFinished(id, false, msg);
                return;
            }
            QJsonObject frame = r.value.toObject();
            if (!frame.contains(u"content"_s))
                frame.insert(u"content"_s, trimmed);
            if (!frame.contains(u"edited_at"_s))
                frame.insert(u"edited_at"_s, double(QDateTime::currentMSecsSinceEpoch()) / 1000.0);
            m_messageModel.applyEdit(id, frame);
            if (m_editingId == id)
                cancelEdit();
            Q_EMIT messageActionFinished(id, true, QString());
        });
}

void ChatEngine::deleteMessage(const QString &messageId)
{
    const int row = m_messageModel.indexOfId(messageId);
    if (row < 0)
        return;
    const Msg &m = m_messageModel.msgs()[row];
    if (!m.own || m.deleted || !m.localId.isEmpty())
        return;
    const int seq = m_openSeq;
    setMessageActionError(QString());
    client()->http(u"DELETE"_s, messagePath(messageId))
        ->then(this, [this, messageId, seq](const Taos::Result &r) {
            if (seq != m_openSeq)
                return;
            if (!r.ok()) {
                const QString msg = r.error.userMessage();
                setMessageActionError(msg);
                Q_EMIT messageActionFinished(messageId, false, msg);
                return;
            }
            if (m_editingId == messageId)
                cancelEdit();
            if (m_replyToId == messageId)
                cancelReply();
            m_messageModel.markDeleted(messageId, double(QDateTime::currentMSecsSinceEpoch()) / 1000.0);
            Q_EMIT messageActionFinished(messageId, true, QString());
        });
}

void ChatEngine::toggleReaction(const QString &messageId, const QString &emoji)
{
    if (messageId.isEmpty() || emoji.isEmpty())
        return;
    const int row = m_messageModel.indexOfId(messageId);
    if (row < 0 || m_messageModel.msgs()[row].deleted || !m_messageModel.msgs()[row].localId.isEmpty())
        return;
    const QString actor = m_userId.isEmpty() ? u"user"_s : m_userId;
    const bool already = m_messageModel.hasUserReaction(messageId, emoji, actor);
    const int seq = m_openSeq;
    // Optimistic update; rolled back on error.
    m_messageModel.applyReactionDelta(messageId, emoji, actor, !already);
    setMessageActionError(QString());
    auto *req = already
        ? client()->http(
            u"DELETE"_s,
            messagePath(messageId) + u"/reactions/"_s + QString::fromLatin1(QUrl::toPercentEncoding(emoji)),
            {{u"author_id"_s, actor}})
        : client()->http(
            u"POST"_s,
            messagePath(messageId) + u"/reactions"_s,
            {},
            QJsonObject{{u"emoji"_s, emoji}, {u"author_id"_s, actor}, {u"author_type"_s, u"user"_s}});
    req->then(this, [this, messageId, emoji, actor, already, seq](const Taos::Result &r) {
        if (seq != m_openSeq)
            return;
        if (!r.ok()) {
            m_messageModel.applyReactionDelta(messageId, emoji, actor, already);
            const QString msg = r.error.userMessage();
            setMessageActionError(msg);
            Q_EMIT messageActionFinished(messageId, false, msg);
            return;
        }
        Q_EMIT messageActionFinished(messageId, true, QString());
    });
}

void ChatEngine::togglePin(const QString &messageId)
{
    if (messageId.isEmpty())
        return;
    const int row = m_messageModel.indexOfId(messageId);
    if (row < 0 || m_messageModel.msgs()[row].deleted || !m_messageModel.msgs()[row].localId.isEmpty())
        return;
    const bool wasPinned = m_messageModel.isPinned(messageId);
    const int seq = m_openSeq;
    m_messageModel.setPinned(messageId, !wasPinned);
    setMessageActionError(QString());
    client()->http(wasPinned ? u"DELETE"_s : u"POST"_s, messagePath(messageId) + u"/pin"_s)
        ->then(this, [this, messageId, wasPinned, seq](const Taos::Result &r) {
            if (seq != m_openSeq)
                return;
            if (!r.ok()) {
                m_messageModel.setPinned(messageId, wasPinned);
                const QString msg = r.error.userMessage();
                setMessageActionError(msg);
                Q_EMIT messageActionFinished(messageId, false, msg);
                return;
            }
            Q_EMIT messageActionFinished(messageId, true, QString());
        });
}

void ChatEngine::fetchPins(const QString &channelId)
{
    if (channelId.isEmpty())
        return;
    const int seq = m_openSeq;
    client()->http(u"GET"_s, channelPath(channelId) + u"/pins"_s)
        ->then(this, [this, seq](const Taos::Result &r) {
            if (seq != m_openSeq || !r.ok())
                return;
            QSet<QString> ids;
            const QJsonArray pins = r.value.toObject().value(u"pins"_s).toArray();
            for (const QJsonValue &v : pins) {
                const QJsonObject o = v.toObject();
                const QString mid = o.value(u"message_id"_s).toString(o.value(u"id"_s).toString());
                if (!mid.isEmpty())
                    ids.insert(mid);
            }
            m_messageModel.setPinnedIds(ids);
        });
}

void ChatEngine::markUnreadFrom(const QString &messageId)
{
    if (m_selected.isEmpty() || messageId.isEmpty())
        return;
    const int row = m_messageModel.indexOfId(messageId);
    if (row < 0 || !m_messageModel.msgs()[row].localId.isEmpty())
        return;
    const int seq = m_openSeq;
    const QString channel = m_selected;
    setMessageActionError(QString());
    client()->http(
        u"POST"_s,
        channelPath(channel) + u"/read-cursor/rewind"_s,
        {},
        QJsonObject{{u"before_message_id"_s, messageId}})
        ->then(this, [this, messageId, seq](const Taos::Result &r) {
            if (seq != m_openSeq)
                return;
            if (!r.ok()) {
                const QString msg = r.error.userMessage();
                setMessageActionError(msg);
                Q_EMIT messageActionFinished(messageId, false, msg);
                return;
            }
            m_messageModel.setDividerAt(messageId);
            fetchUnread();
            Q_EMIT messageActionFinished(messageId, true, QString());
        });
}

} // namespace Taos::Messages
