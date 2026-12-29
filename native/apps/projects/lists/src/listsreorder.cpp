// SPDX-License-Identifier: AGPL-3.0-or-later
// Entry reordering for ListsEngine: optimistic local move, one in-flight POST at a time,
// and rollback on refusal without dropping concurrent adds or resurrecting deletions.
#include "listsengine.h"
#include "listorder.h"
#include "listsrows.h"

#include <QCoreApplication>
#include <QJsonObject>
#include <QSet>

using namespace Qt::StringLiterals;

namespace Taos::ProjectsApp {

using namespace ListsRows;

namespace {
QPair<int, int> visiblePlace(const QVariantList &ordered, const QString &entryId,
                             const QString &filterStatus, bool hideDone)
{
    int pos = -1;
    int total = 0;
    for (const QVariant &v : ordered) {
        const QVariantMap row = v.toMap();
        if (!ListOrder::isVisibleRow(row, filterStatus, hideDone))
            continue;
        if (row.value(u"id"_s).toString() == entryId)
            pos = total;
        ++total;
    }
    return {pos, total};
}
} // namespace

void ListsEngine::moveEntry(const QString &entryId, bool up)
{
    if (m_projectId.isEmpty() || m_selected.isEmpty())
        return;
    const QVariantList ordered = ListOrder::moveOne(m_entries, entryId, up, m_filter.status, m_filter.hideDone);
    if (ordered == m_entries)
        return;
    const int from = ListOrder::indexOf(m_entries, entryId);
    const QString text = m_entries.at(from).toMap().value(u"text"_s).toString();
    const auto [visPos, visTotal] = visiblePlace(ordered, entryId, m_filter.status, m_filter.hideDone);
    const QString words = (visPos >= 0 && visTotal > 0)
        ? (up
            ? QCoreApplication::translate("ListsEngine", "Moved %1 up to %2 of %3").arg(text).arg(visPos + 1).arg(visTotal)
            : QCoreApplication::translate("ListsEngine", "Moved %1 down to %2 of %3").arg(text).arg(visPos + 1).arg(visTotal))
        : QString();
    applyReorder(ordered, words);
}

void ListsEngine::moveEntryTo(const QString &entryId, int targetVisibleIndex)
{
    if (m_projectId.isEmpty() || m_selected.isEmpty())
        return;
    const QVariantList ordered = ListOrder::moveToVisibleIndex(m_entries, entryId, targetVisibleIndex, m_filter.status, m_filter.hideDone);
    if (ordered == m_entries)
        return;
    const int from = ListOrder::indexOf(m_entries, entryId);
    const int to = ListOrder::indexOf(ordered, entryId);
    const QString text = m_entries.at(from).toMap().value(u"text"_s).toString();
    const auto [visPos, visTotal] = visiblePlace(ordered, entryId, m_filter.status, m_filter.hideDone);
    const QString words = (visPos >= 0 && visTotal > 0)
        ? ((to < from)
            ? QCoreApplication::translate("ListsEngine", "Moved %1 up to %2 of %3").arg(text).arg(visPos + 1).arg(visTotal)
            : QCoreApplication::translate("ListsEngine", "Moved %1 down to %2 of %3").arg(text).arg(visPos + 1).arg(visTotal))
        : QString();
    applyReorder(ordered, words);
}

void ListsEngine::applyReorder(const QVariantList &ordered, const QString &announcement)
{
    if (!m_reorderInFlight) {
        m_reorderRollback.clear();
        for (const QVariant &v : std::as_const(m_entries)) {
            const QVariantMap row = v.toMap();
            if (!row.value(u"pending"_s).toBool())
                m_reorderRollback << row.value(u"id"_s).toString();
        }
    }
    m_entries = ordered;
    m_moveAnnouncement = announcement;
    setActionError({});
    Q_EMIT entriesChanged();
    Q_EMIT moveAnnouncementChanged();
    flushReorder();
}

void ListsEngine::rollbackReorder(const QStringList &savedOrder)
{
    QHash<QString, QVariantMap> current;
    for (const QVariant &v : std::as_const(m_entries)) {
        const QVariantMap row = v.toMap();
        current.insert(row.value(u"id"_s).toString(), row);
    }
    QVariantList restored;
    QSet<QString> placed;
    for (const QString &id : savedOrder) {
        if (current.contains(id)) {
            restored << current.value(id);
            placed.insert(id);
        }
    }
    for (const QVariant &v : std::as_const(m_entries)) {
        const QString id = v.toMap().value(u"id"_s).toString();
        if (!placed.contains(id))
            restored << v;
    }
    m_entries = restored;
    Q_EMIT entriesChanged();
}

void ListsEngine::flushReorder()
{
    Taos::Client *c = client();
    if (!c || m_projectId.isEmpty() || m_selected.isEmpty())
        return;
    if (m_reorderInFlight) {
        m_reorderQueued = true;
        return;
    }
    const QJsonArray body = ListOrder::body(m_entries);
    if (body.isEmpty())
        return;
    m_reorderInFlight = true;
    m_reorderQueued = false;
    m_reorderSent.clear();
    for (const QJsonValue &v : body)
        m_reorderSent << v.toObject().value(u"id"_s).toString();
    ++m_ticksOut;
    dropEntriesAnswers();
    const QString project = m_projectId;
    const QString listId = m_selected;
    c->http(u"POST"_s, u"%1/%2/entries/reorder"_s.arg(listsPath(), enc(listId)), {}, QJsonObject{{u"entries"_s, body}})
        ->then(this, [this, project, listId](const Taos::Result &r) {
            if (project != m_projectId)
                return;
            m_ticksOut = qMax(0, m_ticksOut - 1);
            if (listId != m_selected) {
                recoverEntries();
                return;
            }
            m_reorderInFlight = false;
            if (!r.ok()) {
                logFailure("reordering entries", r);
                clearMoveAnnouncement();
                setActionError(changeWords(Change::Reorder, r.error));
                m_reorderQueued = false;
                const QStringList back = m_reorderRollback;
                m_reorderRollback.clear();
                m_reorderSent.clear();
                rollbackReorder(back);
                recount(listId);
                recoverEntries();
                return;
            }
            if (m_reorderQueued) {
                m_reorderRollback = m_reorderSent;
                m_reorderQueued = false;
                flushReorder();
                return;
            }
            m_reorderRollback.clear();
            m_reorderSent.clear();
            recount(listId);
            recoverEntries();
        });
}

} // namespace Taos::ProjectsApp
