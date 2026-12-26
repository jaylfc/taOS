// SPDX-License-Identifier: AGPL-3.0-or-later
// What the open and the locked window do with input, fed to the real window class (no compositor needed). The
// nested KWin test (saver_host/) does the same with a real keyboard and pointer; touch is only tested here.
#include "chipcheck.h"
#include "lockpermit.h"
#include "saverwindow.h"
#include "scenedriver.h"
#include <QGuiApplication>
#include <QQmlEngine>
#include <QQuickItem>
#include <QSignalSpy>
#include <QTest>
#include <memory>

class TstInput : public QObject {
    Q_OBJECT

    QQmlEngine engine;
    Scene::Worker worker{QByteArray()};
    QPointingDevice *finger = QTest::createTouchDevice();

    std::unique_ptr<SaverWindow> open() {
        auto window = std::make_unique<SaverWindow>(qGuiApp->primaryScreen(), nullptr, &engine, &worker, 7);
        window->resize(1280, 720);
        // Not an OLED screen: the clock is always there and a key ends at once. The OLED tests ask for the other.
        window->setShow({QStringLiteral("none"), QStringLiteral("none"), false, false});
        return window;
    }
    std::unique_ptr<SaverWindow> openOled() {
        auto window = open();
        window->setShow({QStringLiteral("none"), QStringLiteral("none"), true, false});
        return window;
    }
    static QQuickItem *button(SaverWindow &w) { return w.contentItem()->findChild<QQuickItem *>("saverClose"); }
    static bool shown(SaverWindow &w) { return button(w)->property("shown").toBool(); }
    static void move(SaverWindow &w, QPointF at) {
        QMouseEvent event(QEvent::MouseMove, at, at, Qt::NoButton, Qt::NoButton, Qt::NoModifier);
        QCoreApplication::sendEvent(&w, &event);
    }
    static void mouse(SaverWindow &w, QEvent::Type type, QPointF at) {
        QMouseEvent event(type, at, at, Qt::LeftButton, Qt::LeftButton, Qt::NoModifier);
        QCoreApplication::sendEvent(&w, &event);
    }
    static void key(SaverWindow &w, QEvent::Type type) {
        QKeyEvent event(type, Qt::Key_A, Qt::NoModifier);
        QCoreApplication::sendEvent(&w, &event);
    }

private Q_SLOTS:
    void nothingUntilThePointerMoves() {
        auto w = open();
        QVERIFY(button(*w));
        QVERIFY(!shown(*w));
        QVERIFY(!button(*w)->isVisible());
        QCOMPARE(w->cursor().shape(), Qt::BlankCursor);
        move(*w, {600, 400});              // where the pointer already lies: not a movement
        QVERIFY(!shown(*w));
    }

    void movementShowsTheButtonAndNeverEnds() {
        auto w = open();
        QSignalSpy ended(w.get(), &SaverWindow::ended);
        move(*w, {100, 100});
        for (int i = 1; i < 20; ++i) move(*w, {100 + i * 30.0, 100 + i * 10.0});
        QVERIFY(shown(*w));
        QCOMPARE(w->cursor().shape(), Qt::ArrowCursor);
        QTest::qWait(3400);
        QVERIFY(!shown(*w));
        QCOMPARE(w->cursor().shape(), Qt::BlankCursor);
        QCOMPARE(ended.count(), 0);
    }

    void theButtonComesAtAnotherPlace() {
        auto w = open();
        move(*w, {100, 100});
        QSet<QString> places;
        for (int i = 0; i < 6; ++i) {
            move(*w, {200 + i * 40.0, 300});
            places.insert(QString("%1 %2").arg(button(*w)->x()).arg(button(*w)->y()));
            w->hideButton();
        }
        QVERIFY(places.size() >= 5);
    }

    void aKeyEndsOnRelease() {
        auto w = open();
        QSignalSpy ended(w.get(), &SaverWindow::ended);
        key(*w, QEvent::KeyPress);
        QCOMPARE(ended.count(), 0);
        key(*w, QEvent::KeyRelease);
        QCOMPARE(ended.count(), 1);
    }

    void aClickEnds() {
        auto w = open();
        QSignalSpy ended(w.get(), &SaverWindow::ended);
        mouse(*w, QEvent::MouseButtonPress, {20, 700});
        mouse(*w, QEvent::MouseButtonRelease, {20, 700});
        QCOMPARE(ended.count(), 1);
    }

    void aPressWithoutReleaseStillEnds() {
        auto w = open();
        QSignalSpy ended(w.get(), &SaverWindow::ended);
        key(*w, QEvent::KeyPress);
        QVERIFY(ended.wait(450));
    }

    void aTapEndsAndADragDoesNot() {
        auto w = open();
        QSignalSpy ended(w.get(), &SaverWindow::ended);
        QTest::touchEvent(w.get(), finger).press(0, {100, 500}, w.get());
        QTest::touchEvent(w.get(), finger).move(0, {400, 500}, w.get());
        QTest::touchEvent(w.get(), finger).release(0, {400, 500}, w.get());
        QCOMPARE(ended.count(), 0);
        QVERIFY(shown(*w));                // touch shows the button as well
        QTest::touchEvent(w.get(), finger).press(0, {100, 500}, w.get());
        QTest::touchEvent(w.get(), finger).release(0, {100, 500}, w.get());
        QCOMPARE(ended.count(), 1);
    }

    // OLED ticked (the default): the first key, click or tap only shows the clock; one while it is there ends.
    void onOledTheFirstInputOnlyShows() {
        QCOMPARE(Scene::Show().oled, true);
        QCOMPARE(Scene::Show().readable, QStringLiteral("none"));
        for (int how = 0; how < 3; ++how) {
            auto w = openOled();
            QSignalSpy ended(w.get(), &SaverWindow::ended);
            const auto once = [&] {
                if (how == 0) key(*w, QEvent::KeyPress), key(*w, QEvent::KeyRelease);
                if (how == 1) mouse(*w, QEvent::MouseButtonPress, {20, 700}), mouse(*w, QEvent::MouseButtonRelease, {20, 700});
                if (how == 2) {
                    QTest::touchEvent(w.get(), finger).press(0, {40, 600});
                    QTest::touchEvent(w.get(), finger).release(0, {40, 600});
                }
            };
            QVERIFY(!w->revealed());
            once();
            QVERIFY2(ended.count() == 0, qPrintable(QString::number(how)));
            QVERIFY(w->revealed());
            QTest::qWait(500);
            QCOMPARE(ended.count(), 0);     // nothing late either
            once();
            QCOMPARE(ended.count(), 1);
        }
    }

    void onOledItIsHiddenAgainAfterThreeSeconds() {
        auto w = openOled();
        QSignalSpy ended(w.get(), &SaverWindow::ended);
        key(*w, QEvent::KeyPress);
        key(*w, QEvent::KeyRelease);
        QTest::qWait(3900);
        QVERIFY(!w->revealed());
        key(*w, QEvent::KeyPress);
        key(*w, QEvent::KeyRelease);
        QCOMPARE(ended.count(), 0);
    }

    void aHeldKeyDoesNotEndByRepeating() {
        auto w = openOled();
        QSignalSpy ended(w.get(), &SaverWindow::ended);
        key(*w, QEvent::KeyPress);
        for (int i = 0; i < 3; ++i) {
            QKeyEvent again(QEvent::KeyPress, Qt::Key_A, Qt::NoModifier, QString(), true);
            QCoreApplication::sendEvent(w.get(), &again);
            QKeyEvent up(QEvent::KeyRelease, Qt::Key_A, Qt::NoModifier, QString(), true);
            QCoreApplication::sendEvent(w.get(), &up);
        }
        QTest::qWait(500);
        key(*w, QEvent::KeyRelease);
        QCOMPARE(ended.count(), 0);
    }

    void theLockedWindowTakesNothing() {
        LockPermit permitNotBound;         // allow() does nothing without a compositor
        auto w = std::make_unique<SaverWindow>(qGuiApp->primaryScreen(), &permitNotBound, &engine, &worker, 7);
        QSignalSpy ended(w.get(), &SaverWindow::ended);
        QVERIFY(w->flags() & Qt::WindowTransparentForInput);
        QVERIFY(!button(*w));
        key(*w, QEvent::KeyPress);
        key(*w, QEvent::KeyRelease);
        mouse(*w, QEvent::MouseButtonPress, {20, 20});
        mouse(*w, QEvent::MouseButtonRelease, {20, 20});
        QTest::qWait(500);
        QCOMPARE(ended.count(), 0);
    }

    void onlyTheDisplayChip() {
        QVERIFY(ChipCheck::sameChip("/dev/null", "/dev/null"));
        QVERIFY(!ChipCheck::sameChip("/dev/null", "/dev/zero"));
        QVERIFY(!ChipCheck::sameChip("/dev/null", ""));
        QVERIFY(ChipCheck::openGlIsOn("/nonexistent/taos-display"));   // no link: goes on
        QVERIFY(!ChipCheck::openGlIsOn("/dev/null"));                  // another chip, or one that cannot be told
    }
};

QTEST_MAIN(TstInput)
#include "tst_input.moc"
