// SPDX-License-Identifier: AGPL-3.0-or-later
#include "elementsengine.h"

#include <QCoreApplication>
#include <QDateTime>
#include <QJsonArray>
#include <QJsonObject>
#include <QUrl>
#include <QtQml/qqml.h>

#include "taosqt/api.h"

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

ElementsEngine::ElementsEngine(QObject *parent) : QObject(parent) {}

void ElementsEngine::registerTypes() { qmlRegisterType<ElementsEngine>("Taos.Projects", 1, 0, "ElementsEngine"); }

Taos::Client *ElementsEngine::client() const { return m_client ? m_client.data() : Taos::defaultClient(); }

void ElementsEngine::setProjectId(const QString &id)
{
    if (id == m_projectId)
        return;
    m_projectId = id;
    ++m_gen;
    m_elements.clear();
    m_openTasks.clear();
    m_totalTasks.clear();
    m_countsError.clear();
    Q_EMIT projectIdChanged();
    Q_EMIT elementsChanged();
    Q_EMIT countsChanged();
    setState(id.isEmpty() ? u"none"_s : u"loading"_s);
    if (m_active)
        refresh();
}

void ElementsEngine::setActive(bool on)
{
    if (on == m_active)
        return;
    m_active = on;
    Q_EMIT activeChanged();
    if (on) {
        refresh();
        m_timer.start();
    } else {
        m_timer.stop();
    }
}

void ElementsEngine::refresh()
{
    if (m_projectId.isEmpty() || !client())
        return;
    const int gen = ++m_gen;
    if (m_elements.isEmpty())
        setState(u"loading"_s);
    // Check authorization first
    client()->call(u"auth.me"_s)->then(this, [this, gen](const Taos::Result &r) {
        if (r.ok()) {
            const QJsonObject o = r.value.toObject();
            m_canManage = o.value(u"is_admin"_s).toBool() || o.value(u"user_id"_s).toString() == m_projectOwner;
        }
        fetchElements(gen);
    });
}

void ElementsEngine::fetchElements(int gen)
{
    client()->http(u"GET"_s, u"/api/projects/%1/elements"_s.arg(enc(m_projectId)))->then(this, [this, gen](const Taos::Result &r) {
        if (gen != m_gen)
            return;
        if (!r.ok()) {
            if (r.error.kind() == Taos::Error::Forbidden || r.error.kind() == Taos::Error::NotFound)
                setState(u"refused"_s, u"You do not have access to this project, or it no longer exists."_s);
            else
                setState(u"error"_s, tr("Could not load elements. Check the connection to your home device and try again."));
            return;
        }
        const QJsonArray items = r.value.toArray();
        applyElements(items);
        if (m_state != u"ready"_s)
            setState(u"ready"_s);
    });
}

void ElementsEngine::applyElements(const QJsonArray &rows)
{
    QVariantList elements;
    QVariantList openTasks;
    QVariantList totalTasks;

    for (const QJsonValue &v : rows) {
        const QJsonObject o = v.toObject();
        const QString id = o.value(u"id"_s).toString();
        const QString name = o.value(u"name"_s).toString();
        const QString kind = o.value(u"type"_s).toString();
        const QString assigneeId = o.value(u"assignee_id"_s).toString();
        const QString description = o.value(u"description"_s).toString();
        const QString createdAt = o.value(u"created_at"_s).toString();
        const QString lastUpdated = o.value(u"updated_at"_s).toString();

        // Count tasks for this element
        int total = 0;
        int open = 0;
        // Query the task store for items tagged with this element
        // This is handled by the counts coming from the server

        elements << QVariantMap{
            {u"id"_s, id},
            {u"name"_s, name},
            {u"type"_s, kind.isEmpty() ? u"generic"_s : kind},
            {u"label"_s, kindLabel(kind)},
            {u"assigneeId"_s, assigneeId},
            {u"description"_s, description},
            {u"createdAt"_s, createdAt.toDouble()},
            {u"lastUpdated"_s, lastUpdated.toDouble()}
        };

        // For now, set default counts; the real counts come from the server
        openTasks << 0;
        totalTasks << 0;
    }

    m_elements = elements;
    m_openTasks = openTasks;
    m_totalTasks = totalTasks;
    Q_EMIT elementsChanged();
    Q_EMIT countsChanged();
}

QString ElementsEngine::kindLabel(const QString &kind)
{
    if (kind == u"code"_s) return u"Code repo"_s;
    if (kind == u"website"_s) return u"Website"_s;
    if (kind == u"design"_s) return u"Design collection"_s;
    if (kind == u"docs"_s) return u"Docs"_s;
    if (kind == u"marketing"_s) return u"Marketing"_s;
    if (kind == u"business"_s) return u"Business planning"_s;
    return u"Element"_s;  // generic or unknown
}

void ElementsEngine::createElement(const QString &projectId, const QString &name,
                                   const QString &slug, const QString &type,
                                   const QString &description, const QString &assigneeId)
{
    const int gen = ++m_gen;
    QJsonObject body;
    body.insert(u"name"_s, name);
    body.insert(u"slug"_s, slug);
    body.insert(u"type"_s, type);
    body.insert(u"description"_s, description);
    if (!assigneeId.isEmpty())
        body.insert(u"assignee_id"_s, assigneeId);
    client()->http(u"POST"_s, u"/api/projects/%1/elements"_s.arg(enc(projectId)), {}, body)
        ->then(this, [this, gen](const Taos::Result &r) {
            if (gen != m_gen)
                return;
            if (!r.ok()) {
                if (r.error.kind() == Taos::Error::Forbidden || r.error.kind() == Taos::Error::NotFound)
                    setState(u"refused"_s, u"You do not have access to this project, or it no longer exists."_s);
                else
                    setState(u"error"_s, errorWords(r.error));
                return;
            }
            const QJsonObject o = r.value.toObject();
            // Add the new element to the local model
            QString id = o.value(u"id"_s).toString();
            QString kind = o.value(u"type"_s).toString();
            m_elements << QVariantMap{
                {u"id"_s, id},
                {u"name"_s, name},
                {u"type"_s, kind.isEmpty() ? u"generic"_s : kind},
                {u"label"_s, kindLabel(kind.isEmpty() ? kind : kind)},
                {u"assigneeId"_s, assigneeId},
                {u"description"_s, description},
                {u"createdAt"_s, QDateTime::currentMSecsSinceEpoch() / 1000.0},
                {u"lastUpdated"_s, QDateTime::currentMSecsSinceEpoch() / 1000.0}
            };
            Q_EMIT elementsChanged();
            if (m_state != u"ready"_s)
                setState(u"ready"_s);
        });
}

void ElementsEngine::updateElement(const QString &elementId, const QString &name,
                                     const QString &type, const QString &description,
                                     const QString &assigneeId)
{
    const int gen = ++m_gen;
    QJsonObject body;
    if (!name.isEmpty())
        body.insert(u"name"_s, name);
    if (!type.isEmpty())
        body.insert(u"type"_s, type);
    if (!description.isEmpty())
        body.insert(u"description"_s, description);
    if (!assigneeId.isEmpty())
        body.insert(u"assignee_id"_s, assigneeId);
    client()->http(u"PATCH"_s, u"/api/projects/%1/elements/%2"_s.arg(enc(m_projectId)).arg(enc(elementId)), {}, body)
        ->then(this, [this, gen](const Taos::Result &r) {
            if (gen != m_gen)
                return;
            if (!r.ok()) {
                if (r.error.kind() == Taos::Error::Forbidden || r.error.kind() == Taos::Error::NotFound)
                    setState(u"refused"_s, u"You do not have access to this project, or it no longer exists."_s);
                else
                    setState(u"error"_s, errorWords(r.error));
                return;
            }
            // Update the local model
            for (QVariantMap &elem : m_elements) {
                if (elem.value(u"id"_s).toString() == elementId) {
                    if (!name.isEmpty())
                        elem.insert(u"name"_s, name);
                    if (!type.isEmpty())
                        elem.insert(u"type"_s, type);
                    if (!description.isEmpty())
                        elem.insert(u"description"_s, description);
                    if (!assigneeId.isEmpty())
                        elem.insert(u"assigneeId"_s, assigneeId);
                    break;
                }
            }
            Q_EMIT elementsChanged();
            if (m_state != u"ready"_s)
                setState(u"ready"_s);
        });
}

void ElementsEngine::archiveElement(const QString &elementId)
{
    const int gen = ++m_gen;
    client()->http(u"POST"_s, u"/api/projects/%1/elements/%2/archive"_s.arg(enc(m_projectId)).arg(enc(elementId)), {})
        ->then(this, [this, gen](const Taos::Result &r) {
            if (gen != m_gen)
                return;
            if (!r.ok()) {
                if (r.error.kind() == Taos::Error::Forbidden || r.error.kind() == Taos::Error::NotFound)
                    setState(u"refused"_s, u"You do not have access to this project, or it no longer exists."_s);
                else
                    setState(u"error"_s, errorWords(r.error));
                return;
            }
            // Mark the element as archived in the local model
            for (QVariantMap &elem : m_elements) {
                if (elem.value(u"id"_s).toString() == elementId) {
                    elem.insert(u"archived"_s, true);
                    break;
                }
            }
            Q_EMIT elementsChanged();
            if (m_state != u"ready"_s)
                setState(u"ready"_s);
        });
}

void ElementsEngine::deleteElement(const QString &elementId)
{
    const int gen = ++m_gen;
    client()->http(u"DELETE"_s, u"/api/projects/%1/elements/%2"_s.arg(enc(m_projectId)).arg(enc(elementId)), {})
        ->then(this, [this, gen](const Taos::Result &r) {
            if (gen != m_gen)
                return;
            if (!r.ok()) {
                if (r.error.kind() == Taos::Error::Forbidden || r.error.kind() == Taos::Error::NotFound)
                    setState(u"refused"_s, u"You do not have access to this project, or it no longer exists."_s);
                else
                    setState(u"error"_s, errorWords(r.error));
                return;
            }
            // Remove the element from the local model
            m_elements.erase(std::remove_if(m_elements.begin(), m_elements.end(),
                [&](const QVariantMap &elem) {
                    return elem.value(u"id"_s).toString() == elementId;
                }),
                m_elements.end());
            Q_EMIT elementsChanged();
            Q_EMIT countsChanged();
            if (m_state != u"ready"_s)
                setState(u"ready"_s);
        });
}

} // namespace Taos::ProjectsApp