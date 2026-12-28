// SPDX-License-Identifier: AGPL-3.0-or-later
// The writing half of NotesEngine: the drafts, the question before unsaved text is left behind, and saving.
#include "notesengine.h"

#include <QCoreApplication>
#include <QJsonObject>
#include <QUrl>

using namespace Qt::StringLiterals;

namespace Taos::ProjectsApp {

namespace {
QString enc(const QString &s) { return QString::fromLatin1(QUrl::toPercentEncoding(s)); }

// What went wrong, in the app's own words. The controller's text is never shown.
QString saveWords(const Taos::Error &e)
{
    if (e.kind() == Taos::Error::Network)
        return QCoreApplication::translate("NotesEngine", "The note was not saved: the controller cannot be reached. Your text is kept.");
    if (e.kind() == Taos::Error::NotFound)
        return QCoreApplication::translate("NotesEngine", "The note was not saved: it no longer exists.");
    if (e.kind() == Taos::Error::Forbidden)
        return QCoreApplication::translate("NotesEngine", "The note was not saved: you are not allowed to change notes here.");
    return QCoreApplication::translate("NotesEngine", "The note was not saved. Your text is kept; try again.");
}
QString deletedElsewhere()
{
    return QCoreApplication::translate("NotesEngine", "This note was deleted somewhere else. Your text is kept: saving it again makes a new note.");
}
// person id -> project id -> the text that person had not saved when they were signed out
using KeptDrafts = QHash<QString, QHash<QString, NoteDraft>>;
constexpr char keptDrafts[] = "_noteDrafts";
} // namespace

// ---- the draft ----------------------------------------------------------------------------------------------------

void NotesEngine::setDraftTitle(const QString &s)
{
    const auto d = m_drafts.find(m_projectId);
    if (d == m_drafts.end() || d->title == s)
        return;
    d->title = s;
    Q_EMIT draftChanged();
}

void NotesEngine::setDraftBody(const QString &s)
{
    const auto d = m_drafts.find(m_projectId);
    if (d == m_drafts.end() || d->body == s)
        return;
    d->body = s;
    Q_EMIT draftChanged();
}

void NotesEngine::startNew()
{
    if (!m_projectId.isEmpty() && !m_busy && !askBefore(u"new"_s))
        go(u"new"_s, {});
}

void NotesEngine::openNote(const QString &noteId)
{
    if (m_busy || (draftDirty() && draft().noteId == noteId) || askBefore(u"open"_s, noteId))
        return;
    go(u"open"_s, noteId);
}

void NotesEngine::leave()
{
    if (!m_busy && !askBefore(u"back"_s))
        go(u"back"_s, {});
}

void NotesEngine::startEdit()
{
    if (m_busy || m_current.isEmpty() || draftOpen())
        return;
    setActionError({});
    m_drafts.insert(m_projectId, NoteDraft::of(m_current));
    Q_EMIT draftChanged();
}

bool NotesEngine::askBefore(const QString &next, const QString &noteId)
{
    if (!draftDirty())
        return false;
    setAsk({u"leave"_s, m_projectId, next, noteId, {}, !hasConflict()});   // both versions are on the page: choose there
    return true;
}

void NotesEngine::go(const QString &next, const QString &noteId)
{
    const bool wasOpen = draftOpen();
    dropDraft(m_projectId);
    if (next == u"open"_s) {
        select(noteId);
    } else if (next == u"new"_s) {
        clearSelection();
        m_drafts.insert(m_projectId, NoteDraft());
        Q_EMIT draftChanged();
    } else if (!wasOpen) {
        clearSelection();
    }
}

void NotesEngine::dropDraft(const QString &project)
{
    m_drafts.remove(project);
    if (project != m_projectId)
        return;
    setConflict({});
    setActionError({});
    Q_EMIT draftChanged();
}

// ---- signing out --------------------------------------------------------------------------------------------------

void NotesEngine::setPersonId(const QString &id)
{
    if (id == m_personId)
        return;
    if (!m_personId.isEmpty()) {
        putDraftsAway();
        m_drafts.clear();
        setConflict({});
        setActionError({});
        setAsk({});
        // a save still on its way was the other person's: its answer is for nobody here
        ++m_personGen;
        m_saves.clear();
        updateBusy();
    }
    m_personId = id;
    takeDraftsBack();
    Q_EMIT personIdChanged();
    Q_EMIT draftChanged();
}

void NotesEngine::setKeeper(QObject *keeper)
{
    if (keeper == m_keeper)
        return;
    m_keeper = keeper;
    takeDraftsBack();
    Q_EMIT keeperChanged();
    Q_EMIT draftChanged();
}

void NotesEngine::putDraftsAway()
{
    if (!m_keeper || m_personId.isEmpty())
        return;
    auto kept = m_keeper->property(keptDrafts).value<KeptDrafts>();
    for (auto d = m_drafts.cbegin(); d != m_drafts.cend(); ++d)
        if (d->dirty())
            kept[m_personId].insert(d.key(), *d);
    m_keeper->setProperty(keptDrafts, QVariant::fromValue(kept));
}

void NotesEngine::takeDraftsBack()
{
    if (!m_keeper || m_personId.isEmpty())
        return;
    auto kept = m_keeper->property(keptDrafts).value<KeptDrafts>();
    const QHash<QString, NoteDraft> mine = kept.take(m_personId);
    for (auto d = mine.cbegin(); d != mine.cend(); ++d) {
        if (m_drafts.value(d.key()).dirty())
            kept[m_personId].insert(d.key(), *d);   // new text was written before the person was known: neither is lost
        else
            m_drafts.insert(d.key(), *d);
    }
    m_keeper->setProperty(keptDrafts, QVariant::fromValue(kept));
}

// ---- the question before unsaved text is left behind --------------------------------------------------------------

void NotesEngine::setAsk(const Ask &ask)
{
    m_ask = ask;
    Q_EMIT askChanged();
}

void NotesEngine::answerSave()
{
    if (m_ask.kind.isEmpty() || !m_ask.canSave)
        return;
    m_ask.error.clear();
    save(m_ask.project);
}

void NotesEngine::answerDiscard()
{
    if (m_ask.kind.isEmpty() || askSaving())
        return;
    const QString project = m_ask.project;
    dropDraft(project);
    draftSettled(project);
}

void NotesEngine::answerStay()
{
    if (!m_ask.kind.isEmpty() && !askSaving())
        setAsk({});
}

/// The draft of this project is saved or thrown away: do what was waiting for it.
void NotesEngine::draftSettled(const QString &project)
{
    if (m_ask.kind.isEmpty() || m_ask.project != project)
        return;
    const Ask done = m_ask;
    setAsk({});
    if (done.kind == u"close"_s) {
        if (mayClose())
            Q_EMIT closeAllowed();
    } else if (done.kind == u"leave"_s && project == m_projectId && done.next != u"back"_s) {
        go(done.next, done.nextNote);
    }
}

bool NotesEngine::mayClose()
{
    QString unsaved;
    if (draftDirty()) {
        unsaved = m_projectId;
    } else {
        for (auto d = m_drafts.cbegin(); d != m_drafts.cend(); ++d)
            if (d->dirty())
                unsaved = d.key();
    }
    if (unsaved.isEmpty())
        return true;
    setAsk({u"close"_s, unsaved, {}, {}, {}, unsaved != m_projectId || !hasConflict()});
    return false;
}

// ---- saving -------------------------------------------------------------------------------------------------------

void NotesEngine::saveDraft()
{
    if (!hasConflict())
        save(m_projectId);
}

void NotesEngine::keepMine()
{
    const auto d = m_drafts.find(m_projectId);
    if (!hasConflict() || d == m_drafts.end())
        return;
    // the version that was shown is the one my text replaces: a still newer one is a new conflict
    d->openedUpdatedAt = m_conflictNote.value(u"updatedAt"_s).toDouble();
    setConflict({});
    save(m_projectId);
}

void NotesEngine::useTheirs()
{
    if (!hasConflict())
        return;
    const QVariantMap theirs = m_conflictNote;
    dropDraft(m_projectId);
    setCurrent(theirs);
}

void NotesEngine::save(const QString &project)
{
    if (!client() || !m_drafts.contains(project) || m_saves.contains(project) || (project == m_projectId && m_busy))
        return;
    m_saves.insert(project);
    if (project == m_projectId)
        setActionError({});
    updateBusy();
    const QString noteId = m_drafts.value(project).noteId;
    if (noteId.isEmpty()) {
        write(project);
        return;
    }
    // The write takes no version, so read the note first: a change made elsewhere is not to be overwritten unseen.
    client()->http(u"GET"_s, u"/api/projects/%1/notes"_s.arg(enc(project)))->then(this, [this, project, noteId, person = m_personGen](const Taos::Result &r) {
        if (person != m_personGen)
            return;
        if (!r.ok()) {
            saveFailed(project, saveWords(r.error));
            return;
        }
        const QJsonArray rows = r.value.toObject().value(u"items"_s).toArray();
        for (const QJsonValue &v : rows) {
            const QJsonObject note = v.toObject();
            if (note.value(u"id"_s).toString() != noteId)
                continue;
            if (note.value(u"updated_at"_s).toDouble() == m_drafts.value(project).openedUpdatedAt)
                write(project);
            else
                foundChanged(project, rows, note);
            return;
        }
        noteGone(project);
    });
}

void NotesEngine::write(const QString &project)
{
    const NoteDraft d = m_drafts.value(project);
    const bool isNew = d.noteId.isEmpty();
    const QString notes = u"/api/projects/%1/notes"_s.arg(enc(project));
    client()->http(isNew ? u"POST"_s : u"PATCH"_s, isNew ? notes : notes + u'/' + enc(d.noteId), {},
                   QJsonObject{{u"title"_s, d.title}, {u"body"_s, d.body}})
        ->then(this, [this, project, isNew, person = m_personGen](const Taos::Result &r) {
            if (person != m_personGen)
                return;
            if (r.ok())
                saved(project, r.value.toObject());
            else if (!isNew && r.error.kind() == Taos::Error::NotFound)
                noteGone(project);
            else
                saveFailed(project, saveWords(r.error));
        });
}

/// The note of this draft is not on the controller any more: what is written becomes a new note.
void NotesEngine::noteGone(const QString &project)
{
    if (const auto d = m_drafts.find(project); d != m_drafts.end())
        d->becomeNew();
    saveFailed(project, deletedElsewhere());
    if (project == m_projectId)
        Q_EMIT draftChanged();
}

void NotesEngine::saved(const QString &project, const QJsonObject &note)
{
    m_saves.remove(project);
    dropDraft(project);
    updateBusy();
    if (project == m_projectId) {
        ++m_loadGen;    // a list answer from before this save is older than it: drop it
        const QVariantMap row = rowOf(note);
        const QString id = row.value(u"id"_s).toString();
        m_notes.removeIf([&](const QVariant &v) { return v.toMap().value(u"id"_s).toString() == id; });
        m_notes.prepend(row);
        sortNotes();
        Q_EMIT notesChanged();
        rebuildVisible();
        setCurrent(row);
        if (m_state != u"ready"_s) {
            // the first load is still on its way and was dropped above: ask again for the whole list
            setState(u"ready"_s);
            refresh();
        }
        if (wantedName(row.value(u"authorId"_s).toString()))
            fetchNames();
        Q_EMIT noteSaved(id);
    }
    draftSettled(project);
}

void NotesEngine::saveFailed(const QString &project, const QString &words, bool again)
{
    m_saves.remove(project);
    updateBusy();
    const bool asked = !m_ask.kind.isEmpty() && m_ask.project == project;
    if (project == m_projectId) {
        setActionError(words);      // the form is on screen and says it
        if (asked)
            setAsk({});
    } else if (asked || m_ask.kind.isEmpty()) {
        setAsk({asked ? m_ask.kind : u"project"_s, project, {}, {}, words, again});
    }
}

void NotesEngine::foundChanged(const QString &project, const QJsonArray &rows, const QJsonObject &note)
{
    if (project != m_projectId) {
        saveFailed(project, QCoreApplication::translate("NotesEngine", "This note was also changed somewhere else. Keep your text for now: in its project you can compare both."), false);
        return;
    }
    m_saves.remove(project);
    updateBusy();
    ++m_loadGen;
    applyNotes(rows);
    setState(u"ready"_s);
    setConflict(rowOf(note));
    if (m_ask.project == project)
        setAsk({});
}

} // namespace Taos::ProjectsApp
