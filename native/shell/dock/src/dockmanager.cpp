// SPDX-License-Identifier: AGPL-3.0-or-later
#include "dockmanager.h"
#include "dockcard.h"

#include <LayerShellQt/Window>
#include <QFileInfo>
#include <QGuiApplication>
#include <QQuickItem>
#include <QQuickView>
#include <QScreen>
#include <cstdio>

#include "dockmetrics.h"
#include "dockpresence.h"
#include "glasspanels.h"
#include "glassregion.h"
#include "pillclient.h"
#include "theme.h"

// The layer-shell scope. sway matches its effects on our own names. KWin reads the scope as the window type, and
// only a "dock" is left out of window snapping: under any other name a window's edge snaps onto the dock itself,
// over the gap the dock reserves.
static QString scope(const char *onSway) {
    // A socket that is there, not just the variable: a finished sway session can leave it in the user's environment.
    return QFileInfo::exists(qEnvironmentVariable("SWAYSOCK")) ? QString::fromLatin1(onSway) : QStringLiteral("dock");
}

DockManager::DockManager(DockController *c, QQmlEngine *engine, Theme *theme, PillClient *pill, DockMetrics *metrics, QObject *parent)
    : QObject(parent), m_c(c), m_engine(engine), m_theme(theme), m_pill(pill), m_metrics(metrics) {
    m_card = new DockCard(c, pill, this);
    connect(m_card, &DockCard::shownChanged, this, &DockManager::apply);
}

bool DockManager::taskbar() const { return m_theme && m_theme->dockMode() == QLatin1String("taskbar"); }   // "cells" is the floating dock, drawn differently

// The taskbar spans the output; with no top bar the far end belongs to the tray (taos-bar's surface).
QRect DockManager::taskbarRect(const QSize &out) const {
    const int h = m_theme->taskbarHeight();
    const int tray = m_theme->topBar() ? 0 : m_theme->trayWidth();
    const int y = m_theme->dockEdge() == QLatin1String("top") ? 0 : out.height() - h;
    return QRect(0, y, out.width() - tray, h);
}

void DockManager::rebuild() {
    closeMenu();
    hideTip();
    for (QQuickView *v : std::as_const(m_views)) {
        delete m_blurs.take(v);
        v->destroy();
        delete v;
    }
    m_views.clear();
    for (QScreen *s : QGuiApplication::screens()) addScreen(s);
    syncPresence();
}

DockManager::~DockManager() {
    if (m_presence) m_presence->stop();
    if (m_menu) { delete m_menuBlur; m_menuBlur = nullptr; m_menu->destroy(); delete m_menu; }
    if (m_tip) { delete m_tipBlur; m_tipBlur = nullptr; m_tip->destroy(); delete m_tip; }
    for (QQuickView *v : std::as_const(m_views)) { delete m_blurs.take(v); v->destroy(); delete v; }
}

bool DockManager::wanted(QScreen *s) const {
    if (m_c->settings()->outputs() == QLatin1String("all")) return true;
    return s == QGuiApplication::primaryScreen();
}

void DockManager::start() {
    if (m_theme) {
        // the theme's zone look (and its cells mode) first, so the surfaces are made at the new size
        auto sync = [this] { m_c->setThemeStyle(m_theme->dockZones(), m_theme->dockMode() == QLatin1String("cells")); };
        sync();
        connect(m_theme, &Theme::layoutChanged, this, sync);
        connect(m_theme, &Theme::layoutChanged, this, &DockManager::rebuild);
        connect(m_theme, &Theme::changed, this, &DockManager::apply);
        connect(m_theme, &Theme::skinChanged, this, &DockManager::apply);
    }
    connect(m_c, &DockController::layoutChanged, this, &DockManager::apply);
    connect(m_c, &DockController::hoveredZoneChanged, this, [this] {
        for (QQuickView *v : std::as_const(m_views)) updateBlur(v);
    });
    connect(m_c, &DockController::layoutChanged, this, &DockManager::syncPresence);
    connect(m_c->model(), &QAbstractItemModel::modelReset, this, &DockManager::syncPresence);
    connect(m_c, &DockController::revealedChanged, this, &DockManager::apply);
    connect(m_c, &DockController::revealedChanged, this, &DockManager::syncPresence);
    if (m_pill) connect(m_pill, &PillClient::changed, this, &DockManager::syncPresence);
    connect(m_c, &DockController::menuRequested, this, &DockManager::openMenu);
    connect(m_c, &DockController::quickSettingsRequested, this, [this](qreal x, qreal y, const QString &outputName) {
        QScreen *target = nullptr;
        if (!outputName.isEmpty()) {
            for (auto it = m_views.cbegin(); it != m_views.cend(); ++it) {
                if (it.key() && it.key()->name() == outputName) { target = it.key(); break; }
            }
        }
        openOverlay(QStringLiteral("QuickSettings.qml"), QPointF(x, y), target);
    });
    connect(m_c, &DockController::shrunkChanged, this, &DockManager::apply);
    connect(m_c, &DockController::tipRequested, this, &DockManager::showTip);
    connect(m_c, &DockController::tipHidden, this, &DockManager::hideTip);
    connect(m_c, &DockController::keyboardActiveChanged, this, &DockManager::apply);
    connect(m_c, &DockController::settingsRequested, this, &DockManager::openSettings);
    connect(m_c, &DockController::menuClosed, this, &DockManager::closeMenu);
    connect(m_c->settings(), &DockSettings::changed, this, [this] {
        for (QScreen *s : QGuiApplication::screens()) {
            if (wanted(s) && !m_views.contains(s)) addScreen(s);
            else if (!wanted(s) && m_views.contains(s)) removeScreen(s);
        }
        fitScreens();
        syncPresence();
    });
    connect(qGuiApp, &QGuiApplication::screenAdded, this, &DockManager::addScreen);
    connect(qGuiApp, &QGuiApplication::screenRemoved, this, &DockManager::removeScreen);
    connect(qGuiApp, &QGuiApplication::primaryScreenChanged, this, [this] {
        for (QScreen *s : QGuiApplication::screens())
            if (wanted(s) && !m_views.contains(s)) addScreen(s);
    });
    if (!m_presence) {
        m_presence = new DockPresenceServer(m_presenceBus, this);
        m_presence->start();
    }
    for (QScreen *s : QGuiApplication::screens()) addScreen(s);
    syncPresence();
}

bool DockManager::showsStatusIsland() const {
    if (taskbar()) return false;
    return m_c && m_c->model() && m_c->model()->rowForKey(QStringLiteral("system:status")) >= 0;
}

bool DockManager::showsPillIsland() const {
    if (taskbar()) return false;
    if (m_theme && m_theme->dockMode() == QLatin1String("cells")) return false;
    if (!m_c || m_c->vertical()) return false;
    if (m_c->autohide() && !m_c->revealed()) return false;
    if (!m_pill || !m_pill->connected()) return false;
    return m_c->model() && m_c->model()->rowForKey(QStringLiteral("system:pill")) >= 0;
}

void DockManager::syncPresence() {
    if (m_metrics) {
        const bool dockVisible = !taskbar() && !m_views.isEmpty() && !(m_c->autohide() && !m_c->revealed());
        m_metrics->setVisible(dockVisible);
    }
    if (!m_presence) return;
    QStringList outs;
    for (auto it = m_views.cbegin(); it != m_views.cend(); ++it) {
        if (it.key()) outs << DockPresence::outputKey(it.key()->name());
    }
    m_presence->setActiveOutputs(showsStatusIsland() ? outs : QStringList{});
    m_presence->setPillOutputs(showsPillIsland() ? outs : QStringList{});
}

void DockManager::addScreen(QScreen *s) {
    if (m_views.contains(s) || !wanted(s)) return;
    auto *v = new QQuickView(m_engine, nullptr);
    v->setScreen(s);
    v->setColor(Qt::transparent);
    v->setFlag(Qt::FramelessWindowHint);
    m_card->watch(v);
    v->setResizeMode(QQuickView::SizeRootObjectToView);
    v->setTitle(QStringLiteral("taos-dock"));
    fitScreens();
    v->resize(taskbar() ? taskbarRect(s->geometry().size()).size() : m_c->layout().surface);
    v->setSource(QUrl(taskbar() ? QStringLiteral("qrc:/taos/dock/qml/Taskbar.qml") : QStringLiteral("qrc:/taos/dock/qml/Dock.qml")));
    if (v->status() != QQuickView::Ready) {
        for (const auto &e : v->errors()) fprintf(stderr, "taos-dock: qml: %s\n", qPrintable(e.toString()));
        delete v;
        return;
    }
    v->create();
    m_blurs.insert(v, new GlassRegion(v, this));
    configure(v, s);
    v->show();
    m_views.insert(s, v);
    syncPresence();
    fprintf(stderr, "taos-dock: dock added on output %s\n", qPrintable(s->name()));
}

void DockManager::removeScreen(QScreen *s) {
    if (s == m_menuScreen) closeMenu();
    QQuickView *v = m_views.take(s);
    if (!v) return;
    delete m_blurs.take(v);
    v->destroy();
    delete v;
    fitScreens(s);
    syncPresence();
}

// One layout serves every screen that shows the dock: made for the smallest, so nothing is cut off on any.
void DockManager::fitScreens(const QScreen *leaving) {
    QVector<QSize> sizes;
    for (QScreen *s : QGuiApplication::screens())
        if (s != leaving && wanted(s)) sizes << s->geometry().size();
    if (!sizes.isEmpty()) m_c->setOutputSize(DockLayout::fitSize(sizes));
}

void DockManager::configure(QQuickView *v, QScreen *s) {
    if (taskbar()) {
        const QRect r = taskbarRect(s->geometry().size());
        const bool bottom = m_theme->dockEdge() != QLatin1String("top");
        const int tray = m_theme->topBar() ? 0 : m_theme->trayWidth();
        if (auto *w = LayerShellQt::Window::get(v)) {
#ifdef TAOS_LSQ_NEW_WINDOW_API
            w->setScreen(s);
#endif
            w->setLayer(LayerShellQt::Window::LayerTop);
            w->setScope(scope("taos-taskbar"));   // on sway its own scope: the dock's layer effects (corner radius, blur) do not touch it
            w->setAnchors(LayerShellQt::Window::Anchors((bottom ? LayerShellQt::Window::AnchorBottom : LayerShellQt::Window::AnchorTop)
                                                        | LayerShellQt::Window::AnchorLeft | LayerShellQt::Window::AnchorRight));
            w->setMargins(QMargins(0, 0, tray, 0));
            w->setExclusiveZone(r.height());
#ifdef TAOS_LSQ_NEW_WINDOW_API
            w->setDesiredSize(QSize(0, r.height()));
#endif
            w->setKeyboardInteractivity(m_c->keyboardActive() ? LayerShellQt::Window::KeyboardInteractivityExclusive
                                                              : LayerShellQt::Window::KeyboardInteractivityNone);
        }
        v->resize(r.size());
        v->setMask(QRegion());
        updateBlur(v);
        return;
    }
    const Layout &l = m_c->layout();
    // The surface is exactly the strip (the gap to the screen edge is a layer-shell margin, not transparent
    // padding), so nothing around the strip is blurred or covered. Auto-hidden: just a thin line on the edge.
    const bool hidden = m_c->autohide() && !m_c->revealed() && m_c->shrunk();
    const QSize size = hidden ? l.hiddenSurface : l.surface;
    const int margin = hidden ? 0 : l.margin;
    if (auto *w = LayerShellQt::Window::get(v)) {
#ifdef TAOS_LSQ_NEW_WINDOW_API
        w->setScreen(s);
#endif
        w->setLayer(LayerShellQt::Window::LayerTop);
        w->setScope(scope("taos-dock"));
        LayerShellQt::Window::Anchors a;
        if (l.anchorBottom) a |= LayerShellQt::Window::AnchorBottom;
        if (l.anchorLeft) a |= LayerShellQt::Window::AnchorLeft;
        if (l.anchorRight) a |= LayerShellQt::Window::AnchorRight;
        w->setAnchors(a);
        w->setMargins(l.anchorBottom ? QMargins(0, 0, 0, margin) : l.anchorLeft ? QMargins(margin, 0, 0, 0) : QMargins(0, 0, margin, 0));
        w->setExclusiveZone(l.exclusiveZone);
#ifdef TAOS_LSQ_NEW_WINDOW_API
        w->setDesiredSize(size);
#endif
        // Super+D takes the keyboard (until Escape). The open pill card may hold it, so that a click on a window
        // closes the card (dockcard.h). Otherwise the dock never steals focus.
        w->setKeyboardInteractivity(m_c->keyboardActive() ? LayerShellQt::Window::KeyboardInteractivityExclusive
                                    : m_card->shown()     ? LayerShellQt::Window::KeyboardInteractivityOnDemand
                                                          : LayerShellQt::Window::KeyboardInteractivityNone);
    }
    v->resize(size);
    // Input mask: two separate rectangles (strip + expanded pill) so an expanded question never widens
    // the hit area above the rest of the dock row.
    v->setMask(hidden ? QRegion(0, 0, size.width(), size.height()) : l.inputRegion());
    updateBlur(v);
}

void DockManager::updateBlur(QQuickView *v) {
    GlassRegion *blur = m_blurs.value(v);
    if (!blur) return;
    const QString surfKind = m_theme ? m_theme->dockSurface() : QStringLiteral("translucent");
    const bool allow = GlassRegion::shouldBlur(surfKind, GlassRegion::reduceTransparency(), GlassRegion::isPhoneProfile());
    blur->setDark(!m_theme || m_theme->dark());
    if (!allow) {
        blur->setEnabled(false);
        blur->clear();
        return;
    }
    if (taskbar()) {
        blur->setEnabled(true);
        blur->setRects({GlassRect{0, 0, v->width(), v->height(), 0}});
        return;
    }
    const bool hidden = m_c->autohide() && !m_c->revealed();
    if (hidden) {
        blur->setEnabled(false);
        blur->clear();
        return;
    }
    const Layout &l = m_c->layout();
    const bool cells = m_theme && m_theme->dockMode() == QLatin1String("cells");
    if (cells) {
        // DockGlass is hidden in cells mode (cells draw their own shapes).
        blur->setEnabled(false);
        blur->clear();
        return;
    }
    const bool pills = m_c->zoneStyle() == QLatin1String("pills");
    const int rad = qRound(m_c->radius() * (m_theme ? m_theme->radiusScale() : 1.0));
    const bool flatBottom = m_c->attached() && m_c->position() == QLatin1String("bottom");
    const bool flatLeft = m_c->attached() && m_c->position() == QLatin1String("left");
    const bool flatRight = m_c->attached() && m_c->position() == QLatin1String("right");
    const int rTL = flatLeft ? 0 : rad;
    const int rTR = flatRight ? 0 : rad;
    const int rBL = (flatLeft || flatBottom) ? 0 : rad;
    const int rBR = (flatRight || flatBottom) ? 0 : rad;
    const bool liftEnabled = m_theme && !m_theme->reduceMotion() && !m_c->attached();
    const QString hoveredZone = liftEnabled ? m_c->hoveredZone() : QString();
    QVector<GlassRect> rects;
    if (pills) {
        const QVariantList zones = m_c->zoneRects();
        for (const QVariant &zv : zones) {
            const QVariantMap zm = zv.toMap();
            const QString zName = zm.value(QStringLiteral("zone")).toString();
            int zx = l.strip.x() + zm.value(QStringLiteral("x")).toInt();
            int zy = l.strip.y() + zm.value(QStringLiteral("y")).toInt();
            if (!hoveredZone.isEmpty() && zName == hoveredZone) {
                if (l.anchorBottom) zy -= 2;
                else if (l.anchorLeft) zx += 2;
                else if (l.anchorRight) zx -= 2;
            }
            const int zw = zm.value(QStringLiteral("width")).toInt();
            const int zh = zm.value(QStringLiteral("height")).toInt();
            if (zw > 0 && zh > 0) {
                if (zName == QLatin1String("pill") && m_c->pillExpanded()) {
                    const int pr = qRound(24 * (m_theme ? m_theme->radiusScale() : 1.0));
                    rects.append(GlassRect{zx, zy, zw, zh, flatLeft ? 0 : pr, flatRight ? 0 : pr,
                                           (flatLeft || flatBottom) ? 0 : pr, (flatRight || flatBottom) ? 0 : pr});
                } else {
                    rects.append(GlassRect{zx, zy, zw, zh, rTL, rTR, rBL, rBR});
                }
            }
        }
    }
    if (rects.isEmpty() && l.strip.width() > 0 && l.strip.height() > 0) {
        rects.append(GlassRect{l.strip.x(), l.strip.y(), l.strip.width(), l.strip.height(), rTL, rTR, rBL, rBR});
    }
    blur->setEnabled(!rects.isEmpty());
    blur->setRects(rects);
}

void DockManager::apply() {
    for (auto it = m_views.begin(); it != m_views.end(); ++it) configure(it.value(), it.key());
}

void DockManager::openMenu(qreal x, qreal y, int) { openOverlay(QStringLiteral("DockMenu.qml"), QPointF(x, y)); }

void DockManager::openSettings() {
    const QRect s = taskbar() ? taskbarRect(QSize(1920, 1080)).translated(0, -taskbarRect(QSize(1920, 1080)).top()) : m_c->layout().strip;
    openOverlay(QStringLiteral("DockSettings.qml"), QPointF(s.center()));
}

void DockManager::openQuickSettingsPage(const QString &kind, const QString &outputName) {
    const QString sub = kind == QLatin1String("network") ? QStringLiteral("net")
                      : kind == QLatin1String("audio") ? QStringLiteral("audio")
                      : kind == QLatin1String("display") ? QStringLiteral("display")
                      : QString();
    if (m_menu && m_menu->rootObject() && m_menu->source().fileName() == QLatin1String("QuickSettings.qml")) {
        m_menu->rootObject()->setProperty("subpage", sub);
        return;
    }
    QScreen *target = nullptr;
    if (!outputName.isEmpty()) {
        for (auto it = m_views.cbegin(); it != m_views.cend(); ++it) {
            if (it.key() && it.key()->name() == outputName) { target = it.key(); break; }
        }
    }
    QPointF anchor = taskbar() ? QPointF(taskbarRect(QSize(1920, 1080)).translated(0, -taskbarRect(QSize(1920, 1080)).top()).center())
                               : QPointF(m_c->layout().strip.center());
    if (!taskbar()) {
        const Layout &l = m_c->layout();
        const int row = m_c->model()->rowForKey(QStringLiteral("system:status"));
        if (row >= 0 && row < l.itemSlots.size()) {
            const QPoint slot = l.itemSlots[row];
            anchor = l.vertical ? QPointF(l.strip.center().x(), l.strip.y() + slot.x() + slot.y() / 2.0)
                                : QPointF(l.strip.x() + slot.x() + slot.y() / 2.0, l.strip.center().y());
        }
    }
    QVariantMap extra;
    if (!sub.isEmpty()) extra.insert(QStringLiteral("subpage"), sub);
    openOverlay(QStringLiteral("QuickSettings.qml"), anchor, target, extra);
}

void DockManager::openOverlay(const QString &qml, const QPointF &p, QScreen *targetScreen, const QVariantMap &extraProps) {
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
    v->setSource(QUrl(QStringLiteral("qrc:/taos/dock/qml/") + qml));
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
    if (allow && v->rootObject()) {
        new GlassPanels::Tracker(v->rootObject(), [this](const QVector<GlassRect> &rects) {
            if (!m_menuBlur) return;
            m_menuBlur->setEnabled(!rects.isEmpty());
            m_menuBlur->setRects(rects);
        }, QStringLiteral("glassPanel"), v);
    }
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

// Tooltips live in their own small surface (sized to the text, input-transparent), so they never
// enlarge the dock's surface or the area swayfx blurs behind it.
void DockManager::showTip(const QString &text, qreal x, qreal y, const QString &detail) {
    hideTip();
    if (text.isEmpty() || m_views.isEmpty()) return;
    QScreen *s = m_views.constBegin().key();
    const Layout &l = m_c->layout();
    const QSize out = s->geometry().size();
    const QPoint origin = taskbar() ? taskbarRect(out).topLeft() : l.surfacePos(out);
    auto *v = new QQuickView(m_engine, nullptr);
    v->setScreen(s);
    v->setColor(Qt::transparent);
    v->setFlags(Qt::FramelessWindowHint | Qt::WindowTransparentForInput);
    v->setResizeMode(QQuickView::SizeViewToRootObject);
    v->setTitle(QStringLiteral("taos-dock-tip"));
    v->setInitialProperties({{QStringLiteral("text"), text}, {QStringLiteral("detail"), detail}});
    v->setSource(QUrl(QStringLiteral("qrc:/taos/dock/qml/Tip.qml")));
    if (v->status() != QQuickView::Ready) {
        for (const auto &e : v->errors()) fprintf(stderr, "taos-dock: tip qml: %s\n", qPrintable(e.toString()));
        delete v;
        return;
    }
    const QSize ts(int(v->rootObject()->implicitWidth()), int(v->rootObject()->implicitHeight()));
    const QPointF c(origin.x() + x, origin.y() + y);
    QPoint p;
    const QRect strip = taskbar() ? taskbarRect(out) : l.strip.translated(origin);
    if (taskbar()) p = QPoint(int(c.x()) - ts.width() / 2, m_theme->dockEdge() == QLatin1String("top") ? strip.bottom() + 6 : strip.top() - ts.height() - 6);
    else if (l.anchorBottom) p = QPoint(int(c.x()) - ts.width() / 2, strip.top() - ts.height() - 6);
    else if (l.anchorLeft) p = QPoint(strip.right() + 7, int(c.y()) - ts.height() / 2);
    else p = QPoint(strip.left() - ts.width() - 6, int(c.y()) - ts.height() / 2);
    p.setX(qBound(4, p.x(), out.width() - ts.width() - 4));
    p.setY(qBound(4, p.y(), out.height() - ts.height() - 4));
    v->resize(ts);
    v->create();
    if (auto *w = LayerShellQt::Window::get(v)) {
#ifdef TAOS_LSQ_NEW_WINDOW_API
        w->setScreen(s);
#endif
        w->setLayer(LayerShellQt::Window::LayerOverlay);
        w->setScope(QStringLiteral("taos-dock-tip"));
        w->setAnchors(LayerShellQt::Window::Anchors(LayerShellQt::Window::AnchorTop | LayerShellQt::Window::AnchorLeft));
        w->setMargins(QMargins(p.x(), p.y(), 0, 0));
        w->setExclusiveZone(-1);
#ifdef TAOS_LSQ_NEW_WINDOW_API
        w->setDesiredSize(ts);
#endif
        w->setKeyboardInteractivity(LayerShellQt::Window::KeyboardInteractivityNone);
    }
    v->show();
    m_tip = v;
    m_tipBlur = new GlassRegion(v, this);
    const QString surfKind = m_theme ? m_theme->dockSurface() : QStringLiteral("translucent");
    const bool allow = GlassRegion::shouldBlur(surfKind, GlassRegion::reduceTransparency(), GlassRegion::isPhoneProfile());
    m_tipBlur->setDark(!m_theme || m_theme->dark());
    m_tipBlur->setEnabled(allow);
    if (allow) m_tipBlur->setRects({GlassRect{0, 0, ts.width(), ts.height(), 7}});
}

void DockManager::hideTip() {
    if (!m_tip) return;
    if (m_tipBlur) { m_tipBlur->clear(); delete m_tipBlur; m_tipBlur = nullptr; }
    QQuickView *v = m_tip;
    m_tip = nullptr;
    v->hide();
    v->deleteLater();
}
