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
    QString name;
    int left = 0;            // of the whole plan, as the controller gave it
    qint64 seenAt = 0;       // 0: not said
    QList<Window> windows;
};

// The plans in the answer's order. What cannot be read is left out; an answer that cannot be read gives none.
QList<Plan> parse(const QByteArray &body);

struct View {
    QList<int> rings;        // percent left: none, the outer, or the outer and the inner
    QStringList lines;       // one for every plan still valid, not only the two with a ring
    qint64 nextReset = 0;    // when this view goes out of date; 0: never
};

View view(const QList<Plan> &plans, qint64 now, const QLocale &locale);

}  // namespace AiLimits
