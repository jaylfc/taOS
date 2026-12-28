// SPDX-License-Identifier: AGPL-3.0-or-later
#include "host.h"

#include <LayerShellQt/Window>
#include <QGuiApplication>
#include <QScreen>

#include "glasspanels.h"
#include "glassregion.h"
#include "runner.h"
#include "theme.h"

namespace taos::launcher {

Host::Host(QQmlEngine *engine, Controller *c, Theme *theme, QObject *parent)
    : QObject(parent), m_engine(engine), m_c(c), m_theme(theme) {
    connect(c, &Controller::showWindow, this, &Host::show);
    connect(c, &Controller::hideWindow, this, &Host::hide);
    connect(qGuiApp, &QGuiApplication::aboutToQuit, this, [this] { if (m_view) m_view->hide(); });
    if (m_theme) {
        connect(m_theme, &Theme::changed, this, [this] { if (m_tracker) m_tracker->schedule(); });
        connect(m_theme, &Theme::skinChanged, this, [this] { if (m_tracker) m_tracker->schedule(); });
    }
}

Host::~Host() {
    if (m_view) { m_view->destroy(); delete m_view; }
}

bool Host::load(const QUrl &qml, QString *error) {
    m_view = new QQuickView(m_engine, nullptr);
    m_view->setColor(Qt::transparent);
    m_view->setFlag(Qt::FramelessWindowHint);
    m_view->setResizeMode(QQuickView::SizeRootObjectToView);
    m_view->setTitle(QStringLiteral("taos-launcher"));
    m_view->setPersistentSceneGraph(true);
    m_view->setSource(qml);
    if (m_view->status() != QQuickView::Ready) {
        QStringList l;
        for (const auto &e : m_view->errors()) l << e.toString();
        if (error) *error = l.join(QLatin1Char('\n'));
        return false;
    }
    connect(m_view, &QQuickView::activeChanged, this, [this] {
        if (m_view->isActive()) m_c->windowActivated();
        else if (m_view->isVisible()) m_c->windowDeactivated();   // focus loss closes the launcher
    });
    return true;
}

void Host::show() {
    if (!m_view || m_view->isVisible()) return;
    // The focused output. With one monitor there is nothing to ask; with several, ask sway (swaymsg, a few
    // ms) and fall back to the primary screen when that is not possible.
    QScreen *s = QGuiApplication::primaryScreen();
    if (QGuiApplication::screens().size() > 1) {
        const QString name = taos::search::focusedOutput();
        for (QScreen *c : QGuiApplication::screens()) if (!name.isEmpty() && c->name() == name) s = c;
    }
    if (s) {
        if (m_view->screen() != s) m_view->setScreen(s);
        m_view->resize(s->geometry().size());
    }
    m_view->create();
    if (auto *w = LayerShellQt::Window::get(m_view)) {
#ifdef TAOS_LSQ_NEW_WINDOW_API
        if (s) w->setScreen(s);
#endif
        const bool home = m_c->home();   // the home screen lies under the apps, beside the bar, and never grabs the keyboard
        w->setLayer(home ? LayerShellQt::Window::LayerBottom : LayerShellQt::Window::LayerOverlay);
        w->setScope(QStringLiteral("taos-launcher"));
        w->setAnchors(LayerShellQt::Window::Anchors(LayerShellQt::Window::AnchorTop | LayerShellQt::Window::AnchorBottom
                                                    | LayerShellQt::Window::AnchorLeft | LayerShellQt::Window::AnchorRight));
        w->setExclusiveZone(home ? 0 : -1);
#ifdef TAOS_LSQ_NEW_WINDOW_API
        w->setDesiredSize(QSize(0, 0));
#endif
        w->setKeyboardInteractivity(home ? LayerShellQt::Window::KeyboardInteractivityOnDemand : LayerShellQt::Window::KeyboardInteractivityExclusive);
    }
    m_view->show();
    if (!m_blur) m_blur = new GlassRegion(m_view, this);
    if (!m_tracker && m_view->rootObject()) {
        m_tracker = new GlassPanels::Tracker(m_view->rootObject(), [this](const QVector<GlassRect> &rects) {
            if (!m_blur || !m_view) return;
            const QString surfKind = m_theme ? m_theme->dockSurface() : QStringLiteral("translucent");
            const bool allow = m_view->isVisible() && GlassRegion::shouldBlur(surfKind, GlassRegion::reduceTransparency(), GlassRegion::isPhoneProfile());
            m_blur->setDark(!m_theme || m_theme->dark());
            const QVector<GlassRect> out = allow ? rects : QVector<GlassRect>{};
            m_blur->setEnabled(!out.isEmpty());
            m_blur->setRects(out);
        }, QStringLiteral("glassPanel"), m_view);
    } else if (m_tracker) {
        m_tracker->syncNow();
    }
}

void Host::hide() {
    if (m_blur) { m_blur->setEnabled(false); m_blur->clear(); }
    if (m_view) m_view->hide();
}

}  // namespace taos::launcher
