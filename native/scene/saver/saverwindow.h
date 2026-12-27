// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include "scenedriver.h"
#include <QElapsedTimer>
#include <QQuickWindow>
#include <QTimer>
#include <atomic>

class LockPermit;
class QQmlEngine;
namespace Scene {
class Item;
class Worker;
}

// One layer-shell window on the overlay layer of one monitor. Without a permit it is the open picture:
// it takes the keyboard and every click, and shows the close button while the pointer moves. With one it
// is the locked picture: it takes no input at all and asks to be shown above the lock screen.
class SaverWindow : public QQuickWindow {
    Q_OBJECT
public:
    SaverWindow(QScreen *screen, LockPermit *permit, QQmlEngine *engine, Scene::Worker *worker, int seed);
    bool drewSinceLastAsked() { return m_frames.exchange(0) > 0; }
    void hideButton();
    void setShow(const Scene::Show &show);
    bool revealed() const;  // are the clock, counts and words at the beams on the screen?

Q_SIGNALS:
    void ended();           // the person ended the picture
    void buttonShown();     // so that no other window keeps one

protected:
    bool event(QEvent *event) override;
    void resizeEvent(QResizeEvent *event) override;

private:
    void showButton();
    void pointerAt(const QPointF &at);
    void press();
    void release();

    Scene::Item *m_picture = nullptr;
    Scene::Driver *m_driver = nullptr;
    QQuickItem *m_button = nullptr;
    QTimer m_rest, m_late;
    QPointF m_pointer, m_touch;
    bool m_havePointer = false, m_pressed = false, m_dragged = false, m_open;
    bool m_oled = true, m_onlyShows = false, m_tapShows = false;
    std::atomic<int> m_frames{0};
};
