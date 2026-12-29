// SPDX-License-Identifier: AGPL-3.0-or-later
// Pace and load of one AI plan window. Pure rules: no network, no clock of their own.
//
// Even use: a window lasts 5 hours or 7 days and ends at its reset, so the share of it that is still ahead is what even
// use would have left now. Every window has that mark: it needs only the clock.
//
// "Runs out": the rate is what was used by the time the figure was seen, spread over the window up to then, and that
// rate carried on. It is said only when all of this holds:
//   - the window is the one the route names in `window` (only that figure has a known age),
//   - the age is known and at most kOldAfterS,
//   - at least a tenth of the window had passed when the figure was seen (30 minutes, or 16 h 48 min),
//   - at least kMinUsed percent is used and something is left,
//   - the estimate falls before the reset and still lies ahead.
// Under the same first four conditions an estimate at or after the reset says it lasts. Otherwise nothing is said.
// Limits: the route sends one figure, not a history, so a burst followed by a pause reads as a steady rate.
#pragma once
#include "ailimits.h"

namespace AiLimits {

constexpr qint64 kOldAfterS = 30 * 60;
constexpr int kMinUsed = 5;       // percent
constexpr int kWarnUsed = 80;     // above this much used: warn
constexpr int kBadUsed = 92;      // above this much used: bad, and the warning is sent

struct Pace {
    int even = 0;             // percent left that even use would have now
    bool known = false;       // enough to say whether it lasts
    qint64 runsOutAt = 0;     // epoch seconds; 0: it lasts, or nothing can be said
};

qint64 lengthOf(const Window &w);
bool old(const Plan &p, qint64 now);   // older than kOldAfterS, or its age is not known
Pace pace(const Plan &p, const Window &w, qint64 now);
QString level(int left, bool runsOut);   // "ok", "warn" or "bad"

}  // namespace AiLimits
