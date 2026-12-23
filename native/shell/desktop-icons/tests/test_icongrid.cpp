// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QtTest>

#include "grid.h"

// The grid decides where every icon sits: these pin the flow, the snapping and what happens to saved cells.
class TestIconGrid : public QObject {
    Q_OBJECT
private slots:
    void sizes() {
        QCOMPARE(GridMetrics::forSize("small").icon, 40);
        QCOMPARE(GridMetrics::forSize("medium").icon, 56);
        QCOMPARE(GridMetrics::forSize("large").icon, 72);
        QCOMPARE(GridMetrics::forSize("nonsense").icon, 56);   // anything unknown is medium
    }
    void dimensions() {
        const GridMetrics m = GridMetrics::forSize("medium");   // 96 x 100 cells, 16 px margin
        const Grid g(QSize(1920, 1040), m, true);
        QCOMPARE(g.columns(), (1920 - 32) / 96);
        QCOMPARE(g.rows(), (1040 - 32) / 100);
    }
    void flowStartsTopRightColumnMajor() {
        const GridMetrics m = GridMetrics::forSize("medium");
        const Grid g(QSize(1000, 432), m, true);   // 4 rows
        QCOMPARE(g.rows(), 4);
        const QVector<QPoint> cells = g.place({"a", "b", "c", "d", "e"}, {}, true);
        QCOMPARE(cells.at(0), QPoint(0, 0));
        QCOMPARE(cells.at(3), QPoint(0, 3));
        QCOMPARE(cells.at(4), QPoint(1, 0));   // fifth item starts the second column
        // column 0 is the rightmost column, flush with the right margin
        QCOMPARE(g.cellRect(QPoint(0, 0)).right() + 1, 1000 - m.margin);
        QVERIFY(g.cellRect(QPoint(1, 0)).x() < g.cellRect(QPoint(0, 0)).x());
    }
    void flowTopLeftMirrors() {
        const GridMetrics m = GridMetrics::forSize("medium");
        const Grid g(QSize(1000, 432), m, false);
        QCOMPARE(g.cellRect(QPoint(0, 0)).x(), m.margin);
        QCOMPARE(g.cellAt(QPointF(m.margin + 5, m.margin + 5)), QPoint(0, 0));
    }
    void savedCellsKeptAndOthersFlowAround() {
        const Grid g(QSize(1000, 432), GridMetrics::forSize("medium"), true);
        QHash<QString, QPoint> saved{{"b", QPoint(0, 0)}};   // b was dragged to the first cell
        const QVector<QPoint> cells = g.place({"a", "b", "c"}, saved, true);
        QCOMPARE(cells.at(1), QPoint(0, 0));
        QCOMPARE(cells.at(0), QPoint(0, 1));   // a flows into the next free cell
        QCOMPARE(cells.at(2), QPoint(0, 2));
        // keepArranged ignores what was saved
        QCOMPARE(g.place({"a", "b"}, saved, false).at(0), QPoint(0, 0));
    }
    void savedCellOffTheGridOrTakenFlows() {
        const Grid g(QSize(1000, 432), GridMetrics::forSize("medium"), true);
        QHash<QString, QPoint> saved{{"a", QPoint(40, 2)}, {"b", QPoint(0, 0)}, {"c", QPoint(0, 0)}};
        const QVector<QPoint> cells = g.place({"a", "b", "c"}, saved, true);
        QCOMPARE(cells.at(1), QPoint(0, 0));    // b keeps it (earlier in order)
        QVERIFY(cells.at(0) != QPoint(40, 2));  // a smaller screen: a flows instead of vanishing
        QVERIFY(g.contains(cells.at(0)));
        QVERIFY(cells.at(2) != QPoint(0, 0));   // c had the same cell: it flows
        QVERIFY(cells.at(0) != cells.at(2));
    }
    void snapAndNearestFree() {
        const GridMetrics m = GridMetrics::forSize("medium");
        const Grid g(QSize(1000, 432), m, true);
        const QRect c = g.cellRect(QPoint(2, 1));
        QCOMPARE(g.cellAt(c.center()), QPoint(2, 1));
        QCOMPARE(g.cellAt(QPointF(-500, 9999)), QPoint(g.columns() - 1, g.rows() - 1));   // clamped into the grid
        QCOMPARE(g.nearestFree(QPoint(2, 1), {}), QPoint(2, 1));
        const QPoint n = g.nearestFree(QPoint(2, 1), {QPoint(2, 1)});
        QVERIFY(n != QPoint(2, 1));
        QCOMPARE(std::abs(n.x() - 2) + std::abs(n.y() - 1), 1);   // a neighbour, not across the screen
    }
};

QTEST_GUILESS_MAIN(TestIconGrid)
#include "test_icongrid.moc"
