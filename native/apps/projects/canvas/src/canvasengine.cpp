// SPDX-License-Identifier: AGPL-3.0-or-later
#include "canvasengine.h"

#include "canvasmodel.h"
#include "taosqt/eventstream.h"

#include <QCoreApplication>
#include <QJsonObject>
#include <QUrl>
#include <QtQml/qqml.h>
#include <algorithm>

using namespace Qt::StringLiterals;

namespace Taos::ProjectsApp {

namespace {

QString enc(const QString &s) { return QString::fromLatin1(QUrl::toPercentEncoding(s)); }

// The controller's own words when it has any, otherwise a plain sentence for the UI.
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

// The short label for each kind, mirroring tinyagentos/projects/canvas/render.py.
// An unknown kind is shown as itself: unknown, never zero.
QString labelOf(const QJsonObject &o)
{
    const QString kind = o.value(u"kind"_s).toString();
    const QJsonObject p = o.value(u"payload"_s).toObject();
    auto text = [&p](const QString &key, const QString &fallback) {
        const QString t = p.value(key).toString().trimmed();
        return t.isEmpty() ? fallback : t;
    };
    if (kind == u"note"_s) return text(u"text"_s, u"Note"_s);
    if (kind == u"link"_s) {
        const QString url = p.value(u"url"_s).toString();
        return text(u"title"_s, url.isEmpty() ? u"Link"_s : url);
    }
    if (kind == u"image"_s) return text(u"alt"_s, u"Image"_s);
    if (kind == u"text"_s) return text(u"text"_s, u"Text"_s);
    if (kind == u"mermaid"_s || kind == u"flowchart"_s) {
        const QString source = p.value(u"source"_s).toString();
        const QString first = source.split(u'\n', Qt::SkipEmptyParts).value(0);
        return first.isEmpty() ? (kind == u"mermaid"_s ? u"Mermaid"_s : u"Flowchart"_s) : first;
    }
    if (kind == u"mindmap_edge"_s) {
        const QString src = p.value(u"from"_s).toString();
        const QString dst = p.value(u"to"_s).toString();
        if (!src.isEmpty() && !dst.isEmpty())
            return u"%1 -> %2"_s.arg(src, dst);
        return u"Mind map edge"_s;
    }
    QString t = kind;
    if (!t.isEmpty())
        t[0] = t[0].toUpper();
    return t.isEmpty() ? u"Unknown"_s : t;
}

CanvasRow rowOf(const QJsonObject &o)
{
    CanvasRow r;
    r.id = o.value(u"id"_s).toString();
    r.kind = o.value(u"kind"_s).toString();
    r.label = labelOf(o);
    r.author = o.value(u"author"_s).toString();
    if (r.author.isEmpty())
        r.author = o.value(u"author_id"_s).toString();
    if (r.author.isEmpty())
        r.author = u"Unknown"_s;
    r.x = o.value(u"x"_s).toDouble();
    r.y = o.value(u"y"_s).toDouble();
    r.w = o.value(u"w"_s).toDouble();
    r.h = o.value(u"h"_s).toDouble();
    r.rotation = o.value(u"rotation"_s).toDouble();
    r.zIndex = o.value(u"z_index"_s).toInt();
    r.payload = o.value(u"payload"_s).toObject().toVariantMap();
    return r;
}

QVariantMap rowMap(const CanvasRow &r)
{
    QVariantMap m;
    m.insert(u"id"_s, r.id);
    m.insert(u"kind"_s, r.kind);
    m.insert(u"label"_s, r.label);
    m.insert(u"author"_s, r.author);
    m.insert(u"x"_s, r.x);
    m.insert(u"y"_s, r.y);
    m.insert(u"w"_s, r.w);
    m.insert(u"h"_s, r.h);
    m.insert(u"rotation"_s, r.rotation);
    m.insert(u"zIndex"_s, r.zIndex);
    m.insert(u"payload"_s, r.payload);
    return m;
}

void sortByZ(QVariantList &out)
{
    std::sort(out.begin(), out.end(), [](const QVariant &a, const QVariant &b) {
        return a.toMap().value(u"zIndex"_s).toInt() < b.toMap().value(u"zIndex"_s).toInt();
    });
}

} // namespace

CanvasEngine::CanvasEngine(QObject *parent) : QObject(parent) {}

void CanvasEngine::registerTypes() { qmlRegisterType<CanvasEngine>("Taos.Projects", 1, 0, "CanvasEngine"); }

Taos::Client *CanvasEngine::client() const { return m_client ? m_client.data() : Taos::defaultClient(); }

void CanvasEngine::setProjectId(const QString &id)
{
    if (id == m_projectId)
        return;
    m_projectId = id;
    ++m_gen;
    m_elements.clear();
    Q_EMIT elementsChanged();
    Q_EMIT projectIdChanged();
    setState(u"loading"_s);
    if (m_stream) {
        m_stream->stop();
        m_stream->deleteLater();
        m_stream = nullptr;
    }
    if (!id.isEmpty() && client() && m_active)
        openStream();
}

void CanvasEngine::setElementId(const QString &id)
{
    if (id == m_elementId)
        return;
    m_elementId = id;
    ++m_gen;
    m_elements.clear();
    Q_EMIT elementsChanged();
    Q_EMIT elementIdChanged();
    setState(u"loading"_s);
    refresh();
}

void CanvasEngine::setState(const QString &s, const QString &err)
{
    m_state = s;
    m_error = err;
    Q_EMIT stateChanged();
}

void CanvasEngine::setActive(bool active)
{
    if (m_active == active)
        return;
    m_active = active;
    Q_EMIT activeChanged();
    if (m_active) {
        if (!m_projectId.isEmpty()) {
            refresh();
            openStream();
        }
    } else if (m_stream) {
        // the page is hidden: stop polling, keep what was drawn
        m_stream->stop();
    }
}

void CanvasEngine::refresh()
{
    if (m_projectId.isEmpty() || !client())
        return;
    const int gen = ++m_gen;
    setState(u"loading"_s);
    QJsonObject query;
    if (!m_elementId.isEmpty())
        query.insert(u"element_id"_s, QJsonValue(m_elementId));
    client()->http(u"GET"_s, u"/api/projects/%1/canvas/elements"_s.arg(enc(m_projectId)), query)
        ->then(this, [this, gen](const Taos::Result &r) {
            if (gen != m_gen)
                return;   // a newer project or scope is asked for: drop the late answer
            if (!r.ok()) {
                if (r.error.kind() == Taos::Error::Forbidden || r.error.kind() == Taos::Error::NotFound) {
                    // existence-hiding: the person may not read this canvas
                    setState(u"refused"_s, u"You can't see this project's canvas."_s);
                } else {
                    setState(u"error"_s, errorWords(r.error));
                }
                return;
            }
            applyElements(r.value.toObject().value(u"elements"_s).toArray(), gen);
        });
}

void CanvasEngine::applyElements(const QJsonArray &rows, int gen)
{
    if (gen != m_gen)
        return;
    QVariantList out;
    out.reserve(rows.size());
    for (const QJsonValue &v : rows) {
        if (!v.isObject())
            continue;
        out << rowMap(rowOf(v.toObject()));
    }
    sortByZ(out);
    m_elements = out;
    Q_EMIT elementsChanged();
    setState(u"ready"_s);
}

void CanvasEngine::openStream()
{
    if (m_stream || m_projectId.isEmpty() || !client())
        return;
    m_stream = client()->openStream(u"/api/projects/%1/canvas/stream"_s.arg(enc(m_projectId)), {}, this);
    connect(m_stream, &Taos::EventStream::eventReceived, this,
                    [this](const QString &event, const QString &id, const QJsonValue &data) {
                        Q_UNUSED(id);
                        onCanvasEvent(event, id, data);
                    });
    connect(m_stream, &Taos::EventStream::connected, this, [this] {
        // Events sent while the stream was down are not replayed: ask for the list again.
        refresh();
    });
    connect(m_stream, &Taos::EventStream::stateChanged, this, [this] {
        const bool live = m_stream && m_stream->state() == Taos::EventStream::Live;
        const bool re = m_stream && m_stream->state() == Taos::EventStream::Reconnecting;
        if (live != m_live || re != m_reconnecting) {
            m_live = live;
            m_reconnecting = re;
            Q_EMIT liveChanged();
        }
    });
    m_stream->start();
}

void CanvasEngine::onCanvasEvent(const QString &event, const QString &, const QJsonValue &data)
{
    if (!data.isObject())
        return;
    const QJsonObject o = data.toObject();
    const QString type = o.value(u"type"_s).toString();
    const QJsonObject payload = o.value(u"payload"_s).toObject();
    if (type == u"canvas.element_added"_s || type == u"canvas.element_updated"_s) {
        const QJsonObject el = payload.value(u"element"_s).toObject();
        const QString id = el.value(u"id"_s).toString();
        if (el.isEmpty() || id.isEmpty())
            return;
        const CanvasRow r = rowOf(el);
        bool found = false;
        for (QVariant &v : m_elements) {
            if (v.toMap().value(u"id"_s).toString() == id) {
                v = rowMap(r);
                found = true;
                break;
            }
        }
        if (!found)
            m_elements << rowMap(r);
        sortByZ(m_elements);
        Q_EMIT elementsChanged();
        if (m_state != u"ready"_s)
            setState(u"ready"_s);
    } else if (type == u"canvas.element_deleted"_s) {
        const QString id = payload.value(u"element_id"_s).toString();
        if (id.isEmpty())
            return;
        for (int i = m_elements.size() - 1; i >= 0; --i) {
            if (m_elements.at(i).toMap().value(u"id"_s).toString() == id) {
                m_elements.removeAt(i);
                Q_EMIT elementsChanged();
                break;
            }
        }
    }
}

} // namespace Taos::ProjectsApp

namespace {
void registerCanvasEngineTypes()
{
    Taos::ProjectsApp::CanvasEngine::registerTypes();
    qmlRegisterType<Taos::ProjectsApp::CanvasModel>("Taos.Projects", 1, 0, "CanvasModel");
}
}
Q_COREAPP_STARTUP_FUNCTION(registerCanvasEngineTypes)
