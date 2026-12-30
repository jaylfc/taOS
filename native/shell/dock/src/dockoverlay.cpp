// SPDX-License-Identifier: AGPL-3.0-or-later
// The one full-screen overlay of the dock: its menus, Customise the dock and Quick settings.
#include "dockmanager.h"

#include <LayerShellQt/Window>
#include <QGuiApplication>
#include <QQuickItem>
#include <QQuickView>
#include <QScreen>
#include <cstdio>

#include "agentspanel.h"
#include "glasspanels.h"
#include "glassregion.h"
#include "limitspanel.h"
#include "theme.h"

void DockManager::openOverlay(const QString &qml, const QPointF &p, QScreen *targetScreen, const QVariantMap &extraProps) {
    const bool customise = qml == QLatin1String("DockCustomise.qml");
    if (!customise && m_c->editing()) m_c->endEdit();
    closeMenu();
    QScreen *s = targetScreen ? targetScreen : (m_views.isEmpty() ? QGuiApplication::primaryScreen() : m_views.constBegin().key());
    if (!s) return;
    const Layout &l = m_c->layout();
    const QPoint origin = taskbar() ? taskbarRect(s->geometry().size()).topLeft() : l.surfacePos(s->geometry().size());
    auto *v = new QQuickView(m_engine, nullptr);
    v->setScreen(s);
    v->setColor(Qt::transparent);
    v->setFlag(Qt::FramelessWindowHint);
    v->setResizeMode(QQuickView::SizeRootObjectToView);
    v->setTitle(QStringLiteral("taos-dock-overlay"));
    QVariantMap props{{QStringLiteral("anchorX"), origin.x() + p.x()}, {QStringLiteral("anchorY"), origin.y() + p.y()},
                      {QStringLiteral("edge"), m_c->position()}};
    if (taskbar()) {
        props[QStringLiteral("edge")] = m_theme->dockEdge();
        props[QStringLiteral("clearance")] = m_theme->taskbarHeight() / 2 + 6;
    }
    for (auto it = extraProps.cbegin(); it != extraProps.cend(); ++it) props.insert(it.key(), it.value());
    v->setInitialProperties(props);
    v->resize(s->geometry().size());
    const QString src = qml.startsWith(QLatin1String("qrc:")) ? qml
                      : qml == QLatin1String("QuickSettings.qml") ? QStringLiteral("qrc:/taos/quicksettings/qml/QuickSettings.qml")
                      : QStringLiteral("qrc:/taos/dock/qml/") + qml;
    v->setSource(QUrl(src));
    if (v->status() != QQuickView::Ready) {
        for (const auto &e : v->errors()) fprintf(stderr, "taos-dock: overlay qml: %s\n", qPrintable(e.toString()));
        delete v;
        m_c->closeMenu();
        return;
    }
    v->create();
    if (auto *w = LayerShellQt::Window::get(v)) {
#ifdef TAOS_LSQ_NEW_WINDOW_API
        w->setScreen(s);
#endif
        w->setLayer(LayerShellQt::Window::LayerOverlay);
        w->setScope(QStringLiteral("taos-dock-menu"));
        w->setAnchors(LayerShellQt::Window::Anchors(LayerShellQt::Window::AnchorTop | LayerShellQt::Window::AnchorBottom
                                                    | LayerShellQt::Window::AnchorLeft | LayerShellQt::Window::AnchorRight));
        w->setExclusiveZone(-1);
        w->setKeyboardInteractivity(LayerShellQt::Window::KeyboardInteractivityExclusive);
    }
    v->show();
    m_menu = v;
    m_menuScreen = s;
    m_menuBlur = new GlassRegion(v, this);
    const QString surfKind = m_theme ? m_theme->dockSurface() : QStringLiteral("translucent");
    const bool allow = GlassRegion::shouldBlur(surfKind, GlassRegion::reduceTransparency(), GlassRegion::isPhoneProfile());
    m_menuBlur->setDark(!m_theme || m_theme->dark());
    m_menuBlur->setEnabled(allow);
    if ((allow || customise) && v->rootObject()) {
        new GlassPanels::Tracker(v->rootObject(), [this, v, allow, customise](const QVector<GlassRect> &rects) {
            // Customise takes the pointer on its panel only: the dock below it takes the drags and the minus.
            if (customise) {
                QRegion panel;
                for (const GlassRect &r : rects) panel += QRect(r.x, r.y, r.w, r.h);
                v->setMask(panel);
            }
            if (!m_menuBlur || !allow) return;
            m_menuBlur->setEnabled(!rects.isEmpty());
            m_menuBlur->setRects(rects);
        }, QStringLiteral("glassPanel"), v);
    }
}

// Nothing at all while locked or behind a full-screen window: not even an empty panel.
void DockManager::openAgents(qreal x, qreal y, const QString &outputName) {
    if (taskbar()) { m_c->openAgentsApp(); return; }   // no agents island there, so no panel: the app
    if (!m_agents || !m_agents->canOpen()) return;
    QScreen *target = nullptr;
    for (auto it = m_views.cbegin(); it != m_views.cend(); ++it)
        if (it.key() && !outputName.isEmpty() && it.key()->name() == outputName) target = it.key();
    const Layout &l = m_c->layout();
    const int thick = l.vertical ? l.strip.width() : l.strip.height();
    hideTip();
    openOverlay(QStringLiteral("AgentsPanel.qml"), QPointF(x, y), target, {{QStringLiteral("clearance"), thick / 2 + 10}});
    if (m_menu) m_c->overlayOpened();   // Escape, a click outside and a second open close it like a menu
}

// Toggles: the panel asked for a second time closes. Nothing while locked or behind a full-screen window.
void DockManager::openLimits(qreal x, qreal y) {
    if (taskbar()) { m_c->openActivityApp(); return; }   // no AI limits island there, so no panel
    if (m_menu && m_menu->source().fileName() == QLatin1String("LimitsPanel.qml")) { m_c->closeMenu(); return; }
    if (!m_limits || !m_limits->canOpen()) return;
    const Layout &l = m_c->layout();
    const int thick = l.vertical ? l.strip.width() : l.strip.height();
    hideTip();
    openOverlay(QStringLiteral("LimitsPanel.qml"), QPointF(x, y), nullptr, {{QStringLiteral("clearance"), thick / 2 + 10}});
    if (m_menu) m_c->overlayOpened();
}

void DockManager::closeMenu() {
    if (!m_menu) return;
    if (m_menuBlur) { m_menuBlur->clear(); delete m_menuBlur; m_menuBlur = nullptr; }
    QQuickView *v = m_menu;
    m_menu = nullptr;
    m_menuScreen = nullptr;
    v->hide();
    v->deleteLater();
}
