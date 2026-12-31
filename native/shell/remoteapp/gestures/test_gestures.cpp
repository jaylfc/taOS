// SPDX-License-Identifier: GPL-3.0-or-later
#include "gestures.h"
#include <cmath>
#include <cstdio>
#include <functional>
#include <string>
#include <vector>
using namespace gestures;
struct Rec : Sink {
    std::vector<std::string> ev; int dx = 0, dy = 0, v = 0, h = 0, pressed = 0; bool c = false;
    void add(const std::string &s) { ev.push_back(s); }
    void moveTo(double x, double y) override { add("to " + std::to_string((int)std::lround(x)) + "," + std::to_string((int)std::lround(y))); }
    void moveBy(int x, int y) override { dx += x; dy += y; if (ev.empty() || ev.back() != "by") add("by"); }
    void button(Button b, bool d) override { pressed += d ? 1 : -1; add(std::string(b == Button::Left ? "L" : b == Button::Right ? "R" : "M") + (d ? "+" : "-")); }
    void wheel(int a, int b) override { v += a; h += b; if (ev.empty() || ev.back() != "wheel") add("wheel"); }
    void ctrl(bool d) override { c = d; add(d ? "C+" : "C-"); }
    std::string all() const { std::string s; for (auto &e : ev) s += (s.empty() ? "" : " ") + e; return s; }
};
static int bad = 0, n = 0;
static void is(const char *name, const std::string &got, const std::string &want) { ++n; if (got != want) { ++bad; printf("FAIL %s\n  got  [%s]\n  want [%s]\n", name, got.c_str(), want.c_str()); } }
static void yes(const char *name, bool ok, const std::string &got) { ++n; if (!ok) { ++bad; printf("FAIL %s: [%s]\n", name, got.c_str()); } }
static void T(Mode m, const std::function<void(Gestures &, Rec &)> &f) { Rec r; Gestures g(r); g.setMode(m); r.ev.clear(); f(g, r); }

int main() {
    const Mode TO = Mode::Touch, TP = Mode::Trackpad;
    // touch mode
    T(TO, [](auto &g, auto &r) { g.down(1, 50, 60, 0); is("touch: nothing before it is clear what it is", r.all(), ""); g.up(1, 80); is("touch: tap = left click there", r.all(), "to 50,60 L+ L-"); });
    T(TO, [](auto &g, auto &r) { g.down(1, 50, 60, 0); g.move(1, 55, 63, 40); g.up(1, 90); is("touch: a small wobble is still a tap", r.all(), "to 50,60 L+ L-"); });
    T(TO, [](auto &g, auto &r) { g.down(1, 50, 60, 0); g.up(1, 60); r.ev.clear(); g.down(1, 60, 70, 200); g.up(1, 260); is("touch: the second tap lands on the first", r.all(), "to 50,60 L+ L-"); });
    T(TO, [](auto &g, auto &r) { g.down(1, 50, 60, 0); g.up(1, 60); r.ev.clear(); g.down(1, 60, 70, 900); g.up(1, 960); is("touch: a later tap is where it is", r.all(), "to 60,70 L+ L-"); });
    T(TO, [](auto &g, auto &r) { g.down(1, 50, 60, 0); yes("touch: a hold has a time", g.deadline() == 500, std::to_string(g.deadline())); g.tick(499); is("touch: not yet", r.all(), ""); g.tick(500); is("touch: hold = right click while the finger is down", r.all(), "to 50,60 R+ R-"); g.move(1, 200, 200, 700); g.up(1, 800); is("touch: and nothing after it", r.all(), "to 50,60 R+ R-"); });
    T(TO, [](auto &g, auto &r) { g.down(1, 50, 60, 0); g.move(1, 70, 60, 30); g.move(1, 90, 60, 60); g.tick(700); g.up(1, 800); is("touch: drag starts where the finger came down", r.all(), "to 50,60 L+ to 70,60 to 90,60 L-"); });
    T(TO, [](auto &g, auto &r) { g.down(1, 50, 60, 0); g.up(1, 300); is("touch: a slow tap still clicks", r.all(), "to 50,60 L+ L-"); });
    for (Mode m : {TO, TP}) {
        const std::string w = m == TO ? "touch" : "trackpad";
        T(m, [&](auto &g, auto &r) { g.down(1, 100, 100, 0); g.down(2, 140, 100, 10); for (int i = 1; i <= 20; ++i) { g.move(1, 100, 100 + 4 * i, 10 + i * 8); g.move(2, 140, 100 + 4 * i, 12 + i * 8); } g.up(1, 200); g.up(2, 205);
            yes((w + ": two fingers down = wheel up").c_str(), r.v > 180 && r.v <= 240 && std::abs(r.h) < 10 && r.pressed == 0 && !r.c, r.all() + " v=" + std::to_string(r.v)); yes((w + ": scrolling presses nothing").c_str(), r.all().find('+') == std::string::npos, r.all()); });
        T(m, [&](auto &g, auto &r) { g.down(1, 100, 100, 0); g.down(2, 140, 100, 10); for (int i = 1; i <= 20; ++i) { g.move(1, 100 + 4 * i, 100, 10 + i * 8); g.move(2, 140 + 4 * i, 100, 12 + i * 8); } g.up(1, 200); g.up(2, 205); yes((w + ": two fingers to the right = wheel to the left").c_str(), r.h < -180 && std::abs(r.v) < 10, std::to_string(r.h)); });
        T(m, [&](auto &g, auto &r) { g.down(1, 200, 100, 0); g.down(2, 240, 100, 10); for (int i = 1; i <= 20; ++i) { g.move(1, 200 - 2 * i, 100, 10 + i * 8); g.move(2, 240 + 2 * i, 100, 12 + i * 8); }
            yes((w + ": spreading = Ctrl and wheel up").c_str(), r.c && r.v >= 480 && r.v % 120 == 0, r.all() + std::to_string(r.v)); g.up(1, 200); yes((w + ": Ctrl goes up with the first finger").c_str(), !r.c, r.all()); g.up(2, 210); });
        T(m, [&](auto &g, auto &r) { g.down(1, 100, 100, 0); g.down(2, 200, 100, 10); for (int i = 1; i <= 20; ++i) { g.move(1, 100 + 2 * i, 100, 10 + i * 8); g.move(2, 200 - 2 * i, 100, 12 + i * 8); } g.cancel(); yes((w + ": pinching = wheel down, cancel lets Ctrl go").c_str(), r.v < 0 && !r.c, std::to_string(r.v)); });
        T(m, [&](auto &g, auto &r) { g.down(1, 100, 100, 0); g.down(2, 140, 100, 10); for (int i = 1; i <= 10; ++i) { g.move(1, 100, 100 + 4 * i, 10 + i * 8); g.move(2, 140, 100 + 4 * i, 12 + i * 8); } g.up(2, 100); r.ev.clear(); r.dx = 0; g.move(1, 180, 220, 130); g.up(1, 150); is((w + ": the finger that stays after a scroll does nothing").c_str(), r.all(), ""); });
    }
    T(TO, [](auto &g, auto &r) { g.down(1, 50, 60, 0); g.move(1, 90, 60, 60); g.down(2, 200, 60, 80); yes("touch: a second finger ends the drag", r.pressed == 0, r.all()); g.up(1, 100); g.up(2, 120); yes("touch: and it stays that way", r.pressed == 0, r.all()); });
    T(TO, [](auto &g, auto &r) { g.down(1, 50, 60, 0); g.move(1, 90, 60, 60); g.cancel(); yes("touch: cancel lets the button go", r.pressed == 0, r.all()); r.ev.clear(); g.move(1, 100, 60, 70); g.up(1, 90); is("touch: nothing after cancel", r.all(), ""); });
    // trackpad mode
    T(TP, [](auto &g, auto &r) { g.down(1, 50, 60, 0); for (int i = 1; i <= 20; ++i) g.move(1, 50 + 3 * i, 60, i * 8); g.up(1, 170); yes("trackpad: moves the pointer, never presses", r.dx > 40 && r.dy == 0 && r.all() == "by", r.all() + std::to_string(r.dx)); });
    T(TP, [](auto &g, auto &r) { int slow, fast; g.down(1, 0, 0, 0); for (int i = 1; i <= 60; ++i) g.move(1, i, 0, i * 8); g.up(1, 500); slow = r.dx; r.dx = 0; g.down(1, 0, 0, 2000); for (int i = 1; i <= 5; ++i) g.move(1, 12 * i, 0, 2000 + i * 8); g.up(1, 2050); fast = r.dx; yes("trackpad: the same way goes further when fast", fast > slow * 1.5 && slow > 20, std::to_string(slow) + " " + std::to_string(fast)); });
    T(TP, [](auto &g, auto &r) { g.down(1, 50, 60, 0); g.up(1, 80); is("trackpad: tap presses at once", r.all(), "L+"); yes("trackpad: and has an end", g.deadline() == 80 + 230, std::to_string(g.deadline())); g.tick(310); is("trackpad: tap = click", r.all(), "L+ L-"); yes("trackpad: no time left", g.deadline() == -1, ""); });
    T(TP, [](auto &g, auto &r) { g.down(1, 50, 60, 0); g.up(1, 60); g.down(1, 52, 61, 150); g.up(1, 210); g.tick(1000); is("trackpad: two taps = double click", r.all(), "L+ L- L+ L-"); });
    T(TP, [](auto &g, auto &r) { g.down(1, 50, 60, 0); g.up(1, 60); g.down(1, 52, 61, 150); g.tick(400); for (int i = 1; i <= 10; ++i) g.move(1, 52 + 4 * i, 61, 400 + i * 8); yes("trackpad: tap, then hold and move = drag", r.all() == "L+ by" && r.pressed == 1, r.all()); g.up(1, 900); yes("trackpad: the drag ends with the finger", r.all() == "L+ by L-", r.all()); });
    T(TP, [](auto &g, auto &r) { g.down(1, 50, 60, 0); g.down(2, 90, 60, 20); g.up(1, 90); g.up(2, 100); g.tick(1000); is("trackpad: two-finger tap = right click", r.all(), "R+ R-"); });
    T(TP, [](auto &g, auto &r) { g.down(1, 50, 60, 0); g.down(2, 90, 60, 20); g.down(3, 130, 60, 30); g.up(1, 90); g.up(2, 100); g.up(3, 105); g.tick(1000); is("trackpad: three-finger tap = middle click", r.all(), "M+ M-"); });
    T(TP, [](auto &g, auto &r) { g.down(1, 50, 60, 0); g.up(1, 600); g.tick(2000); is("trackpad: a long rest is no click", r.all(), ""); });
    T(TP, [](auto &g, auto &r) { g.down(1, 50, 60, 0); g.up(1, 60); g.down(1, 52, 61, 100); g.down(2, 100, 61, 120); g.up(1, 150); g.up(2, 160); g.tick(2000); yes("trackpad: tap, then two fingers: nothing stays pressed", r.pressed == 0, r.all()); });
    T(TP, [](auto &g, auto &r) { g.down(1, 50, 60, 0); g.up(1, 60); g.setMode(Mode::Touch); yes("switching the mode lets everything go", r.pressed == 0 && g.deadline() == -1, r.all()); });
    printf("%d checks, %d failed\n", n, bad); return bad != 0;
}
