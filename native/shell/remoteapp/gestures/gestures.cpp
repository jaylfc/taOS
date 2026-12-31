// SPDX-License-Identifier: GPL-3.0-or-later
#include "gestures.h"

#include <algorithm>
#include <cmath>

namespace gestures {

static constexpr double kStartMove = 3;      // trackpad: the pointer starts to follow
static constexpr double kScrollStart = 8, kPinchStart = 12;

void Gestures::press(Button b, bool down) {
    bool &h = m_held[int(b)];
    if (h == down) return;
    h = down;
    m_out.button(b, down);
}

void Gestures::cancel() {
    for (Button b : {Button::Left, Button::Middle, Button::Right}) press(b, false);
    if (m_ctrl) { m_ctrl = false; m_out.ctrl(false); }
    m_f.clear();
    m_state = State::Idle;
    m_clickOpen = m_second = false;
    m_deadline = -1;
}

double Gestures::spread() const {
    const P &a = m_f.begin()->second, &b = std::next(m_f.begin())->second;
    return std::max(1.0, std::hypot(a.x - b.x, a.y - b.y));
}

void Gestures::centre(double *x, double *y) const {
    const P &a = m_f.begin()->second, &b = std::next(m_f.begin())->second;
    *x = (a.x + b.x) / 2;
    *y = (a.y + b.y) / 2;
}

void Gestures::startTwo() {
    m_state = State::Two;
    m_deadline = -1;
    m_wheelV = m_wheelH = 0;
    centre(&m_cx, &m_cy);
    m_spread = spread();
}

void Gestures::sendWheel(double v, double h) {
    m_wheelV += v;
    m_wheelH += h;
    const int iv = int(m_wheelV), ih = int(m_wheelH);
    if (!iv && !ih) return;
    m_wheelV -= iv;
    m_wheelH -= ih;
    m_out.wheel(iv, ih);
}

void Gestures::moveTwo() {
    double x, y;
    centre(&x, &y);
    const double s = spread();
    if (m_state == State::Two) {
        const bool pinch = std::abs(s - m_spread) > kPinchStart, scroll = std::hypot(x - m_cx, y - m_cy) > kScrollStart;
        if (!pinch && !scroll) return;
        if (m_mode == Mode::Touch) m_out.moveTo(m_cx, m_cy);
        m_state = scroll ? State::Scroll : State::Pinch;
        if (pinch && !scroll) { m_ctrl = true; m_out.ctrl(true); }
    }
    if (m_state == State::Scroll) {
        sendWheel((y - m_cy) * kWheelPerPoint, (m_cx - x) * kWheelPerPoint);
        m_cx = x;
        m_cy = y;
    } else if (m_state == State::Pinch) {
        while (s / m_spread >= kPinchStep) { m_spread *= kPinchStep; m_out.wheel(120, 0); }
        while (m_spread / s >= kPinchStep) { m_spread /= kPinchStep; m_out.wheel(-120, 0); }
    }
}

void Gestures::movePointer(double dx, double dy) {
    // Slow fingers aim, fast fingers travel.
    const double f = std::clamp(0.6 + 0.12 * std::hypot(dx, dy), 0.6, 3.0);
    m_restX += dx * f;
    m_restY += dy * f;
    const int ix = int(m_restX), iy = int(m_restY);
    if (!ix && !iy) return;
    m_restX -= ix;
    m_restY -= iy;
    m_out.moveBy(ix, iy);
}

void Gestures::down(int finger, double x, double y, int64_t t) {
    if (m_f.empty()) {
        m_state = State::Pressed;
        m_t0 = t;
        m_restX = m_restY = 0;
        m_second = m_clickOpen;
        m_deadline = m_mode == Mode::Touch ? t + kHoldMs : -1;
    }
    m_f[finger] = {x, y, x, y};
    if (m_f.size() == 2 && m_state != State::Done) {
        const bool wasDrag = m_state == State::Dragging;
        press(Button::Left, false);
        m_clickOpen = m_second = false;
        if (m_state == State::Moving) m_t0 = t - 10 * kTapMs;  // no tap any more
        startTwo();
        if (wasDrag) m_state = State::Done;
    } else if (m_f.size() == 3) {
        m_state = m_state == State::Two ? State::Three : State::Done;
        if (m_ctrl) { m_ctrl = false; m_out.ctrl(false); }
    }
}

void Gestures::move(int finger, double x, double y, int64_t) {
    auto it = m_f.find(finger);
    if (it == m_f.end()) return;
    P &p = it->second;
    const double dx = x - p.x, dy = y - p.y;
    p.x = x;
    p.y = y;
    const double way = std::hypot(x - p.x0, y - p.y0);
    switch (m_state) {
    case State::Pressed:
        if (m_mode == Mode::Touch) {
            if (way <= kSlop) return;
            m_deadline = -1;
            m_out.moveTo(p.x0, p.y0);
            press(Button::Left, true);
            m_state = State::Dragging;
            m_out.moveTo(x, y);
            return;
        }
        if (way <= kStartMove) return;
        if (m_second) m_state = State::Dragging;
        else if (way > kSlop) m_state = State::Moving;
        movePointer(dx, dy);
        return;
    case State::Moving:
        movePointer(dx, dy);
        return;
    case State::Dragging:
        if (m_mode == Mode::Touch) m_out.moveTo(x, y);
        else movePointer(dx, dy);
        return;
    case State::Two:
    case State::Scroll:
    case State::Pinch:
        moveTwo();
        return;
    case State::Three:
        if (way > kSlop) m_state = State::Done;
        return;
    default:
        return;
    }
}

void Gestures::up(int finger, int64_t t) {
    auto it = m_f.find(finger);
    if (it == m_f.end()) return;
    const P p = it->second;
    const bool quick = t - m_t0 <= kTapMs;
    switch (m_state) {
    case State::Pressed:
        m_deadline = -1;
        if (m_mode == Mode::Touch) {
            if (t - m_tapT > kDoubleMs || std::hypot(p.x0 - m_tapX, p.y0 - m_tapY) > kDoubleDist) { m_tapX = p.x0; m_tapY = p.y0; }
            m_tapT = t;
            m_out.moveTo(m_tapX, m_tapY);
            click(Button::Left);
        } else if (m_second) {
            press(Button::Left, false);
            if (quick) click(Button::Left);
            m_clickOpen = false;
        } else if (quick) {
            press(Button::Left, true);
            m_clickOpen = true;
            m_deadline = t + kTapMs;
        }
        break;
    case State::Dragging:
        press(Button::Left, false);
        m_clickOpen = false;
        break;
    case State::Two:
        if (m_mode == Mode::Trackpad && quick) click(Button::Right);
        break;
    case State::Three:
        if (m_mode == Mode::Trackpad && quick) click(Button::Middle);
        break;
    case State::Pinch:
        if (m_ctrl) { m_ctrl = false; m_out.ctrl(false); }
        break;
    default:
        break;
    }
    m_f.erase(it);
    m_state = m_f.empty() ? State::Idle : State::Done;
}

void Gestures::tick(int64_t t) {
    if (m_deadline < 0 || t < m_deadline) return;
    m_deadline = -1;
    if (m_mode == Mode::Touch && m_state == State::Pressed) {
        const P &p = m_f.begin()->second;
        m_out.moveTo(p.x0, p.y0);
        click(Button::Right);
        m_state = State::Done;
    } else if (m_clickOpen && m_f.empty()) {
        press(Button::Left, false);
        m_clickOpen = false;
    }
}

}  // namespace gestures
