// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// Where events stand: side by side when they overlap, stacked lanes for all-day bars.
#include <QList>

namespace Taos::Apps::cal {

struct Span {
    double from = 0;   // row position (timed) or first day index (all-day)
    double to = 0;     // exclusive
    int column = 0;    // out
    int columns = 1;   // out: how many stand side by side in its group
};

/// Overlapping spans get different columns; every span of one overlapping group gets the same count.
/// A span shorter than `shortest` takes that much room, so a short event is never hidden under another.
void layoutColumns(QList<Span> &spans, double shortest);
/// All-day bars: `column` is the lane. Returns the number of lanes.
int layoutLanes(QList<Span> &spans);

} // namespace Taos::Apps::cal
