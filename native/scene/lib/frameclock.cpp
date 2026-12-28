// SPDX-License-Identifier: AGPL-3.0-or-later
#include "frameclock.h"
#include <cmath>

namespace Scene {

FrameClock::FrameClock(QObject *parent) : QObject(parent) {
    m_timer.setSingleShot(true);
    m_timer.setTimerType(Qt::PreciseTimer);
    connect(&m_timer, &QTimer::timeout, this, [this] {
        arm();
        Q_EMIT tick();
    });
}

void FrameClock::setFps(int fps) {
    const int next = qBound(1, fps, int(MaxFps));
    if (next == m_fps) return;
    m_fps = next;
    if (m_timer.isActive()) start();
}

void FrameClock::start() {
    m_since.start();
    m_slot = 0;
    arm();
}

void FrameClock::stop() { m_timer.stop(); }

// Ticks sit on a grid of 1/fps from the start. A late tick skips the slots it
// missed: they are never made up in a burst.
void FrameClock::arm() {
    const double period = 1000.0 / m_fps;
    const double now = double(m_since.nsecsElapsed()) / 1e6;
    m_slot = qMax(m_slot + 1, qint64(std::floor((now + period * 0.5) / period)) + 1);
    m_timer.start(int(std::ceil(double(m_slot) * period - now)));
}

}
