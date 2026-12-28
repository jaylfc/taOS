// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// The project's notes, with no UI in it. Every call goes through the app's client, so it follows the
// active controller. Routes: GET/POST /api/projects/{id}/notes and PATCH/DELETE /api/projects/{id}/notes/{note_id}
// (tinyagentos/routes/project_notes.py).
#include <QHash>
#include <QJsonArray>
#include <QPointer>
#include <QSet>
#include <QVariantList>
#include <QVariantMap>

#include "notedraft.h"
#include "taosqt/client.h"

namespace Taos::ProjectsApp {

class NotesEngine : public QObject
{
    Q_OBJECT
    Q_PROPERTY(QString projectId READ projectId WRITE setProjectId NOTIFY projectIdChanged)
    /// Who is signed in, and an object that lives as long as the window. Unsaved text outlives a sign-out there, in
    /// memory, and only the person who wrote it gets it back.
    Q_PROPERTY(QString personId READ personId WRITE setPersonId NOTIFY personIdChanged)
    Q_PROPERTY(QObject *keeper READ keeper WRITE setKeeper NOTIFY keeperChanged)
    /// True while the tab is on screen. The notes are asked for each time it comes on screen.
    Q_PROPERTY(bool active READ active WRITE setActive NOTIFY activeChanged)
    /// loading | ready | error
    Q_PROPERTY(QString state READ state NOTIFY stateChanged)
    Q_PROPERTY(QString errorText READ errorText NOTIFY stateChanged)
    Q_PROPERTY(QVariantList notes READ notes NOTIFY notesChanged)
    /// The text the list is filtered by (title, body, author name).
    Q_PROPERTY(QString searchText READ searchText WRITE setSearchText NOTIFY searchTextChanged)
    /// The notes that match searchText, in display order. Changes whenever the notes, the names or the search do.
    Q_PROPERTY(QVariantList visibleNotes READ visibleNotes NOTIFY visibleNotesChanged)
    /// The note shown in the detail view; empty when none is selected.
    Q_PROPERTY(QVariantMap currentNote READ currentNote NOTIFY currentNoteChanged)
    Q_PROPERTY(QString currentNoteId READ currentNoteId NOTIFY currentNoteChanged)
    /// The note body as rendered HTML (markdown subset, raw HTML escaped, only web links are links). Empty when no note is selected.
    Q_PROPERTY(QString currentNoteHtml READ currentNoteHtml NOTIFY currentNoteChanged)
    /// A save or a delete in this project is on its way.
    Q_PROPERTY(bool busy READ busy NOTIFY busyChanged)
    /// A delete is on its way.
    Q_PROPERTY(bool deleting READ deleting NOTIFY busyChanged)
    Q_PROPERTY(QString actionError READ actionError NOTIFY actionErrorChanged)

    // The text being written. Each project keeps its own draft until it is saved or thrown away, in memory only.
    Q_PROPERTY(bool draftOpen READ draftOpen NOTIFY draftChanged)
    Q_PROPERTY(bool draftIsEdit READ draftIsEdit NOTIFY draftChanged)
    Q_PROPERTY(bool draftDirty READ draftDirty NOTIFY draftChanged)
    Q_PROPERTY(QString draftTitle READ draftTitle WRITE setDraftTitle NOTIFY draftChanged)
    Q_PROPERTY(QString draftBody READ draftBody WRITE setDraftBody NOTIFY draftChanged)
    /// The note as the controller has it now, when a save found it changed elsewhere. Empty when there is no conflict.
    Q_PROPERTY(QVariantMap conflictNote READ conflictNote NOTIFY conflictChanged)
    Q_PROPERTY(bool hasConflict READ hasConflict NOTIFY conflictChanged)
    /// The question before unsaved text is left behind: leave | project | close, or empty when nothing is asked.
    Q_PROPERTY(QString asking READ asking NOTIFY askChanged)
    /// The title of the note the question is about.
    Q_PROPERTY(QString askTitle READ askTitle NOTIFY askChanged)
    /// Why Save did not work, when the draft is not on screen to say so.
    Q_PROPERTY(QString askError READ askError NOTIFY askChanged)
    /// False when saving from here cannot work: the note changed elsewhere, and its project shows both versions.
    Q_PROPERTY(bool askCanSave READ askCanSave NOTIFY askChanged)
    Q_PROPERTY(bool askSaving READ askSaving NOTIFY askChanged)
public:
    explicit NotesEngine(QObject *parent = nullptr);
    ~NotesEngine() override;
    static void registerTypes();
    /// For tests: use this client instead of the default one.
    void setClient(Taos::Client *c) { m_client = c; }

    QString projectId() const { return m_projectId; }
    void setProjectId(const QString &id);
    QString personId() const { return m_personId; }
    void setPersonId(const QString &id);
    QObject *keeper() const { return m_keeper; }
    void setKeeper(QObject *keeper);
    bool active() const { return m_active; }
    void setActive(bool a);
    QString state() const { return m_state; }
    QString errorText() const { return m_error; }
    QVariantList notes() const { return m_notes; }
    QString searchText() const { return m_search; }
    void setSearchText(const QString &s);
    QVariantList visibleNotes() const { return m_visible; }
    QVariantMap currentNote() const { return m_current; }
    QString currentNoteId() const { return m_current.value(QStringLiteral("id")).toString(); }
    QString currentNoteHtml() const { return m_currentHtml; }
    bool busy() const { return m_busy; }
    bool deleting() const { return m_deleting; }
    QString actionError() const { return m_actionError; }

    Q_INVOKABLE void refresh();
    Q_INVOKABLE void select(const QString &noteId);
    Q_INVOKABLE void clearSelection();
    // Each of these three asks first when there is unsaved text.
    Q_INVOKABLE void startNew();
    Q_INVOKABLE void openNote(const QString &noteId);
    /// Back: from the form to the note, from the note to the list.
    Q_INVOKABLE void leave();
    Q_INVOKABLE void startEdit();
    Q_INVOKABLE void saveDraft();
    /// After a conflict: save my text over the version that was shown.
    Q_INVOKABLE void keepMine();
    /// After a conflict: take the other version and drop my text.
    Q_INVOKABLE void useTheirs();
    // The answers to `asking`. Staying keeps the draft, also the one of a project that was left.
    Q_INVOKABLE void answerSave();
    Q_INVOKABLE void answerDiscard();
    Q_INVOKABLE void answerStay();
    /// True when the window may close. Otherwise it asks, and closeAllowed() follows once nothing is unsaved.
    Q_INVOKABLE bool mayClose();
    Q_INVOKABLE void deleteNote(const QString &noteId);
    Q_INVOKABLE void clearActionError();
    /// Opens a link only when it is http or https. Returns false, and opens nothing, for every other address.
    Q_INVOKABLE bool openLink(const QString &link);

    bool draftOpen() const { return m_drafts.contains(m_projectId); }
    bool draftIsEdit() const { return !draft().noteId.isEmpty(); }
    bool draftDirty() const { return draft().dirty(); }
    QString draftTitle() const { return draft().title; }
    void setDraftTitle(const QString &s);
    QString draftBody() const { return draft().body; }
    void setDraftBody(const QString &s);
    QString asking() const { return m_ask.kind; }
    QString askTitle() const { return m_drafts.value(m_ask.project).title; }
    QString askError() const { return m_ask.error; }
    bool askCanSave() const { return m_ask.canSave; }
    bool askSaving() const { return !m_ask.kind.isEmpty() && m_saves.contains(m_ask.project); }
    QVariantMap conflictNote() const { return m_conflictNote; }
    bool hasConflict() const { return !m_conflictNote.isEmpty(); }

    /// Filter the notes by text (title, body, author). Returns the matching rows in display order.
    Q_INVOKABLE QVariantList filtered(const QString &query) const;
    /// The rendered note with every link that is not http or https turned into its address as plain text.
    static QString webLinksOnly(const QString &html);

Q_SIGNALS:
    void projectIdChanged();
    void personIdChanged();
    void keeperChanged();
    void activeChanged();
    void stateChanged();
    void notesChanged();
    void searchTextChanged();
    void visibleNotesChanged();
    void currentNoteChanged();
    void busyChanged();
    void actionErrorChanged();
    void conflictChanged();
    void draftChanged();
    void askChanged();
    void closeAllowed();
    /// A create or an edit reached the controller. noteId is the note.
    void noteSaved(const QString &noteId);
    /// A delete reached the controller.
    void noteDeleted(const QString &noteId);

private:
    Taos::Client *client() const;
    void setState(const QString &s, const QString &err = {});
    void setDeleting(bool on);
    void updateBusy();
    void setActionError(const QString &e);
    void applyNotes(const QJsonArray &rows);
    QVariantMap rowOf(const QJsonObject &o) const;
    void nameRow(QVariantMap &row) const;
    void renameAll();
    void rebuildVisible();
    void sortNotes();
    void syncCurrent();
    void setCurrent(const QVariantMap &row);
    void fetchNames();
    bool wantedName(const QString &authorId) const;
    void setConflict(const QVariantMap &row);

    /// What is asked, about which project's draft, and what happens once that draft is saved or thrown away.
    struct Ask { QString kind, project, next, nextNote, error; bool canSave = true; };
    NoteDraft draft() const { return m_drafts.value(m_projectId); }
    bool askBefore(const QString &next, const QString &noteId = {});
    void setAsk(const Ask &ask);
    void go(const QString &next, const QString &noteId);
    void dropDraft(const QString &project);
    void putDraftsAway();
    void takeDraftsBack();
    void draftSettled(const QString &project);
    // A save belongs to the project of its draft, also when another project is on screen by the time it is answered.
    void save(const QString &project);
    void write(const QString &project);
    void noteGone(const QString &project);
    void saved(const QString &project, const QJsonObject &note);
    void saveFailed(const QString &project, const QString &words, bool again = true);
    void foundChanged(const QString &project, const QJsonArray &rows, const QJsonObject &note);

    QPointer<Taos::Client> m_client;
    QString m_projectId;
    QString m_personId;
    QPointer<QObject> m_keeper;
    bool m_active = false;
    QString m_state = QStringLiteral("loading");
    QString m_error;
    QVariantList m_notes;
    QVariantList m_visible;
    QString m_search;
    QVariantMap m_current;
    QString m_currentHtml;
    QVariantMap m_conflictNote;
    QHash<QString, NoteDraft> m_drafts;  ///< project id -> its draft
    QSet<QString> m_saves;               ///< projects with a save on its way
    Ask m_ask;
    int m_personGen = 0;                 ///< bumped when the person changes: an older save answer is dropped
    bool m_busy = false;
    bool m_deleting = false;
    QString m_actionError;
    int m_loadGen = 0;    ///< bumped on every list request and project switch: an older list answer is dropped
    int m_deleteGen = 0;  ///< bumped on every delete and project switch: an older answer is dropped
    QHash<QString, QString> m_names;   ///< author id -> the name a person reads
    QHash<QString, QString> m_alias;   ///< agent handle -> canonical id
    QSet<QString> m_askedNames;        ///< authors the names were asked for again
    bool m_namesInFlight = false;
    bool m_namesAgain = false;
};

} // namespace Taos::ProjectsApp
