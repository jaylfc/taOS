// SPDX-License-Identifier: AGPL-3.0-or-later
#include "surfaces.h"

#include <LayerShellQt/Window>
#include <QGuiApplication>
#include <QQuickView>
#include <QScreen>
#include <cstdio>

Surfaces::Surfaces(QQmlEngine *engine, const QUrl &qml, QObject *parent) : QObject(parent), m_engine(engine), m_qml(qml) {
    connect(qGuiApp, &QGuiApplication::screenAdded, this, [this](QScreen *s) { if (m_shown) add(s); });
    connect(qGuiApp, &QGuiApplication::screenRemoved, this, &Surfaces::remove);
}

Surfaces::~Surfaces() { setShown(false); }

QStringList Surfaces::outputs() const {
    QStringList l;
    for (QScreen *s : m_views.keys()) l << s->name();
    return l;
}

void Surfaces::setShown(bool on) {
    if (on == m_shown) return;
    m_shown = on;
    if (on) {
        for (QScreen *s : QGuiApplication::screens()) add(s);
    } else {
        const auto screens = m_views.keys();
        for (QScreen *s : screens) remove(s);
    }
}

void Surfaces::add(QScreen *s) {
    if (m_views.contains(s)) return;
    auto *v = new QQuickView(m_engine, nullptr);
    v->setScreen(s);
    v->setColor(Qt::transparent);
    v->setFlag(Qt::FramelessWindowHint);
    v->setResizeMode(QQuickView::SizeRootObjectToView);
    v->setTitle(QStringLiteral("taos-overview-desktop"));
    v->setInitialProperties({{QStringLiteral("outputName"), s->name()}});
    v->resize(s->availableGeometry().size());
    v->setSource(m_qml);
    if (v->status() != QQuickView::Ready) {
        for (const auto &e : v->errors()) fprintf(stderr, "taos-overview-desktop: qml: %s\n", qPrintable(e.toString()));
        delete v;
        return;
    }
    v->create();
    if (auto *w = LayerShellQt::Window::get(v)) {
#ifdef TAOS_LSQ_NEW_WINDOW_API
        w->setScreen(s);
#endif
        w->setLayer(LayerShellQt::Window::LayerBottom);
        w->setScope(QStringLiteral("taos-overview-desktop"));
        w->setAnchors(LayerShellQt::Window::Anchors(LayerShellQt::Window::AnchorTop | LayerShellQt::Window::AnchorBottom
                                                    | LayerShellQt::Window::AnchorLeft | LayerShellQt::Window::AnchorRight));
        w->setExclusiveZone(0);   // sit inside the area the bar reserves, never under it
        w->setKeyboardInteractivity(LayerShellQt::Window::KeyboardInteractivityOnDemand);
    } else {
        fprintf(stderr, "taos-overview-desktop: layer shell is not available; the board would be an ordinary window\n");
    }
    v->show();
    m_views.insert(s, v);
}

void Surfaces::remove(QScreen *s) {
    QQuickView *v = m_views.take(s);
    if (!v) return;
    v->hide();
    v->destroy();
    v->deleteLater();
}
