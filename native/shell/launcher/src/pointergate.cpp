// SPDX-License-Identifier: AGPL-3.0-or-later
#include "pointergate.h"

#include <QEnterEvent>
#include <QLineF>
#include <QMouseEvent>
#include <QVariant>

namespace taos::launcher {

void PointerGate::watch(QObject *window) {
    auto *w = qobject_cast<QWindow *>(window);
    if (w == m_window) return;
    if (m_window) {
        m_window->removeEventFilter(this);
        if (m_hiding) m_window->setCursor(m_wanted);
    }
    m_hiding = false;
    m_window = w;
    if (m_window) m_window->installEventFilter(this);
    applyCursor();
}

void PointerGate::reset() {
    m_open = true;
    forget();
    setActive(false);
    applyCursor();
}

void PointerGate::release() {
    m_open = false;
    applyCursor();
}

void PointerGate::hold() {
    m_marked = m_known;
    m_mark = m_last;
    setActive(false);
}

void PointerGate::follow(QAbstractItemModel *list, const QList<int> &roles) {
    const auto read = [list, roles] {
        QVariantList rows;
        for (int i = 0; i < list->rowCount(); ++i)
            for (int role : roles) rows << list->index(i, 0).data(role);
        return rows;
    };
    connect(list, &QAbstractItemModel::modelReset, this, [this, read, last = read()]() mutable {
        const QVariantList now = read();
        if (now == last) return;
        last = now;
        hold();
    });
}

bool PointerGate::eventFilter(QObject *, QEvent *event) {
    switch (event->type()) {
    case QEvent::KeyPress: hold(); break;
    case QEvent::CursorChange:   // Qt Quick wants another shape while we hide: remember it, stay hidden
        if (m_hiding && m_window->cursor().shape() != Qt::BlankCursor) {
            m_wanted = m_window->cursor();
            m_window->setCursor(Qt::BlankCursor);
        }
        break;
    case QEvent::Enter: see(static_cast<QEnterEvent *>(event)->globalPosition(), false); break;
    case QEvent::MouseMove: see(static_cast<QMouseEvent *>(event)->globalPosition(), true); break;
    // the window changed under the pointer: the next position seen is a new starting point, not a movement
    case QEvent::Leave:
    case QEvent::Move:
    case QEvent::Resize: forget(); break;
    default: break;
    }
    return false;   // only watching: clicks, wheel and touch go where they always went
}

void PointerGate::see(const QPointF &at, bool moved) {
    m_last = at;
    m_known = true;
    if (m_active) return;
    if (!moved || !m_marked) {
        m_mark = at;
        m_marked = true;
    } else if (QLineF(m_mark, at).length() >= kThreshold) {
        setActive(true);
    }
}

void PointerGate::setActive(bool on) {
    if (on == m_active) return;
    m_active = on;
    applyCursor();
    emit activeChanged();
}

void PointerGate::applyCursor() {
    const bool hide = m_open && !m_active;
    if (!m_window || hide == m_hiding) return;
    m_hiding = hide;
    if (hide) {
        m_wanted = m_window->cursor();
        m_window->setCursor(Qt::BlankCursor);
    } else {
        m_window->setCursor(m_wanted);
    }
}

}  // namespace taos::launcher
