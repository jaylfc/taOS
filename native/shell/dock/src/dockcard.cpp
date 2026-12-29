// SPDX-License-Identifier: AGPL-3.0-or-later
#include "dockcard.h"

#include "dockcontroller.h"
#include "pillclient.h"
#include "windowengine.h"

#include <QGuiApplication>
#include <QMouseEvent>

DockCard::DockCard(DockController *c, PillClient *pill, QObject *parent) : QObject(parent), m_c(c), m_pill(pill) {
    if (!m_pill) return;
    connect(m_pill, &PillClient::changed, this, &DockCard::update);
    connect(qGuiApp, &QGuiApplication::focusWindowChanged, this, &DockCard::focusMoved);
}

void DockCard::watch(QWindow *dockSurface) {
    m_surfaces.removeAll(nullptr);
    m_surfaces.append(dockSurface);
    dockSurface->installEventFilter(this);
}

bool DockCard::isDock(QWindow *w) const {
    return w && m_surfaces.contains(w);
}

void DockCard::update() {
    const bool now = m_pill->cardShown();
    if (now == m_shown) return;
    m_shown = now;
    if (now) {
        m_window = 0;
        m_hadFocus = false;
        if (!m_c->keyboardActive())  // Super+D has its own way back
            for (const WindowInfo &w : m_c->engine()->windows())
                if (w.focused && !w.minimised) m_window = w.id;
        emit shownChanged();
        return;
    }
    // A card a transient pill took the place of does not come back by itself and take the keyboard again.
    m_pill->setOpen(false);
    const bool giveBack = !m_closingOutside && !m_pill->locked() && !m_c->keyboardActive()
                          && isDock(QGuiApplication::focusWindow());
    emit shownChanged();
    if (!giveBack || m_window <= 0) return;
    for (const WindowInfo &w : m_c->engine()->windows())
        if (w.id == m_window && !w.minimised) m_c->engine()->focus(w.id);  // focus() would restore a minimised one
}

void DockCard::focusMoved(QWindow *w) {
    if (!m_shown) return;
    if (isDock(w)) m_hadFocus = true;
    else if (m_hadFocus) m_pill->setOpen(false);
}

bool DockCard::eventFilter(QObject *o, QEvent *e) {
    // Only watched, never consumed: whatever was pressed still gets the click.
    if (e->type() == QEvent::MouseButtonPress) {
        const Layout &l = m_c->layout();
        const QPoint pos = static_cast<QMouseEvent *>(e)->position().toPoint();
        m_outsidePress = m_shown && !l.pillRect.translated(l.strip.topLeft()).contains(pos);
    } else if (e->type() == QEvent::MouseButtonRelease && m_outsidePress) {
        m_outsidePress = false;
        // Closed after the release is delivered: closing resizes the surface under the pointer.
        QMetaObject::invokeMethod(this, [this] {
            m_closingOutside = true;
            m_pill->setOpen(false);
            m_closingOutside = false;
        }, Qt::QueuedConnection);
    }
    return QObject::eventFilter(o, e);
}
