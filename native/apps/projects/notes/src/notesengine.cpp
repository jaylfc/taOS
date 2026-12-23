// SPDX-License-Identifier: AGPL-3.0-or-later
#include "notesengine.h"

#include <QDateTime>
#include <QJsonObject>
#include <QUrl>
#include <QtQml/qqml.h>
#include <algorithm>

#include "chatlogic.h"

using namespace Qt::StringLiterals;

namespace Taos::ProjectsApp {

namespace {
QString enc(const QString &s) { return QString::fromLatin1(QUrl::toPercentEncoding(s)); }

QString errorWords(const Taos::Error &e)
{
    QString m = e.message().trimmed();
    if (m.isEmpty() || e.kind() == Taos::Error::Network || e.kind() == Taos::Error::Server)
        return e.userMessage();
    m[0] = m[0].toUpper();
    if (!m.endsWith(u'.'))
        m += u'.';
    return m;
}
} // namespace

NotesEngine::NotesEngine(QObject *parent) : QObject(parent) {}

void NotesEngine::registerTypes() { qmlRegisterType<NotesEngine>("Taos.Projects", 1, 0, "NotesEngine"); }

Taos::Client *NotesEngine::client() const { return m_client ? m_client.data() : Taos::defaultClient(); }

void NotesEngine::setProjectId(const QString &id)
{
    if (id == m_projectId)
        return;
    m_projectId = id;
    ++m_gen;
    m_notes.clear();
    m_current.clear();
    m_currentHtml.clear();
    setActionError({});
    Q_EMIT projectIdChanged();
    Q_EMIT notesChanged();
    Q_EMIT currentNoteChanged();
    setState(u"loading"_s);
}

void NotesEngine::setState(const QString &s, const QString &err)
{
    m_state = s;
    m_error = err;
    Q_EMIT stateChanged();
}

void NotesEngine::setBusy(bool b)
{
    if (m_busy == b)
        return;
    m_busy = b;
    Q_EMIT busyChanged();
}

void NotesEngine::setActionError(const QString &e)
{
    if (m_actionError == e)
        return;
    m_actionError = e;
    Q_EMIT actionErrorChanged();
}

void NotesEngine::clearActionError() { setActionError({}); }

QString NotesEngine::firstLine(const QString &body)
{
    QString t = body;
    t.replace(u"\r\n"_s, u"\n"_s);
    t.replace(u'\r', u'\n');
    for (const QString &line : t.split(u'\n')) {
        const QString trimmed = line.trimmed();
        if (!trimmed.isEmpty())
            return trimmed.left(140);
    }
    return {};
}

void NotesEngine::applyNotes(const QJsonArray &rows)
{
    QList<QVariantMap> items;
    items.reserve(rows.size());
    for (const QJsonValue &v : rows) {
        const QJsonObject o = v.toObject();
        const QString body = o.value(u"body"_s).toString();
        QVariantMap row{{u"id"_s, o.value(u"id"_s).toString()},
                        {u"title"_s, o.value(u"title"_s).toString()},
                        {u"body"_s, body},
                        {u"authorId"_s, o.value(u"author_id"_s).toString()},
                        {u"authorKind"_s, o.value(u"author_kind"_s).toString()},
                        {u"createdAt"_s, o.value(u"created_at"_s).toDouble()},
                        {u"updatedAt"_s, o.value(u"updated_at"_s).toDouble()},
                        {u"preview"_s, firstLine(body)}};
        items << row;
    }
    std::sort(items.begin(), items.end(), [](const QVariantMap &a, const QVariantMap &b) {
        return a.value(u"updatedAt"_s).toDouble() > b.value(u"updatedAt"_s).toDouble();
    });
    m_notes.clear();
    m_notes.reserve(items.size());
    for (const QVariantMap &m : std::as_const(items))
        m_notes << m;
    Q_EMIT notesChanged();
    syncCurrent();
}

void NotesEngine::syncCurrent()
{
    const QString id = m_current.value(u"id"_s).toString();
    if (id.isEmpty()) {
        if (!m_current.isEmpty() || !m_currentHtml.isEmpty()) {
            m_current.clear();
            m_currentHtml.clear();
            Q_EMIT currentNoteChanged();
        }
        return;
    }
    for (const QVariant &v : std::as_const(m_notes)) {
        const QVariantMap m = v.toMap();
        if (m.value(u"id"_s).toString() == id) {
            m_current = m;
            m_currentHtml = Taos::Messages::markdownToHtml(m.value(u"body"_s).toString());
            Q_EMIT currentNoteChanged();
            return;
        }
    }
    m_current.clear();
    m_currentHtml.clear();
    Q_EMIT currentNoteChanged();
}

void NotesEngine::refresh()
{
    if (m_projectId.isEmpty() || !client())
        return;
    const int gen = ++m_gen;
    if (m_notes.isEmpty())
        setState(u"loading"_s);
    client()->http(u"GET"_s, u"/api/projects/%1/notes"_s.arg(enc(m_projectId)))->then(this, [this, gen](const Taos::Result &r) {
        if (gen != m_gen)
            return;
        if (!r.ok()) {
            setState(u"error"_s, r.error.userMessage());
            return;
        }
        const QJsonArray rows = r.value.toObject().value(u"items"_s).toArray();
        applyNotes(rows);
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
            m_current = m;
            m_currentHtml = Taos::Messages::markdownToHtml(m.value(u"body"_s).toString());
            Q_EMIT currentNoteChanged();
            return;
        }
    }
}

void NotesEngine::clearSelection()
{
    if (m_current.isEmpty())
        return;
    m_current.clear();
    m_currentHtml.clear();
    Q_EMIT currentNoteChanged();
}

void NotesEngine::createNote(const QString &title, const QString &body)
{
    if (m_projectId.isEmpty() || !client() || m_busy)
        return;
    setBusy(true);
    setActionError({});
    // Bump generation so an in-flight list refresh cannot overwrite this mutation's
    // optimistic result; the late-answer guard below drops stale responses.
    const int gen = ++m_gen;
    const QJsonObject payload{{u"title"_s, title}, {u"body"_s, body}};
    client()->http(u"POST"_s, u"/api/projects/%1/notes"_s.arg(enc(m_projectId)), {}, payload)
        ->then(this, [this, gen](const Taos::Result &r) {
            setBusy(false);
            if (gen != m_gen)
                return;
            if (!r.ok()) {
                setActionError(errorWords(r.error));
                return;
            }
            const QJsonObject o = r.value.toObject();
            QVariantMap row{{u"id"_s, o.value(u"id"_s).toString()},
                            {u"title"_s, o.value(u"title"_s).toString()},
                            {u"body"_s, o.value(u"body"_s).toString()},
                            {u"authorId"_s, o.value(u"author_id"_s).toString()},
                            {u"authorKind"_s, o.value(u"author_kind"_s).toString()},
                            {u"createdAt"_s, o.value(u"created_at"_s).toDouble()},
                            {u"updatedAt"_s, o.value(u"updated_at"_s).toDouble()},
                            {u"preview"_s, firstLine(o.value(u"body"_s).toString())}};
            QVariantList next;
            next.reserve(m_notes.size() + 1);
            next << row;
            for (const QVariant &v : std::as_const(m_notes))
                if (v.toMap().value(u"id"_s).toString() != row.value(u"id"_s).toString())
                    next << v;
            m_notes = next;
            Q_EMIT notesChanged();
            m_current = row;
            m_currentHtml = Taos::Messages::markdownToHtml(row.value(u"body"_s).toString());
            Q_EMIT currentNoteChanged();
        });
}

void NotesEngine::deleteNote(const QString &noteId)
{
    if (m_projectId.isEmpty() || !client() || noteId.isEmpty() || m_busy)
        return;
    setBusy(true);
    setActionError({});
    // Bump generation so an in-flight list refresh cannot resurrect the deleted row.
    const int gen = ++m_gen;
    client()->http(u"DELETE"_s, u"/api/projects/%1/notes/%2"_s.arg(enc(m_projectId), enc(noteId)))
        ->then(this, [this, gen, noteId](const Taos::Result &r) {
            setBusy(false);
            if (gen != m_gen)
                return;
            if (!r.ok()) {
                setActionError(errorWords(r.error));
                return;
            }
            QVariantList next;
            next.reserve(m_notes.size());
            for (const QVariant &v : std::as_const(m_notes))
                if (v.toMap().value(u"id"_s).toString() != noteId)
                    next << v;
            m_notes = next;
            Q_EMIT notesChanged();
            if (m_current.value(u"id"_s).toString() == noteId) {
                m_current.clear();
                m_currentHtml.clear();
                Q_EMIT currentNoteChanged();
            }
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
                             + m.value(u"authorId"_s).toString())
                                .toLower();
        if (hay.contains(q))
            out << v;
    }
    return out;
}

} // namespace Taos::ProjectsApp

namespace {
void registerNotesTypes() { Taos::ProjectsApp::NotesEngine::registerTypes(); }
}
Q_COREAPP_STARTUP_FUNCTION(registerNotesTypes)
