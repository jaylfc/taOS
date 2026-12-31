// SPDX-License-Identifier: AGPL-3.0-or-later
// The phone's pull-down panel as a finger meets it: the real BarManager with the real PhoneBar.qml, driven by touch
// events, on a small and a high screen side by side (offscreen: no compositor, see main below).
#include <LayerShellQt/Window>
#include <QQuickItem>
#include <QQuickView>
#include <QSignalSpy>
#include <QtQml>
#include <QtTest>

#include "barmanager.h"
#include "barstandins.h"
#include "menuhost.h"
#include "phoneshade.h"
#include "theme.h"
#include "thememanager.h"

using Shell = LayerShellQt::Window;

class TestPhoneShade : public QObject {
    Q_OBJECT
    Theme theme;
    std::unique_ptr<ThemeManager> themes;
    MenuHost host{nullptr, nullptr, nullptr};
    std::unique_ptr<BarManager> bars;
    QPointingDevice *finger = QTest::createTouchDevice();
    QQuickView *view = nullptr;
    PhoneShade *shade = nullptr;
    bool m_down = false;

    static constexpr int Bar = 64;

    void setMotion(bool reduced) {
        ThemeManager::Options o;
        o.reduceMotion = reduced;
        themes = std::make_unique<ThemeManager>(&theme, o);
        QVERIFY(themes->start(nullptr));
        QCOMPARE(theme.reduceMotion(), reduced);
    }
    QQuickView *barOn(const QString &screen) {
        for (QQuickView *v : bars->bars()) if (v->rootObject()->property("outputName").toString() == screen) return v;
        return nullptr;
    }
    void use(const QString &screen) {
        view = barOn(screen);
        QVERIFY(view);
        shade = bars->shadeOf(view);
        QVERIFY(shade);
        QVERIFY(QTest::qWaitForWindowExposed(view));
    }
    // The hidden strip form of the bar has items of the same names: the one that is seen, if there is one.
    QQuickItem *item(const char *name) {
        const auto all = view->rootObject()->findChildren<QQuickItem *>(QLatin1String(name));
        for (QQuickItem *i : all) if (i->isVisible()) return i;
        return all.value(0);
    }
    QPoint middle(const char *name) { return item(name)->mapToScene(QPointF(item(name)->width() / 2, 32)).toPoint(); }
    qreal edge() { QQuickItem *p = item("shadePanel"); return item("phoneShade")->isVisible() ? p->y() + p->height() : Bar; }
    void press(QPoint p) { m_down = true; QTest::touchEvent(view, finger).press(0, p, view); }
    void to(QPoint p) { QTest::touchEvent(view, finger).move(0, p, view); }
    void release(QPoint p) { m_down = false; QTest::touchEvent(view, finger).release(0, p, view); }
    void drag(QPoint from, QPoint way, int steps, int ms) {
        for (int i = 1; i <= steps; ++i) { QTest::qWait(ms); to(from + way * i / steps); }
    }
    // Slowly, and a rest before letting go: only the way counts.
    void slowly(QPoint from, int down) { press(from); drag(from, {0, down}, 8, 20); QTest::qWait(120); release(from + QPoint(0, down)); }
    void openFirst() { shade->openTo(1); QTRY_COMPARE(edge(), Bar + shade->stepHeight()); }
    int asked(const char *singleton) {
        const QJSValue v = bars->engine()->singletonInstance<QJSValue>("Taos.Bar", QString::fromLatin1(singleton));
        return v.isObject() ? v.property(QStringLiteral("calls")).toInt() : -1;
    }

private slots:
    void initTestCase() {
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Theme", &theme);
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "MenuHost", &host);
        registerBarStandIns(true);
    }
    void init() {
        qputenv("TAOS_KWIN_PROFILE", "mobile");
        setMotion(false);
        BarManager::Options o;
        o.height = Bar;
        o.heightPinned = true;
        o.safeArea = QMargins(94, 0, 54, 0);
        o.safeAreaRefScale = 1;
        o.qmlUrl = QUrl::fromLocalFile(QStringLiteral(TAOS_BAR_QML_DIR "/Bar.qml")).toString();
        o.phoneQmlUrl = QUrl::fromLocalFile(QStringLiteral(TAOS_BAR_QML_DIR "/PhoneBar.qml")).toString();
        o.host = &host;
        // A theme manager loads per engine: the singletons above belong to the first one, so there is one BarManager
        // for all tests and each begins with its panels closed.
        if (!bars) { bars = std::make_unique<BarManager>(o); bars->start(); }
        QCOMPARE(bars->barCount(), 2);
        bars->setLocked(true);
        bars->setLocked(false);
        use(QStringLiteral("small"));
        QTRY_COMPARE(view->height(), Bar);
    }

    void cleanup() { if (m_down) release({270, 40}); }   // a failed test must not leave its finger to the next one

    void letGo_data() {
        QTest::addColumn<QString>("screen");
        QTest::addColumn<int>("percent");
        QTest::addColumn<int>("level");
        for (const char *s : {"small", "high"}) {
            QTest::addRow("%s 20", s) << s << 20 << 0;
            QTest::addRow("%s 24", s) << s << 24 << 0;
            QTest::addRow("%s 30", s) << s << 30 << 1;
        }
    }
    void letGo() {
        QFETCH(QString, screen);
        QFETCH(int, percent);
        QFETCH(int, level);
        use(screen);
        slowly({270, 40}, qRound(shade->stepHeight() * percent / 100));
        QCOMPARE(shade->level(), level);
        QTRY_COMPARE(edge(), Bar + (level ? shade->stepHeight() : 0));   // seen, not only decided
        QTRY_COMPARE(shade->tall(), level > 0);
        QCOMPARE(view->height(), level ? (screen == "high" ? 2400 : 1200) : Bar);
    }
    void aShortFastFlickOpens() {
        press({270, 40});
        drag({270, 40}, {0, 60}, 4, 8);
        release({270, 100});
        QVERIFY(60 < shade->stepHeight() / 4);
        QCOMPARE(shade->level(), 1);
    }
    // Fast to the very end: the panel goes as far as the finger went, not one step from where it began.
    void aFastLongPullGoesAllTheWay_data() {
        QTest::addColumn<int>("from");      // the level it begins at
        QTest::addColumn<double>("to");     // how far the finger takes it
        QTest::addColumn<int>("back");      // px the finger flicks back at the end
        QTest::addColumn<int>("level");
        QTest::newRow("closed, to the foot") << 0 << 1.95 << 0 << 2;
        QTest::newRow("closed, a little past the first step") << 0 << 1.1 << 0 << 1;
        QTest::newRow("full, to the bar") << 2 << 0.05 << 0 << 0;
        QTest::newRow("full, a little up") << 2 << 1.8 << 0 << 1;
        QTest::newRow("closed, far down and thrown back up") << 0 << 1.9 << 90 << 0;
    }
    void aFastLongPullGoesAllTheWay() {
        QFETCH(int, from);
        QFETCH(double, to);
        QFETCH(int, back);
        QFETCH(int, level);
        const auto at = [this](double p) { return p <= 1 ? p * shade->stepHeight() : shade->stepHeight() + (p - 1) * (shade->fullHeight() - shade->stepHeight()); };
        if (from) { shade->openTo(from); QTRY_COMPARE(edge(), Bar + at(from)); }
        const int way = qRound(at(to) - at(from));
        const QPoint start(270, from ? 1150 : 40);
        press(start);
        drag(start, {0, way}, 6, 8);
        if (back) drag(start + QPoint(0, way), {0, -back}, 4, 8);
        release(start + QPoint(0, way - back));
        QCOMPARE(shade->level(), level);
    }
    void aFastFingerThatRestsFirstDidNotFlick() {
        press({270, 40});
        drag({270, 40}, {0, 60}, 4, 8);
        QTest::qWait(150);
        release({270, 100});
        QCOMPARE(shade->level(), 0);
        QTRY_VERIFY(!shade->tall());
    }
    void theEdgeStaysUnderTheFinger() {
        for (const char *s : {"small", "high"}) {
            use(QLatin1String(s));
            const QPoint at(270, Bar - 2);
            press(at);
            for (int y : {50, 200, 330, 700}) {   // the last one is in the second step
                QTest::qWait(16);
                to(at + QPoint(0, y));
                QTRY_VERIFY2(qAbs(edge() - (at.y() + y)) < 3, qPrintable(QStringLiteral("%1 for a finger at %2").arg(edge()).arg(at.y() + y)));
            }
            release(at + QPoint(0, 700));
        }
    }
    void aSecondPullOpensItFully() {
        openFirst();
        slowly({270, 200}, qRound((shade->fullHeight() - shade->stepHeight()) * 0.3));
        QCOMPARE(shade->level(), 2);
        QTRY_COMPARE(edge(), 1200.0 - 24);
    }
    void aFingerCatchesItOnItsWay() {
        openFirst();
        shade->close();
        QTRY_VERIFY(edge() < Bar + shade->stepHeight() * 0.8);
        press({270, 40});
        QTest::qWait(16);
        const qreal before = edge();
        to({270, 60});
        QVERIFY2(edge() <= before + 21 && edge() >= before - 60, qPrintable(QStringLiteral("%1 to %2").arg(before).arg(edge())));
        release({270, 60});
    }
    void aPullMayBeginOnAnItemAndATapStaysATap() {
        QSignalSpy menus(&host, &MenuHost::openRequested);
        const int home = asked("SystemMenu");
        slowly(middle("clockButton"), 150);
        QCOMPARE(shade->level(), 1);
        QCOMPARE(asked("SystemMenu"), home);
        shade->close();
        QTRY_VERIFY(!shade->tall());
        const QPoint clock = middle("clockButton");
        press(clock);
        QTest::qWait(16);
        to(clock + QPoint(1, 5));
        QTest::qWait(16);
        release(clock + QPoint(1, 5));
        QCOMPARE(asked("SystemMenu"), home + 1);
        QVERIFY(!shade->tall());
        QCOMPARE(menus.count(), 0);
    }
    void twoFingersAndSidewaysDoNothing() {
        QSignalSpy grew(shade, &PhoneShade::tallChanged);
        QTest::touchEvent(view, finger).press(0, {200, 30}, view).press(1, {330, 30}, view);
        for (int y = 20; y <= 200; y += 20) {
            QTest::qWait(16);
            QTest::touchEvent(view, finger).move(0, {200, 30 + y}, view).move(1, {330, 30 + y}, view);
        }
        QTest::touchEvent(view, finger).release(0, {200, 230}, view).release(1, {330, 230}, view);
        press({200, 30});
        drag({200, 30}, {200, 25}, 10, 16);
        release({400, 55});
        QCOMPARE(grew.count(), 0);
    }
    void closing_data() {
        QTest::addColumn<QString>("way");
        for (const char *w : {"swipe on the panel", "swipe from below it", "tap below", "escape", "taos button"}) QTest::newRow(w) << w;
    }
    void closing() {
        QFETCH(QString, way);
        QSignalSpy menus(&host, &MenuHost::openRequested);
        openFirst();
        if (way == "swipe on the panel") slowly({270, 300}, -150);
        else if (way == "swipe from below it") slowly({270, 900}, -150);
        else if (way == "tap below") { press({270, 1000}); release({270, 1000}); }
        else if (way == "escape") { view->requestActivate(); QVERIFY(QTest::qWaitForWindowActive(view)); QTest::keyClick(view, Qt::Key_Escape); }
        else { const QPoint p = middle("taosButton"); press(p); release(p); }
        QCOMPARE(shade->level(), 0);
        QVERIFY(shade->tall());           // still to be seen closing
        QCOMPARE(view->height(), 1200);
        QTRY_VERIFY(!shade->tall());
        QCOMPARE(edge(), qreal(Bar));
        QCOMPARE(view->height(), Bar);
        QCOMPARE(menus.count(), 0);
    }
    void aTapOnThePanelKeepsIt() {
        openFirst();
        press({270, 200});
        release({270, 200});
        QCOMPARE(shade->level(), 1);
    }
    void anotherItemClosesItAndOpensItsMenu() {
        QSignalSpy menus(&host, &MenuHost::openRequested);
        openFirst();
        const QPoint p = middle("networkItem");
        press(p);
        release(p);
        QCOMPARE(shade->level(), 0);
        QCOMPARE(menus.count(), 1);
        QCOMPARE(menus.first().first().toString(), QStringLiteral("network"));
    }
    void withoutMotionItIsThereAndGoneAtOnce() {
        setMotion(true);
        shade->openTo(1);
        QCOMPARE(edge(), Bar + shade->stepHeight());
        shade->close();
        QVERIFY(!shade->tall());
        QCOMPARE(edge(), qreal(Bar));
    }
    void aLockClosesItInTheSameCall() {
        openFirst();
        bars->setLocked(true);
        QVERIFY(!shade->tall() && !item("phoneShade")->isVisible());
        QCOMPARE(view->height(), Bar);
        bars->setLocked(false);
        press({270, 40});
        drag({270, 40}, {0, 200}, 5, 16);
        QVERIFY(shade->tall());
        bars->setLocked(true);
        QVERIFY(!shade->tall() && !item("phoneShade")->isVisible());
        to({270, 400});
        release({270, 400});
        slowly({270, 40}, 200);
        shade->openTo(1);
        QVERIFY(!shade->tall());
        PhoneShade fresh;                 // nobody has said anything about the lock yet
        fresh.setMetrics(Bar, 1200);
        fresh.openTo(1);
        QVERIFY(!fresh.tall());
    }
    // What the bar reserves and where it is fixed must not change, else every open window jumps at a pull.
    void theWindowsBelowStayWhereTheyAre() {
        auto *w = Shell::get(view);
        QVERIFY(w);
        const auto anchors = Shell::Anchors(Shell::AnchorTop | Shell::AnchorLeft | Shell::AnchorRight);
        QSignalSpy zone(w, &Shell::exclusionZoneChanged), heights(view, &QWindow::heightChanged);
        QCOMPARE(w->exclusionZone(), Bar);
        QCOMPARE(w->layer(), Shell::LayerTop);
        QCOMPARE(w->keyboardInteractivity(), Shell::KeyboardInteractivityNone);
        press({270, 40});
        drag({270, 40}, {0, 300}, 20, 8);
        QCOMPARE(heights.count(), 1);
        QCOMPARE(w->anchors(), anchors);
        QCOMPARE(w->layer(), Shell::LayerOverlay);
        QCOMPARE(w->keyboardInteractivity(), Shell::KeyboardInteractivityOnDemand);
        QVERIFY(!bars->shadeOf(barOn(QStringLiteral("high")))->tall());   // only the bar that was touched
        drag({270, 340}, {0, -290}, 20, 8);
        QTest::qWait(120);
        release({270, 50});
        QTRY_VERIFY(!shade->tall());
        QCOMPARE(heights.count(), 2);
        QCOMPARE(zone.count(), 0);
        QCOMPARE(w->anchors(), anchors);
        QCOMPARE(w->layer(), Shell::LayerTop);
        QCOMPARE(w->keyboardInteractivity(), Shell::KeyboardInteractivityNone);
    }
};

int main(int argc, char **argv) {
    QTemporaryFile screens;
    if (!screens.open()) return 1;
    screens.write(R"({"screens": [
        {"name": "small", "x": 0, "y": 0, "width": 540, "height": 1200, "logicalDpi": 96, "logicalBaseDpi": 96, "dpr": 1},
        {"name": "high", "x": 540, "y": 0, "width": 1080, "height": 2400, "logicalDpi": 96, "logicalBaseDpi": 96, "dpr": 1}]})");
    screens.flush();
    qputenv("QT_QPA_PLATFORM", "offscreen:configfile=" + screens.fileName().toUtf8());
    QGuiApplication app(argc, argv);
    TestPhoneShade t;
    return QTest::qExec(&t, argc, argv);
}
#include "test_phone_shade.moc"
