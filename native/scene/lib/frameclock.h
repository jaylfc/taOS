// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QElapsedTimer>
#include <QObject>
#include <QTimer>

namespace Scene {

// Our own clock for the picture. At most `fps` ticks a second, whatever the monitor does.
class FrameClock : public QObject {
    Q_OBJECT
public:
    static constexpr int MaxFps = 30;
    explicit FrameClock(QObject *parent = nullptr);
    void setFps(int fps);
    int fps() const { return m_fps; }
    void start();
    void stop();

Q_SIGNALS:
    void tick();

private:
    void arm();
    QTimer m_timer;
    QElapsedTimer m_since;
    qint64 m_slot = 0;
    int m_fps = MaxFps;
};

}
