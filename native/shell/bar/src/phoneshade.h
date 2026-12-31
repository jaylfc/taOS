// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QObject>

// The phone's pull-down panel, one per bar: what a finger's way means and where the panel belongs. The QML
// (PhoneBar.qml, PhoneShade.qml) reports the finger, draws, and says when the panel stands still.
class PhoneShade : public QObject {
    Q_OBJECT
    // 0 closed, 1 first step, 2 full. While a finger holds the panel this is where it is, else where it belongs.
    Q_PROPERTY(qreal progress READ progress NOTIFY changed)
    Q_PROPERTY(bool following READ following NOTIFY changed)   // a finger holds it
    Q_PROPERTY(bool instant READ instant NOTIFY changed)       // closed by the lock: no motion
    Q_PROPERTY(bool open READ open NOTIFY changed)
    // From the moment a pull is decided until the panel stands still, closed. The window follows this alone.
    Q_PROPERTY(bool tall READ tall NOTIFY tallChanged)
    Q_PROPERTY(qreal stepHeight READ stepHeight NOTIFY metricsChanged)
    Q_PROPERTY(qreal fullHeight READ fullHeight NOTIFY metricsChanged)

public:
    explicit PhoneShade(QObject *parent = nullptr) : QObject(parent) {}

    qreal progress() const { return m_progress; }
    int level() const { return m_level; }
    bool following() const { return m_following; }
    bool instant() const { return m_instant; }
    bool open() const { return m_following || m_level > 0; }
    bool tall() const { return m_tall; }
    qreal stepHeight() const;
    qreal fullHeight() const;

    void setMetrics(qreal barHeight, qreal screenHeight);
    void setLocked(bool locked);   // locked until somebody says otherwise

    // from: where the panel is drawn now, so a finger can catch it on its way.
    Q_INVOKABLE void begin(qreal x, qreal y, qreal from);
    Q_INVOKABLE void move(qreal x, qreal y);
    Q_INVOKABLE void end(qreal velocityY);   // px per second, down is positive
    Q_INVOKABLE void openTo(int level);
    Q_INVOKABLE void close() { openTo(0); }
    Q_INVOKABLE void settled();

signals:
    void changed();
    void tallChanged();
    void metricsChanged();

private:
    qreal heightAt(qreal progress) const;
    qreal progressAt(qreal height) const;
    void setTall(bool tall);

    qreal m_progress = 0;
    int m_level = 0;
    bool m_following = false;
    bool m_instant = false;
    bool m_tall = false;
    bool m_locked = true;
    qreal m_barHeight = 0;
    qreal m_screenHeight = 0;
    bool m_touching = false;   // between begin and end, not turned down
    qreal m_startX = 0;
    qreal m_startY = 0;
    qreal m_startHeight = 0;
};
