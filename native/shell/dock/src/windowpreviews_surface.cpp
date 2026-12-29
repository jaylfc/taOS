// SPDX-License-Identifier: AGPL-3.0-or-later
#include "windowpreviews_surface.h"

#include <LayerShellQt/Window>
#include <QGuiApplication>
#include <QQuickItem>
#include <QScreen>
#include <QTimer>
#include <cstdio>
#ifdef __GLIBC__
#include <malloc.h>
#endif

#include "dockcontroller.h"
#include "glassregion.h"
#include "theme.h"
#include "windowpreviews.h"

namespace {
constexpr int kEdge = 8, kGap = 12;
constexpr int kTrimMs = 500;   // after the view is gone: its render thread ends a moment later
}

PreviewSurface::PreviewSurface(WindowPreviews *previews, DockController *dock, QQmlEngine *engine, Theme *theme, QObject *parent)
    : QObject(parent), m_previews(previews), m_dock(dock), m_engine(engine), m_theme(theme) {
    connect(previews, &WindowPreviews::changed, this, &PreviewSurface::sync);
    connect(dock, &DockController::layoutChanged, this, [this] { if (m_view) place(); });
    // The dock is made again or loses a screen: the icon the panel stood on is gone.
    if (theme) connect(theme, &Theme::layoutChanged, previews, &WindowPreviews::dismiss);
    connect(qGuiApp, &QGuiApplication::screenRemoved, previews, &WindowPreviews::dismiss);
}

PreviewSurface::~PreviewSurface() {
    delete m_blur;
    delete m_view;
}

void PreviewSurface::destroy() {
    if (!m_view) return;
    if (m_blur) { m_blur->clear(); delete m_blur; m_blur = nullptr; }
    QQuickView *v = m_view;
    m_view = nullptr;
    m_geometry = QRect();
    v->hide();
#ifdef __GLIBC__
    // glibc keeps what was freed; the pictures and the view are megabytes that would stay the dock's until it ends.
    connect(v, &QObject::destroyed, this, [this] { QTimer::singleShot(kTrimMs, this, [] { malloc_trim(0); }); });
#endif
    v->deleteLater();   // the call may come from a click inside it
}

void PreviewSurface::sync() {
    if (!m_previews->isOpen()) { destroy(); return; }
    if (!m_view) {
        auto *v = new QQuickView(m_engine, nullptr);
        v->setColor(Qt::transparent);
        v->setFlag(Qt::FramelessWindowHint);
        v->setResizeMode(QQuickView::SizeRootObjectToView);
        v->setTitle(QStringLiteral("taos-dock-preview"));
        v->setSource(QUrl(QStringLiteral("qrc:/taos/dock/qml/WindowPreviews.qml")));
        if (v->status() != QQuickView::Ready) {
            for (const auto &e : v->errors()) fprintf(stderr, "taos-dock: preview qml: %s\n", qPrintable(e.toString()));
            delete v;
            return;
        }
        m_view = v;
        place();
        v->show();
        m_blur = new GlassRegion(v, this);
    }
    place();
}

void PreviewSurface::place() {
    QScreen *s = QGuiApplication::primaryScreen();
    for (QScreen *c : QGuiApplication::screens())
        if (c->name() == m_previews->output()) s = c;
    const int row = m_dock->model()->rowForKey(m_previews->key());
    const Layout &l = m_dock->layout();
    QQuickItem *root = m_view ? m_view->rootObject() : nullptr;
    if (!s || !root || row < 0 || row >= l.itemSlots.size()) return;
    const QSize screen = s->geometry().size();
    const QRect strip = l.strip.translated(l.surfacePos(screen));
    const QString edge = m_dock->position();
    // Clear of magnified icons, which grow out of the strip into the dock surface's headroom.
    const int headroom = edge == QLatin1String("left") ? l.surface.width() - l.strip.x() - l.strip.width()
                       : edge == QLatin1String("right") ? l.strip.x() : l.strip.y();
    const int gap = qMax(kGap, headroom);
    const int room = edge == QLatin1String("left") ? screen.width() - strip.x() - strip.width()
                   : edge == QLatin1String("right") ? strip.x() : strip.y();
    root->setProperty("availableWidth", (l.vertical ? room - gap : screen.width() - kEdge) - kEdge);
    root->setProperty("availableHeight", (l.vertical ? screen.height() - kEdge : room - gap) - kEdge);
    const int w = root->property("panelWidth").toInt(), h = root->property("panelHeight").toInt();
    const int along = l.itemSlots[row].x() + l.itemSlots[row].y() / 2;
    QRect r(0, 0, w + (l.vertical ? gap : 0), h + (l.vertical ? 0 : gap));
    if (l.vertical) {
        r.moveTop(qBound(kEdge, strip.y() + along - h / 2, qMax(kEdge, screen.height() - h - kEdge)));
        r.moveLeft(edge == QLatin1String("left") ? strip.x() + strip.width() : strip.x() - r.width());
    } else {
        r.moveLeft(qBound(kEdge, strip.x() + along - w / 2, qMax(kEdge, screen.width() - w - kEdge)));
        r.moveTop(strip.y() - r.height());
    }
    const int px = edge == QLatin1String("left") ? gap : 0;
    root->setProperty("panelX", px);
    m_previews->setColumns(root->property("columns").toInt());
    m_geometry = r;
    m_view->setScreen(s);
    if (auto *win = LayerShellQt::Window::get(m_view)) {
#ifdef TAOS_LSQ_NEW_WINDOW_API
        win->setScreen(s);
#endif
        win->setLayer(LayerShellQt::Window::LayerOverlay);
        win->setScope(QStringLiteral("taos-dock-preview"));
        win->setAnchors(LayerShellQt::Window::Anchors(LayerShellQt::Window::AnchorTop | LayerShellQt::Window::AnchorLeft));
        win->setMargins(QMargins(r.x(), r.y(), 0, 0));
        win->setExclusiveZone(-1);
#ifdef TAOS_LSQ_NEW_WINDOW_API
        win->setDesiredSize(r.size());
#endif
        win->setKeyboardInteractivity(LayerShellQt::Window::KeyboardInteractivityNone);   // the keys stay with the dock
    }
    m_view->resize(r.size());
    if (m_blur) {
        const bool allow = m_theme && GlassRegion::shouldBlur(m_theme->dockSurface(), GlassRegion::reduceTransparency(), GlassRegion::isPhoneProfile());
        m_blur->setDark(!m_theme || m_theme->dark());
        m_blur->setEnabled(allow);
        const int rad = qRound(20 * (m_theme ? m_theme->radiusScale() : 1.0));
        if (allow) m_blur->setRects({GlassRect{px, 0, w, h, rad}});
        else m_blur->clear();
    }
}
