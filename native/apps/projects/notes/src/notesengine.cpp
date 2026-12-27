// SPDX-License-Identifier: AGPL-3.0-or-later
#include "notesengine.h"

#include <QCoreApplication>
#include <QDateTime>
#include <QDesktopServices>
#include <QJsonObject>
#include <QRegularExpression>
#include <QUrl>
#include <QtQml/qqml.h>
#include <algorithm>
#include <utility>

#include "chatlogic.h"

using namespace Qt::StringLiterals;

namespace Taos::ProjectsApp {

namespace {
QString enc(const QString &s) { return QString::fromLatin1(QUrl::toPercentEncoding(s)); }

bool isWebLink(const QString &link)
{
    const QUrl u(link.trimmed());
    const QString s = u.scheme().toLower();
    return u.isValid() && (s == u"http"_s || s == u"https"_s) && !u.host().isEmpty();
}

QString unescapeHtml(QString s)
{
    s.replace(u"&lt;"_s, u"<"_s);
    s.replace(u"&gt;"_s, u">"_s);
    s.replace(u"&quot;"_s, u"\""_s);
    s.replace(u"&#39;"_s, u"'"_s);
    s.replace(u"&amp;"_s, u"&"_s);
    return s;
}

QString escapeHtml(const QString &s)
{
    QString o = s;
    o.replace(u'&', u"&amp;"_s);
    o.replace(u'<', u"&lt;"_s);
    o.replace(u'>', u"&gt;"_s);
    o.replace(u'"', u"&quot;"_s);
    return o;
}

// What went wrong, in the app's own words. The controller's text is never shown.
QString loadWords(const Taos::Error &e)
{
    if (e.kind() == Taos::Error::Network)
        return QCoreApplication::translate("NotesEngine", "Can't reach the controller. Check the connection and try again.");
    if (e.kind() == Taos::Error::NotFound || e.kind() == Taos::Error::Forbidden)
        return QCoreApplication::translate("NotesEngine", "These notes are not available to you.");
    return QCoreApplication::translate("NotesEngine", "The notes could not be loaded. Try again.");
}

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

QString deleteWords(const Taos::Error &e)
{
    if (e.kind() == Taos::Error::Network)
        return QCoreApplication::translate("NotesEngine", "The note was not deleted: the controller cannot be reached.");
    if (e.kind() == Taos::Error::NotFound)
        return QCoreApplication::translate("NotesEngine", "The note was not deleted: it no longer exists.");
    if (e.kind() == Taos::Error::Forbidden)
        return QCoreApplication::translate("NotesEngine", "The note was not deleted: you are not allowed to delete notes here.");
    return QCoreApplication::translate("NotesEngine", "The note was not deleted. Try again.");
}
} // namespace

NotesEngine::NotesEngine(QObject *parent) : QObject(parent) {}

void NotesEngine::registerTypes() { qmlRegisterType<NotesEngine>("Taos.Projects", 1, 0, "NotesEngine"); }

Taos::Client *NotesEngine::client() const { return m_client ? m_client.data() : Taos::defaultClient(); }

void NotesEngine::setProjectId(const QString &id)
{
    if (id == m_projectId)
        return;
    const QString left = std::exchange(m_projectId, id);
    // every list or delete answer still on its way belongs to the old project
    ++m_loadGen;
    ++m_deleteGen;
    m_notes.clear();
    m_current.clear();
    m_currentHtml.clear();
    m_names.clear();
    m_alias.clear();
    m_askedNames.clear();
    m_namesInFlight = false;
    m_namesAgain = false;
    m_deleting = false;
    updateBusy();
    setActionError({});
    setConflict({});    // the next save of that draft finds it again
    if (!m_drafts.value(left).dirty())
        m_drafts.remove(left);
    Q_EMIT projectIdChanged();
    Q_EMIT draftChanged();
    Q_EMIT notesChanged();
    rebuildVisible();
    Q_EMIT currentNoteChanged();
    setState(u"loading"_s);
    if (m_active && !m_projectId.isEmpty())
        refresh();
    // The project is changed already. Its draft waits there; ask what to do with it. A save on its way answers itself.
    if (m_drafts.contains(left) && !m_saves.contains(left))
        setAsk({u"project"_s, left, {}, {}, {}});
    else if (!m_ask.kind.isEmpty() && (m_ask.kind == u"leave"_s || m_ask.project == m_projectId))
        setAsk({});
}

void NotesEngine::setActive(bool a)
{
    if (a == m_active)
        return;
    m_active = a;
    Q_EMIT activeChanged();
    // coming on screen asks once, so a note changed elsewhere shows; the rows stay while the answer is on its way
    if (m_active && !m_projectId.isEmpty())
        refresh();
}

void NotesEngine::setState(const QString &s, const QString &err)
{
    m_state = s;
    m_error = err;
    Q_EMIT stateChanged();
}

void NotesEngine::setDeleting(bool on)
{
    if (m_deleting == on)
        return;
    m_deleting = on;
    updateBusy();
}

void NotesEngine::updateBusy()
{
    m_busy = m_deleting || m_saves.contains(m_projectId);
    Q_EMIT busyChanged();
    Q_EMIT askChanged();
}

void NotesEngine::setActionError(const QString &e)
{
    if (m_actionError == e)
        return;
    m_actionError = e;
    Q_EMIT actionErrorChanged();
}

void NotesEngine::clearActionError() { setActionError({}); }

void NotesEngine::setSearchText(const QString &s)
{
    if (s == m_search)
        return;
    m_search = s;
    Q_EMIT searchTextChanged();
    rebuildVisible();
}

QString NotesEngine::webLinksOnly(const QString &html)
{
    static const QRegularExpression anchor(u"<a\\s+href=\"([^\"]*)\"[^>]*>(.*?)</a>"_s,
                                           QRegularExpression::DotMatchesEverythingOption | QRegularExpression::CaseInsensitiveOption);
    QString out;
    qsizetype last = 0;
    auto it = anchor.globalMatch(html);
    while (it.hasNext()) {
        const QRegularExpressionMatch m = it.next();
        out += html.mid(last, m.capturedStart() - last);
        const QString href = unescapeHtml(m.captured(1));
        if (isWebLink(href))
            out += m.captured(0);
        else
            out += escapeHtml(href);
        last = m.capturedEnd();
    }
    out += html.mid(last);
    return out;
}

QVariantMap NotesEngine::rowOf(const QJsonObject &o) const
{
    const QString body = o.value(u"body"_s).toString();
    QVariantMap row{{u"id"_s, o.value(u"id"_s).toString()},
                    {u"title"_s, o.value(u"title"_s).toString()},
                    {u"body"_s, body},
                    {u"authorId"_s, o.value(u"author_id"_s).toString()},
                    {u"authorKind"_s, o.value(u"author_kind"_s).toString()},
                    {u"createdAt"_s, o.value(u"created_at"_s).toDouble()},
                    {u"updatedAt"_s, o.value(u"updated_at"_s).toDouble()},
                    {u"preview"_s, notePreview(body)}};
    nameRow(row);
    return row;
}

void NotesEngine::nameRow(QVariantMap &row) const
{
    const QString id = row.value(u"authorId"_s).toString();
    const QString key = m_alias.value(id, id);
    row.insert(u"authorName"_s, m_names.value(key, QCoreApplication::translate("NotesEngine", "Unknown")));
}

void NotesEngine::renameAll()
{
    for (QVariant &v : m_notes) {
        QVariantMap m = v.toMap();
        nameRow(m);
        v = m;
    }
    if (!m_current.isEmpty()) {
        nameRow(m_current);
        Q_EMIT currentNoteChanged();
    }
    Q_EMIT notesChanged();
    rebuildVisible();
}

void NotesEngine::sortNotes()
{
    std::sort(m_notes.begin(), m_notes.end(), [](const QVariant &a, const QVariant &b) {
        return a.toMap().value(u"updatedAt"_s).toDouble() > b.toMap().value(u"updatedAt"_s).toDouble();
    });
}

QVariantList NotesEngine::filtered(const QString &query) const
{
    const QString q = query.trimmed().toLower();
    if (q.isEmpty())
        return m_notes;
    QVariantList out;
    for (const QVariant &v : m_notes) {
        const QVariantMap m = v.toMap();
        const QString hay = (m.value(u"title"_s).toString() + u' ' + m.value(u"body"_s).toString() + u' '
                             + m.value(u"authorName"_s).toString())
                                .toLower();
        if (hay.contains(q))
            out << v;
    }
    return out;
}

void NotesEngine::rebuildVisible()
{
    m_visible = filtered(m_search);
    Q_EMIT visibleNotesChanged();
}

void NotesEngine::applyNotes(const QJsonArray &rows)
{
    m_notes.clear();
    m_notes.reserve(rows.size());
    for (const QJsonValue &v : rows)
        m_notes << rowOf(v.toObject());
    sortNotes();
    Q_EMIT notesChanged();
    rebuildVisible();
    syncCurrent();
    // an author the names do not know yet: ask once more, a member may have joined
    bool stranger = false;
    for (const QVariant &v : std::as_const(m_notes)) {
        const QString id = v.toMap().value(u"authorId"_s).toString();
        if (wantedName(id)) {
            m_askedNames.insert(id);
            stranger = true;
        }
    }
    if (stranger)
        fetchNames();
}

bool NotesEngine::wantedName(const QString &authorId) const
{
    if (authorId.isEmpty() || m_askedNames.contains(authorId) || m_names.isEmpty())
        return false;
    return !m_names.contains(m_alias.value(authorId, authorId));
}

void NotesEngine::setCurrent(const QVariantMap &row)
{
    m_current = row;
    m_currentHtml = row.isEmpty() ? QString() : webLinksOnly(Taos::Messages::markdownToHtml(row.value(u"body"_s).toString()));
    Q_EMIT currentNoteChanged();
}

void NotesEngine::syncCurrent()
{
    const QString id = m_current.value(u"id"_s).toString();
    if (id.isEmpty()) {
        if (!m_current.isEmpty() || !m_currentHtml.isEmpty())
            setCurrent({});
        return;
    }
    for (const QVariant &v : std::as_const(m_notes)) {
        const QVariantMap m = v.toMap();
        if (m.value(u"id"_s).toString() == id) {
            setCurrent(m);
            return;
        }
    }
    setCurrent({});
}

void NotesEngine::fetchNames()
{
    Taos::Client *c = client();
    if (!c || m_projectId.isEmpty())
        return;
    if (m_namesInFlight) {
        m_namesAgain = true;
        return;
    }
    m_namesInFlight = true;
    const int gen = m_loadGen;
    const QString project = m_projectId;
    // the names as the Members panel has them: the agent registry names the agents, auth.me the signed-in person.
    // The members route carries no names, so a member neither of them names reads "Unknown".
    c->http(u"GET"_s, u"/api/agents/registry"_s)->then(this, [this, gen, c, project](const Taos::Result &reg) {
        if (project != m_projectId)
            return;
        const QJsonArray registry = reg.ok() ? reg.value.toArray() : QJsonArray();
        // the signed-in person owns the project and is not one of its members: their own name comes from here
        c->call(u"auth.me"_s)->then(this, [this, gen, project, registry](const Taos::Result &me) {
            Q_UNUSED(gen);
            if (project != m_projectId)
                return;
            m_names.clear();
            m_alias.clear();
            for (const QJsonValue &v : registry) {
                const QJsonObject o = v.toObject();
                const QString id = o.value(u"canonical_id"_s).toString();
                const QString handle = o.value(u"handle"_s).toString();
                const QString display = o.value(u"display_name"_s).toString();
                if (id.isEmpty() || (display.isEmpty() && handle.isEmpty()))
                    continue;
                m_names.insert(id, !display.isEmpty() ? display : handle);
                if (!handle.isEmpty() && handle != id)
                    m_alias.insert(handle, id);
            }
            if (me.ok()) {
                const QJsonObject o = me.value.toObject();
                const QJsonObject u = o.contains(u"user"_s) ? o.value(u"user"_s).toObject() : o;
                const QString id = u.value(u"id"_s).toString();
                const QString full = u.value(u"full_name"_s).toString().trimmed();
                const QString user = u.value(u"username"_s).toString().trimmed();
                if (!id.isEmpty() && (!full.isEmpty() || !user.isEmpty()))
                    m_names.insert(id, !full.isEmpty() ? full : user);
            }
            m_namesInFlight = false;
            renameAll();
            if (m_namesAgain) {
                m_namesAgain = false;
                fetchNames();
            }
        });
    });
}

void NotesEngine::refresh()
{
    if (m_projectId.isEmpty() || !client())
        return;
    const int gen = ++m_loadGen;
    const QString project = m_projectId;
    if (m_notes.isEmpty())
        setState(u"loading"_s);
    fetchNames();
    client()->http(u"GET"_s, u"/api/projects/%1/notes"_s.arg(enc(project)))->then(this, [this, gen, project](const Taos::Result &r) {
        if (gen != m_loadGen || project != m_projectId)
            return;
        if (!r.ok()) {
            // rows already shown stay; the error takes the page only when there is nothing to show
            if (m_notes.isEmpty())
                setState(u"error"_s, loadWords(r.error));
            else
                setState(u"ready"_s);
            return;
        }
        applyNotes(r.value.toObject().value(u"items"_s).toArray());
        setState(u"ready"_s);
    });
}

void NotesEngine::select(const QString &noteId)
{
    if (noteId.isEmpty()) {
        clearSelection();
        return;
    }
    for (const QVariant &v : std::as_const(m_notes)) {
        const QVariantMap m = v.toMap();
        if (m.value(u"id"_s).toString() == noteId) {
            setCurrent(m);
            return;
        }
    }
}

void NotesEngine::clearSelection()
{
    if (m_current.isEmpty())
        return;
    setCurrent({});
}

void NotesEngine::setConflict(const QVariantMap &row)
{
    if (m_conflictNote.isEmpty() && row.isEmpty())
        return;
    m_conflictNote = row;
    Q_EMIT conflictChanged();
}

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
    setAsk({u"leave"_s, m_projectId, next, noteId, {}});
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

// ---- the question before unsaved text is left behind --------------------------------------------------------------

void NotesEngine::setAsk(const Ask &ask)
{
    m_ask = ask;
    Q_EMIT askChanged();
}

void NotesEngine::answerSave()
{
    if (m_ask.kind.isEmpty())
        return;
    m_ask.error.clear();
    if (m_ask.project == m_projectId && hasConflict()) {
        setAsk({});     // both versions are on the page: that choice comes first
        return;
    }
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
    setAsk({u"close"_s, unsaved, {}, {}, {}});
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
    client()->http(u"GET"_s, u"/api/projects/%1/notes"_s.arg(enc(project)))->then(this, [this, project, noteId](const Taos::Result &r) {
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
        m_drafts[project].becomeNew();
        saveFailed(project, QCoreApplication::translate("NotesEngine", "This note was deleted somewhere else. Your text is kept: saving it again makes a new note."));
        if (project == m_projectId)
            Q_EMIT draftChanged();
    });
}

void NotesEngine::write(const QString &project)
{
    const NoteDraft d = m_drafts.value(project);
    const bool isNew = d.noteId.isEmpty();
    const QString notes = u"/api/projects/%1/notes"_s.arg(enc(project));
    client()->http(isNew ? u"POST"_s : u"PATCH"_s, isNew ? notes : notes + u'/' + enc(d.noteId), {},
                   QJsonObject{{u"title"_s, d.title}, {u"body"_s, d.body}})
        ->then(this, [this, project](const Taos::Result &r) {
            if (r.ok())
                saved(project, r.value.toObject());
            else
                saveFailed(project, saveWords(r.error));
        });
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

void NotesEngine::saveFailed(const QString &project, const QString &words)
{
    m_saves.remove(project);
    updateBusy();
    const bool asked = !m_ask.kind.isEmpty() && m_ask.project == project;
    if (project == m_projectId) {
        setActionError(words);      // the form is on screen and says it
        if (asked)
            setAsk({});
    } else if (asked || m_ask.kind.isEmpty()) {
        setAsk({asked ? m_ask.kind : u"project"_s, project, {}, {}, words});
    }
}

void NotesEngine::foundChanged(const QString &project, const QJsonArray &rows, const QJsonObject &note)
{
    if (project != m_projectId) {
        saveFailed(project, QCoreApplication::translate("NotesEngine", "This note was also changed somewhere else. Keep your text for now: in its project you can compare both."));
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

void NotesEngine::deleteNote(const QString &noteId)
{
    if (m_projectId.isEmpty() || !client() || noteId.isEmpty() || m_busy)
        return;
    setDeleting(true);
    setActionError({});
    const int gen = ++m_deleteGen;
    const QString project = m_projectId;
    client()->http(u"DELETE"_s, u"/api/projects/%1/notes/%2"_s.arg(enc(project), enc(noteId)))
        ->then(this, [this, gen, project, noteId](const Taos::Result &r) {
            if (gen != m_deleteGen || project != m_projectId)
                return;
            setDeleting(false);
            if (!r.ok()) {
                setActionError(deleteWords(r.error));
                return;
            }
            // a list answer from before the delete would bring the note back: drop it
            ++m_loadGen;
            QVariantList next;
            next.reserve(m_notes.size());
            for (const QVariant &v : std::as_const(m_notes))
                if (v.toMap().value(u"id"_s).toString() != noteId)
                    next << v;
            m_notes = next;
            Q_EMIT notesChanged();
            rebuildVisible();
            if (m_current.value(u"id"_s).toString() == noteId)
                setCurrent({});
            Q_EMIT noteDeleted(noteId);
        });
}

bool NotesEngine::openLink(const QString &link)
{
    const QString t = link.trimmed();
    if (!isWebLink(t))
        return false;
    return QDesktopServices::openUrl(QUrl(t));
}

} // namespace Taos::ProjectsApp

namespace {
void registerNotesTypes() { Taos::ProjectsApp::NotesEngine::registerTypes(); }
}
Q_COREAPP_STARTUP_FUNCTION(registerNotesTypes)
