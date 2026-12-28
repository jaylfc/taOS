// SPDX-License-Identifier: AGPL-3.0-or-later
#include "saverwindow.h"
#include "lockpermit.h"
#include "scenedriver.h"
#include "sceneitem.h"
#include <LayerShellQt/Window>
#include <QGuiApplication>
#include <QKeyEvent>
#include <QMouseEvent>
#include <QQmlComponent>
#include <QQmlEngine>
#include <QRandomGenerator>
#include <QScreen>
#include <QTouchEvent>
#include <qpa/qplatformwindow_p.h>

namespace {
constexpr int RestMs = 3000;       // without movement the button goes
constexpr int LateReleaseMs = 300; // a press ends the picture even when its release never comes
constexpr double Moved = 3;        // pixels
}

SaverWindow::SaverWindow(QScreen *screen, LockPermit *permit, QQmlEngine *engine, Scene::Worker *worker, int seed)
    : m_open(!permit) {
    setTitle(QStringLiteral("taOS screensaver"));
    setColor(Qt::black);
    setScreen(screen);
    Qt::WindowFlags flags = Qt::FramelessWindowHint;
    if (!m_open) flags |= Qt::WindowTransparentForInput | Qt::WindowDoesNotAcceptFocus;
    setFlags(flags);

    auto *shell = LayerShellQt::Window::get(this);
    shell->setScope(QStringLiteral("taos-saver"));
    shell->setLayer(LayerShellQt::Window::LayerOverlay);
    shell->setAnchors(LayerShellQt::Window::Anchors(LayerShellQt::Window::AnchorTop | LayerShellQt::Window::AnchorBottom
                                                    | LayerShellQt::Window::AnchorLeft | LayerShellQt::Window::AnchorRight));
    shell->setExclusiveZone(-1);
    shell->setScreen(screen);
    shell->setActivateOnShow(m_open);
    shell->setKeyboardInteractivity(m_open ? LayerShellQt::Window::KeyboardInteractivityExclusive
                                           : LayerShellQt::Window::KeyboardInteractivityNone);
    resize(screen->size());

    m_picture = new Scene::Item(contentItem());
    m_picture->setSize(size());
    m_driver = new Scene::Driver(worker, m_picture, seed);

    if (m_open) {
        setCursor(Qt::BlankCursor);
        QQmlComponent component(engine, QUrl(QStringLiteral("qrc:/saver/CloseButton.qml")));
        m_button = qobject_cast<QQuickItem *>(component.create());
        if (!m_button) qFatal("taos-saver-host: %s", qUtf8Printable(component.errorString()));
        m_button->setParent(contentItem());
        m_button->setParentItem(contentItem());
        m_button->setZ(1);
        connect(m_button, SIGNAL(activated()), this, SIGNAL(ended()));
        m_rest.setSingleShot(true);
        m_rest.setInterval(RestMs);
        connect(&m_rest, &QTimer::timeout, this, &SaverWindow::hideButton);
        m_late.setSingleShot(true);
        m_late.setInterval(LateReleaseMs);
        connect(&m_late, &QTimer::timeout, this, &SaverWindow::ended);
    }

    connect(this, &QQuickWindow::frameSwapped, this, [this] { ++m_frames; }, Qt::DirectConnection);
    connect(this, &QQuickWindow::sceneGraphInitialized, this, [this] {
        if (rendererInterface()->graphicsApi() != QSGRendererInterface::OpenGL) {
            fputs("taos-saver-host: OpenGL is not available\n", stderr);
            _exit(5);
        }
    }, Qt::DirectConnection);
    connect(this, &QQuickWindow::sceneGraphError, this, [](QQuickWindow::SceneGraphError, const QString &message) {
        fprintf(stderr, "taos-saver-host: cannot draw: %s\n", qPrintable(message));
        _exit(5);
    }, Qt::DirectConnection);

    create();
    if (permit) {
        // KWin ignores the request before the layer surface exists and ends the program after the first
        // buffer. Qt says when the surface has its role: between the two.
        auto *wayland = nativeInterface<QNativeInterface::Private::QWaylandWindow>();
        if (!wayland && QGuiApplication::platformName() == QLatin1String("wayland"))
            qFatal("taos-saver-host: no Wayland surface");
        if (wayland)
            connect(wayland, &QNativeInterface::Private::QWaylandWindow::surfaceRoleCreated, this,
                    [permit, wayland] { permit->allow(wayland->surface()); });
    }
    show();
    m_driver->start();
}

void SaverWindow::resizeEvent(QResizeEvent *event) {
    QQuickWindow::resizeEvent(event);
    if (m_picture) m_picture->setSize(event->size());
    if (m_button) hideButton();
}

void SaverWindow::setShow(const Scene::Show &show) {
    m_oled = show.oled;
    m_driver->setShow(show);
}

bool SaverWindow::revealed() const { return !m_oled || m_driver->revealed(); }

void SaverWindow::hideButton() {
    if (!m_button) return;
    m_rest.stop();
    m_button->setProperty("shown", false);
    setCursor(Qt::BlankCursor);
}

// A new place each time it appears, near the top middle, sized from the short side.
void SaverWindow::showButton() {
    if (!m_button) return;
    if (!m_button->property("shown").toBool()) {
        const double unit = qMin(width(), height()) / 1080.0;
        const double side = qMax(44.0, 60.0 * unit);
        auto *random = QRandomGenerator::global();
        m_button->setSize(QSizeF(side, side));
        m_button->setPosition(QPointF(width() / 2.0 - side / 2 + (random->bounded(2.0) - 1.0) * 90 * unit,
                                      height() * 0.06 + random->bounded(1.0) * 50 * unit));
        m_button->setProperty("shown", true);
        unsetCursor();
        Q_EMIT buttonShown();
    }
    m_rest.start();
}

void SaverWindow::pointerAt(const QPointF &at) {
    const bool moved = m_havePointer && (at - m_pointer).manhattanLength() > Moved;
    if (!m_havePointer || moved) m_pointer = at;
    m_havePointer = true;
    if (moved) {
        m_driver->reveal();
        showButton();
    }
}

void SaverWindow::press() {
    if (m_pressed || m_onlyShows) return;
    // OLED screen with the clock not drawn: this one only brings it.
    if (!revealed()) {
        m_onlyShows = true;
        m_driver->reveal();
        return;
    }
    m_pressed = true;
    m_late.start();
}

void SaverWindow::release() {
    if (m_onlyShows) m_onlyShows = false;
    else if (m_pressed) Q_EMIT ended();
}

// The open picture swallows every input: nothing of it reaches an app. A key, a click, a tap on empty
// space or the button ends it (on release, so the release goes nowhere else). Movement alone never does.
bool SaverWindow::event(QEvent *event) {
    if (!m_open) return QQuickWindow::event(event);
    switch (event->type()) {
    case QEvent::KeyPress:
        if (!static_cast<QKeyEvent *>(event)->isAutoRepeat()) press();
        return true;
    case QEvent::KeyRelease:
        if (!static_cast<QKeyEvent *>(event)->isAutoRepeat()) release();
        return true;
    case QEvent::Enter:
        m_pointer = static_cast<QEnterEvent *>(event)->position();
        m_havePointer = true;
        break;
    case QEvent::MouseMove:
        pointerAt(static_cast<QMouseEvent *>(event)->position());
        return true;
    case QEvent::MouseButtonPress:
    case QEvent::MouseButtonDblClick:
        press();
        return true;
    case QEvent::MouseButtonRelease:
        release();
        return true;
    case QEvent::Wheel:
        m_driver->reveal();
        showButton();
        return true;
    case QEvent::TouchBegin:
        m_touch = static_cast<QTouchEvent *>(event)->points().constFirst().position();
        m_dragged = false;
        m_tapShows = !revealed();
        m_driver->reveal();
        showButton();
        event->accept();
        return true;
    case QEvent::TouchUpdate:
        if ((static_cast<QTouchEvent *>(event)->points().constFirst().position() - m_touch).manhattanLength() > 24) {
            m_dragged = true;    // a finger moving over the screen is movement, not a tap
            m_driver->reveal();
            showButton();
        }
        event->accept();
        return true;
    case QEvent::TouchEnd:
        if (!m_dragged && !m_tapShows) Q_EMIT ended();
        event->accept();
        return true;
    case QEvent::TouchCancel:
        event->accept();
        return true;
    default:
        break;
    }
    return QQuickWindow::event(event);
}
