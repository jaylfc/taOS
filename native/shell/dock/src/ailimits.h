// SPDX-License-Identifier: AGPL-3.0-or-later
// The answer of GET /api/ai-limits, and what the dock shows of it at a given time. No network, no clock of its own.
#pragma once
#include <QByteArray>
#include <QList>
#include <QLocale>
#include <QString>
#include <QStringList>

namespace AiLimits {

struct Window {
    bool week = false;       // the weekly window, else the 5 hour one
    int left = 0;            // percent
    qint64 resetsAt = 0;     // epoch seconds
};

struct Plan {
    QString tool, bucket;    // which plan; two accounts of one tool share both
    QString name;
    int left = 0;            // of the whole plan, as the controller gave it
    qint64 seenAt = 0;       // 0: not said. The age of the `tight` window's figure only.
    bool tightIsWeek = false;   // the route's `window`: the one left and seenAt belong to
    QList<Window> windows;
};

// The plans in the answer's order. What cannot be read is left out; an answer that cannot be read gives none.
QList<Plan> parse(const QByteArray &body);

// A plan as it stands at a time: only the windows whose reset is still ahead, and the headline they give.
struct Live {
    Plan plan;       // with `windows` cut to the valid ones
    int left = 0;
    Window tight;    // the window with the least left
};
QList<Live> live(const QList<Plan> &plans, qint64 now);
// The words of "how old": "seen 3 hours ago".
QString ago(qint64 seconds);
// The day and the time in the person's own words; today, the time alone.
QString when(qint64 at, qint64 now, const QLocale &locale);

struct View {
    QList<int> rings;        // percent left: none, the outer, or the outer and the inner
    QStringList levels;      // for each ring: "ok", "warn", "bad" or "old" (ailimits_pace.h)
    QStringList names;       // the plan each ring stands for
    QStringList lines;       // one for every plan still valid, not only the two with a ring
    qint64 nextReset = 0;    // when this view goes out of date; 0: never
};

View view(const QList<Plan> &plans, qint64 now, const QLocale &locale);

}  // namespace AiLimits
