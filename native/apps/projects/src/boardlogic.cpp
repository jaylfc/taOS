// SPDX-License-Identifier: AGPL-3.0-or-later
#include "boardlogic.h"

#include <QJsonArray>
#include <algorithm>

using namespace Qt::StringLiterals;

namespace Taos::ProjectsApp {

double parseTime(const QJsonValue &v)
{
    if (v.isDouble())
        return v.toDouble();
    if (v.isString()) {
        bool ok = false;
        const double d = v.toString().toDouble(&ok);
        if (ok)
            return d;
        const QDateTime t = QDateTime::fromString(v.toString(), Qt::ISODate);
        if (t.isValid())
            return t.toMSecsSinceEpoch() / 1000.0;
    }
    return 0;
}


Card Card::fromJson(const QJsonObject &o)
{
    Card c;
    c.id = o.value(u"id"_s).toString();
    c.projectId = o.value(u"project_id"_s).toString();
    c.parentId = o.value(u"parent_task_id"_s).toString();
    c.title = o.value(u"title"_s).toString();
    c.body = o.value(u"body"_s).toString();
    c.status = o.value(u"status"_s).toString();
    c.assignee = o.value(u"assignee_id"_s).toString();
    c.claimedBy = o.value(u"claimed_by"_s).toString();
    c.closedBy = o.value(u"closed_by"_s).toString();
    c.createdBy = o.value(u"created_by"_s).toString();
    c.priority = o.value(u"priority"_s).toInt();
    for (const QJsonValue &l : o.value(u"labels"_s).toArray())
        c.labels << l.toString();
    c.createdAt = parseTime(o.value(u"created_at"_s));
    c.updatedAt = parseTime(o.value(u"updated_at"_s));
    c.claimedAt = parseTime(o.value(u"claimed_at"_s));
    c.closedAt = parseTime(o.value(u"closed_at"_s));
    c.strikes = o.value(u"strike_count"_s).toInt();
    c.strikeStep = o.value(u"latest_strike"_s).toObject().value(u"step"_s).toString();
    return c;
}

QJsonObject Card::toJson() const
{
    auto nul = [](const QString &s) { return s.isEmpty() ? QJsonValue(QJsonValue::Null) : QJsonValue(s); };
    QJsonObject o{{u"id"_s, id}, {u"project_id"_s, projectId}, {u"parent_task_id"_s, nul(parentId)}, {u"title"_s, title},
                  {u"body"_s, body}, {u"status"_s, status}, {u"priority"_s, priority},
                  {u"labels"_s, QJsonArray::fromStringList(labels)}, {u"assignee_id"_s, nul(assignee)},
                  {u"claimed_by"_s, nul(claimedBy)}, {u"closed_by"_s, nul(closedBy)}, {u"created_by"_s, createdBy},
                  {u"created_at"_s, createdAt}, {u"updated_at"_s, updatedAt}, {u"claimed_at"_s, claimedAt},
                  {u"closed_at"_s, closedAt}, {u"strike_count"_s, strikes}};
    if (!strikeStep.isEmpty())
        o.insert(u"latest_strike"_s, QJsonObject{{u"step"_s, strikeStep}});
    return o;
}

bool Card::blocked() const
{
    for (const QString &l : labels)
        if (l.startsWith(u"blocked-on:"_s))
            return true;
    return false;
}

// ---- columns and order -------------------------------------------------------------------------

Column columnOf(const QString &status)
{
    if (status == u"open"_s)
        return Column::Ready;
    if (status == u"claimed"_s)
        return Column::InProgress;
    if (status == u"closed"_s)
        return Column::Done;
    if (status == u"quarantined"_s || status == u"parked"_s)
        return Column::Tray;
    return Column::None;
}

QString columnId(Column c)
{
    switch (c) {
    case Column::Ready: return u"ready"_s;
    case Column::InProgress: return u"inprogress"_s;
    case Column::Done: return u"done"_s;
    case Column::Tray: return u"tray"_s;
    default: return {};
    }
}
QString columnTitle(Column c)
{
    switch (c) {
    case Column::Ready: return u"Ready"_s;
    case Column::InProgress: return u"In progress"_s;
    case Column::Done: return u"Done"_s;
    case Column::Tray: return u"Needs attention"_s;
    default: return {};
    }
}
Column columnFromId(const QString &id)
{
    for (Column c : {Column::Ready, Column::InProgress, Column::Done, Column::Tray})
        if (columnId(c) == id)
            return c;
    return Column::None;
}

bool lessInColumn(const Card &a, const Card &b, Column c)
{
    switch (c) {
    case Column::Ready:
        if (a.priority != b.priority)
            return a.priority > b.priority;
        if (a.createdAt != b.createdAt)
            return a.createdAt < b.createdAt;
        break;
    case Column::InProgress:
        if (a.claimedAt != b.claimedAt)
            return a.claimedAt < b.claimedAt;
        break;
    case Column::Done: {
        const double x = a.closedAt > 0 ? a.closedAt : a.updatedAt, y = b.closedAt > 0 ? b.closedAt : b.updatedAt;
        if (x != y)
            return x > y;
        break;
    }
    default:
        if (a.updatedAt != b.updatedAt)
            return a.updatedAt > b.updatedAt;
    }
    return a.id < b.id;
}

void sortCards(QList<Card> &cards, Column c)
{
    std::stable_sort(cards.begin(), cards.end(), [c](const Card &a, const Card &b) { return lessInColumn(a, b, c); });
}

// ---- filters and lanes -------------------------------------------------------------------------

int Filters::activeCount() const
{
    return (search.isEmpty() ? 0 : 1) + (assignees.isEmpty() ? 0 : 1) + (labels.isEmpty() ? 0 : 1) + (priorities.isEmpty() ? 0 : 1) + (hideFinished ? 1 : 0);
}

bool matches(const Card &c, const Filters &f)
{
    if (!f.assignees.isEmpty() && !f.assignees.contains(c.claimedBy) && !f.assignees.contains(c.assignee))
        return false;
    if (!f.labels.isEmpty()) {
        bool any = false;
        for (const QString &l : f.labels)
            any = any || c.labels.contains(l);
        if (!any)
            return false;
    }
    if (!f.priorities.isEmpty() && !f.priorities.contains(c.priority))
        return false;
    if (f.hideFinished && c.status == u"closed"_s)
        return false;
    if (!f.search.trimmed().isEmpty()) {
        const QString hay = (c.id + u' ' + c.title + u' ' + c.body + u' ' + c.labels.join(u' ') + u' ' + c.holder()).toLower();
        for (const QString &w : f.search.toLower().split(u' ', Qt::SkipEmptyParts))
            if (!hay.contains(w))
                return false;
    }
    return true;
}

GroupBy groupFromId(const QString &id)
{
    if (id == u"parent"_s)
        return GroupBy::Parent;
    if (id == u"label"_s)
        return GroupBy::Label;
    if (id == u"priority"_s)
        return GroupBy::Priority;
    return GroupBy::Assignee;
}

QString priorityName(int p)
{
    if (p >= 3)
        return u"Urgent"_s;
    if (p == 2)
        return u"High"_s;
    if (p == 1)
        return u"Medium"_s;
    return u"Normal"_s;
}

LaneKey laneOf(const Card &c, GroupBy g, const QHash<QString, Card> *all)
{
    switch (g) {
    case GroupBy::Assignee:
        return c.holder().isEmpty() ? LaneKey{QString(), u"Unassigned"_s, {}} : LaneKey{c.holder(), c.holder(), {}};
    case GroupBy::Parent: {
        if (c.parentId.isEmpty())
            return {QString(), u"No parent"_s, {}};
        QString title = c.parentId;
        if (all && all->contains(c.parentId))
            title = all->value(c.parentId).title;
        return {c.parentId, title, c.parentId};
    }
    case GroupBy::Label: {
        if (c.labels.isEmpty())
            return {QString(), u"No label"_s, {}};
        QStringList l = c.labels;
        l.sort(Qt::CaseInsensitive);
        return {l.first(), l.first(), {}};
    }
    case GroupBy::Priority:
        return {QString::number(c.priority), priorityName(c.priority), {}};
    }
    return {};
}

// ---- moves -------------------------------------------------------------------------------------

static MoveResult refuse(const QString &why)
{
    MoveResult r;
    r.refusal = why;
    return r;
}

MoveResult moveTable(const Card &c, Column target, const QString &me)
{
    const Column from = columnOf(c.status);
    if (c.pending)
        return refuse(u"Wait for the last change to finish."_s);
    if (from == Column::None)
        return refuse(u"This card is %1, so it cannot be moved."_s.arg(c.status.isEmpty() ? u"in a state this app does not know"_s : c.status));
    if (target == Column::None || target == Column::Tray)
        return refuse(u"Cards are not moved into Needs attention by hand."_s);
    if (from == target)
        return {};
    MoveResult r;
    r.allowed = true;
    r.target = target;
    switch (from) {
    case Column::Ready:
        r.ops = {{target == Column::InProgress ? Op::Claim : Op::Close, me}};
        break;
    case Column::InProgress:
        // handed back or closed as its holder: the controller refuses a release by anyone else
        r.ops = {target == Column::Ready ? Op{Op::Release, c.claimedBy.isEmpty() ? me : c.claimedBy} : Op{Op::Close, me}};
        break;
    case Column::Done:
        r.ops = {{Op::Reopen, me}};
        if (target == Column::InProgress)
            r.ops << Op{Op::Claim, me};
        break;
    case Column::Tray:
        if (c.status == u"parked"_s)
            return refuse(u"Parked cards cannot be moved from here yet."_s);
        if (target != Column::Ready)
            return refuse(u"Release it from quarantine first."_s);
        r.ops = {{Op::Unquarantine, me}};
        break;
    default:
        return refuse({});
    }
    switch (r.ops.first().kind) {
    case Op::Claim: r.pendingText = u"Starting"_s; break;
    case Op::Release: r.pendingText = u"Handing back"_s; break;
    case Op::Close: r.pendingText = u"Closing"_s; break;
    case Op::Reopen: r.pendingText = u"Reopening"_s; break;
    case Op::Unquarantine: r.pendingText = u"Releasing"_s; break;
    }
    return r;
}

void applyOptimistic(Card &c, Op::Kind k, const QString &actor, double now)
{
    c.error.clear();
    switch (k) {
    case Op::Claim:
        c.status = u"claimed"_s;
        c.claimedBy = actor;
        c.claimedAt = now;
        break;
    case Op::Release:
        c.status = u"open"_s;
        c.claimedBy.clear();
        c.claimedAt = 0;
        break;
    case Op::Close:
        c.status = u"closed"_s;
        c.closedBy = actor;
        c.closedAt = now;
        break;
    case Op::Reopen:
        c.status = u"open"_s;
        c.closedBy.clear();
        c.closedAt = 0;
        c.claimedBy.clear();
        c.claimedAt = 0;
        break;
    case Op::Unquarantine:
        c.status = u"open"_s;
        c.strikes = 0;
        c.strikeStep.clear();
        break;
    }
}

QList<MoveOption> moveOptions(const Card &c, const QString &me)
{
    QList<MoveOption> out;
    const Column from = columnOf(c.status);
    for (Column t : {Column::Ready, Column::InProgress, Column::Done}) {
        MoveOption o;
        o.id = columnId(t);
        const MoveResult m = moveTable(c, t, me);
        o.enabled = m.allowed;
        o.reason = m.refusal;
        if (t == Column::InProgress)
            o.text = from == Column::Done ? u"Reopen and start"_s : u"Start"_s, o.glyph = u"play"_s;
        else if (t == Column::Done)
            o.text = u"Mark done"_s, o.glyph = u"check"_s;
        else
            o.text = from == Column::Done ? u"Reopen"_s : from == Column::Tray ? u"Release from quarantine"_s : u"Hand back"_s,
            o.glyph = u"refresh"_s;
        out << o;
    }
    return out;
}

// ---- events ------------------------------------------------------------------------------------

namespace {
void clearClaim(Card &c)
{
    c.claimedBy.clear();
    c.claimedAt = 0;
}
}

EventEffect applyEvent(QHash<QString, Card> &cards, const QJsonObject &ev, const QSet<QString> &pending)
{
    EventEffect fx;
    const QString kind = ev.value(u"kind"_s).toString();
    const QJsonObject p = ev.value(u"payload"_s).toObject();
    const double ts = parseTime(ev.value(u"ts"_s));
    const QString taskId = !p.value(u"id"_s).toString().isEmpty() && !kind.startsWith(u"checklist"_s) && !kind.startsWith(u"comment"_s)
        ? p.value(u"id"_s).toString() : p.value(u"task_id"_s).toString();

    if (kind == u"task.created"_s) {
        Card c = Card::fromJson(p.value(u"task"_s).toObject());
        if (c.id.isEmpty())
            c.id = p.value(u"id"_s).toString();
        if (c.id.isEmpty()) {
            fx.refetchAll = true;
            return fx;
        }
        const bool had = cards.contains(c.id);
        if (pending.contains(c.id))
            return fx;
        c.isNew = !had;
        cards.insert(c.id, c);
        (had ? fx.changed : fx.added) << c.id;
        return fx;
    }
    if (kind == u"comment.added"_s || kind.startsWith(u"checklist."_s)) {
        fx.detailChanged = true;
        fx.detailId = taskId;
        if (kind == u"comment.added"_s && cards.contains(taskId))
            cards[taskId].comments++;
        return fx;
    }
    if (kind == u"relationship.added"_s) {
        fx.detailChanged = true;
        fx.detailId = p.value(u"from"_s).toString();
        return fx;
    }
    static const QSet<QString> known{u"task.updated"_s, u"task.claimed"_s, u"task.released"_s, u"task.closed"_s,
                                     u"task.reopened"_s, u"task.quarantined"_s, u"task.unquarantined"_s, u"task.parked"_s};
    if (taskId.isEmpty()) {
        fx.refetchAll = true;
        return fx;
    }
    if (!known.contains(kind) || !cards.contains(taskId)) {
        fx.refetch << taskId;
        return fx;
    }
    Card &c = cards[taskId];
    if (c.pending || pending.contains(taskId))
        return fx;
    c.error.clear();
    if (ts > 0)
        c.updatedAt = ts;
    if (kind == u"task.claimed"_s) {
        c.status = u"claimed"_s;
        c.claimedBy = p.value(u"claimed_by"_s).toString();
        c.claimedAt = ts;
    } else if (kind == u"task.released"_s) {
        c.status = u"open"_s;
        clearClaim(c);
    } else if (kind == u"task.closed"_s) {
        c.status = u"closed"_s;
        c.closedBy = p.value(u"closed_by"_s).toString();
        c.closedAt = ts;
    } else if (kind == u"task.reopened"_s) {
        c.status = u"open"_s;
        c.closedBy.clear();
        c.closedAt = 0;
        clearClaim(c);
    } else if (kind == u"task.quarantined"_s) {
        c.status = u"quarantined"_s;
        c.strikes = p.value(u"strike_count"_s).toInt(c.strikes);
        c.strikeStep = p.value(u"latest_strike"_s).toObject().value(u"step"_s).toString(c.strikeStep);
        clearClaim(c);
    } else if (kind == u"task.unquarantined"_s) {
        c.status = u"open"_s;
        c.strikes = 0;
        c.strikeStep.clear();
    } else if (kind == u"task.parked"_s) {
        c.status = u"parked"_s;
        clearClaim(c);
    } else { // task.updated
        const QJsonObject patch = p.value(u"patch"_s).toObject();
        for (auto it = patch.begin(); it != patch.end(); ++it) {
            const QString k = it.key();
            if (k == u"title"_s) c.title = it->toString();
            else if (k == u"body"_s) c.body = it->toString();
            else if (k == u"priority"_s) c.priority = it->toInt();
            else if (k == u"status"_s) c.status = it->toString();
            else if (k == u"assignee_id"_s) c.assignee = it->toString();
            else if (k == u"parent_task_id"_s) c.parentId = it->toString();
            else if (k == u"labels"_s) {
                c.labels.clear();
                for (const QJsonValue &l : it->toArray())
                    c.labels << l.toString();
            }
        }
        if (patch.isEmpty())
            fx.refetch << taskId;
    }
    fx.changed << taskId;
    return fx;
}

// ---- words -------------------------------------------------------------------------------------

QString refusalText(int status, const QString &message, const QString &holderName)
{
    const QString m = message.toLower();
    if (status == 409) {
        if (m.contains(u"already holds an active task"_s))
            return u"You already hold another card. Finish it or hand it back first."_s;
        if (m.contains(u"already claimed"_s))
            return holderName.isEmpty() ? u"Someone else already holds it."_s : u"Already held by %1."_s.arg(holderName);
        if (m.contains(u"not closed"_s))
            return u"It is not closed any more, so there is nothing to reopen."_s;
        if (m.contains(u"not claimed"_s))
            return u"It is not held by that person any more."_s;
        if (m.contains(u"not quarantined"_s))
            return u"It already left quarantine."_s;
        if (m.contains(u"cannot close"_s))
            return u"It cannot be closed from where it is."_s;
        return message.isEmpty() ? u"Someone changed this card first."_s : message;
    }
    if (status == 403)
        return u"You are not allowed to do that on this project."_s;
    if (status == 404)
        return u"That card is gone."_s;
    if (status == 401)
        return u"Sign in again to change cards."_s;
    if (status == 422 || status == 400)
        return message.isEmpty() ? u"The controller did not accept that change."_s : message;
    if (status == 0)
        return u"Can't reach your home device."_s;
    return u"The controller could not do that. Try again."_s;
}

QString ageText(double ts, qint64 nowMs)
{
    if (ts <= 0)
        return {};
    const qint64 s = qMax<qint64>(0, nowMs / 1000 - qint64(ts));
    if (s < 45)
        return u"now"_s;
    if (s < 3600)
        return QString::number(qMax<qint64>(1, s / 60)) + u"m"_s;
    if (s < 86400)
        return QString::number(s / 3600) + u"h"_s;
    const qint64 d = s / 86400;
    if (d < 14)
        return QString::number(d) + u"d"_s;
    if (d < 60)
        return QString::number(d / 7) + u"w"_s;
    return QString::number(d / 30) + u"mo"_s;
}

QString heldText(double since, qint64 nowMs)
{
    const QString a = ageText(since, nowMs);
    return a.isEmpty() ? QString() : (a == u"now"_s ? u"just now"_s : u"for "_s + a);
}

QString clockStamp(double ts)
{
    if (ts <= 0)
        return {};
    return QDateTime::fromMSecsSinceEpoch(qint64(ts * 1000)).toString(u"MMM d, HH:mm"_s);
}

} // namespace Taos::ProjectsApp
