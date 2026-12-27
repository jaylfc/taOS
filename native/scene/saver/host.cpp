// SPDX-License-Identifier: AGPL-3.0-or-later
#include "host.h"
#include "saverwindow.h"
#include <QGuiApplication>
#include <QPainter>
#include <QScreen>
#include <unistd.h>

namespace {
// A window that has drawn nothing for this long cannot be drawn: a fault. (taos-power is stricter.)
constexpr int SilentSeconds = 8;
// Locked, a new monitor gets a new lock window from the greeter, which KWin raises above ours. Ours is
// made again after it, twice, as KWin gives no sign of when that was.
constexpr int RemakeMs[] = {1500, 4000};
}

Host::Host(LockPermit *permit, const QByteArray &feed, const Scene::Show &show, QObject *parent)
    : QObject(parent), m_permit(permit), m_worker(feed), m_show(show) {
    m_beat.setInterval(1000);
    connect(&m_beat, &QTimer::timeout, this, &Host::beat);
}

void Host::start() {
    connect(qGuiApp, &QGuiApplication::screenRemoved, this, &Host::remove);
    connect(qGuiApp, &QGuiApplication::screenAdded, this, [this](QScreen *screen) {
        add(screen);
        if (!m_permit) return;
        for (const int after : RemakeMs)
            QTimer::singleShot(after, this, [this, screen = QPointer<QScreen>(screen)] {
                if (!screen) return;
                remove(screen);
                add(screen);
            });
    });
    for (QScreen *screen : QGuiApplication::screens()) add(screen);
    m_beat.start();
}

void Host::setFeed(const QByteArray &feed) {
    m_worker.setFeed(feed);
}

void Host::setReadings(const QByteArray &readings) {
    m_worker.setReadings(readings);
}

void Host::setShow(const Scene::Show &show) {
    m_show = show;
    for (SaverWindow *window : std::as_const(m_windows)) window->setShow(show);
}

QImage Host::still() const {
    QRect all;
    for (QScreen *screen : m_windows.keys()) all |= screen->geometry();
    if (all.isEmpty()) return {};
    QImage image(all.size(), QImage::Format_RGB32);
    image.fill(Qt::black);
    QPainter painter(&image);
    for (auto it = m_windows.cbegin(); it != m_windows.cend(); ++it) {
        QImage window = it.value()->grabWindow();
        window.setDevicePixelRatio(1);
        painter.drawImage(it.key()->geometry().translated(-all.topLeft()), window);
    }
    return image;
}

void Host::add(QScreen *screen) {
    // A placeholder stands in while there is no monitor at all.
    if (m_windows.contains(screen) || screen->size().isEmpty() || screen->name().isEmpty()) return;
    auto *window = new SaverWindow(screen, m_permit, &m_engine, &m_worker, m_seed++);
    window->setShow(m_show);
    connect(window, &SaverWindow::ended, this, [] { _exit(0); });   // at once: nothing to save
    connect(window, &SaverWindow::buttonShown, this, [this, window] {
        for (SaverWindow *other : std::as_const(m_windows))
            if (other != window) other->hideButton();
    });
    m_windows.insert(screen, window);
}

void Host::remove(QScreen *screen) {
    delete m_windows.take(screen);
}

void Host::beat() {
    bool all = !m_windows.isEmpty();
    for (SaverWindow *window : std::as_const(m_windows)) all = window->drewSinceLastAsked() && all;
    if (all) {
        m_silent = 0;
        if (write(STDOUT_FILENO, "drawn\n", 6) != 6) _exit(5);
    } else if (!m_windows.isEmpty() && ++m_silent >= SilentSeconds) {
        fputs("taos-saver-host: a window could not be drawn\n", stderr);
        _exit(5);
    }
}
