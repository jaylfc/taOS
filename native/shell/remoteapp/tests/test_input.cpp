// SPDX-License-Identifier: GPL-3.0-or-later
// Fingers and keys on the real item, up to the calls that would go to the other computer.
#include "keys.h"
#include "stream.h"
#include "videoitem.h"
#include <QInputMethodEvent>
#include <QQuickWindow>
#include <QTest>

class Rec : public Stream {
public:
    Rec() : Stream({}, [](FramePtr) {}) {}
    ~Rec() override = default;
    QStringList ev;
    QPointF at, moved;
    void mousePosition(double x, double y, double, double) override { at = {x, y}; add("pos"); }
    void mouseMotion(double x, double y, double, double) override { moved += QPointF(x, y); add("motion"); }
    void mouseButton(int b, bool d) override { ev << QString("%1%2").arg(b).arg(d ? '+' : '-'); }
    void wheel(int v, int) override { add(v > 0 ? "wheel up" : "wheel down"); }
    void key(int vk, bool d, char m) override { ev << QString("k%1%2/%3").arg(vk, 0, 16).arg(d ? '+' : '-').arg(int(m)); }
    void text(const QString &s) override { ev << "text " + s; }
    void add(const QString &s) { if (ev.isEmpty() || ev.last() != s) ev << s; }
    QString all() { const QString r = ev.join(' '); ev.clear(); return r; }
};

class TestInput : public QObject {
    Q_OBJECT
    QQuickWindow w;
    VideoItem *v = nullptr;
    Rec *r = nullptr;
    QPointingDevice *dev = QTest::createTouchDevice();
private slots:
    void init() {
        w.resize(400, 800);
        v = new VideoItem(w.contentItem());
        v->setSize({400, 800});
        r = new Rec;
        v->setStream(r);
        w.show();
        QVERIFY(QTest::qWaitForWindowExposed(&w));
        v->forceActiveFocus();
        r->ev.clear();
    }
    void cleanup() { v->setStream(nullptr); delete v; delete r; }
    void touchTap() {
        QTest::touchEvent(&w, dev).press(0, {100, 200});
        QTest::touchEvent(&w, dev).release(0, {100, 200});
        QCOMPARE(r->all(), "pos 1+ 1-");
        QCOMPARE(r->at, QPointF(100, 200));
    }
    void turnedTap() {  // the picture turned by 90 degrees: the finger lands on the turned point
        v->setSize({800, 400});
        v->setPosition({-200, 200});
        v->setRotation(90);
        QTest::touchEvent(&w, dev).press(0, {100, 200});
        QTest::touchEvent(&w, dev).release(0, {100, 200});
        QCOMPARE(r->at, QPointF(200, 300));
    }
    void touchDragSendsMotion() {  // Blender does not see a drag made of positions
        QTest::touchEvent(&w, dev).press(0, {100, 200});
        for (int i = 1; i <= 4; ++i) { QTest::touchEvent(&w, dev).move(0, QPoint(100 + 20 * i, 200)); QTest::qWait(30); }
        QTest::touchEvent(&w, dev).release(0, {180, 200});
        QCOMPARE(r->all(), "pos 1+ motion 1- pos");
        QCOMPARE(r->moved, QPointF(80, 0));
        QCOMPARE(r->at, QPointF(180, 200));
    }
    void holdIsRightClick() {
        QTest::touchEvent(&w, dev).press(0, {100, 200});
        QTRY_COMPARE_WITH_TIMEOUT(r->ev.join(' '), "pos 3+ 3-", 1500);
        QTest::touchEvent(&w, dev).release(0, {100, 200});
        QCOMPARE(r->all(), "pos 3+ 3-");
    }
    void trackpadMovesAndClicks() {
        v->setTrackpad(true);
        const QPointF before = v->pointer();
        QTest::touchEvent(&w, dev).press(0, {100, 200});
        for (int i = 1; i <= 10; ++i) QTest::touchEvent(&w, dev).move(0, QPoint(100 + 5 * i, 200));
        QTest::touchEvent(&w, dev).release(0, {150, 200});
        QCOMPARE(r->all(), "pos");
        QVERIFY2(v->pointer().x() > before.x() + 30, qPrintable(QString("%1 to %2").arg(before.x()).arg(v->pointer().x())));
        QCOMPARE(r->at, v->pointer());
        QTest::touchEvent(&w, dev).press(0, {100, 200});
        QTest::touchEvent(&w, dev).release(0, {100, 200});
        QTRY_COMPARE_WITH_TIMEOUT(r->ev.join(' '), "1+ 1-", 1000);
    }
    void trackpadDragSendsMotion() {  // past the edge too, and the position is told again afterwards
        v->setTrackpad(true);
        QTest::touchEvent(&w, dev).press(0, {20, 200});
        QTest::touchEvent(&w, dev).release(0, {20, 200});
        QTest::touchEvent(&w, dev).press(0, {20, 200});
        for (int i = 1; i <= 17; ++i) QTest::touchEvent(&w, dev).move(0, QPoint(20 + 20 * i, 200));
        QTest::touchEvent(&w, dev).release(0, {360, 200});
        QCOMPARE(r->all(), "1+ motion 1- pos");
        QVERIFY(r->moved.x() > 400);
        QCOMPARE(v->pointer().x(), 399.0);
    }
    void typing() {
        QInputMethodEvent e;
        e.setCommitString(QString::fromUtf8("aB:é"));
        QCoreApplication::sendEvent(v, &e);
        QCOMPARE(r->all(), QString::fromUtf8("k41+/0 k41-/0 ka0+/1 k42+/1 k42-/1 ka0-/0 ka0+/1 kba+/1 kba-/1 ka0-/0 text é"));
    }
    void stickyKeyIsForOneKey() {
        v->tapSticky(0);
        QInputMethodEvent e;
        e.setCommitString("zz");
        QCoreApplication::sendEvent(v, &e);
        QCOMPARE(r->all(), "ka2+/2 k5a+/2 k5a-/2 ka2-/0 k5a+/0 k5a-/0");
        QCOMPARE(v->ctrlKey(), 0);
    }
    void lockedKeyStaysUntilReleased() {
        v->tapSticky(1);
        v->tapSticky(1);
        v->tapKey(Qt::Key_Tab);
        QCOMPARE(v->shiftKey(), 2);
        v->releaseAll();
        QCOMPARE(v->shiftKey(), 0);
        QCOMPARE(r->all(), "ka0+/1 k9+/1 k9-/1 ka0-/0");
    }
    void nothingStaysPressedWhenTheNetworkGoes() {
        QTest::touchEvent(&w, dev).press(0, {100, 200});
        QTest::touchEvent(&w, dev).move(0, QPoint(180, 200));
        QTRY_COMPARE(r->ev.join(' '), "pos 1+ motion");  // Qt hands a movement on with the next frame
        v->releaseAll();
        QCOMPARE(r->all(), "pos 1+ motion 1- pos");
        QTest::touchEvent(&w, dev).release(0, {180, 200});
        QCOMPARE(r->all(), "");
    }
    void pausesGrow() {
        QCOMPARE(Stream::pauseMs(0), 250);
        QCOMPARE(Stream::pauseMs(3), 2000);
        QCOMPARE(Stream::pauseMs(50), 5000);
    }
};
QTEST_MAIN(TestInput)
#include "test_input.moc"
