// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// The two list models of the Messages app: the channel list (section headers and
// channel rows in one flat list, so a ListView can collapse sections) and the
// conversation (ascending, with run grouping, day separators and the optimistic
// rows of messages being sent).
#include <tuple>
#include <QAbstractListModel>
#include <QHash>
#include <QJsonArray>
#include <QJsonObject>
#include <QSet>
#include <QVariantList>

namespace Taos::Messages {

struct ChannelRow
{
    bool header = false;
    QString id;
    QString name;        // display name
    QString type;
    QString section;
    QString presence;    // live, working, idle, or empty
    QString preview;
    QString previewAuthor;
    QString emoji;
    QString lastLine;
    double lastAt = 0;
    int unread = 0;
    bool collapsed = false;
    bool muted = false;
    QString agent;          // the agent this chat is with, by its own name
    bool canDelete = false;
    bool withAgent = false; // archived together with its agent
    int count = 0;       // headers: channels in the section
    auto all() const
    {
        return std::tie(header, id, name, type, section, presence, preview, previewAuthor, emoji, lastLine, lastAt, unread,
                        collapsed, muted, agent, canDelete, withAgent, count);
    }
};

class ChannelModel : public QAbstractListModel
{
    Q_OBJECT
public:
    enum Role {
        IdRole = Qt::UserRole + 1, NameRole, TypeRole, SectionRole, PresenceRole, PreviewRole,
        PreviewAuthorRole, EmojiRole, LastAtRole, UnreadRole, IsHeaderRole, CollapsedRole, CountRole, MutedRole,
        SectionLabelRole, WhenTextRole, LastLineRole, AgentRole, CanDeleteRole, WithAgentRole
    };
    explicit ChannelModel(QObject *parent = nullptr) : QAbstractListModel(parent) {}
    int rowCount(const QModelIndex &p = {}) const override { return p.isValid() ? 0 : int(m_rows.size()); }
    QVariant data(const QModelIndex &i, int role) const override;
    QHash<int, QByteArray> roleNames() const override;
    /// Changes only the rows that differ: a press, the focus and the scroll position outlive a new message.
    void setRows(const QList<ChannelRow> &rows);
    const QList<ChannelRow> &rows() const { return m_rows; }
    Q_INVOKABLE int indexOfChannel(const QString &id) const;
    /// Re-emit whenText for every row (the clock ticked).
    Q_INVOKABLE void refreshTimes();

private:
    QList<ChannelRow> m_rows;
};

struct Msg
{
    QString id;
    QString localId;     // set while the row is an optimistic one
    QString channelId;
    QString authorId;
    QString authorType;
    QString content;
    QString state;       // complete, pending, streaming, error, sending, failed
    QString error;
    double createdAt = 0;
    double editedAt = 0;
    bool deleted = false;
    bool own = false;
    bool expanded = false;
    int replyCount = 0;
    QJsonArray blocks;
    QJsonValue reactions;
    QJsonValue attachments;
    QVariantList parts;
    bool isLong = false;
    QString threadId;
    QString receipt;     // "", "sent", "delivered", "seen"
    double receiptAt = 0;
};

class MessageModel : public QAbstractListModel
{
    Q_OBJECT
public:
    enum Role {
        IdRole = Qt::UserRole + 1, AuthorIdRole, AuthorNameRole, AuthorTypeRole, OwnRole, ContentRole, PartsRole,
        StateRole, ErrorRole, TimeTextRole, FullTimeRole, GroupStartRole, GroupEndRole, DayLabelRole, DividerRole, DeletedRole,
        EditedRole, LongRole, ExpandedRole, ReactionsTextRole, ReactionsRole, ReplyCountRole, CreatedAtRole, LocalRole,
        PinnedRole, ParentIdRole, ReplyAuthorRole, ReplyPreviewRole, ReceiptRole, ReceiptAtRole, IsLatestOwnRole
    };
    explicit MessageModel(QObject *parent = nullptr) : QAbstractListModel(parent) {}
    int rowCount(const QModelIndex &p = {}) const override { return p.isValid() ? 0 : int(m_msgs.size()); }
    QVariant data(const QModelIndex &i, int role) const override;
    QHash<int, QByteArray> roleNames() const override;

    void clear();
    void setAll(QList<Msg> msgs, int unreadAtOpen);
    void prepend(QList<Msg> older);
    /// A reload of what is already shown: rows are added, removed and updated in place.
    /// `locals` are the optimistic rows to keep. The unread divider stays where it was.
    void merge(QList<Msg> msgs, const QList<Msg> &locals);
    /// Insert (by time) or, when the id exists, ignore. Returns the row, or -1 when it existed.
    int add(const Msg &m);
    bool has(const QString &id) const { return indexOfId(id) >= 0; }
    int indexOfId(const QString &id) const;
    int indexOfLocal(const QString &localId) const;
    void removeAt(int row);
    /// Replace the optimistic row by the stored message (keeps its place unless the time order says otherwise).
    void replaceLocal(const QString &localId, const Msg &m);
    void setFailed(const QString &localId, const QString &error);
    void setSending(const QString &localId);
    void appendDelta(const QString &id, const QString &delta);
    void setState(const QString &id, const QString &state);
    void applyEdit(const QString &id, const QJsonObject &frame);
    void markDeleted(const QString &id, double at);
    void setReactions(const QString &id, const QJsonValue &r);
    void applyReactionDelta(const QString &id, const QString &emoji, const QString &actorId, bool added);
    bool hasUserReaction(const QString &id, const QString &emoji, const QString &actorId) const;
    void setPinnedIds(const QSet<QString> &ids);
    void setPinned(const QString &id, bool pinned);
    void setReceipt(const QString &id, const QString &state, double at = 0);
    int latestOwnRow() const;
    bool isPinned(const QString &id) const { return m_pinnedIds.contains(id); }
    void setCurrentUser(const QString &uid);
    void setDisplayNames(QHash<QString, QString> names);
    void setDividerAt(const QString &id) { m_dividerId = id; refreshAll(); }
    Q_INVOKABLE void toggleExpanded(const QString &id);
    const QList<Msg> &msgs() const { return m_msgs; }
    double oldestServerTime() const;
    int count() const { return int(m_msgs.size()); }

    static QVariantList partsFor(const QString &content, const QJsonArray &blocks,
                                 const QJsonValue &attachments = {}, bool allowLocalPath = false);
    static Msg fromJson(const QJsonObject &o, const QString &currentUser);

Q_SIGNALS:
    void aboutToMerge(); // for a view that follows the newest message

private:
    bool startsRun(int row) const;
    void refreshAll();
    void refreshAround(int row);
    QList<Msg> m_msgs;
    QHash<QString, QString> m_names;
    QSet<QString> m_pinnedIds;
    QString m_currentUser;
    QString m_dividerId;
};

} // namespace Taos::Messages
