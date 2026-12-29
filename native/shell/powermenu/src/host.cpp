// SPDX-License-Identifier: AGPL-3.0-or-later
#include "host.h"

#include <LayerShellQt/Window>
#include <QEvent>
#include <QGuiApplication>
#include <QScreen>

namespace taos::powermenu {

Host::Host(QQmlEngine *engine, Menu *menu, QObject *parent) : QObject(parent), m_menu(menu), m_view(engine, nullptr) {
    connect(menu, &Menu::showWindow, this, &Host::show);
    connect(menu, &Menu::hideWindow, &m_view, &QWindow::hide);
    m_view.installEventFilter(this);
}

bool Host::load(QString *error) {
    m_view.setColor(Qt::transparent);
    m_view.setFlag(Qt::FramelessWindowHint);
    m_view.setResizeMode(QQuickView::SizeRootObjectToView);
    m_view.setTitle(QStringLiteral("taos-power-menu"));
    m_view.setSource(QUrl(QStringLiteral("qrc:/taos/powermenu/qml/PowerMenu.qml")));
    if (m_view.status() == QQuickView::Ready) return true;
    QStringList l;
    for (const auto &e : m_view.errors()) l << e.toString();
    *error = l.join(QLatin1Char('\n'));
    return false;
}

bool Host::eventFilter(QObject *o, QEvent *e) {
    // Exposed = the compositor has given the surface its size and shows it. Only then is the menu "open".
    if (o == &m_view && e->type() == QEvent::Expose && m_view.isExposed()) m_menu->surfaceUp();
    return QObject::eventFilter(o, e);
}

void Host::show() {
    if (QScreen *s = QGuiApplication::primaryScreen()) {
        m_view.setScreen(s);
        m_view.resize(s->geometry().size());
    }
    m_view.create();
    if (auto *w = LayerShellQt::Window::get(&m_view)) {
        w->setLayer(LayerShellQt::Window::LayerOverlay);
        w->setScope(QStringLiteral("taos-power-menu"));
        w->setAnchors(LayerShellQt::Window::Anchors(LayerShellQt::Window::AnchorTop | LayerShellQt::Window::AnchorBottom
                                                    | LayerShellQt::Window::AnchorLeft | LayerShellQt::Window::AnchorRight));
        w->setExclusiveZone(-1);
#ifdef TAOS_LSQ_NEW_WINDOW_API
        w->setDesiredSize(QSize(0, 0));
#endif
        w->setKeyboardInteractivity(LayerShellQt::Window::KeyboardInteractivityExclusive);
    }
    m_view.show();
}

}  // namespace taos::powermenu
