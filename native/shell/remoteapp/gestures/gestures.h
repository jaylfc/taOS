// SPDX-License-Identifier: GPL-3.0-or-later
// Finger rules for a streamed desktop app: touch mode and trackpad mode.
// No window system, no network, no clock of its own: the caller hands in finger
// positions (in points, not pixels) with a time in milliseconds, and gets mouse,
// wheel and key events back through Sink.
#pragma once
#include <cstdint>
#include <map>

namespace gestures {

enum class Mode { Touch, Trackpad };
enum class Button { Left, Middle, Right };

struct Sink {
    virtual ~Sink() = default;
    virtual void moveTo(double x, double y) = 0;       // points inside the picture
    virtual void moveBy(int dx, int dy) = 0;           // mouse counts
    virtual void button(Button b, bool down) = 0;
    virtual void wheel(int vertical, int horizontal) = 0;  // 120 = one notch, up and right are positive
    virtual void ctrl(bool down) = 0;
};

class Gestures {
public:
    static constexpr double kSlop = 10;          // points a finger may wander and still tap
    static constexpr int64_t kTapMs = 230;       // longest tap; also how long a trackpad click waits for a drag
    static constexpr int64_t kHoldMs = 500;      // touch mode: press and hold = right click
    static constexpr int64_t kDoubleMs = 350;    // touch mode: the second tap lands on the first
    static constexpr double kDoubleDist = 24;
    static constexpr double kWheelPerPoint = 3;  // 40 points of finger travel = one notch
    static constexpr double kPinchStep = 1.12;   // each 12 % of spread = one notch with Ctrl

    explicit Gestures(Sink &s) : m_out(s) {}
    ~Gestures() { cancel(); }

    Mode mode() const { return m_mode; }
    void setMode(Mode m) { cancel(); m_mode = m; }

    void down(int finger, double x, double y, int64_t t);
    void move(int finger, double x, double y, int64_t t);
    void up(int finger, int64_t t);
    void cancel();               // lost focus, lost network: nothing stays pressed
    void tick(int64_t t);        // call at or after deadline()
    int64_t deadline() const { return m_deadline; }  // -1: nothing to wait for

private:
    struct P { double x, y, x0, y0; };
    enum class State { Idle, Pressed, Moving, Dragging, Two, Scroll, Pinch, Three, Done };

    void press(Button b, bool down);
    void click(Button b) { press(b, true); press(b, false); }
    void startTwo();
    void moveTwo();
    void movePointer(double dx, double dy);
    void sendWheel(double dy, double dx);
    double spread() const;
    void centre(double *x, double *y) const;

    Sink &m_out;
    Mode m_mode = Mode::Touch;
    State m_state = State::Idle;
    std::map<int, P> m_f;
    int64_t m_t0 = 0, m_deadline = -1;
    bool m_held[3] = {false, false, false};
    bool m_ctrl = false;
    bool m_clickOpen = false;   // trackpad: left is down since a tap, waits for a drag or its end
    bool m_second = false;      // trackpad: this finger came down while a click was open
    double m_restX = 0, m_restY = 0, m_wheelV = 0, m_wheelH = 0;
    double m_cx = 0, m_cy = 0, m_spread = 1;
    double m_tapX = 0, m_tapY = 0;
    int64_t m_tapT = -100000;
};

}  // namespace gestures
