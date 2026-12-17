// SPDX-License-Identifier: AGPL-3.0-or-later
#include "boardmodels.h"

#include <QDateTime>
#include <QRegularExpression>
#include <QSet>

using namespace Qt::StringLiterals;

namespace Taos::ProjectsApp {

namespace {
bool same(const Card &a, const Card &b)
{
    return a.title == b.title && a.status == b.status && a.priority == b.priority && a.labels == b.labels
        && a.claimedBy == b.claimedBy && a.assignee == b.assignee && a.strikes == b.strikes && a.pending == b.pending
        && a.pendingText == b.pendingText && a.error == b.error && a.isNew == b.isNew && a.comments == b.comments
        && a.parentId == b.parentId && a.body == b.body && a.claimedAt == b.claimedAt && a.strikeStep == b.strikeStep;
}
QString preview(const QString &body)
{
    for (const QString &line : body.split(u'\n', Qt::SkipEmptyParts)) {
        QString t = line.trimmed();
        t.remove(QRegularExpression(u"^[#>*\\-\\s]+"_s));
        t.remove(u'`');
        t.remove(u"**"_s);
        if (!t.isEmpty())
            return t.left(140);
    }
    return {};
}
} // namespace

// ---- CardModel ----------------------------------------------------------------------------------

QHash<int, QByteArray> CardModel::roleNames() const
{
    return {{IdRole, "cardId"}, {TitleRole, "title"}, {StatusRole, "status"}, {PriorityRole, "priority"},
            {PriorityNameRole, "priorityName"}, {LabelsRole, "labels"}, {HolderRole, "holder"}, {AgeRole, "age"},
            {HeldRole, "held"}, {StrikesRole, "strikes"}, {StrikeStepRole, "strikeStep"}, {PendingRole, "pending"},
            {PendingTextRole, "pendingText"}, {ErrorRole, "errorText"}, {BlockedRole, "blocked"}, {NewRole, "isNew"},
            {ParentRole, "parentId"}, {CommentsRole, "comments"}, {PreviewRole, "preview"}, {ColumnRole, "column"}};
}

QVariant CardModel::data(const QModelIndex &i, int role) const
{
    if (!i.isValid() || i.row() >= m_cards.size())
        return {};
    const Card &c = m_cards[i.row()];
    const qint64 now = QDateTime::currentMSecsSinceEpoch();
    switch (role) {
    case IdRole: return c.id;
    case TitleRole: return c.title;
    case StatusRole: return c.status;
    case PriorityRole: return c.priority;
    case PriorityNameRole: return priorityName(c.priority);
    case LabelsRole: return c.labels;
    case HolderRole: return c.holder();
    case AgeRole: return ageText(c.createdAt, now);
    case HeldRole: return c.status == u"claimed"_s ? heldText(c.claimedAt, now) : QString();
    case StrikesRole: return c.strikes;
    case StrikeStepRole: return c.strikeStep;
    case PendingRole: return c.pending;
    case PendingTextRole: return c.pendingText;
    case ErrorRole: return c.error;
    case BlockedRole: return c.blocked();
    case NewRole: return c.isNew;
    case ParentRole: return c.parentId;
    case CommentsRole: return c.comments;
    case PreviewRole: return preview(c.body);
    case ColumnRole: return columnId(columnOf(c.status));
    }
    return {};
}

int CardModel::indexOfId(const QString &id) const
{
    for (int i = 0; i < m_cards.size(); ++i)
        if (m_cards[i].id == id)
            return i;
    return -1;
}

void CardModel::setCards(const QList<Card> &n)
{
    const int before = m_cards.size();
    QSet<QString> keep;
    keep.reserve(n.size());
    for (const Card &c : n)
        keep.insert(c.id);
    for (int i = m_cards.size() - 1; i >= 0; --i)
        if (!keep.contains(m_cards[i].id)) {
            beginRemoveRows({}, i, i);
            m_cards.removeAt(i);
            endRemoveRows();
        }
    for (int i = 0; i < n.size(); ++i) {
        if (i < m_cards.size() && m_cards[i].id == n[i].id) {
            if (!same(m_cards[i], n[i])) {
                m_cards[i] = n[i];
                Q_EMIT dataChanged(index(i), index(i));
            }
            continue;
        }
        int j = -1;
        for (int k = i + 1; k < m_cards.size(); ++k)
            if (m_cards[k].id == n[i].id) {
                j = k;
                break;
            }
        if (j >= 0) {
            beginMoveRows({}, j, j, {}, i);
            m_cards.move(j, i);
            endMoveRows();
            if (!same(m_cards[i], n[i])) {
                m_cards[i] = n[i];
                Q_EMIT dataChanged(index(i), index(i));
            }
        } else {
            beginInsertRows({}, i, i);
            m_cards.insert(i, n[i]);
            endInsertRows();
        }
    }
    if (before != m_cards.size())
        Q_EMIT countChanged();
}

void CardModel::touchAges()
{
    if (!m_cards.isEmpty())
        Q_EMIT dataChanged(index(0), index(m_cards.size() - 1), {AgeRole, HeldRole});
}

// ---- LaneModel ----------------------------------------------------------------------------------

QHash<int, QByteArray> LaneModel::roleNames() const
{
    return {{KeyRole, "laneKey"}, {TitleRole, "title"}, {SubtitleRole, "subtitle"}, {CountRole, "count"},
            {ReadyRole, "ready"}, {ProgressRole, "progress"}, {DoneRole, "done"}, {DoneTotalRole, "doneTotal"}};
}

QVariant LaneModel::data(const QModelIndex &i, int role) const
{
    if (!i.isValid() || i.row() >= m_lanes.size())
        return {};
    const Lane &l = m_lanes[i.row()];
    switch (role) {
    case KeyRole: return l.key;
    case TitleRole: return l.title;
    case SubtitleRole: return l.subtitle;
    case CountRole: return l.total;
    case ReadyRole: return QVariant::fromValue<QObject *>(l.ready);
    case ProgressRole: return QVariant::fromValue<QObject *>(l.progress);
    case DoneRole: return QVariant::fromValue<QObject *>(l.done);
    case DoneTotalRole: return l.doneTotal;
    }
    return {};
}

void LaneModel::setLanes(const QList<Lane> &lanes, const QList<QList<Card>> &ready, const QList<QList<Card>> &progress,
                         const QList<QList<Card>> &done)
{
    // keep the models of lanes that stay, by key; the lane order follows `lanes`
    QHash<QString, Lane> old;
    for (const Lane &l : std::as_const(m_lanes))
        old.insert(l.key, l);
    QList<Lane> next;
    bool sameKeys = lanes.size() == m_lanes.size();
    for (int i = 0; i < lanes.size(); ++i) {
        Lane l = lanes[i];
        if (old.contains(l.key)) {
            const Lane o = old.take(l.key);
            l.ready = o.ready;
            l.progress = o.progress;
            l.done = o.done;
        } else {
            l.ready = new CardModel(this);
            l.progress = new CardModel(this);
            l.done = new CardModel(this);
        }
        l.ready->setCards(ready[i]);
        l.progress->setCards(progress[i]);
        l.done->setCards(done[i]);
        sameKeys = sameKeys && i < m_lanes.size() && m_lanes[i].key == l.key;
        next << l;
    }
    for (const Lane &l : std::as_const(old)) {
        l.ready->deleteLater();
        l.progress->deleteLater();
        l.done->deleteLater();
    }
    const int before = m_lanes.size();
    if (sameKeys) {
        m_lanes = next;
        if (!m_lanes.isEmpty())
            Q_EMIT dataChanged(index(0), index(m_lanes.size() - 1), {TitleRole, SubtitleRole, CountRole, DoneTotalRole});
    } else {
        beginResetModel();
        m_lanes = next;
        endResetModel();
    }
    if (before != m_lanes.size())
        Q_EMIT countChanged();
}

void LaneModel::touchAges()
{
    for (const Lane &l : std::as_const(m_lanes)) {
        l.ready->touchAges();
        l.progress->touchAges();
        l.done->touchAges();
    }
}

void LaneModel::setNow(qint64 ms) { m_now = ms; }

// ---- ProjectModel -------------------------------------------------------------------------------

QHash<int, QByteArray> ProjectModel::roleNames() const
{
    return {{IdRole, "projectId"}, {NameRole, "name"}, {SlugRole, "slug"}, {ReadyRole, "ready"}, {ProgressRole, "progress"},
            {StatusRole, "status"}, {LeadRole, "lead"}};
}

QVariant ProjectModel::data(const QModelIndex &i, int role) const
{
    if (!i.isValid() || i.row() >= m_rows.size())
        return {};
    const Row &r = m_rows[i.row()];
    switch (role) {
    case IdRole: return r.id;
    case NameRole: return r.name;
    case SlugRole: return r.slug;
    case ReadyRole: return r.ready;     // -1: not known yet (shown as nothing, never as zero)
    case ProgressRole: return r.progress;
    case StatusRole: return r.status;
    case LeadRole: return r.lead;
    }
    return {};
}

void ProjectModel::setRows(const QList<Row> &rows)
{
    QHash<QString, Row> old;
    for (const Row &r : std::as_const(m_rows))
        old.insert(r.id, r);
    QList<Row> next = rows;
    for (Row &r : next)
        if (old.contains(r.id)) { // counts survive a refresh of the list
            r.ready = old[r.id].ready;
            r.progress = old[r.id].progress;
        }
    const int before = m_rows.size();
    beginResetModel();
    m_rows = next;
    endResetModel();
    if (before != m_rows.size())
        Q_EMIT countChanged();
}

void ProjectModel::setCounts(const QString &id, int ready, int progress)
{
    for (int i = 0; i < m_rows.size(); ++i)
        if (m_rows[i].id == id) {
            if (m_rows[i].ready == ready && m_rows[i].progress == progress)
                return;
            m_rows[i].ready = ready;
            m_rows[i].progress = progress;
            Q_EMIT dataChanged(index(i), index(i), {ReadyRole, ProgressRole});
            return;
        }
}

QString ProjectModel::nameOf(const QString &id) const
{
    for (const Row &r : m_rows)
        if (r.id == id)
            return r.name;
    return {};
}

} // namespace Taos::ProjectsApp
