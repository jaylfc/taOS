// SPDX-License-Identifier: AGPL-3.0-or-later
// The resting pill says how much waits in Decisions: unknown, none, one, several; what a press does; nothing on a
// locked screen. The real PillFace.qml with the real PillClient and a taos-pilld on a private bus.
#include <QtTest>
#include <QAccessible>
#include <QQmlEngine>
#include <QQuickItem>
#include <QQuickView>
#include <QTemporaryDir>
#include <QtQml>

#include "decisioncount.h"
#include "dockcontroller.h"
#include "fakebus.h"
#include "pillclient.h"
#include "pillservice.h"
#include "pillstore.h"
#include "theme.h"

using namespace Qt::StringLiterals;

namespace {
class StubDock : public QObject {
    Q_OBJECT
    Q_PROPERTY(bool pillExpanded READ no CONSTANT)
    Q_PROPERTY(bool autohide READ no CONSTANT)
    Q_PROPERTY(bool revealed READ yes CONSTANT)
    Q_PROPERTY(int minText READ minText CONSTANT)
    Q_PROPERTY(QString iconRevision READ rev CONSTANT)
public:
    int opened = 0, notifications = 0;
    bool no() const { return false; }
    bool yes() const { return true; }
    int minText() const { return 11; }
    QString rev() const { return u"1"_s; }
    Q_INVOKABLE void openDecisionsApp() { ++opened; }
    Q_INVOKABLE void openNotificationsApp() { ++notifications; }
};
QQuickItem *find(QQuickItem *root, const QString &name) {
    if (!root) return nullptr;
    if (root->objectName() == name) return root;
    for (QQuickItem *c : root->childItems())
        if (QQuickItem *f = find(c, name)) return f;
    return nullptr;
}
QString spoken(QObject *o, QAccessible::Text which = QAccessible::Name) {
    QAccessibleInterface *a = o ? QAccessible::queryAccessibleInterface(o) : nullptr;
    return a ? a->text(which) : QString();
}
}  // namespace

class DockPillWaitingTest : public QObject {
    Q_OBJECT
    PrivateBus m_bus;
    Taos::Pilld::PillStore m_store;
    std::unique_ptr<Taos::Pilld::PillService> m_svc;
    std::unique_ptr<PillClient> m_pill;
    Theme m_theme;
    StubDock m_dock;
    std::unique_ptr<QQmlEngine> m_engine;
    std::unique_ptr<QQuickView> m_view;

    QQuickItem *face() const { return m_view->rootObject(); }
    QQuickItem *rest() const { return find(face(), u"pillRestLabel"_s); }
    QString text() const { return rest() ? rest()->property("text").toString() : QString(); }
    void setWaiting(int n) { m_pill->setProperty("waiting", n); QTest::qWait(20); }
    void click() {
        const QPointF mid = rest()->mapToScene(QPointF(rest()->width() / 2, rest()->height() / 2));
        QTest::mouseClick(m_view.get(), Qt::LeftButton, Qt::NoModifier, mid.toPoint());
        QTest::qWait(20);
    }

private slots:
    void initTestCase() {
        QVERIFY2(m_bus.start(), "dbus-daemon");
        QDBusConnection srv = m_bus.connect(u"srv"_s), cli = m_bus.connect(u"cli"_s);
        m_store.setLocked(false);
        m_svc = std::make_unique<Taos::Pilld::PillService>(&m_store);
        m_svc->setTrustedDirs({QCoreApplication::applicationDirPath(), u"/usr/bin"_s, u"/bin"_s});
        QVERIFY(m_svc->attach(srv));
        m_pill = std::make_unique<PillClient>(cli);
        m_pill->start();
        QTRY_VERIFY_WITH_TIMEOUT(m_pill->connected(), 3000);
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Theme", &m_theme);
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Dock", &m_dock);
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Pill", m_pill.get());
        m_engine = std::make_unique<QQmlEngine>();
        m_view = std::make_unique<QQuickView>(m_engine.get(), nullptr);
        m_view->setResizeMode(QQuickView::SizeRootObjectToView);
        m_view->resize(200, 40);
        m_view->setSource(QUrl::fromLocalFile(QStringLiteral(TAOS_DOCK_QML_DIR "/PillFace.qml")));
        QVERIFY2(m_view->errors().isEmpty(), qPrintable(m_view->errors().isEmpty() ? QString() : m_view->errors().first().toString()));
        m_view->show();
        QTest::qWait(150);
    }
    void says_what_waits_data() {
        QTest::addColumn<int>("count");
        QTest::addColumn<QString>("words");
        QTest::newRow("unknown") << -1 << u"Decisions unavailable"_s;
        QTest::newRow("none") << 0 << u"Nothing needs you"_s;
        QTest::newRow("one") << 1 << u"1 decision waiting"_s;
        QTest::newRow("three") << 3 << u"3 decisions waiting"_s;
    }
    void says_what_waits() {
        QFETCH(int, count);
        QFETCH(QString, words);
        setWaiting(count);
        QCOMPARE(text(), words);
        QCOMPARE(spoken(rest()), words);
    }
    void not_told_yet_is_not_nothing() {
        PillClient fresh(m_bus.connect(u"fresh"_s));
        QCOMPARE(fresh.property("restText").toString(), u"Decisions unavailable"_s);
        fresh.setProperty("waiting", 3);  // nor is a count shown before the lock state is known
        QCOMPARE(fresh.property("restText").toString(), u"Decisions unavailable"_s);
    }
    void the_count_of_the_decisions_icon_reaches_the_pill() {
        DecisionCountSource source;  // not started: only its signal is used
        m_pill->follow(&source);
        emit source.changed(3);
        QCOMPARE(m_pill->waiting(), 3);
        emit source.changed(-1);
        QCOMPARE(m_pill->waiting(), -1);
    }
    void a_press_opens_decisions_when_something_waits_and_notifications_when_nothing_does() {
        setWaiting(3);
        m_dock.opened = 0;
        click();
        QCOMPARE(m_dock.opened, 1);
        QVERIFY(!m_pill->cardShown());
        QMetaObject::invokeMethod(face(), "activatePrimary");  // Enter on the dock
        QCOMPARE(m_dock.opened, 2);
        QCOMPARE(spoken(rest(), QAccessible::Description), u"Opens Decisions"_s);
        QAccessibleInterface *a = QAccessible::queryAccessibleInterface(rest());
        QVERIFY(a && a->actionInterface());
        a->actionInterface()->doAction(QAccessibleActionInterface::pressAction());
        QCOMPARE(m_dock.opened, 3);
        setWaiting(0);
        click();
        QCOMPARE(m_dock.notifications, 1);
        QCOMPARE(spoken(rest(), QAccessible::Description), u"Opens Notifications"_s);
        QMetaObject::invokeMethod(face(), "activatePrimary");
        QCOMPARE(m_dock.notifications, 2);
        QCOMPARE(m_dock.opened, 3);
        setWaiting(-1);   // "Decisions unavailable": Decisions itself says why
        click();
        QCOMPARE(m_dock.opened, 4);
        QCOMPARE(m_dock.notifications, 2);
        QVERIFY(!m_pill->cardShown());   // the timer never opens by itself
    }
    void the_side_dock_says_it_too() {
        setWaiting(3);
        face()->setProperty("vertical", true);
        QTest::qWait(30);
        QQuickItem *glyph = find(face(), u"pillSideGlyph"_s);
        QVERIFY(glyph && glyph->isVisible());
        QCOMPARE(spoken(glyph), u"3 decisions waiting"_s);
        m_dock.opened = 0;
        QMetaObject::invokeMethod(face(), "activatePrimary");
        QCOMPARE(m_dock.opened, 1);
        const QPointF mid = glyph->mapToScene(QPointF(glyph->width() / 2, glyph->height() / 2));
        QTest::mouseClick(m_view.get(), Qt::LeftButton, Qt::NoModifier, mid.toPoint());  // a click on the side dock
        QTRY_COMPARE_WITH_TIMEOUT(m_dock.opened, 2, 1000);
        face()->setProperty("vertical", false);
    }
    void a_locked_screen_tells_nothing() {
        setWaiting(3);
        m_store.setLocked(true);
        QTRY_VERIFY_WITH_TIMEOUT(m_pill->locked(), 3000);
        QTest::qWait(30);
        QCOMPARE(text(), u"Locked"_s);
        QCOMPARE(spoken(rest()), u"Locked"_s);
        QCOMPARE(spoken(rest(), QAccessible::Description), QString());
        QCOMPARE(m_pill->property("restText").toString(), u"Locked"_s);
        m_dock.opened = 0;
        click();
        QMetaObject::invokeMethod(face(), "activatePrimary");
        QCOMPARE(m_dock.opened, 0);
        m_store.setLocked(false);
        QTRY_VERIFY_WITH_TIMEOUT(!m_pill->locked(), 3000);
    }
    void the_pills_menu_opens_the_timer() {
        m_store.setLocked(false);
        QTRY_VERIFY_WITH_TIMEOUT(!m_pill->locked(), 3000);
        QTemporaryDir tmp;
        DockController::Options o;
        o.configPath = tmp.path() + u"/dock.json"_s;
        o.modePath = tmp.path() + u"/desktop.json"_s;
        o.appDirs = {QStringLiteral(TAOS_DOCK_FIXTURES "/applications")};
        o.watch = false;
        o.engine = u"sway"_s;
        o.swaySocket = tmp.path() + u"/none"_s;
        DockController dock(o);
        QStringList run;
        dock.setLauncherForTests([&](const QString &p, const QStringList &a) { run << (QStringList{p} + a).join(u' '); });
        dock.attachPill(m_pill.get());
        int row = -1;
        for (int i = 0; i < dock.model()->rowCount(); ++i)
            if (dock.model()->items()[i].itemId == u"pill"_s) row = i;
        QVERIFY(row >= 0);
        dock.openMenu(row, 0, 0);
        int at = -1;
        const QVariantList rows = dock.menuRows();
        for (int i = 0; i < rows.size(); ++i) if (rows[i].toMap().value(u"text"_s) == u"Start a timer"_s) at = i;
        QVERIFY(at >= 0);
        dock.invokeMenu(at);
        QVERIFY(m_pill->cardShown());
        m_pill->setOpen(false);
        dock.openNotificationsApp();
        QCOMPARE(run.size(), 1);
        QVERIFY2(run.first().contains(u"notifications"_s), qPrintable(run.first()));
    }
    void the_dock_opens_the_decisions_app() {
        QTemporaryDir tmp;
        DockController::Options o;
        o.configPath = tmp.path() + u"/dock.json"_s;
        o.modePath = tmp.path() + u"/desktop.json"_s;
        o.appDirs = {QStringLiteral(TAOS_DOCK_FIXTURES "/applications")};
        o.watch = false;
        o.engine = u"sway"_s;
        o.swaySocket = tmp.path() + u"/none"_s;
        DockController dock(o);
        QStringList run;
        dock.setLauncherForTests([&](const QString &p, const QStringList &a) { run << (QStringList{p} + a).join(u' '); });
        QVERIFY(QMetaObject::invokeMethod(&dock, "openDecisionsApp"));
        QCOMPARE(run.size(), 1);
        QVERIFY2(run.first().contains(u"decisions"_s), qPrintable(run.first()));
    }
};

QTEST_MAIN(DockPillWaitingTest)
#include "test_dockpillwaiting.moc"
