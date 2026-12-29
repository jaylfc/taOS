// SPDX-License-Identifier: AGPL-3.0-or-later
#include "callayout.h"

#include <algorithm>
#include <numeric>

namespace Taos::Apps::cal {

namespace {
QList<int> byStart(const QList<Span> &spans)
{
    QList<int> order(spans.size());
    std::iota(order.begin(), order.end(), 0);
    std::stable_sort(order.begin(), order.end(), [&spans](int a, int b) {
        if (spans.at(a).from != spans.at(b).from)
            return spans.at(a).from < spans.at(b).from;
        return spans.at(a).to > spans.at(b).to;
    });
    return order;
}
}

void layoutColumns(QList<Span> &spans, double shortest)
{
    QList<double> ends;    // per column of the current group, where it is free again
    QList<int> group;
    double groupEnd = -1;
    const auto close = [&] {
        for (int i : group)
            spans[i].columns = ends.size();
        group.clear();
        ends.clear();
    };
    for (int i : byStart(spans)) {
        Span &s = spans[i];
        const double to = std::max(s.to, s.from + shortest);
        if (s.from >= groupEnd)
            close();
        int column = 0;
        while (column < ends.size() && ends.at(column) > s.from + 1e-9)
            ++column;
        if (column == ends.size())
            ends.append(to);
        else
            ends[column] = to;
        s.column = column;
        group.append(i);
        groupEnd = std::max(groupEnd, to);
    }
    close();
}

int layoutLanes(QList<Span> &spans)
{
    QList<double> ends;
    for (int i : byStart(spans)) {
        Span &s = spans[i];
        int lane = 0;
        while (lane < ends.size() && ends.at(lane) > s.from)
            ++lane;
        if (lane == ends.size())
            ends.append(s.to);
        else
            ends[lane] = s.to;
        s.column = lane;
    }
    return ends.size();
}

} // namespace Taos::Apps::cal
