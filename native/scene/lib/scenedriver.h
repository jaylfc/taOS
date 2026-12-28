// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include "frameclock.h"
#include "loadguard.h"
#include "scenecore.h"
#include <QElapsedTimer>
#include <QMutex>
#include <QPointer>
#include <QThread>
#include <QVariantMap>

namespace Scene {

class Item;

// What may be on the screen, for the way the picture runs (open or locked). The safe side by default.
struct Show {
    QString readable = QStringLiteral("none");  // "all", "names" or "none": not locked
    QString whileLocked = QStringLiteral("none");
    bool oled = true;       // clock, counts and the words at the beams only for 3 seconds after movement, touch or a key
    bool locked = false;    // no input reaches a locked picture: with oled they stay away
    QVariantMap beams;      // which orbs with beams to draw, as Request::beams
    QString level() const { return locked ? whileLocked : readable; }
};

// The core's own thread. Every driver of the process shares it.
class Worker : public QObject {
    Q_OBJECT
public:
    explicit Worker(const QByteArray &feed = QByteArray());
    ~Worker() override;
    // Calls done(frame) in the thread of `context`.
    void render(const Request &request, QObject *context, std::function<void(const Frame &)> done);
    // The feed can change while the picture plays. Thread safe: it is taken up by the next frame. False
    // when `feed` is not a JSON object; the feed before stands. An empty feed is no feed at all.
    bool setFeed(const QByteArray &feed);
    // What the machines measure, about once a second. Thread safe. Older than StaleMs it counts as not known.
    void setReadings(const QByteArray &readings);
    static constexpr int StaleMs = 5000;

private:
    QThread m_thread;
    QObject *m_inThread = nullptr;
    Core *m_core = nullptr;
    QByteArray m_feed;       // the newest feed, from the constructor or the last setFeed
    bool m_fresh = false;    // the core is to take m_feed on its next readable frame
    QByteArray m_readings;
    QElapsedTimer m_readAt;
    bool m_freshReadings = false;
    QMutex m_mutex;          // guards everything from m_feed to here, between the setters and the core's thread
};

// Feeds one item: a tick of the clock, a frame from the worker, the item draws it.
class Driver : public QObject {
    Q_OBJECT
public:
    Driver(Worker *worker, Item *item, int seed);
    void start();
    void setShow(const Show &show) { m_show = show; }
    void reveal() { m_revealed.start(); }
    bool revealed() const { return shown() > 0; }
    double shown() const;    // how much of clock, counts and the words at the beams to draw
    int ticks() const { return m_ticks; }
    const LoadGuard &guard() const { return m_guard; }

private:
    void tick();
    void look();
    double now() const;

    Worker *m_worker;
    QPointer<Item> m_item;
    FrameClock m_clock;
    Show m_show;
    QElapsedTimer m_revealed;
    LoadGuard m_guard;
    QElapsedTimer m_since, m_looked;
    double m_epoch = 0, m_coreMs = 0;
    qint64 m_gpuNs = -1;
    int m_seed = 0, m_ticks = 0, m_missed = 0, m_wanted = 0;
    bool m_waiting = false, m_still = false;
};

// The drawing engine's busy time in one fdinfo file, and its drm client id. -1: the driver does not say.
qint64 engineBusyNs(const QByteArray &fdinfo, QByteArray *client);

// Nanoseconds this process has used the graphics chip for drawing, from fdinfo. -1: not known.
qint64 gpuBusyNs();

}
