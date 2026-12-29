// SPDX-License-Identifier: AGPL-3.0-or-later
// The bar's Window menu without a compositor: where it stands beside an app's own menus, what is greyed, and that
// nothing acts while locked, without the right, or for another window. The compositor side: the KWin test
// native/kwin/tests/bar-menus/test_window_menu_kwin.py.
#include <QtTest>
#include "appmenu/windowactions.h"
#include "appmenu_rig.h"

class FakeActions : public WindowActions {
public:
    QString watched;
    bool granted = true;
    WindowState now{true, true, true, true, true, false, {"d1"}};
    QStringList asked;
    void watch(const QString &uuid) override { watched = uuid; }
    std::optional<WindowState> state(const QString &uuid) const override {
        if (!granted || uuid.isEmpty() || uuid != watched) return std::nullopt;
        return now;
    }
    QList<ScreenChoice> screens() const override { return {{"DP-1", "Left"}, {"DP-2", "Right"}}; }
    bool note(const QString &what) { asked << what; return true; }
    bool close(const QString &u) override { return note("close " + u); }
    bool minimise(const QString &u) override { return note("minimise " + u); }
    bool setMaximised(const QString &u, bool on) override { return note(QString("maximise %1 %2").arg(u).arg(on)); }
    bool moveToDesktop(const QString &u, const QString &d) override { return note("desktop " + u + " " + d); }
    bool moveToScreen(const QString &u, const QString &s) override { return note("screen " + u + " " + s); }
};

class TestWindowMenu : public QObject {
    Q_OBJECT
    std::unique_ptr<Rig> r;
    std::unique_ptr<FakeActions> actions;

    void show(const char *appId, qint64 pid = 4242) {
        QJsonArray windows{QJsonObject::fromVariantMap(win("a", appId, pid, true))};
        QJsonArray spaces{QJsonObject{{"id", "d1"}, {"name", "Desktop 1"}},
                          QJsonObject{{"id", "d2"}, {"name", "Desktop 2"}}};
        r->state = QJsonDocument(QJsonObject{{"windows", windows}, {"spaces", spaces}}).toJson();
        r->bridge->emitSignal("/org/taos/KWinBridge", "org.taos.KWinBridge", "Changed", {});
    }
    QVariantMap row(int menu, const QString &id) {
        for (const QVariant &v : r->menu->rows(menu)) {
            const QVariantMap m = v.toMap();
            if (m.value("id").toString() == id) return m;
            for (const QVariant &s : m.value("rows").toList())
                if (s.toMap().value("id").toString() == id) return s.toMap();
        }
        return {};
    }
    QStringList texts(int menu) {
        QStringList out;
        for (const QVariant &v : r->menu->rows(menu))
            if (!v.toMap().value("separator").toBool()) out << v.toMap().value("text").toString();
        return out;
    }
    bool press(const QString &id) { return r->menu->press(r->menu->serial(), id); }
    const QStringList kOwn{"Minimise", "Full Size", "Move to Desktop", "Move to Screen", "Close Window"};

private slots:
    void init() {
        r = std::make_unique<Rig>();
        QVERIFY(r->start());
        actions = std::make_unique<FakeActions>();
        r->menu->setWindowActions(actions.get());
    }
    void cleanup() { r.reset(); }

    void everyWindowGetsAWindowMenu() {
        show("org.example.Writer");
        QTRY_COMPARE(r->menu->titles(), QStringList({"Window"}));
        QCOMPARE(actions->watched, QStringLiteral("a"));
        QCOMPARE(texts(0), kOwn);
        QVERIFY(press("win.minimise"));
        QVERIFY(press("win.maximise"));
        QVERIFY(press("win.desktop:d2"));
        QVERIFY(press("win.screen:DP-2"));
        QVERIFY(press("win.close"));
        QCOMPARE(actions->asked, QStringList({"minimise a", "maximise a 1", "desktop a d2", "screen a DP-2", "close a"}));
        QCOMPARE(row(0, "win.desktop:d1").value("checked").toBool(), true);
        QCOMPARE(row(0, "win.desktop:d2").value("checked").toBool(), false);
        QCOMPARE(r->verbs.size(), 0);
    }
    void whatIsNotAllowedIsGreyedAndRefused() {
        actions->now = {false, false, false, false, false, false, {}};
        show("org.example.Writer");
        QTRY_COMPARE(r->menu->titles(), QStringList({"Window"}));
        for (const char *id : {"win.minimise", "win.maximise", "win.desktops", "win.screens", "win.close"}) {
            QVERIFY2(!row(0, id).isEmpty(), id);
            QVERIFY2(!row(0, id).value("enabled").toBool(), id);
            QVERIFY2(!row(0, id).value("reason").toString().isEmpty(), id);
        }
        for (const char *id : {"win.minimise", "win.maximise", "win.desktop:d2", "win.screen:DP-2", "win.close"})
            QVERIFY2(!press(id), id);
        QCOMPARE(actions->asked, QStringList());
    }
    void aChangeOfTheWindowRedrawsTheRows() {
        show("org.example.Writer");
        QTRY_COMPARE(r->menu->titles(), QStringList({"Window"}));
        const int before = r->menu->revision();
        actions->now.maximised = true;
        emit actions->changed();
        QVERIFY(r->menu->revision() > before);
        QVERIFY(row(0, "win.maximise").value("checked").toBool());
        QVERIFY(press("win.maximise"));
        QCOMPARE(actions->asked, QStringList({"maximise a 0"}));
    }
    void withoutTheRightThereIsNoWindowMenu() {
        actions->granted = false;
        show("org.example.Writer");
        QTRY_COMPARE(r->menu->appName(), QStringLiteral("Writer"));
        QTest::qWait(200);
        QCOMPARE(r->menu->titles(), QStringList());
        QVERIFY(!press("win.close"));
        QCOMPARE(actions->asked, QStringList());
    }
    void nothingActsWhileLocked() {
        show("org.example.Writer");
        QTRY_COMPARE(r->menu->titles(), QStringList({"Window"}));
        const int before = r->menu->serial();
        r->locked = true;
        QVERIFY(!r->menu->press(before, "win.close"));  // the lock came before the bar heard of it
        r->menu->update();
        QCOMPARE(r->menu->titles(), QStringList());
        QCOMPARE(actions->watched, QString());
        QVERIFY(!r->menu->press(before, "win.close"));
        QVERIFY(!press("win.close"));
        QCOMPARE(actions->asked, QStringList());
    }
    void aPressDrawnForAGoneWindowDoesNothing() {
        show("org.example.Writer");
        QTRY_COMPARE(r->menu->titles(), QStringList({"Window"}));
        const int drawn = r->menu->serial();
        r->menu->setOpen(true);
        r->show({win("b", "org.example.paint", 4243, false)});
        QTRY_VERIFY(r->menu->serial() != drawn);
        QVERIFY(!r->menu->press(drawn, "win.close"));
        QCOMPARE(actions->asked, QStringList());
    }
    void itStandsBeforeHelp() {
        const qint64 pid = QCoreApplication::applicationPid();
        auto app = r->app({"File", "Help"});
        show("org.example.Writer", pid);
        QTRY_COMPARE(r->menu->titles(), QStringList({"File", "Window", "Help"}));
        QCOMPARE(texts(1), kOwn);
        QCOMPARE(texts(2), QStringList({"Help one"}));
    }
    void anAppsOwnWindowMenuKeepsItsRows() {
        auto app = r->app({"Window", "Help"});
        show("org.example.Writer", QCoreApplication::applicationPid());
        QTRY_COMPARE(r->menu->titles(), QStringList({"Window", "Help"}));
        QTRY_COMPARE(texts(0), QStringList({"Window one"}) + kOwn);
        QVERIFY(press("m:101"));
        QTRY_COMPARE(app->eventCount(), 1);
    }
    void aTaosAppsWindowRowsAreNotShownTwice() {
        auto app = r->app({"File", "Window"});
        show("my.taos.notes", QCoreApplication::applicationPid());
        QTRY_COMPARE(r->menu->titles(), QStringList({"File", "Window"}));
        QCOMPARE(texts(1), kOwn);
    }
};
QTEST_GUILESS_MAIN(TestWindowMenu)
#include "test_windowmenu.moc"
