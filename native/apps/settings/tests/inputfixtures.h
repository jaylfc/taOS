// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// /proc/bus/input/devices texts for the tests. No test reads the machine's own.
#include <QByteArray>

namespace InputFixtures {

// A phone with no keyboard attached (shortened): power keys, volume keys, the touch screen and the headset jack all
// have the `kbd` handler or a KEY line, and none of them can type.
inline const QByteArray Phone = QByteArrayLiteral(
    "N: Name=\"pmic_pwrkey\"\nH: Handlers=kbd event0\nB: EV=3\nB: KEY=10000000000000 0\n\n"
    "N: Name=\"pmic_resin\"\nH: Handlers=kbd event1\nB: EV=3\nB: KEY=4000000000000 0\n\n"
    "N: Name=\"gpio-keys\"\nH: Handlers=kbd event2\nB: EV=3\nB: KEY=8000000000000 0\n\n"
    "N: Name=\"fts_ts\"\nH: Handlers=event3\nB: EV=b\nB: KEY=400 0 0 0 0 0\n\n"
    "N: Name=\"NP1 Headset Jack\"\nH: Handlers=kbd event4\nB: EV=23\nB: KEY=40 0 0 0 0 30 400000000 0 c000000000000 0\n\n");

// A full keyboard: several words, the letters in the last (least significant) one.
inline const QByteArray Keyboard = QByteArrayLiteral(
    "N: Name=\"Keyboard K380\"\nH: Handlers=sysrq kbd event5\nB: EV=120013\n"
    "B: KEY=1000000000007 ff9f207ac14057ff febeffdfffefffff fffffffffffffffe\n\n");

} // namespace InputFixtures
