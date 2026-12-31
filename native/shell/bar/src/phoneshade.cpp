// SPDX-License-Identifier: AGPL-3.0-or-later
#include "phoneshade.h"

#include <cmath>

namespace {
constexpr qreal kThreshold = 12;      // px before a touch is a pull; PhoneBar.qml's handler has the same
constexpr qreal kOpenShare = 0.25;    // of a step: from here on letting go goes on, below it goes back
constexpr qreal kFlick = 800;         // px per second
constexpr qreal kBottomMargin = 24;
}

qreal PhoneShade::stepHeight() const {
    return qMin(qBound(qreal(220), (m_screenHeight - m_barHeight) * 0.28, qreal(360)), fullHeight());
}

qreal PhoneShade::fullHeight() const { return qMax(qreal(1), m_screenHeight - m_barHeight - kBottomMargin); }

qreal PhoneShade::heightAt(qreal p) const {
    const qreal step = stepHeight();
    return p <= 1 ? p * step : step + (p - 1) * (fullHeight() - step);
}

qreal PhoneShade::progressAt(qreal h) const {
    const qreal step = stepHeight(), rest = fullHeight() - step;
    if (h <= step || rest <= 0) return qBound(qreal(0), h / step, qreal(1));
    return qMin(qreal(2), 1 + (h - step) / rest);
}

void PhoneShade::setMetrics(qreal barHeight, qreal screenHeight) {
    if (m_barHeight == barHeight && m_screenHeight == screenHeight) return;
    m_barHeight = barHeight;
    m_screenHeight = screenHeight;
    emit metricsChanged();
}

void PhoneShade::setTall(bool tall) {
    if (m_tall == tall) return;
    m_tall = tall;
    emit tallChanged();
}

void PhoneShade::setLocked(bool locked) {
    m_locked = locked;
    if (!locked) return;
    m_touching = false;
    if (!m_tall) return;
    m_following = false;
    m_level = 0;
    m_progress = 0;
    m_instant = true;
    emit changed();
    setTall(false);
}

void PhoneShade::begin(qreal x, qreal y, qreal from) {
    m_touching = !m_locked;
    m_startX = x;
    m_startY = y;
    m_startHeight = heightAt(from);
}

void PhoneShade::move(qreal x, qreal y) {
    if (!m_touching) return;
    const qreal dx = x - m_startX, dy = y - m_startY;
    if (!m_following) {
        if (std::abs(dx) > kThreshold && std::abs(dx) > std::abs(dy)) m_touching = false;   // sideways: not ours
        if (!m_touching || std::abs(dy) < kThreshold) return;
        if (dy < 0 && m_startHeight <= 0) return;   // up on a closed bar
        m_following = true;
        m_instant = false;
        setTall(true);
    }
    m_progress = progressAt(m_startHeight + dy);
    emit changed();
}

void PhoneShade::end(qreal velocityY) {
    m_touching = false;
    if (!m_following) return;
    m_following = false;
    const bool down = m_progress > m_level;
    const qreal way = std::abs(m_progress - m_level);
    int steps = int(way) + (way - int(way) >= kOpenShare ? 1 : 0);
    // A flick goes one step at least, and never less far than the finger has already pulled. Against the pull it goes back.
    const bool flick = std::abs(velocityY) > kFlick;
    const bool onward = way == 0 || (velocityY > 0) == down;
    if (flick) steps = onward ? qMax(1, steps) : 1;
    const bool open = flick ? velocityY > 0 : down;
    m_level = qBound(0, m_level + (open ? steps : -steps), 2);
    m_progress = m_level;
    emit changed();
}

void PhoneShade::openTo(int level) {
    if (level > 0 && m_locked) return;
    if (level <= 0 && !m_tall) return;
    m_touching = false;
    m_following = false;
    m_instant = false;
    m_level = qBound(0, level, 2);
    m_progress = m_level;
    setTall(true);
    emit changed();
}

void PhoneShade::settled() {
    if (!m_following && m_progress <= 0) setTall(false);
}
