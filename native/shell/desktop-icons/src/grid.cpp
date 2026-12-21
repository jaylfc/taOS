// SPDX-License-Identifier: AGPL-3.0-or-later
#include "grid.h"

#include <QSet>
#include <algorithm>
#include <limits>

GridMetrics GridMetrics::forSize(const QString &size) {
    GridMetrics m;
    if (size == u"small") { m.icon = 40; m.cell = QSize(84, 84); }
    else if (size == u"large") { m.icon = 72; m.cell = QSize(116, 120); }
    return m;
}

Grid::Grid(const QSize &area, const GridMetrics &m, bool topRight) : m_area(area), m_m(m), m_topRight(topRight) {
    m_cols = std::max(1, (area.width() - 2 * m.margin) / m.cell.width());
    m_rows = std::max(1, (area.height() - 2 * m.margin) / m.cell.height());
}

QRect Grid::cellRect(const QPoint &cell) const {
    const int w = m_m.cell.width(), h = m_m.cell.height();
    const int x = m_topRight ? m_area.width() - m_m.margin - (cell.x() + 1) * w : m_m.margin + cell.x() * w;
    return QRect(x, m_m.margin + cell.y() * h, w, h);
}

QPoint Grid::cellAt(const QPointF &p) const {
    const int w = m_m.cell.width(), h = m_m.cell.height();
    const double fromStart = m_topRight ? (m_area.width() - m_m.margin) - p.x() : p.x() - m_m.margin;
    const int c = std::clamp(int(fromStart / w), 0, m_cols - 1);
    const int r = std::clamp(int((p.y() - m_m.margin) / h), 0, m_rows - 1);
    return QPoint(c, r);
}

QPoint Grid::flowCell(int index) const {
    const int last = m_cols * m_rows - 1;
    const int i = std::clamp(index, 0, last);
    return QPoint(i / m_rows, i % m_rows);
}

QVector<QPoint> Grid::place(const QStringList &keys, const QHash<QString, QPoint> &saved, bool useSaved) const {
    QVector<QPoint> out(keys.size(), QPoint(-1, -1));
    QSet<int> taken;
    if (useSaved)
        for (int i = 0; i < keys.size(); ++i) {
            const auto it = saved.constFind(keys.at(i));
            if (it == saved.constEnd() || !contains(it.value())) continue;
            const int f = flowIndex(it.value());
            if (taken.contains(f)) continue;
            taken.insert(f);
            out[i] = it.value();
        }
    int next = 0;
    const int total = m_cols * m_rows;
    for (int i = 0; i < keys.size(); ++i) {
        if (out.at(i).x() >= 0) continue;
        while (next < total && taken.contains(next)) ++next;
        out[i] = flowCell(next);   // a full grid stacks the rest on the last cell (still reachable by keyboard and menu)
        taken.insert(next);
    }
    return out;
}

QPoint Grid::nearestFree(const QPoint &want, const QVector<QPoint> &occupied) const {
    QSet<int> taken;
    for (const QPoint &c : occupied) taken.insert(flowIndex(c));
    const QPoint w(std::clamp(want.x(), 0, m_cols - 1), std::clamp(want.y(), 0, m_rows - 1));
    if (!taken.contains(flowIndex(w))) return w;
    QPoint best = w;
    long bestD = std::numeric_limits<long>::max();
    for (int c = 0; c < m_cols; ++c)
        for (int r = 0; r < m_rows; ++r) {
            const QPoint p(c, r);
            if (taken.contains(flowIndex(p))) continue;
            const long d = long(c - w.x()) * (c - w.x()) + long(r - w.y()) * (r - w.y());
            if (d < bestD) { bestD = d; best = p; }   // ties keep the earlier cell in flow order
        }
    return best;
}
