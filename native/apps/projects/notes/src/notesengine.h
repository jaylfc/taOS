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
    /// A create, an edit or a delete is on its way.
    Q_PROPERTY(bool busy READ busy NOTIFY busyChanged)
    /// A delete is on its way.
    Q_PROPERTY(bool deleting READ deleting NOTIFY busyChanged)
    Q_PROPERTY(QString actionError READ actionError NOTIFY actionErrorChanged)
public:
    explicit NotesEngine(QObject *parent = nullptr);
    static void registerTypes();
    /// For tests: use this client instead of the default one.
    void setClient(Taos::Client *c) { m_client = c; }

    QString projectId() const { return m_projectId; }
    void setProjectId(const QString &id);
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
    Q_INVOKABLE void createNote(const QString &title, const QString &body);
    Q_INVOKABLE void updateNote(const QString &noteId, const QString &title, const QString &body, double openedUpdatedAt = 0);
    /// Save again after a conflict, keeping this draft.
    Q_INVOKABLE void saveConflictMine(const QString &noteId, const QString &title, const QString &body);
    Q_INVOKABLE void dismissConflict();
    Q_INVOKABLE void deleteNote(const QString &noteId);
    Q_INVOKABLE void clearActionError();
    /// Opens a link only when it is http or https. Returns false, and opens nothing, for every other address.
    Q_INVOKABLE bool openLink(const QString &link);

    /// The note as the controller has it now, when a save found it changed elsewhere. Empty when there is no conflict.
    Q_PROPERTY(QVariantMap conflictNote READ conflictNote NOTIFY conflictChanged)
    Q_PROPERTY(bool hasConflict READ hasConflict NOTIFY conflictChanged)
    QVariantMap conflictNote() const { return m_conflictNote; }
    bool hasConflict() const { return !m_conflictNote.isEmpty(); }

    /// Filter the notes by text (title, body, author). Returns the matching rows in display order.
    Q_INVOKABLE QVariantList filtered(const QString &query) const;
    /// First line of a note body, for the list preview.
    static QString firstLine(const QString &body);
    /// The rendered note with every link that is not http or https turned into its address as plain text.
    static QString webLinksOnly(const QString &html);

Q_SIGNALS:
    void projectIdChanged();
    void activeChanged();
    void stateChanged();
    void notesChanged();
    void searchTextChanged();
    void visibleNotesChanged();
    void currentNoteChanged();
    void busyChanged();
    void actionErrorChanged();
    void conflictChanged();
    /// A create or an edit reached the controller. noteId is the note.
    void noteSaved(const QString &noteId);
    /// A delete reached the controller.
    void noteDeleted(const QString &noteId);

private:
    Taos::Client *client() const;
    void setState(const QString &s, const QString &err = {});
    void setBusy(bool b, bool deleting = false);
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
    void finishWrite();
    void setConflict(const QVariantMap &row);
    void doSave(const QString &noteId, const QString &title, const QString &body);

    QPointer<Taos::Client> m_client;
    QString m_projectId;
    bool m_active = false;
    QString m_state = QStringLiteral("loading");
    QString m_error;
    QVariantList m_notes;
    QVariantList m_visible;
    QString m_search;
    QVariantMap m_current;
    QString m_currentHtml;
    QVariantMap m_conflictNote;
    bool m_busy = false;
    bool m_deleting = false;
    QString m_actionError;
    int m_loadGen = 0;    ///< bumped on every list request and project switch: an older list answer is dropped
    int m_writeGen = 0;   ///< bumped on every write and project switch: an older write answer is dropped
    QHash<QString, QString> m_names;   ///< author id -> the name a person reads
    QHash<QString, QString> m_alias;   ///< agent handle -> canonical id
    QSet<QString> m_askedNames;        ///< authors the names were asked for again
    bool m_namesInFlight = false;
    bool m_namesAgain = false;
};

} // namespace Taos::ProjectsApp
