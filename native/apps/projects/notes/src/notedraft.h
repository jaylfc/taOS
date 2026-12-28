// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// The text a person is writing, and the plain first line of a note. No UI and no network. A draft lives in memory only.
#include <QString>
#include <QVariantMap>

namespace Taos::ProjectsApp {

struct NoteDraft
{
    QString noteId;                ///< empty: a new note
    QString title, body;
    QString openedTitle, openedBody;
    double openedUpdatedAt = 0;    ///< the version the person started from

    /// The draft that edits this note (a row of NotesEngine).
    static NoteDraft of(const QVariantMap &row);
    bool dirty() const { return title != openedTitle || body != openedBody; }
    /// The note is gone from the controller: what is written here becomes a new note.
    void becomeNew();
};

/// The first line of a note with words in it, without its Markdown marks.
QString notePreview(const QString &body);

} // namespace Taos::ProjectsApp
