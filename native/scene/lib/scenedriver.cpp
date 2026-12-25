// SPDX-License-Identifier: AGPL-3.0-or-later
#include "scenedriver.h"
#include "motion.h"
#include "sceneitem.h"
#include <QDateTime>
#include <QDir>
#include <QFile>
#include <QLocale>
#include <QQuickWindow>
#include <QSet>

namespace Scene {

Worker::Worker(const QByteArray &feed) : m_feed(feed) {
    m_inThread = new QObject;
    m_inThread->moveToThread(&m_thread);
    m_thread.setObjectName(QStringLiteral("scene-core"));
    m_thread.start();
}

Worker::~Worker() {
    QMetaObject::invokeMethod(m_inThread, [this] { delete m_core; m_core = nullptr; }, Qt::BlockingQueuedConnection);
    m_thread.quit();
    m_thread.wait();
    delete m_inThread;
}

void Worker::render(const Request &request, QObject *context, std::function<void(const Frame &)> done) {
    QPointer<QObject> alive(context);
    QMetaObject::invokeMethod(m_inThread, [this, request, alive, done] {
        if (!m_core) {
            m_core = new Core;
            QString error;
            if (!m_core->load(&error)) qFatal("scene: the core does not load: %s", qUtf8Printable(error));
            m_core->setFeed(m_feed);
        }
        const Frame frame = m_core->render(request);
        if (alive) QMetaObject::invokeMethod(alive.data(), [done, frame] { done(frame); }, Qt::QueuedConnection);
    });
}

// i915 counts drawing as "render", amdgpu as "gfx".
qint64 engineBusyNs(const QByteArray &fdinfo, QByteArray *client) {
    qint64 busy = -1;
    for (const QByteArray &line : fdinfo.split('\n')) {
        if (line.startsWith("drm-client-id:")) *client = line.mid(14).trimmed();
        else if (line.startsWith("drm-engine-render:") || line.startsWith("drm-engine-gfx:")) {
            const QByteArray value = line.mid(line.indexOf(':') + 1).trimmed();
            busy = qMax<qint64>(busy, 0) + value.split(' ').first().toLongLong();
        }
    }
    return busy;
}

qint64 gpuBusyNs() {
    QSet<QByteArray> seen;
    qint64 total = -1;
    const QDir dir(QStringLiteral("/proc/self/fdinfo"));
    for (const QString &name : dir.entryList(QDir::Files)) {
        QFile f(dir.filePath(name));
        if (!f.open(QIODevice::ReadOnly)) continue;
        QByteArray client;
        const qint64 busy = engineBusyNs(f.readAll(), &client);
        if (busy < 0 || seen.contains(client)) continue;
        seen.insert(client);
        total = qMax<qint64>(total, 0) + busy;
    }
    return total;
}

Driver::Driver(Worker *worker, Item *item, int seed) : QObject(item), m_worker(worker), m_item(item), m_seed(seed) {
    connect(&m_clock, &FrameClock::tick, this, &Driver::tick);
}

// The wall clock at the start, then a steady one: a clock change never jumps the picture.
double Driver::now() const { return m_epoch + m_since.nsecsElapsed() / 1e9; }

void Driver::start() {
    m_epoch = QDateTime::currentMSecsSinceEpoch() / 1000.0;
    m_since.start();
    m_looked.start();
    m_still = reducedMotion();
    m_clock.start();
    tick();
}

// Not an OLED screen: always. Else for 3 seconds after a reveal, then fading out in half a second.
double Driver::shown() const {
    if (!m_show.oled) return 1;
    if (m_show.locked || !m_revealed.isValid()) return 0;
    return qBound(0.0, (3500 - m_revealed.elapsed()) / 500.0, 1.0);
}

void Driver::tick() {
    ++m_ticks;
    ++m_wanted;
    if (m_looked.elapsed() >= 1000) look();
    if (!m_item || !m_item->window()) return;
    if (m_waiting) {
        ++m_missed;
        return;
    }
    const double ratio = m_item->window()->effectiveDevicePixelRatio();
    Request request;
    request.time = now();
    request.size = (m_item->size() * ratio).toSize();
    if (request.size.isEmpty()) return;
    request.seed = m_seed;
    request.glow = m_guard.glow();
    request.still = m_still;
    request.readable = m_show.readable;
    request.shown = shown();
    if (request.shown > 0) {
        // The person's language and 12 or 24 hours.
        const QDateTime wall = QDateTime::currentDateTime();
        request.clockTime = QLocale().toString(wall.time(), QLocale::ShortFormat);
        request.clockDate = QLocale().toString(wall.date(), QStringLiteral("dddd d MMMM"));
    }
    m_waiting = true;
    m_worker->render(request, this, [this](const Frame &frame) {
        m_waiting = false;
        m_coreMs = qMax(m_coreMs, frame.coreMs);
        if (!m_item) return;
        const bool half = m_guard.scale() < 1;
        m_item->setFixedColorBufferWidth(half ? frame.size.width() / 2 : 0);
        m_item->setFixedColorBufferHeight(half ? frame.size.height() / 2 : 0);
        m_item->setFrame(frame);
    });
}

// Once a second: was that second over budget? Frames that could not be made in
// time, a core too slow for the pace, or a graphics chip more than a quarter busy.
void Driver::look() {
    const double seconds = m_looked.restart() / 1000.0;
    const qint64 gpu = gpuBusyNs();
    const bool gpuOver = gpu >= 0 && m_gpuNs >= 0 && double(gpu - m_gpuNs) / 1e9 > 0.25 * seconds;
    const bool over = gpuOver || m_missed * 5 > m_wanted || m_coreMs > 600.0 / m_clock.fps();
    m_gpuNs = gpu;
    m_guard.look(m_since.nsecsElapsed() / 1e9, over);
    m_clock.setFps(m_guard.fps());
    m_missed = m_wanted = 0;
    m_coreMs = 0;
    m_still = reducedMotion();
}

}
