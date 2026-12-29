// SPDX-License-Identifier: AGPL-3.0-or-later
#include "settingsengine.h"

#include <QCoreApplication>
#include <QJsonArray>
#include <QJsonObject>
#include <QRegularExpression>
#include <QUrl>
#include <QtQml/qqml.h>

#include <utility>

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

QStringList suggestionList(const QJsonObject &fields)
{
    QStringList out;
    for (const QJsonValue &v : fields.value(u"suggestions"_s).toArray()) {
        const QString s = v.toString().trimmed();
        if (!s.isEmpty())
            out << s;
    }
    return out;
}
} // namespace

SettingsEngine::SettingsEngine(QObject *parent) : QObject(parent) {}

void SettingsEngine::registerTypes() { qmlRegisterType<SettingsEngine>("Taos.Projects", 1, 0, "SettingsEngine"); }

Taos::Client *SettingsEngine::client() const { return m_client ? m_client.data() : Taos::defaultClient(); }

void SettingsEngine::setProjectId(const QString &id)
{
    if (id == m_projectId)
        return;
    m_projectId = id;
    ++m_gen;
    ++m_saveGen;
    ++m_archivedGen;
    m_name.clear();
    m_description.clear();
    m_savedName.clear();
    m_savedDescription.clear();
    m_slug.clear();
    m_projectCode.clear();
    m_busy = false;
    clearErrors();
    m_archived.clear();
    m_archivedState = u"loading"_s;
    m_archivedError.clear();
    Q_EMIT projectIdChanged();
    Q_EMIT projectChanged();
    Q_EMIT fieldsChanged();
    Q_EMIT busyChanged();
    Q_EMIT errorsChanged();
    Q_EMIT archivedChanged();
    setState(u"loading"_s);
    if (m_active && !m_projectId.isEmpty()) {
        refresh();
        loadArchived();
    }
}

void SettingsEngine::setActive(bool a)
{
    if (a == m_active)
        return;
    m_active = a;
    Q_EMIT activeChanged();
    if (m_active && !m_projectId.isEmpty()) {
        refresh();
        loadArchived();
    }
}

void SettingsEngine::setState(const QString &s, const QString &err)
{
    m_state = s;
    m_error = err;
    Q_EMIT stateChanged();
}

void SettingsEngine::setBusy(bool b)
{
    if (m_busy == b)
        return;
    m_busy = b;
    Q_EMIT busyChanged();
}

void SettingsEngine::clearErrors()
{
    m_nameError.clear();
    m_nameSuggestions.clear();
    m_descriptionError.clear();
    m_actionError.clear();
    Q_EMIT errorsChanged();
}

void SettingsEngine::clearActionError()
{
    if (m_actionError.isEmpty())
        return;
    m_actionError.clear();
    Q_EMIT errorsChanged();
}

void SettingsEngine::setName(const QString &name)
{
    if (name == m_name)
        return;
    m_name = name;
    if (!m_nameError.isEmpty() || !m_nameSuggestions.isEmpty()) {
        m_nameError.clear();
        m_nameSuggestions.clear();
        Q_EMIT errorsChanged();
    }
    Q_EMIT fieldsChanged();
}

void SettingsEngine::setDescription(const QString &description)
{
    if (description == m_description)
        return;
    m_description = description;
    if (!m_descriptionError.isEmpty()) {
        m_descriptionError.clear();
        Q_EMIT errorsChanged();
    }
    Q_EMIT fieldsChanged();
}

void SettingsEngine::applyProject(const QJsonObject &o)
{
    m_slug = o.value(u"slug"_s).toString();
    m_projectCode = o.value(u"id"_s).toString(m_projectId);
    const QString name = o.value(u"name"_s).toString();
    const QString description = o.value(u"description"_s).toString();
    // Keep typed text only when the user has unsaved edits; otherwise follow the controller.
    // Asked before the saved values are replaced, so a first load still fills the fields.
    const bool nameTyped = nameDirty();
    const bool descriptionTyped = descriptionDirty();
    m_savedName = name;
    m_savedDescription = description;
    if (!nameTyped || m_name.trimmed() == name) // a space at the end is no change
        m_name = name;
    if (!descriptionTyped)
        m_description = description;
    Q_EMIT projectChanged();
    Q_EMIT fieldsChanged();
}

void SettingsEngine::refresh()
{
    if (m_projectId.isEmpty() || !client())
        return;
    const int gen = ++m_gen;
    if (m_name.isEmpty() && m_savedName.isEmpty())
        setState(u"loading"_s);
    client()->http(u"GET"_s, u"/api/projects/%1"_s.arg(enc(m_projectId)))
        ->then(this, [this, gen](const Taos::Result &r) {
            if (gen != m_gen)
                return;
            if (!r.ok()) {
                if (r.error.kind() == Taos::Error::Forbidden || r.error.kind() == Taos::Error::NotFound)
                    setState(u"error"_s, QCoreApplication::translate("SettingsEngine",
                               "You do not have access to this project, or it no longer exists."));
                else
                    setState(u"error"_s, errorWords(r.error));
                return;
            }
            applyProject(r.value.toObject());
            setState(u"ready"_s);
        });
}

void SettingsEngine::save()
{
    if (m_busy || m_projectId.isEmpty() || !client() || !dirty())
        return;
    if (m_name.trimmed().isEmpty()) {
        m_nameError = QCoreApplication::translate("SettingsEngine", "A project needs a name.");
        m_nameSuggestions.clear();
        Q_EMIT errorsChanged();
        return;
    }
    QJsonObject body;
    if (nameDirty())
        body.insert(u"name"_s, m_name.trimmed());
    if (descriptionDirty())
        body.insert(u"description"_s, m_description);
    if (body.isEmpty())
        return;
    m_busy = true;
    clearErrors();
    Q_EMIT busyChanged();
    const int gen = ++m_saveGen;
    client()->http(u"PATCH"_s, u"/api/projects/%1"_s.arg(enc(m_projectId)), {}, body)
        ->then(this, [this, gen](const Taos::Result &r) {
            if (gen != m_saveGen) {
                if (r.ok())
                    Q_EMIT projectSaved(); // another project is open by now, the list still has the old name
                return;
            }
            m_busy = false;
            Q_EMIT busyChanged();
            if (!r.ok()) {
                if (r.error.kind() == Taos::Error::Conflict) {
                    const QJsonObject fields = r.error.fields().toObject();
                    const QString field = fields.value(u"field"_s).toString();
                    const QStringList suggestions = suggestionList(fields);
                    if (field == u"name"_s) {
                        m_nameError = QCoreApplication::translate("SettingsEngine",
                            "That name is already used by another project.");
                        m_nameSuggestions = suggestions;
                    } else {
                        m_actionError = errorWords(r.error);
                    }
                    Q_EMIT errorsChanged();
                    return;
                }
                m_actionError = errorWords(r.error);
                Q_EMIT errorsChanged();
                return;
            }
            applyProject(r.value.toObject());
            clearErrors();
            Q_EMIT projectSaved();
        });
}

void SettingsEngine::undo()
{
    if (m_busy)
        return;
    m_name = m_savedName;
    m_description = m_savedDescription;
    clearErrors();
    Q_EMIT fieldsChanged();
}

void SettingsEngine::archiveProject()
{
    if (m_busy || m_projectId.isEmpty() || !client())
        return;
    setBusy(true);
    clearErrors();
    const int gen = ++m_saveGen;
    client()->http(u"POST"_s, u"/api/projects/%1/archive"_s.arg(enc(m_projectId)))
        ->then(this, [this, gen, id = m_projectId](const Taos::Result &r) {
            if (gen != m_saveGen) {
                if (r.ok())
                    Q_EMIT projectArchived(id);
                return;
            }
            setBusy(false);
            if (!r.ok()) {
                m_actionError = errorWords(r.error);
                Q_EMIT errorsChanged();
                return;
            }
            Q_EMIT projectArchived(id);
        });
}

void SettingsEngine::deleteProject(const QString &typedName)
{
    if (m_busy || m_projectId.isEmpty() || !client())
        return;
    if (typedName.trimmed() != m_savedName) {
        m_actionError = QCoreApplication::translate("SettingsEngine",
            "Type the project name exactly to delete this project.");
        Q_EMIT errorsChanged();
        return;
    }
    setBusy(true);
    clearErrors();
    const int gen = ++m_saveGen;
    client()->http(u"DELETE"_s, u"/api/projects/%1"_s.arg(enc(m_projectId)))
        ->then(this, [this, gen, id = m_projectId](const Taos::Result &r) {
            if (gen != m_saveGen) {
                if (r.ok())
                    Q_EMIT projectDeleted(id);
                return;
            }
            setBusy(false);
            if (!r.ok()) {
                m_actionError = errorWords(r.error);
                Q_EMIT errorsChanged();
                return;
            }
            Q_EMIT projectDeleted(id);
        });
}

void SettingsEngine::applyArchived(const QJsonArray &items)
{
    m_archived.clear();
    for (const QJsonValue &v : items) {
        const QJsonObject o = v.toObject();
        QVariantMap row;
        row.insert(u"id"_s, o.value(u"id"_s).toString());
        row.insert(u"name"_s, o.value(u"name"_s).toString());
        row.insert(u"slug"_s, o.value(u"slug"_s).toString());
        row.insert(u"description"_s, o.value(u"description"_s).toString());
        if (!row.value(u"id"_s).toString().isEmpty())
            m_archived << row;
    }
}

void SettingsEngine::loadArchived()
{
    if (!client())
        return;
    const int gen = ++m_archivedGen;
    if (m_archived.isEmpty())
        m_archivedState = u"loading"_s;
    m_archivedError.clear();
    Q_EMIT archivedChanged();
    client()->http(u"GET"_s, u"/api/projects"_s, {{u"status"_s, u"archived"_s}})
        ->then(this, [this, gen](const Taos::Result &r) {
            if (gen != m_archivedGen)
                return;
            if (!r.ok()) {
                m_archivedState = u"error"_s;
                m_archivedError = errorWords(r.error);
                Q_EMIT archivedChanged();
                return;
            }
            applyArchived(r.value.toObject().value(u"items"_s).toArray());
            m_archivedState = u"ready"_s;
            Q_EMIT archivedChanged();
        });
}

void SettingsEngine::unarchiveProject(const QString &id)
{
    if (id.isEmpty() || !client() || m_archivedBusy)
        return;
    m_archivedBusy = true;
    m_actionError.clear();
    Q_EMIT archivedChanged();
    Q_EMIT errorsChanged();
    // No generation here: the answer counts even when the list was read again or another project was opened.
    client()->http(u"POST"_s, u"/api/projects/%1/unarchive"_s.arg(enc(id)))
        ->then(this, [this, id](const Taos::Result &r) {
            m_archivedBusy = false;
            ++m_archivedGen; // a list read before this answer still has the project
            if (!r.ok()) {
                m_actionError = errorWords(r.error);
                Q_EMIT archivedChanged();
                Q_EMIT errorsChanged();
                return;
            }
            QVariantList next;
            for (const QVariant &v : std::as_const(m_archived)) {
                const QVariantMap m = v.toMap();
                if (m.value(u"id"_s).toString() != id)
                    next << v;
            }
            m_archived = next;
            m_archivedState = u"ready"_s;
            Q_EMIT archivedChanged();
            Q_EMIT projectUnarchived(id);
        });
}

} // namespace Taos::ProjectsApp

namespace {
void registerSettingsEngineTypes() { Taos::ProjectsApp::SettingsEngine::registerTypes(); }
}
Q_COREAPP_STARTUP_FUNCTION(registerSettingsEngineTypes)
