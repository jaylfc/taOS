// SPDX-License-Identifier: AGPL-3.0-or-later
#include "desktopmanager.h"

#include <LayerShellQt/Window>
#include <QGuiApplication>
#include <QQmlEngine>
#include <QQuickItem>
#include <QQuickView>
#include <QScreen>
#include <QTimer>
#include <cstdio>

#include "desktopcontroller.h"
#include "desktopmodel.h"

using LSW = LayerShellQt::Window;

DesktopManager::DesktopManager(DesktopController *c, QQmlEngine *engine, QObject *parent)
    : QObject(parent), m_c(c), m_engine(engine) {}

DesktopManager::~DesktopManager() {
    closeOverlay();
    for (QQuickView *v : std::as_const(m_views)) { v->destroy(); delete v; }
    qDeleteAll(m_models);
}

void DesktopManager::start() {
    connect(qGuiApp, &QGuiApplication::screenAdded, this, &DesktopManager::addScreen);
    connect(qGuiApp, &QGuiApplication::screenRemoved, this, &DesktopManager::removeScreen);
    connect(qGuiApp, &QGuiApplication::primaryScreenChanged, this, [this](QScreen *p) {
        for (auto it = m_models.begin(); it != m_models.end(); ++it) it.value()->setPrimary(it.key() == p);
    });
    connect(m_c, &DesktopController::settingsChanged, this, &DesktopManager::applyEnabled);
    connect(m_c, &DesktopController::menuRequested, this, &DesktopManager::openMenu);
    connect(m_c, &DesktopController::propertiesRequested, this, &DesktopManager::openProperties);
    // a rename started from outside (the CLI) closes an open menu first, as a click on the desktop would
    connect(m_c, &DesktopController::renameRequested, this, &DesktopManager::closeOverlay, Qt::QueuedConnection);
    for (QScreen *s : QGuiApplication::screens()) addScreen(s);
}

void DesktopManager::addScreen(QScreen *s) {
    if (m_views.contains(s)) return;
    auto *model = new DesktopModel(m_c, s->name(), s == QGuiApplication::primaryScreen());
    auto *v = new QQuickView(m_engine, nullptr);
    v->setScreen(s);
    v->setColor(Qt::transparent);
    v->setFlag(Qt::FramelessWindowHint);
    v->setResizeMode(QQuickView::SizeRootObjectToView);
    v->setTitle(QStringLiteral("taos-desktop-icons"));
    v->setInitialProperties({{QStringLiteral("desk"), QVariant::fromValue(model)}});
    v->setSource(QUrl(QStringLiteral("qrc:/taos/desktop-icons/qml/Desktop.qml")));
    if (v->status() != QQuickView::Ready) {
        for (const auto &e : v->errors()) fprintf(stderr, "taos-desktop-icons: qml: %s\n", qPrintable(e.toString()));
        delete v;
        delete model;
        return;
    }
    v->create();
    if (auto *w = LSW::get(v)) {
#ifdef TAOS_LSQ_NEW_WINDOW_API
        w->setScreen(s);
#endif
        w->setLayer(LSW::LayerBottom);
        w->setScope(QStringLiteral("taos-desktop-icons"));
        w->setAnchors(LSW::Anchors(LSW::AnchorTop | LSW::AnchorBottom | LSW::AnchorLeft | LSW::AnchorRight));
        w->setExclusiveZone(0);
        w->setKeyboardInteractivity(LSW::KeyboardInteractivityOnDemand);
    }
    v->resize(s->geometry().size());
    m_views.insert(s, v);
    m_models.insert(s, model);
    if (m_c->active()) v->show();
    applyEnabled();   // keeps the mapped count current
    fprintf(stderr, "taos-desktop-icons: desktop on output %s%s\n", qPrintable(s->name()), model->primary() ? " (primary)" : "");
}

void DesktopManager::removeScreen(QScreen *s) {
    if (m_overlay && m_overlay->screen() == s) closeOverlay();
    if (QQuickView *v = m_views.take(s)) { v->destroy(); delete v; }
    delete m_models.take(s);
}

// Off (disabled, or the desktop view is the overview board): every surface is unmapped (the process stays, so the
// supervisor does not restart it) and the overview desktop, or nothing, gets the desktop's input.
void DesktopManager::applyEnabled() {
    const bool on = m_c->active();
    for (QQuickView *v : std::as_const(m_views)) {
        if (on && !v->isVisible()) v->show();
        else if (!on && v->isVisible()) v->hide();
    }
    if (!on) closeOverlay();
    int mapped = 0;
    for (QQuickView *v : std::as_const(m_views)) mapped += v->isVisible() ? 1 : 0;
    m_c->setMapped(mapped, int(m_views.size()));
}

QScreen *DesktopManager::screenNamed(const QString &output) const {
    for (QScreen *s : m_views.keys()) if (s->name() == output) return s;
    return QGuiApplication::primaryScreen();
}

void DesktopManager::openMenu(const QString &output, qreal x, qreal y, const QStringList &keys) {
    QScreen *s = screenNamed(output);
    if (!s || !m_views.contains(s)) return;
    // The overlay keeps clear of the bar and the dock exactly like the desktop surface (exclusive zone 0), so both
    // share one origin and (x, y) on the desktop is (x, y) on the overlay.
    openOverlay(s, QStringLiteral("MenuOverlay.qml"),
                {{QStringLiteral("anchorX"), x}, {QStringLiteral("anchorY"), y},
                 {QStringLiteral("rows"), m_c->menuRows(keys)}, {QStringLiteral("keys"), keys}});
}

void DesktopManager::openProperties(const QString &output, const QString &key) {
    QScreen *s = screenNamed(output);
    if (!s) return;
    const QVariantMap info = m_c->properties(key);
    if (info.isEmpty()) return;
    QTimer::singleShot(0, this, [this, s, info] { openOverlay(s, QStringLiteral("PropertiesCard.qml"), {{QStringLiteral("info"), info}}); });
}

void DesktopManager::openOverlay(QScreen *s, const QString &qml, const QVariantMap &props) {
    closeOverlay();
    auto *v = new QQuickView(m_engine, nullptr);
    v->setScreen(s);
    v->setColor(Qt::transparent);
    v->setFlag(Qt::FramelessWindowHint);
    v->setResizeMode(QQuickView::SizeRootObjectToView);
    v->setTitle(QStringLiteral("taos-desktop-icons-menu"));
    v->setInitialProperties(props);
    v->resize(s->geometry().size());
    v->setSource(QUrl(QStringLiteral("qrc:/taos/desktop-icons/qml/") + qml));
    if (v->status() != QQuickView::Ready) {
        for (const auto &e : v->errors()) fprintf(stderr, "taos-desktop-icons: overlay qml: %s\n", qPrintable(e.toString()));
        delete v;
        return;
    }
    v->create();
    if (auto *w = LSW::get(v)) {
#ifdef TAOS_LSQ_NEW_WINDOW_API
        w->setScreen(s);
#endif
        w->setLayer(LSW::LayerOverlay);
        w->setScope(QStringLiteral("taos-desktop-icons-menu"));
        w->setAnchors(LSW::Anchors(LSW::AnchorTop | LSW::AnchorBottom | LSW::AnchorLeft | LSW::AnchorRight));
        w->setExclusiveZone(0);
        w->setKeyboardInteractivity(LSW::KeyboardInteractivityExclusive);   // only while it is open
    }
    // The overlay's root says `done()` when a row ran, Escape was pressed or the scrim was clicked.
    if (QQuickItem *root = v->rootObject()) connect(root, SIGNAL(done()), this, SLOT(overlayDone()), Qt::QueuedConnection);
    m_overlay = v;
    v->show();
}

void DesktopManager::overlayDone() { closeOverlay(); }

void DesktopManager::closeOverlay() {
    if (!m_overlay) return;
    QQuickView *v = m_overlay;
    m_overlay = nullptr;
    v->destroy();
    v->deleteLater();
}
