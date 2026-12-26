// SPDX-License-Identifier: AGPL-3.0-or-later
#include "listsengine.h"
#include "listorder.h"
#include "listsrows.h"

#include <QCoreApplication>
#include <QJsonObject>
#include <QUrl>
#include <QtQml/qqml.h>

using namespace Qt::StringLiterals;

namespace Taos::ProjectsApp {

using namespace ListsRows;

namespace {
// What went wrong, in the app's own words. The controller's text is never shown; it goes to the log.
QString loadWords(const Taos::Error &e)
{
    if (e.kind() == Taos::Error::Network)
        return QCoreApplication::translate("ListsEngine", "Can't reach the controller. Check the connection and try again.");
    if (e.kind() == Taos::Error::NotFound || e.kind() == Taos::Error::Forbidden)
        return QCoreApplication::translate("ListsEngine", "The lists of this project are not available to you.");
    return QCoreApplication::translate("ListsEngine", "The lists could not be loaded. Try again.");
}

QString refreshWords(const Taos::Error &e)
{
    if (e.kind() == Taos::Error::Network)
        return QCoreApplication::translate("ListsEngine", "Could not refresh: the controller cannot be reached. What you see may be out of date.");
    return QCoreApplication::translate("ListsEngine", "Could not refresh the lists. What you see may be out of date.");
}

QString entriesWords(const Taos::Error &e)
{
    if (e.kind() == Taos::Error::Network)
        return QCoreApplication::translate("ListsEngine", "Can't reach the controller. Check the connection and try again.");
    if (e.kind() == Taos::Error::NotFound)
        return QCoreApplication::translate("ListsEngine", "This list is no longer there.");
    return QCoreApplication::translate("ListsEngine", "The entries could not be loaded. Try again.");
}

} // namespace

ListsEngine::ListsEngine(QObject *parent) : QObject(parent) {}

void ListsEngine::registerTypes() { qmlRegisterType<ListsEngine>("Taos.Projects", 1, 0, "ListsEngine"); }

Taos::Client *ListsEngine::client() const { return m_client ? m_client.data() : Taos::defaultClient(); }

QString ListsEngine::listsPath() const { return u"/api/projects/%1/lists"_s.arg(enc(m_projectId)); }

void ListsEngine::setProjectId(const QString &id)
{
    if (id == m_projectId)
        return;
    m_projectId = id;
    // every answer still on its way belongs to the old project
    ++m_listsGen;
    ++m_entriesGen;
    m_lists.clear();
    m_entries.clear();
    m_counts.clear();
    m_selected.clear();
    m_creating = false;
    m_adding = 0;
    m_entriesOpenGen = -1;
    m_entriesMissed = false;
    m_listsOpenGen = -1;
    m_listsMissed = false;
    m_renamesOut = 0;
    m_ticksOut = 0;
    m_countStamp.clear();
    m_stale = true;
    // the filter and the hide setting belong to this project, not to the page
    m_filter.load(m_filters, m_projectId);
    setActionError({});
    setRefreshError({});
    Q_EMIT projectIdChanged();
    Q_EMIT listsChanged();
    Q_EMIT entriesChanged();
    Q_EMIT selectionChanged();
    Q_EMIT busyChanged();
    setEntriesState(u"none"_s);
    setState(u"loading"_s);
    if (m_active && !m_projectId.isEmpty())
        refresh();
}

void ListsEngine::setActive(bool a)
{
    if (a == m_active)
        return;
    m_active = a;
    Q_EMIT activeChanged();
    // coming on screen asks once, so a list changed elsewhere shows; the rows stay while the answer is on its way
    if (m_active && !m_projectId.isEmpty())
        refresh();
}

void ListsEngine::setState(const QString &s, const QString &err)
{
    if (s == m_state && err == m_error)
        return;
    m_state = s;
    m_error = err;
    Q_EMIT stateChanged();
}

void ListsEngine::setRefreshError(const QString &e)
{
    if (e == m_refreshError)
        return;
    m_refreshError = e;
    Q_EMIT refreshErrorChanged();
}

void ListsEngine::setEntriesState(const QString &s, const QString &err)
{
    if (s == m_entriesState && err == m_entriesError)
        return;
    m_entriesState = s;
    m_entriesError = err;
    Q_EMIT entriesStateChanged();
}

void ListsEngine::setActionError(const QString &e)
{
    if (e == m_actionError)
        return;
    m_actionError = e;
    Q_EMIT actionErrorChanged();
}

void ListsEngine::clearActionError() { setActionError({}); }

int ListsEngine::listIndex(const QString &listId) const
{
    for (int i = 0; i < m_lists.size(); ++i)
        if (m_lists.at(i).toMap().value(u"id"_s).toString() == listId)
            return i;
    return -1;
}

int ListsEngine::entryIndex(const QString &entryId) const
{
    for (int i = 0; i < m_entries.size(); ++i)
        if (m_entries.at(i).toMap().value(u"id"_s).toString() == entryId)
            return i;
    return -1;
}

QVariantMap ListsEngine::selectedList() const
{
    const int i = listIndex(m_selected);
    return i < 0 ? QVariantMap() : m_lists.at(i).toMap();
}

void ListsEngine::refresh()
{
    Taos::Client *c = client();
    if (m_projectId.isEmpty() || !c || !m_active)
        return;
    m_stale = false;
    const int gen = ++m_listsGen;
    m_listsOpenGen = gen;
    const QString project = m_projectId;
    if (m_lists.isEmpty() && m_state != u"ready"_s)
        setState(u"loading"_s);
    c->http(u"GET"_s, listsPath())->then(this, [this, gen, project](const Taos::Result &r) {
        if (m_listsOpenGen == gen)
            m_listsOpenGen = -1;
        if (gen != m_listsGen || project != m_projectId)
            return;
        // a rename is still on its way: this answer may hold the old name, so ask again once it is answered
        if (m_renamesOut > 0) {
            m_listsMissed = true;
            return;
        }
        if (!r.ok()) {
            logFailure("loading the lists", r);
            // rows already shown stay, with one line that says the refresh failed
            if (m_state == u"ready"_s) {
                setRefreshError(refreshWords(r.error));
            } else {
                setState(u"error"_s, loadWords(r.error));
            }
            return;
        }
        applyLists(r.value.toObject().value(u"items"_s).toArray());
        setRefreshError({});
        setState(u"ready"_s);
        fetchCounts(gen);
        if (!m_selected.isEmpty())
            fetchEntries(m_selected, ++m_entriesGen);
    });
}

void ListsEngine::applyLists(const QJsonArray &rows)
{
    QVariantList next;
    for (const QJsonValue &v : rows) {
        QVariantMap row = listRow(v.toObject());
        const QString id = row.value(u"id"_s).toString();
        if (m_counts.contains(id)) {
            const auto c = m_counts.value(id);
            row.insert(u"openCount"_s, c.first);
            row.insert(u"entryCount"_s, c.second);
            row.insert(u"countsKnown"_s, true);
            row.insert(u"countText"_s, QString::number(c.first));
        }
        next << row;
    }
    m_lists = next;
    Q_EMIT listsChanged();
    // keep the chosen list while it is still there; otherwise the first one
    QString sel = m_selected;
    if (listIndex(sel) < 0)
        sel = m_lists.isEmpty() ? QString() : m_lists.first().toMap().value(u"id"_s).toString();
    if (sel != m_selected) {
        m_selected = sel;
        m_entries.clear();
        Q_EMIT entriesChanged();
        setEntriesState(sel.isEmpty() ? u"none"_s : u"loading"_s);
    }
    if (m_selected.isEmpty()) {
        m_entries.clear();
        Q_EMIT entriesChanged();
        setEntriesState(u"none"_s);
    }
    Q_EMIT selectionChanged();
}

void ListsEngine::fetchCounts(int gen)
{
    Taos::Client *c = client();
    if (!c)
        return;
    const QString project = m_projectId;
    for (const QVariant &v : std::as_const(m_lists)) {
        const QString id = v.toMap().value(u"id"_s).toString();
        const int stamp = m_countStamp.value(id);
        c->http(u"GET"_s, u"%1/%2/entries"_s.arg(listsPath(), enc(id)))->then(this, [this, gen, stamp, project, id](const Taos::Result &r) {
            if (project != m_projectId || gen != m_listsGen)
                return;
            // the count changed here after this answer was asked: the newer count stays
            if (stamp != m_countStamp.value(id))
                return;
            if (!r.ok()) {
                logFailure("counting a list", r);
                return;   // the count stays unknown, never zero
            }
            int open = 0, all = 0;
            for (const QJsonValue &e : r.value.toObject().value(u"items"_s).toArray()) {
                const QJsonValue d = e.toObject().value(u"done"_s);
                ++all;
                if (!(d.isBool() ? d.toBool() : d.toInt() != 0))
                    ++open;
            }
            m_counts.insert(id, {open, all});
            const int i = listIndex(id);
            if (i < 0)
                return;
            QVariantMap row = m_lists.at(i).toMap();
            row.insert(u"openCount"_s, open);
            row.insert(u"entryCount"_s, all);
            row.insert(u"countsKnown"_s, true);
            row.insert(u"countText"_s, QString::number(open));
            m_lists[i] = row;
            Q_EMIT listsChanged();
            Q_EMIT selectionChanged();
        });
    }
}

void ListsEngine::selectList(const QString &listId)
{
    if (listId == m_selected || listIndex(listId) < 0)
        return;
    m_selected = listId;
    ++m_entriesGen;   // an answer for the list just left is dropped
    m_entries.clear();
    Q_EMIT entriesChanged();
    Q_EMIT selectionChanged();
    setEntriesState(u"loading"_s);
    if (m_active)
        fetchEntries(listId, m_entriesGen);
    else
        m_stale = true;
}

void ListsEngine::fetchEntries(const QString &listId, int gen)
{
    Taos::Client *c = client();
    if (!c || listId.isEmpty())
        return;
    if (m_entries.isEmpty())
        setEntriesState(u"loading"_s);
    const QString project = m_projectId;
    m_entriesOpenGen = gen;
    c->http(u"GET"_s, u"%1/%2/entries"_s.arg(listsPath(), enc(listId)))->then(this, [this, gen, project, listId](const Taos::Result &r) {
        if (m_entriesOpenGen == gen)
            m_entriesOpenGen = -1;
        if (gen != m_entriesGen || project != m_projectId || listId != m_selected)
            return;
        // a tick or an edit is still on its way: this answer may hold the old values, so ask again once it is answered
        if (m_ticksOut > 0) {
            m_entriesMissed = true;
            return;
        }
        if (!r.ok()) {
            logFailure("loading the entries", r);
            if (m_entries.isEmpty())
                setEntriesState(u"error"_s, entriesWords(r.error));
            else
                setEntriesState(u"ready"_s);
            if (m_state == u"ready"_s && !m_entries.isEmpty())
                setRefreshError(refreshWords(r.error));
            return;
        }
        applyEntries(r.value.toObject().value(u"items"_s).toArray());
        setEntriesState(u"ready"_s);
    });
}

QString ListsEngine::filterNote() const
{
    const int hidden = m_filter.hiddenCount(m_entries);
    if (hidden == 0)
        return QString();
    return QCoreApplication::translate("ListsEngine", "%1 hidden").arg(hidden);
}

void ListsEngine::setFilterStatus(const QString &status)
{
    if (!ListOrder::setFilterStatus(m_filter, m_filters, m_projectId, status))
        return;
    Q_EMIT filterChanged();
    Q_EMIT entriesChanged();
}

void ListsEngine::setHideDone(bool hide)
{
    if (!ListOrder::setHideDone(m_filter, m_filters, m_projectId, hide))
        return;
    Q_EMIT filterChanged();
    Q_EMIT entriesChanged();
}

void ListsEngine::moveEntry(const QString &entryId, bool up)
{
    if (m_projectId.isEmpty() || m_selected.isEmpty())
        return;
    // the order the controller stores, not the rows shown: hidden entries keep their place
    const QVariantList ordered = ListOrder::moveOne(m_entries, entryId, up);
    if (ordered == m_entries)
        return;
    const int from = ListOrder::indexOf(m_entries, entryId);
    const int to = ListOrder::indexOf(ordered, entryId);
    const QVariantMap moved = m_entries.at(from).toMap();
    const QString words = up ? QCoreApplication::translate("ListsEngine", "Moved %1 up to %2 of %3").arg(moved.value(u"text"_s).toString()).arg(to + 1).arg(ordered.size())
                            : QCoreApplication::translate("ListsEngine", "Moved %1 down to %2 of %3").arg(moved.value(u"text"_s).toString()).arg(to + 1).arg(ordered.size());
    Taos::Client *c = client();
    if (!c)
        return;
    setActionError({});
    const QString project = m_projectId;
    const QString listId = m_selected;
    const QJsonArray body = ListOrder::body(ordered);
    // one request for the whole list
    c->http(u"POST"_s, u"%1/%2/entries/reorder"_s.arg(listsPath(), enc(listId)), {}, QJsonObject{{u"entries"_s, body}})
        ->then(this, [this, project, listId, words, ordered](const Taos::Result &r) {
            if (project != m_projectId)
                return;
            if (!r.ok()) {
                logFailure("reordering entries", r);
                setActionError(changeWords(Change::Reorder, r.error));
                return;
            }
            // apply the new order, keeping every row as it was except the positions
            QVariantMap byId;
            for (const QVariant &v : std::as_const(m_entries))
                byId.insert(v.toMap().value(u"id"_s).toString(), v.toMap());
            QVariantList next;
            for (const QVariant &v : std::as_const(ordered)) {
                const QVariantMap m = byId.value(v.toMap().value(u"id"_s).toString()).toMap();
                next << m;
            }
            m_entries = next;
            Q_EMIT entriesChanged();
            recount(listId);
            m_moveAnnouncement = words;
            Q_EMIT moveAnnouncementChanged();
        });
}

void ListsEngine::rebuildCategories()
{
    QVariantList cats;
    for (const QVariant &v : std::as_const(m_entries)) {
        const QString c = v.toMap().value(u"category"_s).toString();
        if (c.isEmpty() || cats.contains(c))
            continue;
        cats << c;
    }
    if (cats == m_categories)
        return;
    m_categories = cats;
    Q_EMIT categoriesChanged();
}

void ListsEngine::applyEntries(const QJsonArray &rows)
{
    QVariantList next;
    for (const QJsonValue &v : rows)
        next << entryRow(v.toObject());
    // entries still on their way to the controller stay at the end
    for (const QVariant &v : std::as_const(m_entries))
        if (v.toMap().value(u"pending"_s).toBool())
            next << v;
    m_entries = next;
    Q_EMIT entriesChanged();
    rebuildCategories();
    recount(m_selected);
}

void ListsEngine::recount(const QString &listId)
{
    if (listId != m_selected)
        return;
    int open = 0, all = 0;
    for (const QVariant &v : std::as_const(m_entries)) {
        const QVariantMap m = v.toMap();
        if (m.value(u"pending"_s).toBool())
            continue;
        ++all;
        if (!m.value(u"done"_s).toBool())
            ++open;
    }
    m_counts.insert(listId, {open, all});
    const int i = listIndex(listId);
    if (i < 0)
        return;
    QVariantMap row = m_lists.at(i).toMap();
    if (row.value(u"countsKnown"_s).toBool() && row.value(u"openCount"_s).toInt() == open && row.value(u"entryCount"_s).toInt() == all)
        return;
    row.insert(u"openCount"_s, open);
    row.insert(u"entryCount"_s, all);
    row.insert(u"countsKnown"_s, true);
    row.insert(u"countText"_s, QString::number(open));
    m_lists[i] = row;
    ++m_countStamp[listId];
    Q_EMIT listsChanged();
    Q_EMIT selectionChanged();
}

void ListsEngine::dropEntriesAnswers()
{
    if (m_entriesOpenGen == m_entriesGen && m_entriesOpenGen >= 0)
        m_entriesMissed = true;
    ++m_entriesGen;
    m_entriesOpenGen = -1;
}

void ListsEngine::recoverEntries()
{
    if (!m_entriesMissed || m_ticksOut > 0)
        return;
    m_entriesMissed = false;
    if (m_active && !m_selected.isEmpty())
        fetchEntries(m_selected, ++m_entriesGen);
    else
        m_stale = true;
}

void ListsEngine::dropListsAnswers()
{
    if (m_listsOpenGen < 0)
        return;
    m_listsMissed = true;
    ++m_listsGen;
    m_listsOpenGen = -1;
}

void ListsEngine::recoverLists()
{
    if (!m_listsMissed)
        return;
    m_listsMissed = false;
    if (m_active && !m_projectId.isEmpty())
        refresh();
    else
        m_stale = true;
}

} // namespace Taos::ProjectsApp
