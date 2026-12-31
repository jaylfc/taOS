// SPDX-License-Identifier: AGPL-3.0-or-later
#include "barmanager.h"

#include "dockpresence.h"

#include <LayerShellQt/Window>
#include "glasspanels.h"
#include "glassregion.h"
#include "menuhost.h"
#include "phoneshade.h"
#include "theme.h"
#include <QDBusConnection>
#include <QDBusMessage>
#include <QDBusPendingCall>
#include <QGuiApplication>
#include <QQuickItem>
#include <QQuickView>
#include <QScreen>
#include <QTimer>
#include <QUrl>
#include <QVariantMap>
#include <algorithm>
#include <cstdio>

BarManager::BarManager(const Options &o, QObject *parent) : QObject(parent), m_o(o) {}

BarManager::~BarManager() {
    if (m_menu) { delete m_menuBlur; m_menuBlur = nullptr; m_menu->destroy(); delete m_menu; }
    if (m_osd) { delete m_osdBlur; m_osdBlur = nullptr; m_osd->destroy(); delete m_osd; }
    for (QQuickView *v : std::as_const(m_views)) {
        delete m_blurs.take(v);
        v->destroy();
        delete v;
    }
    for (QQuickView *v : std::as_const(m_trays)) {
        delete m_blurs.take(v);
        v->destroy();
        delete v;
    }
}

int BarManager::barHeight() const {
    int h = (!m_o.theme || m_o.heightPinned) ? m_o.height : m_o.theme->barHeight();
    if (!m_o.safeArea.isNull()) h = std::max(h, 64);
    return h;
}

bool BarManager::parseSafeArea(const QString &text, QMargins *area, qreal *refScale) {
    const QStringList parts = text.split(QLatin1Char(','));
    if (parts.size() != 3 && !(refScale && parts.size() == 4)) return false;
    int v[3];
    for (int i = 0; i < 3; ++i) {
        bool ok = false;
        v[i] = parts.at(i).trimmed().toInt(&ok);
        if (!ok || v[i] < 0 || v[i] > 400) return false;
    }
    qreal scale = 2.0;
    if (parts.size() == 4) {
        bool ok = false;
        scale = parts.at(3).trimmed().toDouble(&ok);
        if (!ok || !(scale >= 0.5 && scale <= 8.0)) return false;
    }
    *area = QMargins(v[0], v[1], v[2], 0);
    if (refScale) *refScale = scale;
    return true;
}

QMargins BarManager::scaleSafeArea(const QMargins &area, qreal refScale, qreal screenScale) {
    if (refScale <= 0 || screenScale <= 0) return area;
    const qreal f = refScale / screenScale;
    return QMargins(qRound(area.left() * f), qRound(area.top() * f), qRound(area.right() * f), 0);
}

// The scale is asked of the window, not of its screen: on Wayland a screen only knows whole numbers (3 for 2.75), and
// the window learns the true one a moment after it is shown and at every change (DevicePixelRatioChange).
void BarManager::applySafeArea(QQuickView *v) {
    QObject *root = v->rootObject();
    if (!root || m_o.safeArea.isNull()) return;
    const qreal scale = v->devicePixelRatio();
    const QMargins safe = scaleSafeArea(m_o.safeArea, m_o.safeAreaRefScale, scale);
    if (safe == QMargins(root->property("safeAreaLeft").toInt(), root->property("safeAreaTop").toInt(), root->property("safeAreaRight").toInt(), 0)) return;
    root->setProperty("safeAreaLeft", safe.left());
    root->setProperty("safeAreaTop", safe.top());
    root->setProperty("safeAreaRight", safe.right());
    fprintf(stderr, "taos-bar: safe area %d,%d,%d at scale %.2f\n", safe.left(), safe.top(), safe.right(), scale);
}

bool BarManager::eventFilter(QObject *watched, QEvent *event) {
    if (event->type() == QEvent::DevicePixelRatioChange)
        if (auto *v = qobject_cast<QQuickView *>(watched)) applySafeArea(v);
    return QObject::eventFilter(watched, event);
}

static bool bottomEdge(const Theme *t) { return t && t->barEdge() == QLatin1String("bottom"); }

// The layout decides which surfaces exist. A theme switch that changes it drops every surface and makes the
// wanted ones again (the process, its menus and its volume key socket stay up).
void BarManager::rebuild() {
    closeMenu();
    for (QQuickView *v : std::as_const(m_views)) { delete m_blurs.take(v); v->destroy(); delete v; }
    for (QQuickView *v : std::as_const(m_trays)) { delete m_blurs.take(v); v->destroy(); delete v; }
    m_views.clear();
    m_trays.clear();
    for (QScreen *s : QGuiApplication::screens()) addScreen(s);
    emit surfacesChanged();
}

bool BarManager::showsAppMenus() const {
    return !m_views.isEmpty() && (!m_o.theme || m_o.theme->barStyle() != QLatin1String("strip"));
}

void BarManager::updateSurfaceBlur(QQuickView *v, const QString &surfaceKind, int radius) {
    GlassRegion *blur = m_blurs.value(v);
    if (!blur) return;
    const bool allow = GlassRegion::shouldBlur(surfaceKind, GlassRegion::reduceTransparency(), GlassRegion::isPhoneProfile());
    blur->setDark(!m_o.theme || m_o.theme->dark());
    if (!allow || v->width() <= 0 || v->height() <= 0) {
        blur->setEnabled(false);
        blur->clear();
        return;
    }
    blur->setEnabled(true);
    blur->setRects({GlassRect{0, 0, v->width(), v->height(), radius}});
}

void BarManager::syncAllBlurs() {
    const QString barKind = m_o.theme ? m_o.theme->barSurface() : QStringLiteral("translucent");
    const QString dockKind = m_o.theme ? m_o.theme->dockSurface() : QStringLiteral("translucent");
    for (QQuickView *v : std::as_const(m_views)) updateSurfaceBlur(v, barKind, 0);
    for (QQuickView *v : std::as_const(m_trays)) updateSurfaceBlur(v, dockKind, 0);
}

QString BarManager::describeOutputs() const {
    QStringList l;
    for (QScreen *s : QGuiApplication::screens())
        l << QStringLiteral("%1(%2x%3@%4)").arg(s->name()).arg(s->geometry().width()).arg(s->geometry().height()).arg(s->devicePixelRatio());
    return l.join(QLatin1Char(','));
}

void BarManager::openMenu(const QString &kind, const QString &output, qreal anchorRight) {
    const QString url = kind == QLatin1String("audio") ? m_o.audioMenuUrl
                      : kind == QLatin1String("display") ? m_o.displayMenuUrl
                      : kind == QLatin1String("system") ? m_o.systemMenuUrl
                      : kind == QLatin1String("app") || kind == QLatin1String("status") ? m_o.appMenuUrl
                      : m_o.networkMenuUrl;
    if (url.isEmpty()) return;
    // The same icon again closes it: the menu window covers the bar, so that click already closed it; a second open is ignored.
    closeMenu();
    QScreen *s = nullptr;
    for (QScreen *c : QGuiApplication::screens())
        if (c->name() == output) s = c;
    if (!s) s = QGuiApplication::primaryScreen();
    if (!s) return;
    auto *v = new QQuickView(&m_engine, nullptr);
    v->setScreen(s);
    v->setColor(Qt::transparent);
    v->setFlag(Qt::FramelessWindowHint);
    v->setResizeMode(QQuickView::SizeRootObjectToView);
    v->setTitle(QStringLiteral("taos-menu"));
    const bool trayMenu = m_o.theme && !m_o.theme->topBar();
    const bool atBottom = trayMenu ? m_o.theme->dockEdge() == QLatin1String("bottom") : bottomEdge(m_o.theme);
    const bool leftAnchored = (kind == QLatin1String("system"));
    QVariantMap props{{QStringLiteral("barHeight"), trayMenu ? m_o.theme->taskbarHeight() : barHeight()},
                      {QStringLiteral("barEdge"), atBottom ? QStringLiteral("bottom") : QStringLiteral("top")}};
    if (kind == QLatin1String("status")) props.insert(QStringLiteral("anchorRight"), anchorRight);
    else if (leftAnchored) {
        props.insert(QStringLiteral("anchorLeft"), true);
        props.insert(QStringLiteral("anchorX"), anchorRight);
    } else {
        if (kind != QLatin1String("app")) props.insert(QStringLiteral("anchorRight"), anchorRight);
    }
    v->setInitialProperties(props);
    v->resize(s->geometry().size());
    v->setSource(QUrl(url));
    if (v->status() != QQuickView::Ready) {
        for (const auto &e : v->errors()) fprintf(stderr, "taos-bar: menu qml: %s\n", qPrintable(e.toString()));
        delete v;
        return;
    }
    v->create();
    if (auto *w = LayerShellQt::Window::get(v)) {
#ifdef TAOS_LSQ_NEW_WINDOW_API
        w->setScreen(s);
#endif
        w->setLayer(LayerShellQt::Window::LayerOverlay);
        w->setScope(QStringLiteral("taos-menu"));
        // Whole output: the clear area behind the panel catches the click that dismisses the menu.
        w->setAnchors(LayerShellQt::Window::Anchors(LayerShellQt::Window::AnchorTop | LayerShellQt::Window::AnchorBottom
                                                    | LayerShellQt::Window::AnchorLeft | LayerShellQt::Window::AnchorRight));
        w->setExclusiveZone(-1);
        w->setKeyboardInteractivity(LayerShellQt::Window::KeyboardInteractivityExclusive);
    } else {
        fprintf(stderr, "taos-bar: layer shell is not available for the network menu\n");
    }
    v->show();
    m_menu = v;
    m_menuScreen = s;
    m_menuKind = kind;
    m_menuBlur = new GlassRegion(v, this);
    const QString surfKind = m_o.theme ? m_o.theme->barSurface() : QStringLiteral("translucent");
    const bool allow = GlassRegion::shouldBlur(surfKind, GlassRegion::reduceTransparency(), GlassRegion::isPhoneProfile());
    m_menuBlur->setDark(!m_o.theme || m_o.theme->dark());
    m_menuBlur->setEnabled(allow);
    if (allow && v->rootObject()) {
        new GlassPanels::Tracker(v->rootObject(), [this](const QVector<GlassRect> &rects) {
            if (!m_menuBlur) return;
            m_menuBlur->setEnabled(!rects.isEmpty());
            m_menuBlur->setRects(rects);
        }, QStringLiteral("glassPanel"), v);
    }
    if (m_o.host) m_o.host->setOpen(true, kind);
}

bool BarManager::osdVisible() const { return m_osd && m_osd->isVisible(); }

void BarManager::showOsd(const QString &kind, int percent, bool muted) {
    // Feed taos-pilld on the session bus (harmless no-op if taos-pilld is not running).
    QDBusConnection bus = m_o.pilldBusName.isEmpty() ? QDBusConnection::sessionBus()
                                                     : QDBusConnection(m_o.pilldBusName);
    if (bus.isConnected()) {
        if (kind == QLatin1String("volume")) {
            QDBusMessage pm = QDBusMessage::createMethodCall(QStringLiteral("my.taos.Pilld"), QStringLiteral("/my/taos/Pilld"),
                                                             QStringLiteral("my.taos.Pilld1"), QStringLiteral("PushVolume"));
            pm.setArguments({percent, muted});
            bus.asyncCall(pm);
        } else if (kind == QLatin1String("brightness")) {
            QDBusMessage pm = QDBusMessage::createMethodCall(QStringLiteral("my.taos.Pilld"), QStringLiteral("/my/taos/Pilld"),
                                                             QStringLiteral("my.taos.Pilld1"), QStringLiteral("PushBrightness"));
            pm.setArguments({percent});
            bus.asyncCall(pm);
        }
    }
    if (m_o.osdUrl.isEmpty()) return;
    QScreen *primary = QGuiApplication::primaryScreen();
    if (!primary) return;
    // Rule 6 of DESIGN.md section 5b: suppress the floating OSD only while the dock pill itself is live on this screen.
    if (m_o.dockPresence && m_o.dockPresence->pillPresentOn(DockPresence::outputKey(primary->name()))) return;
    if (!m_osd) {
        QScreen *s = primary;
        auto *v = new QQuickView(&m_engine, nullptr);
        v->setScreen(s);
        v->setColor(Qt::transparent);
        v->setFlags(Qt::FramelessWindowHint | Qt::WindowTransparentForInput);  // clicks go to what is underneath
        v->setResizeMode(QQuickView::SizeRootObjectToView);
        v->setTitle(QStringLiteral("taos-osd"));
        v->resize(260, 84);
        v->setSource(QUrl(m_o.osdUrl));
        if (v->status() != QQuickView::Ready) {
            for (const auto &e : v->errors()) fprintf(stderr, "taos-bar: osd qml: %s\n", qPrintable(e.toString()));
            delete v;
            return;
        }
        v->create();
        if (auto *w = LayerShellQt::Window::get(v)) {
#ifdef TAOS_LSQ_NEW_WINDOW_API
            w->setScreen(s);
#endif
            w->setLayer(LayerShellQt::Window::LayerOverlay);
            w->setScope(QStringLiteral("taos-osd"));
            w->setAnchors(LayerShellQt::Window::Anchors(LayerShellQt::Window::AnchorBottom));  // bottom centre
            w->setMargins(QMargins(0, 0, 0, 96));
            w->setExclusiveZone(-1);
#ifdef TAOS_LSQ_NEW_WINDOW_API
            w->setDesiredSize(QSize(260, 84));
#endif
            w->setKeyboardInteractivity(LayerShellQt::Window::KeyboardInteractivityNone);
        }
        v->show();  // stays mapped and clear between flashes: no map/unmap churn
        m_osd = v;
        m_osdBlur = new GlassRegion(v, this);
        if (v->rootObject()) {
            new GlassPanels::Tracker(v->rootObject(), [this](const QVector<GlassRect> &rects) {
                if (!m_osdBlur) return;
                const QString surfKind = m_o.theme ? m_o.theme->barSurface() : QStringLiteral("translucent");
                const bool allow = GlassRegion::shouldBlur(surfKind, GlassRegion::reduceTransparency(), GlassRegion::isPhoneProfile());
                m_osdBlur->setDark(!m_o.theme || m_o.theme->dark());
                const QVector<GlassRect> out = allow ? rects : QVector<GlassRect>{};
                m_osdBlur->setEnabled(!out.isEmpty());
                m_osdBlur->setRects(out);
            }, QStringLiteral("osdCard"), v);
        }
    }
    QMetaObject::invokeMethod(static_cast<QObject *>(m_osd->rootObject()), "flash", Q_ARG(QVariant, kind), Q_ARG(QVariant, percent), Q_ARG(QVariant, muted));
}

void BarManager::closeMenu() {
    if (!m_menu) return;
    if (m_menuBlur) { m_menuBlur->clear(); delete m_menuBlur; m_menuBlur = nullptr; }
    QQuickView *v = m_menu;
    m_menu = nullptr;
    m_menuScreen = nullptr;
    if (m_o.host) m_o.host->setOpen(false, m_menuKind);
    v->hide();
    v->deleteLater();  // may be called from inside the menu's own handler
}

void BarManager::start() {
    if (m_o.host) {
        // The phone's panel first: a page open in it ends what the menu then begins (the search for networks).
        connect(m_o.host, &MenuHost::openRequested, this, [this] {
            for (QQuickView *v : std::as_const(m_views)) if (PhoneShade *shade = shadeOf(v)) shade->close();
        });
        connect(m_o.host, &MenuHost::openRequested, this, &BarManager::openMenu);
        connect(m_o.host, &MenuHost::closeFinished, this, &BarManager::closeMenu, Qt::QueuedConnection);
    }
    if (m_o.theme) {
        connect(m_o.theme, &Theme::layoutChanged, this, &BarManager::rebuild);
        connect(m_o.theme, &Theme::changed, this, &BarManager::syncAllBlurs);
        connect(m_o.theme, &Theme::skinChanged, this, &BarManager::syncAllBlurs);
    }
    connect(qGuiApp, &QGuiApplication::screenAdded, this, &BarManager::addScreen);
    connect(qGuiApp, &QGuiApplication::screenRemoved, this, &BarManager::removeScreen);
    for (QScreen *s : QGuiApplication::screens()) addScreen(s);
}

// The tray: display, network, sound and the clock as a small surface at the far end of the taskbar edge, tiled beside
// taos-dock's taskbar surface (which leaves Theme::trayWidth() free). It reserves nothing: the taskbar's zone covers it.
void BarManager::addTray(QScreen *s) {
    if (m_trays.contains(s) || m_o.trayUrl.isEmpty() || !m_o.theme) return;
    const int h = m_o.theme->taskbarHeight(), w = m_o.theme->trayWidth();
    auto *v = new QQuickView(&m_engine, nullptr);
    v->setColor(Qt::transparent);
    v->setFlag(Qt::FramelessWindowHint);
    v->setResizeMode(QQuickView::SizeRootObjectToView);
    v->setTitle(QStringLiteral("taos-tray"));
    v->setInitialProperties({{QStringLiteral("outputName"), s->name()}});
    v->resize(w, h);
    v->setSource(QUrl(m_o.trayUrl));
    if (v->status() != QQuickView::Ready) {
        for (const auto &e : v->errors()) fprintf(stderr, "taos-bar: tray qml: %s\n", qPrintable(e.toString()));
        delete v;
        return;
    }
    v->create();
    const bool bottom = m_o.theme->dockEdge() == QLatin1String("bottom");
    configureSurface(v, s, h, bottom, false, "taos-tray");
    if (!LayerShellQt::Window::get(v) && !m_warnedOutputs.contains(s))
        { m_warnedOutputs.insert(s); fprintf(stderr, "taos-bar: layer shell is not available on output %s (not a layer-shell compositor?)\n", qPrintable(s->name())); }
    v->show();
    disconnect(s, &QScreen::geometryChanged, this, nullptr);
    connect(s, &QScreen::geometryChanged, this, [this, s] { resyncScreen(s); });
    connect(v, &QWindow::visibilityChanged, this, [this, s](QWindow::Visibility) { handleSurfaceLost(s); });
    m_blurs.insert(v, new GlassRegion(v, this));
    updateSurfaceBlur(v, m_o.theme->dockSurface(), 0);
    m_trays.insert(s, v);
    fprintf(stderr, "taos-bar: tray added on output %s\n", qPrintable(s->name()));
}

PhoneShade *BarManager::shadeOf(QQuickView *v) const {
    return v ? v->findChild<PhoneShade *>(Qt::FindDirectChildrenOnly) : nullptr;
}

void BarManager::setLocked(bool locked) {
    m_locked = locked;
    for (QQuickView *v : std::as_const(m_views)) if (PhoneShade *shade = shadeOf(v)) shade->setLocked(locked);
}

void BarManager::configureBar(QQuickView *v, QScreen *s) {
    const int height = barHeight(), screen = s->geometry().height();
    PhoneShade *shade = shadeOf(v);
    if (shade) shade->setMetrics(height, screen);
    configureSurface(v, s, height, bottomEdge(m_o.theme), true, "taos-bar", shade && shade->tall() ? screen : 0);
}

// The anchors and the reserved strip never change with tallHeight: the windows below must not move at a pull.
void BarManager::configureSurface(QQuickView *v, QScreen *s, int height, bool atBottom, bool reserve, const char *scope, int tallHeight) {
    if (!v || !s) return;
    if (v->screen() != s) v->setScreen(s);
    const bool fullWidth = qstrcmp(scope, "taos-bar") == 0;
    const QSize want(fullWidth ? s->geometry().width() : v->width(), tallHeight > 0 ? tallHeight : height);
    if (v->size() != want) v->resize(want);
    if (auto *w = LayerShellQt::Window::get(v)) {
#ifdef TAOS_LSQ_NEW_WINDOW_API
        w->setScreen(s);
#endif
        w->setLayer(tallHeight > 0 ? LayerShellQt::Window::LayerOverlay : LayerShellQt::Window::LayerTop);
        w->setScope(QString::fromLatin1(scope));
        if (fullWidth) {
            w->setAnchors(LayerShellQt::Window::Anchors((atBottom ? LayerShellQt::Window::AnchorBottom : LayerShellQt::Window::AnchorTop)
                                                        | LayerShellQt::Window::AnchorLeft
                                                        | LayerShellQt::Window::AnchorRight));
        } else {
            w->setAnchors(LayerShellQt::Window::Anchors((atBottom ? LayerShellQt::Window::AnchorBottom : LayerShellQt::Window::AnchorTop)
                                                        | LayerShellQt::Window::AnchorRight));
        }
        w->setExclusiveZone(reserve ? height : -1);
#ifdef TAOS_LSQ_NEW_WINDOW_API
        w->setDesiredSize(QSize(fullWidth ? 0 : want.width(), want.height()));
#endif
        w->setKeyboardInteractivity(fullWidth && tallHeight <= 0 ? LayerShellQt::Window::KeyboardInteractivityNone
                                                                 : LayerShellQt::Window::KeyboardInteractivityOnDemand);
    }
}

void BarManager::addScreen(QScreen *s) {
    if (m_views.contains(s)) return;
    if (!m_o.onlyOutput.isEmpty() && s->name() != m_o.onlyOutput) return;
    if (m_o.theme && !m_o.theme->topBar()) {   // no top bar in this layout: only the tray (when the dock is a taskbar)
        if (m_o.theme->dockMode() == QLatin1String("taskbar") && !m_trays.contains(s)) addTray(s);
        return;
    }
    const int barH = barHeight();
    const bool atBottom = bottomEdge(m_o.theme);

    auto *v = new QQuickView(&m_engine, nullptr);
    v->setColor(Qt::transparent);
    v->setFlag(Qt::FramelessWindowHint);
    v->setResizeMode(QQuickView::SizeRootObjectToView);
    v->setTitle(QStringLiteral("taos-bar"));
    const bool phone = GlassRegion::isPhoneProfile();
    QVariantMap props{{QStringLiteral("barHeight"), barH},
                      {QStringLiteral("barEdge"), atBottom ? QStringLiteral("bottom") : QStringLiteral("top")},
                      {QStringLiteral("outputName"), s->name()},
                      {QStringLiteral("phoneProfile"), phone}};
    const bool pullDown = phone && !atBottom && !m_o.phoneQmlUrl.isEmpty();
    if (pullDown) {
        auto *shade = new PhoneShade(v);   // one per bar: only the bar that was touched opens
        shade->setLocked(m_locked);
        props.insert(QStringLiteral("shade"), QVariant::fromValue(shade));
        connect(shade, &PhoneShade::tallChanged, this, [this, v, s] { configureBar(v, s); });
    }
    v->setInitialProperties(props);
    v->setSource(QUrl(pullDown ? m_o.phoneQmlUrl : m_o.qmlUrl));
    if (v->status() != QQuickView::Ready) {
        for (const auto &e : v->errors()) fprintf(stderr, "taos-bar: qml: %s\n", qPrintable(e.toString()));
        delete v;
        return;
    }
    v->create();  // platform window must exist before LayerShellQt can configure it
    applySafeArea(v);
    v->installEventFilter(this);
    configureBar(v, s);
    if (!LayerShellQt::Window::get(v) && !m_warnedOutputs.contains(s))
        { m_warnedOutputs.insert(s); fprintf(stderr, "taos-bar: layer shell is not available on output %s (not a layer-shell compositor?)\n", qPrintable(s->name())); }
    v->show();
    disconnect(s, &QScreen::geometryChanged, this, nullptr);
    connect(s, &QScreen::geometryChanged, this, [this, s] { resyncScreen(s); });
    connect(v, &QWindow::visibilityChanged, this, [this, s](QWindow::Visibility) { handleSurfaceLost(s); });
    m_blurs.insert(v, new GlassRegion(v, this));
    updateSurfaceBlur(v, m_o.theme ? m_o.theme->barSurface() : QStringLiteral("translucent"), 0);
    m_views.insert(s, v);
    fprintf(stderr, "taos-bar: bar added on output %s\n", qPrintable(s->name()));
    emit surfacesChanged();
}

void BarManager::removeScreen(QScreen *s) {
    if (s == m_menuScreen) closeMenu();
    m_warnedOutputs.remove(s);
    if (QQuickView *t = m_trays.take(s)) { delete m_blurs.take(t); t->destroy(); delete t; }
    QQuickView *v = m_views.take(s);
    if (!v) return;
    fprintf(stderr, "taos-bar: bar removed from output %s\n", qPrintable(s->name()));
    delete m_blurs.take(v);
    v->destroy();
    delete v;
    emit surfacesChanged();
}

void BarManager::resyncScreen(QScreen *s) {
    if (!s) return;
    if (QQuickView *v = m_views.value(s)) {
        applySafeArea(v);
        configureBar(v, s);
        updateSurfaceBlur(v, m_o.theme ? m_o.theme->barSurface() : QStringLiteral("translucent"), 0);
    }
    if (QQuickView *t = m_trays.value(s)) {
        const int h = m_o.theme ? m_o.theme->taskbarHeight() : t->height();
        configureSurface(t, s, h, m_o.theme && m_o.theme->dockEdge() == QLatin1String("bottom"), false, "taos-tray");
        updateSurfaceBlur(t, m_o.theme ? m_o.theme->dockSurface() : QStringLiteral("translucent"), 0);
    }
}

void BarManager::handleSurfaceLost(QScreen *s) {
    if (!s) return;
    QQuickView *v = m_views.value(s);
    QQuickView *t = m_trays.value(s);
    if ((!v || v->isVisible()) && (!t || t->isVisible())) return;
    // After a moment: at once, a screen that is off would keep a core busy.
    QTimer::singleShot(250, this, [this, s] {
        if (!QGuiApplication::screens().contains(s)) return;
        QQuickView *v = m_views.value(s);
        QQuickView *t = m_trays.value(s);
        if (!v && !t) return;
        if (v && !v->isVisible()) { configureBar(v, s); v->show(); }
        if (t && !t->isVisible()) { configureSurface(t, s, m_o.theme ? m_o.theme->taskbarHeight() : t->height(), m_o.theme && m_o.theme->dockEdge() == QLatin1String("bottom"), false, "taos-tray"); t->show(); }
    });
}
