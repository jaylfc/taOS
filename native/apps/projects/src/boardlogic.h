// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// Pure logic of the Projects board: no QML, no network. Status to column, ordering, grouping into lanes,
// filter and search, the move table (what a drop or a menu choice means as controller calls, with the
// refusals), applying a live event to the in-memory set, and optimistic change with rollback.
#include <QDateTime>
#include <QHash>
#include <QJsonObject>
#include <QList>
#include <QSet>
#include <QString>
#include <QStringList>
#include <QVariantMap>

namespace Taos::ProjectsApp {

enum class Column { Ready, InProgress, Done, Tray, None };

struct Card
{
    QString id, projectId, parentId, title, body, status, assignee, claimedBy, closedBy, createdBy;
    int priority = 0;
    QStringList labels;
    double createdAt = 0, updatedAt = 0, claimedAt = 0, closedAt = 0;
    int strikes = 0;
    QString strikeStep;
    // local only
    int comments = 0;              ///< live comment events seen since load (the inspector refetches)
    bool pending = false;          ///< an action is in flight
    QString pendingText;           ///< "Starting", "Closing", ...
    QString error;                 ///< a refusal, in the person's words, shown on the tile
    bool isNew = false;            ///< arrived while the board was open (fade in)

    static Card fromJson(const QJsonObject &o);
    QJsonObject toJson() const;
    /// The person or agent who holds it, or who it is assigned to.
    QString holder() const { return !claimedBy.isEmpty() ? claimedBy : assignee; }
    bool blocked() const;          ///< a `blocked-on:<id>` label
};

double parseTime(const QJsonValue &v);

Column columnOf(const QString &status);
QString columnId(Column c);
QString columnTitle(Column c);
Column columnFromId(const QString &id);

/// Ready: priority (high first), then oldest first. In progress: longest held first. Done: newest first.
void sortCards(QList<Card> &cards, Column c);
bool lessInColumn(const Card &a, const Card &b, Column c);

struct Filters
{
    QString search;
    QStringList assignees, labels;
    QList<int> priorities;
    bool hideFinished = false;
    bool any() const { return !search.isEmpty() || !assignees.isEmpty() || !labels.isEmpty() || !priorities.isEmpty() || hideFinished; }
    int activeCount() const;
};
/// Search matches id, title, body and labels, case insensitive, every word. Assignee filter is holder or assignee.
/// When hideFinished is true, cards with status "closed" are excluded.
bool matches(const Card &c, const Filters &f);

enum class GroupBy { Assignee, Parent, Label, Priority };
GroupBy groupFromId(const QString &id);
struct LaneKey { QString key, title, subtitle; };
/// The lane a card belongs to for a grouping ("" key is the lane of nobody, no parent, no label).
LaneKey laneOf(const Card &c, GroupBy g, const QHash<QString, Card> *all = nullptr);
QString priorityName(int p);

// ---- moves --------------------------------------------------------------------------------------
struct Op
{
    enum Kind { Claim, Release, Close, Reopen, Unquarantine } kind;
    QString actor;   ///< who the controller records the action as
};
struct MoveResult
{
    bool allowed = false;
    QList<Op> ops;
    QString refusal;     ///< plain words when not allowed
    QString pendingText; ///< what the tile says while it runs
    Column target = Column::None;
};
/// What dropping `c` on `target` (or choosing it in the move menu) means. `me` is the person's id.
MoveResult moveTable(const Card &c, Column target, const QString &me);
/// The status a card has after `op` succeeds (the optimistic state).
void applyOptimistic(Card &c, Op::Kind k, const QString &actor, double now);

/// One entry of the move menu.
struct MoveOption { QString id, text, glyph; bool enabled; QString reason; };
QList<MoveOption> moveOptions(const Card &c, const QString &me);

// ---- events -------------------------------------------------------------------------------------
struct EventEffect
{
    QStringList changed;     ///< ids of cards changed in place
    QStringList added;       ///< ids of cards created
    QStringList refetch;     ///< unknown kind or a change the payload cannot express: refetch these cards
    bool refetchAll = false; ///< a kind without a card to name
    bool detailChanged = false; ///< the open card's comments, checklist or relationships changed
    QString detailId;
};
/// Apply one `{kind, payload, ts}` event to `cards` in place. Applying twice gives the same set (an echo of
/// the person's own action is harmless). Cards in `pending` are not touched: the reply of their action wins.
EventEffect applyEvent(QHash<QString, Card> &cards, const QJsonObject &ev, const QSet<QString> &pending);

// ---- errors -------------------------------------------------------------------------------------
/// The controller's refusal in the person's words. `message` is its `error` text, `status` the HTTP status.
QString refusalText(int status, const QString &message, const QString &holderName = {});

// ---- small formatting -----------------------------------------------------------------------------
QString ageText(double ts, qint64 nowMs);          ///< "now", "5m", "3h", "2d", "6w", "4mo"
QString heldText(double since, qint64 nowMs);      ///< "for 2h"
QString clockStamp(double ts);                     ///< "Dec 6, 14:05"

} // namespace Taos::ProjectsApp
