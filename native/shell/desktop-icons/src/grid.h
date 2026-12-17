// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QHash>
#include <QPoint>
#include <QRect>
#include <QSize>
#include <QString>
#include <QStringList>
#include <QVector>

// The desktop grid: pure geometry, no Qt Quick. Items always sit on cells. Cells are counted from the start edge
// (column 0 is the rightmost column when the grid starts top-right) and from the top, so a saved layout mirrors
// cleanly when the person switches the start side.
struct GridMetrics {
    int icon = 56;          // icon edge, px
    QSize cell{96, 100};    // one cell, icon and two label lines included
    int margin = 16;        // space kept clear along the area's edges
    static GridMetrics forSize(const QString &size);   // small | medium | large (anything else: medium)
};

class Grid {
public:
    Grid() = default;
    Grid(const QSize &area, const GridMetrics &m, bool topRight);
    int columns() const { return m_cols; }
    int rows() const { return m_rows; }
    QSize area() const { return m_area; }
    bool contains(const QPoint &cell) const { return cell.x() >= 0 && cell.y() >= 0 && cell.x() < m_cols && cell.y() < m_rows; }
    QRect cellRect(const QPoint &cell) const;            // the cell's rectangle in area pixels
    QPoint cellAt(const QPointF &p) const;               // the cell under a point, clamped into the grid
    int flowIndex(const QPoint &cell) const { return cell.x() * m_rows + cell.y(); }   // column-major order
    QPoint flowCell(int index) const;                    // the inverse (past the end: the last cell)
    // Places `keys` in order. A key with a saved cell keeps it when `useSaved`, the cell exists and is still free;
    // the others flow into the free cells in column-major order. Returns one cell per key.
    QVector<QPoint> place(const QStringList &keys, const QHash<QString, QPoint> &saved, bool useSaved) const;
    // The free cell nearest to `want` (by distance, then flow order); `want` itself when free.
    QPoint nearestFree(const QPoint &want, const QVector<QPoint> &occupied) const;
private:
    QSize m_area;
    GridMetrics m_m;
    bool m_topRight = true;
    int m_cols = 1, m_rows = 1;
};
