// SPDX-License-Identifier: AGPL-3.0-or-later
// Quick settings as the dock opens it, on the dock's own overlay: how it is closed.
namespace {
struct Overlay {
    World w;
    std::unique_ptr<DockManager> manager;
    bool start() {
        if (!w.start({})) return false;
        w.view.reset();
        manager = std::make_unique<DockManager>(w.dock.get(), w.engine.get(), &w.theme);
        manager->setPresenceBus(w.bus.connect(u"qs-presence"_s));
        w.dock->start();
        manager->start();
        return true;
    }
    QQuickView *view() const { return manager->overlayView(); }
    bool open() const { return view() && view()->source().fileName() == u"QuickSettings.qml"_s; }
    QString page() const { return open() ? view()->rootObject()->property("subpage").toString() : u"closed"_s; }
    bool ask(const QString &how) {
        if (how == u"page"_s) manager->openQuickSettingsPage(u"audio"_s);
        else w.dock->openQuickSettings(600, 700);
        if (!QTest::qWaitFor([this] { return open(); }, 3000)) return false;
        view()->requestActivate();
        QTest::qWait(300);
        return true;
    }
    void escape() {
        QTest::keyClick(view(), Qt::Key_Escape);
        QTest::qWait(150);
    }
};
}   // namespace

static void bothWays() {
    QTest::addColumn<QString>("how");
    QTest::newRow("from the dock item") << u"item"_s;
    QTest::newRow("from the pill or the command line") << u"page"_s;
}
void QuickSettingsTest::escapeAndAClickOutsideClose_data() { bothWays(); }
void QuickSettingsTest::escapeAndAClickOutsideClose() {
    QFETCH(QString, how);
    Overlay o;
    QVERIFY(o.start());
    QVERIFY(o.ask(how));
    o.escape();
    if (how == u"page"_s && o.open()) o.escape();   // from a page: back first, then closed
    QTRY_VERIFY2(!o.open(), "Escape left it open");
    QVERIFY(o.ask(how));
    QTest::mouseClick(o.view(), Qt::LeftButton, Qt::NoModifier, QPoint(5, 5));
    QTRY_VERIFY2(!o.open(), "a click outside left it open");
}
void QuickSettingsTest::askingASecondTimeCloses() {
    Overlay o;
    QVERIFY(o.start());
    QVERIFY(o.ask(u"item"_s));
    o.w.dock->openQuickSettings(600, 700);
    QTRY_VERIFY2(!o.open(), "the dock item asked twice");
    QVERIFY(o.ask(u"page"_s));
    o.manager->openQuickSettingsPage(u"network"_s);   // another page: shown, not closed
    QCOMPARE(o.page(), u"net"_s);
    o.manager->openQuickSettingsPage(u"network"_s);
    QTRY_VERIFY2(!o.open(), "the same page asked twice");
}
void QuickSettingsTest::theDockStaysWhileItIsOpen_data() { bothWays(); }
void QuickSettingsTest::theDockStaysWhileItIsOpen() {
    QFETCH(QString, how);
    Overlay o;
    QVERIFY(o.start());
    QVERIFY(o.w.dock->settings()->set(u"autohide"_s, u"true"_s));
    QTRY_VERIFY(!o.w.dock->revealed());
    // Each way of closing it lets the dock hide again.
    for (const QString &close : {u"escape"_s, u"outside"_s, u"again"_s}) {
        QVERIFY(o.ask(how));
        QVERIFY2(o.w.dock->revealed(), "the dock hid under its own panel");
        o.w.dock->setPointerInside(false);   // the pointer is on the panel, not on the dock
        QTest::qWait(900);
        QVERIFY2(o.w.dock->revealed(), "the dock hid under its own panel");
        if (close == u"escape"_s) {
            o.escape();
            if (o.open()) o.escape();
        } else if (close == u"outside"_s) {
            QTest::mouseClick(o.view(), Qt::LeftButton, Qt::NoModifier, QPoint(5, 5));
        } else if (how == u"page"_s) {
            o.manager->openQuickSettingsPage(u"audio"_s);
        } else {
            o.w.dock->openQuickSettings(600, 700);
        }
        QTRY_VERIFY2(!o.open(), qPrintable(close));
        o.w.dock->setPointerInside(false);   // offscreen puts every window at the corner the pointer was left in
        QTRY_VERIFY2(!o.w.dock->revealed(), qPrintable(u"the dock stayed after: "_s + close));
    }
}
