// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QAbstractItemModel>
#include <QCursor>
#include <QObject>
#include <QPointF>
#include <QPointer>
#include <QWindow>

namespace taos::launcher {

// May the pointer steer the launcher? Not while it stands still: rows that arrive under a resting pointer
// (a list change, a sheet or a panel opening) are hovered by Qt, and must not take the selection from the
// keyboard. `active` is false when the launcher opens, after every key press or text change and whenever a
// followed list changes (results arriving, reordered or removed), and turns true
// only once the pointer has moved by `kThreshold` from where it was then. It watches the window's own events,
// which the hover Qt delivers to items again never passes through. Positions are on the screen, so a window
// that moves under the pointer moves nothing.
//
// While the launcher is open and the gate is closed the pointer is invisible over it. That is the cursor of the
// launcher's own window (never an override cursor): Qt Quick sets item cursors only on mouse events, and a
// still pointer sends none. Measured with Qt 6.12 (offscreen): the window also gets cursor changes back to the
// arrow while we hide (which call in Qt makes them was not traced), so every CursorChange is answered by hiding
// again, and the last shape asked for is put back when the pointer shows.
class PointerGate : public QObject {
    Q_OBJECT
    Q_PROPERTY(bool active READ active NOTIFY activeChanged)
public:
    using QObject::QObject;
    static constexpr qreal kThreshold = 4;

    bool active() const { return m_active; }
    Q_INVOKABLE void watch(QObject *window);
    void reset();   // the launcher opens: where the pointer was last is forgotten
    void release(); // the launcher closes: the pointer is normal again
    void hold();    // a key press, a text or list change: measure from where the pointer is now
    // hold() whenever a reset of `list` leaves other rows, or another order, told apart by `roles`. The same
    // rows delivered again, and scrolling, change nothing. Follow before any view does, so that the gate is
    // closed by the time the view hovers its new rows.
    void follow(QAbstractItemModel *list, const QList<int> &roles);

    bool eventFilter(QObject *watched, QEvent *event) override;

signals:
    void activeChanged();

private:
    void see(const QPointF &at, bool moved);
    void forget() { m_known = m_marked = false; }
    void setActive(bool on);
    void applyCursor();
    QPointer<QWindow> m_window;
    QCursor m_wanted;   // what the window would show if we were not hiding it
    QPointF m_last, m_mark;
    bool m_active = false, m_known = false, m_marked = false, m_open = false, m_hiding = false;
};

}  // namespace taos::launcher
