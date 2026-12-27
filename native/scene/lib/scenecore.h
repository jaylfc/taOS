// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include "sprites.h"
#include <QByteArray>
#include <QJSEngine>
#include <QJSValue>
#include <QObject>
#include <QSize>
#include <QVariantMap>
#include <array>
#include <memory>

namespace Scene {

struct Request {
    double time = 0;      // the controller's clock, seconds
    QSize size;           // pixels of the picture
    int seed = 0;
    double glow = 1;      // 0..1, the load guard lowers it
    bool still = false;   // reduced motion
    QString readable = QStringLiteral("none");   // "all", "names" or "none"; anything else is none
    double shown = 0;     // clock, counts and the words at the beams: 0 is not drawn at all
    QString clockTime, clockDate;                // already in the person's language
    QVariantMap beams;    // which beams to draw (scenes/neurons/beams.mjs); what is not named keeps its default
};

// The draw lists of one frame, as the shaders take them. See shared/scene/scenes/neurons/paint.mjs.
struct Frame {
    static constexpr int QuadFloats = 9, LineFloats = 11, DustLayers = 3;
    QSize size;
    QByteArray glow, shape, line;
    QByteArray beam;     // orbs of the machine with their rays, QuadFloats each, drawn under everything
    std::array<float, 4> clear{};   // where the clock is: the beams stay dark behind it
    std::array<float, DustLayers * 4> dust{};
    float sparse = 0;    // share of the dust cells left empty
    double coreMs = 0;
    QList<Sprite> sprites;   // letters and cards, drawn over everything
};

// Runs shared/scene in QJSEngine. Use it in the thread that made it.
class Core : public QObject {
    Q_OBJECT
public:
    explicit Core(QObject *parent = nullptr);
    bool load(QString *error = nullptr);
    // The activity feed (scene core shape) as JSON. Empty: no feed. False when it is not an object.
    bool setFeed(const QByteArray &json);
    // What the machines measure, as JSON (shared/scene/core/flow.mjs). Empty: nothing is known, the orbs go.
    bool setReadings(const QByteArray &json);
    Frame render(const Request &request);
    QJSEngine &engine() { return *m_engine; }

private:
    std::unique_ptr<QJSEngine> m_engine;
    QJSValue parsed(const QByteArray &json);
    QJSValue m_frame, m_advance;
    QJSValue m_readings{QJSValue::NullValue};
    QJSValue m_flow{QJSValue::NullValue};   // the smoothed readings, one for all windows
    QJSValue m_feed{QJSValue::NullValue};
    Painter m_painter;
};

}
