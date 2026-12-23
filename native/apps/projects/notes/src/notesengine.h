// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// The project's notes, with no UI in it. Every call goes through the app's client, so it follows the
// active controller. Routes: GET/POST /api/projects/{id}/notes and PATCH/DELETE /api/projects/{id}/notes/{note_id}
// (tinyagentos/routes/project_notes.py).
#include <QJsonArray>
#include <QPointer>
#include <QVariantList>
#include <QVariantMap>

#include "taosqt/client.h"

namespace Taos::ProjectsApp {

class NotesEngine : public QObject
{
    Q_OBJECT
    Q_PROPERTY(QString projectId READ projectId WRITE setProjectId NOTIFY projectIdChanged)
    /// loading | ready | error
    Q_PROPERTY(QString state READ state NOTIFY stateChanged)
    Q_PROPERTY(QString errorText READ errorText NOTIFY stateChanged)
    Q_PROPERTY(QVariantList notes READ notes NOTIFY notesChanged)
    /// The note shown in the detail view; empty when none is selected.
    Q_PROPERTY(QVariantMap currentNote READ currentNote NOTIFY currentNoteChanged)
    Q_PROPERTY(QString currentNoteId READ currentNoteId NOTIFY currentNoteChanged)
    /// The note body as rendered HTML (markdown subset, raw HTML escaped). Empty when no note is selected.
    Q_PROPERTY(QString currentNoteHtml READ currentNoteHtml NOTIFY currentNoteChanged)
    Q_PROPERTY(bool busy READ busy NOTIFY busyChanged)
    Q_PROPERTY(QString actionError READ actionError NOTIFY actionErrorChanged)
public:
    explicit NotesEngine(QObject *parent = nullptr);
    static void registerTypes();
    /// For tests: use this client instead of the default one.
    void setClient(Taos::Client *c) { m_client = c; }

    QString projectId() const { return m_projectId; }
    void setProjectId(const QString &id);
    QString state() const { return m_state; }
    QString errorText() const { return m_error; }
    QVariantList notes() const { return m_notes; }
    QVariantMap currentNote() const { return m_current; }
    QString currentNoteId() const { return m_current.value(QStringLiteral("id")).toString(); }
    QString currentNoteHtml() const { return m_currentHtml; }
    bool busy() const { return m_busy; }
    QString actionError() const { return m_actionError; }

    Q_INVOKABLE void refresh();
    Q_INVOKABLE void select(const QString &noteId);
    Q_INVOKABLE void clearSelection();
    Q_INVOKABLE void createNote(const QString &title, const QString &body);
    Q_INVOKABLE void deleteNote(const QString &noteId);
    Q_INVOKABLE void clearActionError();

    /// Filter the notes by text (title, body, author). Returns the matching rows in display order.
    Q_INVOKABLE QVariantList filtered(const QString &query) const;
    /// First line of a note body, for the list preview.
    static QString firstLine(const QString &body);

Q_SIGNALS:
    void projectIdChanged();
    void stateChanged();
    void notesChanged();
    void currentNoteChanged();
    void busyChanged();
    void actionErrorChanged();

private:
    Taos::Client *client() const;
    void setState(const QString &s, const QString &err = {});
    void setBusy(bool b);
    void setActionError(const QString &e);
    void applyNotes(const QJsonArray &rows);
    void syncCurrent();

    QPointer<Taos::Client> m_client;
    QString m_projectId;
    QString m_state = QStringLiteral("loading");
    QString m_error;
    QVariantList m_notes;
    QVariantMap m_current;
    QString m_currentHtml;
    bool m_busy = false;
    QString m_actionError;
    int m_gen = 0;
};

} // namespace Taos::ProjectsApp
