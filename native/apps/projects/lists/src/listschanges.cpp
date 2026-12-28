// SPDX-License-Identifier: AGPL-3.0-or-later
// The changes the Lists tab makes: creating and deleting a list, adding, ticking and removing an entry.
// A tick and an add show at once and roll back with a plain message when the controller refuses.
#include "listsengine.h"
#include "listsrows.h"

#include <QCoreApplication>
#include <QJsonObject>
#include <QMetaType>
#include <QStringList>
#include <QUrl>

using namespace Qt::StringLiterals;

namespace Taos::ProjectsApp {

using namespace ListsRows;


void ListsEngine::createList(const QString &title)
{
    Taos::Client *c = client();
    const QString name = title.trimmed();
    if (m_projectId.isEmpty() || !c || name.isEmpty() || m_creating)
        return;
    m_creating = true;
    Q_EMIT busyChanged();
    setActionError({});
    const QString project = m_projectId;
    c->http(u"POST"_s, listsPath(), {}, QJsonObject{{u"title"_s, name}})->then(this, [this, project](const Taos::Result &r) {
        if (project != m_projectId)
            return;
        m_creating = false;
        Q_EMIT busyChanged();
        if (!r.ok()) {
            logFailure("creating a list", r);
            setActionError(changeWords(Change::CreateList, r.error));
            return;
        }
        // a lists answer asked before this one does not know the new list
        ++m_listsGen;
        const QVariantMap row = listRow(r.value.toObject());
        const QString id = row.value(u"id"_s).toString();
        if (listIndex(id) < 0)
            m_lists << row;
        m_counts.insert(id, {0, 0});
        Q_EMIT listsChanged();
        m_selected = id;
        ++m_entriesGen;
        m_entries.clear();
        Q_EMIT entriesChanged();
        setEntriesState(u"ready"_s);
        recount(id);
        Q_EMIT selectionChanged();
        if (m_state != u"ready"_s)
            setState(u"ready"_s);
        Q_EMIT listCreated(id);
        if (m_active)
            refresh();
    });
}

void ListsEngine::deleteList(const QString &listId)
{
    Taos::Client *c = client();
    if (m_projectId.isEmpty() || !c || listIndex(listId) < 0)
        return;
    setActionError({});
    const QString project = m_projectId;
    c->http(u"DELETE"_s, u"%1/%2"_s.arg(listsPath(), enc(listId)))->then(this, [this, project, listId](const Taos::Result &r) {
        if (project != m_projectId)
            return;
        if (!r.ok()) {
            logFailure("deleting a list", r);
            setActionError(changeWords(Change::DeleteList, r.error));
            if (r.error.kind() != Taos::Error::NotFound)
                return;
        }
        ++m_listsGen;
        const int i = listIndex(listId);
        if (i >= 0)
            m_lists.removeAt(i);
        m_counts.remove(listId);
        Q_EMIT listsChanged();
        if (m_selected == listId) {
            ++m_entriesGen;
            m_selected = m_lists.isEmpty() ? QString() : m_lists.first().toMap().value(u"id"_s).toString();
            m_entries.clear();
            Q_EMIT entriesChanged();
            setEntriesState(m_selected.isEmpty() ? u"none"_s : u"loading"_s);
            if (!m_selected.isEmpty() && m_active)
                fetchEntries(m_selected, m_entriesGen);
        }
        Q_EMIT selectionChanged();
        // the bump above dropped the count answers on their way for the other lists: ask again, as createList does
        if (m_active)
            refresh();
        else
            m_stale = true;
    });
}

void ListsEngine::addEntry(const QString &text)
{
    Taos::Client *c = client();
    const QString t = text.trimmed();
    if (m_projectId.isEmpty() || !c || t.isEmpty() || m_selected.isEmpty())
        return;
    setActionError({});
    const QString project = m_projectId;
    const QString listId = m_selected;
    const QString pendingId = u"pending-%1"_s.arg(++m_pendingSeq);
    QVariantMap pending{{u"id"_s, pendingId}, {u"listId"_s, listId}, {u"text"_s, t}, {u"done"_s, false},
                        {u"status"_s, u"new"_s}, {u"category"_s, QString()}, {u"position"_s, 0}, {u"pending"_s, true}};
    m_entries << pending;
    Q_EMIT entriesChanged();
    if (m_entriesState != u"ready"_s)
        setEntriesState(u"ready"_s);
    ++m_adding;
    Q_EMIT busyChanged();
    c->http(u"POST"_s, u"%1/%2/entries"_s.arg(listsPath(), enc(listId)), {}, QJsonObject{{u"text"_s, t}})
        ->then(this, [this, project, listId, pendingId, t](const Taos::Result &r) {
            if (project != m_projectId)
                return;
            m_adding = qMax(0, m_adding - 1);
            Q_EMIT busyChanged();
            const int i = listId == m_selected ? entryIndex(pendingId) : -1;
            if (!r.ok()) {
                logFailure("adding an entry", r);
                if (i >= 0) {
                    m_entries.removeAt(i);
                    Q_EMIT entriesChanged();
                }
                // the text goes back only while its own list is still the chosen one
                const bool sameList = listId == m_selected;
                setActionError(changeWords(Change::AddEntry, r.error, sameList));
                if (sameList)
                    Q_EMIT entryRefused(t, listId);
                return;
            }
            ++m_countStamp[listId];
            // another list is shown now: its entries, perhaps still on their way, have nothing to do with this
            if (listId != m_selected)
                return;
            // an entries answer asked before this one does not know the new entry
            dropEntriesAnswers();
            const QVariantMap row = entryRow(r.value.toObject());
            const int already = entryIndex(row.value(u"id"_s).toString());
            if (i >= 0) {
                if (already >= 0 && already != i)
                    m_entries.removeAt(i);
                else
                    m_entries[i] = row;
            } else if (already < 0) {
                m_entries << row;
            }
            Q_EMIT entriesChanged();
            setEntriesState(u"ready"_s);
            recount(listId);
            Q_EMIT entryAdded();
            recoverEntries();
        });
}

void ListsEngine::setDone(const QString &entryId, bool done)
{
    Taos::Client *c = client();
    const int i = entryIndex(entryId);
    if (m_projectId.isEmpty() || !c || i < 0 || m_selected.isEmpty())
        return;
    QVariantMap row = m_entries.at(i).toMap();
    if (row.value(u"pending"_s).toBool() || row.value(u"done"_s).toBool() == done)
        return;
    const bool before = row.value(u"done"_s).toBool();
    row.insert(u"done"_s, done);
    m_entries[i] = row;
    Q_EMIT entriesChanged();
    recount(m_selected);
    setActionError({});
    // an entries answer asked before this tick may hold the old done value
    ++m_ticksOut;
    dropEntriesAnswers();
    ++m_countStamp[m_selected];
    const QString project = m_projectId;
    const QString listId = m_selected;
    c->http(u"PATCH"_s, u"%1/%2/entries/%3"_s.arg(listsPath(), enc(listId), enc(entryId)), {}, QJsonObject{{u"done"_s, done}})
        ->then(this, [this, project, listId, entryId, before](const Taos::Result &r) {
            if (project != m_projectId) {
                return;
            }
            m_ticksOut = qMax(0, m_ticksOut - 1);
            if (listId != m_selected) {
                recoverEntries();
                return;
            }
            if (r.ok()) {
                recoverEntries();
                return;
            }
            logFailure("ticking an entry", r);
            const int j = entryIndex(entryId);
            if (j >= 0) {
                QVariantMap back = m_entries.at(j).toMap();
                back.insert(u"done"_s, before);
                m_entries[j] = back;
                Q_EMIT entriesChanged();
                recount(listId);
            }
            setActionError(changeWords(Change::Tick, r.error));
            recoverEntries();
        });
}

void ListsEngine::deleteEntry(const QString &entryId)
{
    Taos::Client *c = client();
    const int i = entryIndex(entryId);
    if (m_projectId.isEmpty() || !c || i < 0 || m_selected.isEmpty())
        return;
    setActionError({});
    const QString project = m_projectId;
    const QString listId = m_selected;
    c->http(u"DELETE"_s, u"%1/%2/entries/%3"_s.arg(listsPath(), enc(listId), enc(entryId)))
        ->then(this, [this, project, listId, entryId](const Taos::Result &r) {
            if (project != m_projectId)
                return;
            if (!r.ok()) {
                logFailure("removing an entry", r);
                setActionError(changeWords(Change::RemoveEntry, r.error));
                if (r.error.kind() != Taos::Error::NotFound)
                    return;
            }
            dropEntriesAnswers();
            ++m_countStamp[listId];
            if (listId != m_selected) {
                recoverEntries();
                return;
            }
            const int j = entryIndex(entryId);
            if (j >= 0) {
                m_entries.removeAt(j);
                Q_EMIT entriesChanged();
            }
            recount(listId);
            recoverEntries();
        });
}

namespace {

// A null or missing value means "do not change". An empty string is a real value (it clears a category).
bool leaveField(const QVariant &v)
{
    if (!v.isValid())
        return true;
    const int type = v.metaType().id();
    if (type == QMetaType::UnknownType || type == QMetaType::Nullptr)
        return true;
    return type == QMetaType::QString && v.toString().isNull();
}

const QStringList kStatuses{u"new"_s, u"seen"_s, u"actioned"_s, u"discuss"_s};

} // namespace

void ListsEngine::setEntry(const QString &entryId, const QVariantMap &fields)
{
    Taos::Client *c = client();
    const int i = entryIndex(entryId);
    if (m_projectId.isEmpty() || !c || i < 0 || m_selected.isEmpty())
        return;
    QVariantMap row = m_entries.at(i).toMap();
    const QString oldText = row.value(u"text"_s).toString();
    const QString oldStatus = row.value(u"status"_s).toString();
    const QString oldCategory = row.value(u"category"_s).toString();
    QJsonObject body;
    if (fields.contains(u"text"_s) && !leaveField(fields.value(u"text"_s))) {
        const QString text = fields.value(u"text"_s).toString().trimmed();
        // a blank text is not a change: the editor stays open and nothing is written
        if (!text.isEmpty() && text != oldText) {
            body.insert(u"text"_s, text);
            row.insert(u"text"_s, text);
        }
    }
    if (fields.contains(u"status"_s) && !leaveField(fields.value(u"status"_s))) {
        const QString status = fields.value(u"status"_s).toString();
        if (kStatuses.contains(status) && status != oldStatus) {
            body.insert(u"status"_s, status);
            row.insert(u"status"_s, status);
        }
    }
    if (fields.contains(u"category"_s) && !leaveField(fields.value(u"category"_s))) {
        const QString category = fields.value(u"category"_s).toString();
        if (category != oldCategory) {
            // QJsonValue turns a null QString into JSON null, which would not clear. Keep a real empty string.
            body.insert(u"category"_s, category.isNull() ? QStringLiteral("") : category);
            row.insert(u"category"_s, category);
        }
    }
    if (body.isEmpty())
        return;
    m_entries[i] = row;
    Q_EMIT entriesChanged();
    rebuildCategories();
    setActionError({});
    // an entries answer asked before this one is answered does not know the new words; the counts do not move here
    ++m_ticksOut;
    dropEntriesAnswers();
    const QString project = m_projectId;
    const QString listId = m_selected;
    c->http(u"PATCH"_s, u"%1/%2/entries/%3"_s.arg(listsPath(), enc(listId), enc(entryId)), {}, body)
        ->then(this, [this, project, listId, entryId, oldText, oldStatus, oldCategory, body](const Taos::Result &r) {
            if (project != m_projectId) {
                return;
            }
            m_ticksOut = qMax(0, m_ticksOut - 1);
            if (listId != m_selected) {
                recoverEntries();
                return;
            }
            if (r.ok()) {
                recoverEntries();
                return;
            }
            logFailure("editing an entry", r);
            const int j = entryIndex(entryId);
            if (j >= 0) {
                QVariantMap back = m_entries.at(j).toMap();
                // only what still shows the refused value goes back: a newer change of the same field stays
                const auto undo = [&back, &body](const QString &key, const QString &old) {
                    if (body.contains(key) && back.value(key).toString() == body.value(key).toString())
                        back.insert(key, old);
                };
                undo(u"text"_s, oldText);
                undo(u"status"_s, oldStatus);
                undo(u"category"_s, oldCategory);
                m_entries[j] = back;
                Q_EMIT entriesChanged();
                rebuildCategories();
            }
            setActionError(changeWords(Change::EditEntry, r.error));
            recoverEntries();
        });
}

void ListsEngine::renameList(const QString &listId, const QString &title)
{
    Taos::Client *c = client();
    const int i = listIndex(listId);
    if (m_projectId.isEmpty() || !c || i < 0)
        return;
    const QString name = title.trimmed();
    if (name.isEmpty())
        return;
    const QString oldTitle = m_lists.at(i).toMap().value(u"title"_s).toString();
    if (name == oldTitle)
        return;
    QVariantMap row = m_lists.at(i).toMap();
    row.insert(u"title"_s, name);
    m_lists[i] = row;
    Q_EMIT listsChanged();
    Q_EMIT selectionChanged();
    setActionError({});
    // a lists answer asked before this rename still carries the old name
    ++m_renamesOut;
    dropListsAnswers();
    const QString project = m_projectId;
    c->http(u"PATCH"_s, u"%1/%2"_s.arg(listsPath(), enc(listId)), {}, QJsonObject{{u"title"_s, name}})
        ->then(this, [this, project, listId, oldTitle, name](const Taos::Result &r) {
            if (project != m_projectId)
                return;
            m_renamesOut = qMax(0, m_renamesOut - 1);
            if (!r.ok()) {
                logFailure("renaming a list", r);
                const int j = listIndex(listId);
                if (j >= 0 && m_lists.at(j).toMap().value(u"title"_s).toString() == name) {
                    QVariantMap back = m_lists.at(j).toMap();
                    back.insert(u"title"_s, oldTitle);
                    m_lists[j] = back;
                    Q_EMIT listsChanged();
                    Q_EMIT selectionChanged();
                }
                setActionError(changeWords(Change::RenameList, r.error));
            }
            recoverLists();
        });
}

} // namespace Taos::ProjectsApp

namespace {
void registerListsTypes() { Taos::ProjectsApp::ListsEngine::registerTypes(); }
}
Q_COREAPP_STARTUP_FUNCTION(registerListsTypes)
