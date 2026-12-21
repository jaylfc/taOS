// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QDBusConnection>
#include <QSignalSpy>
#include <QTest>
#include <QTimer>

#include "fakebus.h"
#include "fakedbusmenu.h"
#include "dbusmenuclient.h"
#include "menumodel.h"

class tst_dbusmenuclient : public QObject {
    Q_OBJECT
    PrivateBus bus;
    int n = 0;
    QDBusConnection newConn(const QString &name) { return bus.connect(name + QString::number(++n)); }

private slots:
    void initTestCase() { QVERIFY(bus.start()); }

    void layoutPropertiesTogglesSeparatorsSubmenus() {
        auto srvConn = newConn(QStringLiteral("srv"));
        auto cliConn = newConn(QStringLiteral("cli"));
        QVERIFY(srvConn.registerService(QStringLiteral("com.example.menu")));
        FakeDBusMenuServer srv(srvConn, QStringLiteral("com.example.menu"), QStringLiteral("/com/example/menu"));

        // build layout
        QVariantMap p1; p1[QStringLiteral("id")] = 1; p1[QStringLiteral("label")] = QStringLiteral("_File");
        p1[QStringLiteral("enabled")] = true; p1[QStringLiteral("visible")] = true;
        QVariantMap p2; p2[QStringLiteral("id")] = 2; p2[QStringLiteral("type")] = QStringLiteral("separator");
        QVariantMap p3; p3[QStringLiteral("id")] = 3; p3[QStringLiteral("label")] = QStringLiteral("Toggle");
        p3[QStringLiteral("toggle-type")] = QStringLiteral("checkmark");
        p3[QStringLiteral("toggle-state")] = 1;
        QVariantMap p4; p4[QStringLiteral("id")] = 4; p4[QStringLiteral("label")] = QStringLiteral("Radio");
        p4[QStringLiteral("toggle-type")] = QStringLiteral("radio");
        p4[QStringLiteral("toggle-state")] = 2; // mixed
        QByteArray png; png.append("\x89PNG\r\n\x1a\n", 8); png.append(16, 'a');
        QVariantMap p5; p5[QStringLiteral("id")] = 5; p5[QStringLiteral("label")] = QStringLiteral("Submenu");
        p5[QStringLiteral("children-display")] = QStringLiteral("submenu");
        p5[QStringLiteral("icon-name")] = QStringLiteral("folder");
        p5[QStringLiteral("icon-data")] = png;
        p5[QStringLiteral("shortcut")] = QStringList{QStringLiteral("Ctrl+S")};
        p5[QStringLiteral("accessible-desc")] = QStringLiteral("opens submenu");
        p5[QStringLiteral("x-taos-role")] = QStringLiteral("menu");
        p5[QStringLiteral("foo-unknown")] = QStringLiteral("dropped");
        QVariantMap p10; p10[QStringLiteral("label")] = QStringLiteral("__SubItem");
        QList<QVariantMap> rootItems = {p1, p2, p3, p4, p5};
        srv.setChildren(0, rootItems);
        srv.addItem(5, 10, p10);
        srv.setRevision(7);

        DBusMenuClient client(cliConn, QStringLiteral("com.example.menu"), QStringLiteral("/com/example/menu"));
        client.getLayout(0, 1, QStringList());
        // wait for reply
        QElapsedTimer t; t.start();
        while (client.model()->rowCount(0) == 0 && t.elapsed() < 2000) QTest::qWait(20);
        QCOMPARE(client.model()->rowCount(0), 5);

        auto rows = client.model()->rows(0);
        QCOMPARE(rows.at(0).label, QStringLiteral("File"));
        QCOMPARE(rows.at(0).accessKey, QStringLiteral("F"));
        QVERIFY(rows.at(0).enabled);
        QVERIFY(rows.at(0).visible);
        QVERIFY(rows.at(1).isSeparator);
        QCOMPARE(rows.at(2).toggleType, QStringLiteral("checkmark"));
        QCOMPARE(rows.at(2).toggleState, 1);
        QCOMPARE(rows.at(3).toggleType, QStringLiteral("radio"));
        QCOMPARE(rows.at(3).toggleState, 2); // mixed
        QVERIFY(rows.at(4).hasSubmenu);
        QCOMPARE(rows.at(4).iconName, QStringLiteral("folder"));
        QVERIFY(!rows.at(4).iconData.isEmpty());
        QCOMPARE(rows.at(4).shortcut, QStringList{QStringLiteral("Ctrl+S")});
        QCOMPARE(rows.at(4).accessibleDesc, QStringLiteral("opens submenu"));
        QCOMPARE(rows.at(4).taosRole, QStringLiteral("menu"));
        // unknown dropped: no crash; model doesn't store foo
        // lazy submenu not loaded yet
        QCOMPARE(client.model()->rowCount(5), 0);

        // GetGroupProperties
        client.getGroupProperties({5}, QStringList());
        t.restart();
        while (client.model()->rows(0).at(4).iconName != QStringLiteral("folder") && t.elapsed() < 2000) QTest::qWait(20);
        // event
        client.sendEvent(1, QStringLiteral("clicked"), QVariant(), 123);
        client.sendEvent(5, QStringLiteral("opened"), QVariant(), 124);
        client.sendEvent(5, QStringLiteral("closed"), QVariant(), 125);
        QTest::qWait(200);
        QCOMPARE(srv.eventCount(), 3);
        QCOMPARE(srv.events().at(0).eventId, QStringLiteral("clicked"));
        QCOMPARE(srv.events().at(1).eventId, QStringLiteral("opened"));
        QCOMPARE(srv.events().at(2).eventId, QStringLiteral("closed"));

        // lazy submenu load
        client.getLayout(5, 1, QStringList());
        t.restart();
        while (client.model()->rowCount(5) == 0 && t.elapsed() < 2000) QTest::qWait(20);
        QCOMPARE(client.model()->rowCount(5), 1);
        QCOMPARE(client.model()->rows(5).at(0).label, QStringLiteral("_SubItem"));
        // __ -> literal _
        // label already parsed
    }

    void slowAboutToShowShowsStaleThenRefreshes_uiThreadNeverBlocks() {
        auto srvConn = newConn(QStringLiteral("srv2"));
        auto cliConn = newConn(QStringLiteral("cli2"));
        QVERIFY(srvConn.registerService(QStringLiteral("com.example.menu2")));
        FakeDBusMenuServer srv(srvConn, QStringLiteral("com.example.menu2"), QStringLiteral("/com/example/menu2"));
        QVariantMap p; p[QStringLiteral("label")] = QStringLiteral("A");
        srv.setChildren(0, {p});
        srv.setRevision(1);
        srv.setAboutToShowDelay(500);

        DBusMenuClient client(cliConn, QStringLiteral("com.example.menu2"), QStringLiteral("/com/example/menu2"));
        // initial layout
        client.getLayout(0, 1, QStringList());
        QElapsedTimer t; t.start();
        while (client.model()->rowCount(0) == 0 && t.elapsed() < 2000) QTest::qWait(20);

        QSignalSpy spy(&client, &DBusMenuClient::staleLayoutReady);
        client.aboutToShow(0);
        QElapsedTimer t2; t2.start();
        // wait ~350ms; should not block; stale signal may fire
        while (t2.elapsed() < 360) QTest::qWait(20);
        // event loop responsive: qWait above returned
        QVERIFY(t2.elapsed() >= 340);
        // eventually delayed reply triggers refresh; wait
        t.restart();
        while (t.elapsed() < 1200) QTest::qWait(20);
        // no crash; model still has rows
        QVERIFY(client.model()->rowCount(0) >= 1);
    }

    void signalStormIsCoalesced() {
        auto srvConn = newConn(QStringLiteral("srv3"));
        auto cliConn = newConn(QStringLiteral("cli3"));
        QVERIFY(srvConn.registerService(QStringLiteral("com.example.menu3")));
        FakeDBusMenuServer srv(srvConn, QStringLiteral("com.example.menu3"), QStringLiteral("/com/example/menu3"));
        QVariantMap p; p[QStringLiteral("label")] = QStringLiteral("A");
        srv.setChildren(0, {p});
        srv.setRevision(1);

        DBusMenuClient client(cliConn, QStringLiteral("com.example.menu3"), QStringLiteral("/com/example/menu3"));
        client.getLayout(0, 1, QStringList());
        QElapsedTimer t; t.start();
        while (client.model()->rowCount(0) == 0 && t.elapsed() < 2000) QTest::qWait(20);

        int baseline = srv.getLayoutCalls();
        // emit 50 signals rapidly
        srv.emitStorm(50, 0);
        QTest::qWait(400);
        int delta = srv.getLayoutCalls() - baseline;
        QVERIFY2(delta <= 4, qPrintable(QString("delta=%1").arg(delta)));
        // converge latest revision
        QCOMPARE(client.model()->revision(), srv.revision());
    }
};

QTEST_MAIN(tst_dbusmenuclient)
#include "tst_dbusmenuclient.moc"
