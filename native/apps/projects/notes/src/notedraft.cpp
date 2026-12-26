// SPDX-License-Identifier: AGPL-3.0-or-later
#include "notedraft.h"

using namespace Qt::StringLiterals;

namespace Taos::ProjectsApp {

NoteDraft::NoteDraft(QObject *parent) : QObject(parent) {}

void NoteDraft::setTitle(const QString &s)
{
    if (s == m_title)
        return;
    m_title = s;
    Q_EMIT changed();
}

void NoteDraft::setBody(const QString &s)
{
    if (s == m_body)
        return;
    m_body = s;
    Q_EMIT changed();
}

void NoteDraft::setAll(const QString &noteId, const QString &title, const QString &body, double openedUpdatedAt)
{
    m_noteId = noteId;
    m_title = title;
    m_body = body;
    m_originalTitle = title;
    m_originalBody = body;
    m_openedUpdatedAt = openedUpdatedAt;
    Q_EMIT changed();
}

void NoteDraft::beginNew()
{
    setAll(QString(), QString(), QString(), 0);
}

void NoteDraft::beginEdit(const QVariantMap &note)
{
    setAll(note.value(u"id"_s).toString(), note.value(u"title"_s).toString(), note.value(u"body"_s).toString(),
           note.value(u"updatedAt"_s).toDouble());
}

void NoteDraft::markSaved(const QVariantMap &note)
{
    // Keep the note id and the text the person sees, but record the new base.
    m_noteId = note.value(u"id"_s).toString();
    m_originalTitle = m_title;
    m_originalBody = m_body;
    m_openedUpdatedAt = note.value(u"updatedAt"_s).toDouble();
    Q_EMIT changed();
}

void NoteDraft::clear()
{
    setAll(QString(), QString(), QString(), 0);
}

} // namespace Taos::ProjectsApp
