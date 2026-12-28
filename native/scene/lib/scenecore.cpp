// SPDX-License-Identifier: AGPL-3.0-or-later
#include "scenecore.h"
#include <QElapsedTimer>
#include <QJsonDocument>
#include <cstring>

static void initSceneResources() { Q_INIT_RESOURCE(taosscene_scripts); }

namespace Scene {

Core::Core(QObject *parent) : QObject(parent), m_engine(std::make_unique<QJSEngine>()) {}

bool Core::load(QString *error) {
    initSceneResources();
    const QJSValue module = m_engine->importModule(QStringLiteral(":/taosscene/scenes/neurons/draw.mjs"));
    m_frame = module.property(QStringLiteral("frame"));
    m_advance = module.property(QStringLiteral("advance"));
    if (m_frame.isCallable() && m_advance.isCallable()) return true;
    if (error) *error = module.toString();
    return false;
}

bool Core::setFeed(const QByteArray &json) {
    if (json.isEmpty()) {
        m_feed = QJSValue(QJSValue::NullValue);
        return true;
    }
    if (!QJsonDocument::fromJson(json).isObject()) return false;
    m_feed = parsed(json);
    return true;
}

QJSValue Core::parsed(const QByteArray &json) {
    const QJSValue parse = m_engine->globalObject().property(QStringLiteral("JSON")).property(QStringLiteral("parse"));
    return parse.call({QJSValue(QString::fromUtf8(json))});
}

bool Core::setReadings(const QByteArray &json) {
    if (!json.isEmpty() && !QJsonDocument::fromJson(json).isObject()) return false;
    m_readings = json.isEmpty() ? QJSValue(QJSValue::NullValue) : parsed(json);
    return true;
}

Frame Core::render(const Request &request) {
    Frame out;
    out.size = request.size;
    if (!m_frame.isCallable() || request.size.isEmpty()) return out;
    QElapsedTimer timer;
    timer.start();
    QJSValue options = m_engine->newObject();
    options.setProperty(QStringLiteral("width"), request.size.width());
    options.setProperty(QStringLiteral("height"), request.size.height());
    options.setProperty(QStringLiteral("seed"), request.seed);
    options.setProperty(QStringLiteral("glow"), request.glow);
    options.setProperty(QStringLiteral("still"), request.still);
    options.setProperty(QStringLiteral("readable"), request.readable);
    options.setProperty(QStringLiteral("shown"), request.shown);
    if (!request.clockTime.isEmpty()) {
        QJSValue clock = m_engine->newObject();
        clock.setProperty(QStringLiteral("time"), request.clockTime);
        clock.setProperty(QStringLiteral("date"), request.clockDate);
        options.setProperty(QStringLiteral("clock"), clock);
    }
    options.setProperty(QStringLiteral("beams"), m_engine->toScriptValue(request.beams));
    const QJSValue tokens = m_feed.isObject() ? m_feed.property(QStringLiteral("tokens")) : QJSValue(QJSValue::NullValue);
    const QJSValue flow = m_advance.call({m_flow, m_readings, tokens, QJSValue(request.time), QJSValue(request.still)});
    if (flow.isError()) qWarning("scene: %s", qUtf8Printable(flow.toString()));
    else options.setProperty(QStringLiteral("flow"), m_flow = flow);
    const QJSValue result = m_frame.call({m_feed, QJSValue(request.time), options});
    if (result.isError()) {
        qWarning("scene: %s", qUtf8Printable(result.toString()));
        return out;
    }
    out.glow = result.property(QStringLiteral("glow")).toVariant().toByteArray();
    out.shape = result.property(QStringLiteral("shape")).toVariant().toByteArray();
    out.line = result.property(QStringLiteral("line")).toVariant().toByteArray();
    out.beam = result.property(QStringLiteral("beam")).toVariant().toByteArray();
    const QJSValue clear = result.property(QStringLiteral("clear"));
    for (size_t i = 0; i < out.clear.size(); ++i) out.clear[i] = float(clear.property(quint32(i)).toNumber());
    const QJSValue dust = result.property(QStringLiteral("dust"));
    for (size_t i = 0; i < out.dust.size(); ++i) out.dust[i] = float(dust.property(quint32(i)).toNumber());
    out.sparse = float(result.property(QStringLiteral("sparse")).toNumber());
    out.sprites = m_painter.paint(result.property(QStringLiteral("text")));
    out.coreMs = timer.nsecsElapsed() / 1e6;
    return out;
}

}
