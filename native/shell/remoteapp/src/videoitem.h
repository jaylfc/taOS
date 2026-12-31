// SPDX-License-Identifier: GPL-3.0-or-later
// The picture of the remote app, and the fingers, mouse and keys on it.
#pragma once
#include "decoder.h"
#include "gestures/gestures.h"
#include <QElapsedTimer>
#include <QMutex>
#include <QPointF>
#include <QQuickItem>
#include <QSet>
#include <QTimer>

class Stream;

class VideoItem : public QQuickItem, private gestures::Sink {
    Q_OBJECT
    QML_ELEMENT
    Q_PROPERTY(bool trackpad READ trackpad WRITE setTrackpad NOTIFY trackpadChanged)
    Q_PROPERTY(QPointF pointer READ pointer NOTIFY pointerChanged)
    Q_PROPERTY(bool typing READ typing WRITE setTyping NOTIFY typingChanged)
    // 0 off, 1 for the next key or click, 2 until tapped again
    Q_PROPERTY(int ctrlKey READ ctrlKey NOTIFY stickyChanged)
    Q_PROPERTY(int shiftKey READ shiftKey NOTIFY stickyChanged)
    Q_PROPERTY(int altKey READ altKey NOTIFY stickyChanged)
public:
    explicit VideoItem(QQuickItem *parent = nullptr);
    ~VideoItem() override;
    void setStream(Stream *s) { m_stream = s; }
    void present(FramePtr f);  // any thread
    int shown() const { return m_shown; }

    bool trackpad() const { return m_g.mode() == gestures::Mode::Trackpad; }
    void setTrackpad(bool on);
    QPointF pointer() const { return m_pointer; }
    bool typing() const { return m_typing; }
    void setTyping(bool on);
    int ctrlKey() const { return m_sticky[0]; }
    int shiftKey() const { return m_sticky[1]; }
    int altKey() const { return m_sticky[2]; }
    Q_INVOKABLE void tapSticky(int which);  // 0 Ctrl, 1 Shift, 2 Alt
    Q_INVOKABLE void tapKey(int qtKey);
    Q_INVOKABLE void releaseAll();

signals:
    void trackpadChanged();
    void pointerChanged();
    void typingChanged();
    void stickyChanged();
    void touched();

protected:
    QSGNode *updatePaintNode(QSGNode *old, UpdatePaintNodeData *) override;
    void touchEvent(QTouchEvent *e) override;
    void mousePressEvent(QMouseEvent *e) override;
    void mouseMoveEvent(QMouseEvent *e) override;
    void mouseReleaseEvent(QMouseEvent *e) override;
    void hoverMoveEvent(QHoverEvent *e) override;
    void wheelEvent(QWheelEvent *e) override;
    void keyPressEvent(QKeyEvent *e) override;
    void keyReleaseEvent(QKeyEvent *e) override;
    void inputMethodEvent(QInputMethodEvent *e) override;
    QVariant inputMethodQuery(Qt::InputMethodQuery q) const override;
    void focusOutEvent(QFocusEvent *e) override;
    void geometryChange(const QRectF &n, const QRectF &o) override;

private:
    void moveTo(double x, double y) override;
    void moveBy(int dx, int dy) override;
    void button(gestures::Button b, bool down) override;
    void wheel(int v, int h) override;
    void ctrl(bool down) override;

    void arm();
    void go(QPointF to);
    void setPointer(QPointF p, bool tell = true);
    void rawKey(int vk, bool down);
    void typeText(const QString &s);
    void usedSticky();
    char modifiers() const;

    Stream *m_stream = nullptr;
    gestures::Gestures m_g{*this};
    QElapsedTimer m_clock;
    QTimer m_wait;
    QPointF m_pointer, m_fingerAt;
    qint64 m_lastFinger = -1;
    bool m_typing = false, m_gestureCtrl = false;
    int m_held = 0;  // buttons down from a gesture
    bool m_dragged = false;
    int m_sticky[3] = {0, 0, 0};
    QSet<int> m_down;
    QMutex m_lock;
    FramePtr m_next;
    std::atomic<int> m_shown{0};
};
