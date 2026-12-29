// SPDX-License-Identifier: AGPL-3.0-or-later
// The network menu keeps no Wi-Fi password: not after Join, Escape, closing the menu, choosing something else or
// folding the hidden-network fields. NetworkManager and BlueZ are scripted ones on a private bus.
#include <QQuickItem>
#include <QQuickView>
#include <QtQml>
#include <QAccessible>
#include <QtTest>

#include "bluezclient.h"
#include "fakebluez.h"
#include "fakenm.h"
#include "menuhost.h"
#include "network.h"
#include "nmclient.h"
#include "theme.h"
#include "thememanager.h"

static const QString PW = QStringLiteral("hunter2-secret-pw");

class TestNetMenu : public QObject {
    Q_OBJECT
    PrivateBus bus;
    QDBusConnection fakeBus{QStringLiteral("none")};
    std::unique_ptr<FakeNm> nm;
    std::unique_ptr<NmClient> nmc;
    std::unique_ptr<BluezClient> bzc;
    std::unique_ptr<MenuHost> host;
    std::unique_ptr<Network> network;
    std::unique_ptr<QQuickView> view;
    Theme theme;

    static void collect(QQuickItem *i, const std::function<bool(QQuickItem *)> &pred, QList<QQuickItem *> &out) {
        if (pred(i)) out << i;
        for (QQuickItem *c : i->childItems()) collect(c, pred, out);
    }
    QList<QQuickItem *> fields() {  // the pill fields, in the order they are on screen
        QList<QQuickItem *> out;
        collect(view->rootObject(), [](QQuickItem *i) { return i->property("secret").isValid() && i->property("placeholder").isValid(); }, out);
        return out;
    }
    QQuickItem *field(const QString &placeholder) {
        for (QQuickItem *f : fields())
            if (f->property("placeholder").toString().startsWith(placeholder)) return f;
        return nullptr;
    }
    static QString text(QQuickItem *f) { return f->property("text").toString(); }
    // Asks for Neighbour's password and types one.
    QQuickItem *ask() {
        nmc->connectTo(QStringLiteral("Neighbour"));
        QQuickItem *f = nullptr;
        if (!QTest::qWaitFor([&] { f = field(QStringLiteral("Password for Neighbour")); return f && f->isVisible(); })) return nullptr;
        QTest::qWait(100);
        f->setProperty("text", PW);
        QMetaObject::invokeMethod(f, "focusInput");
        return f;
    }
    // Opens the fields of a hidden network and types both.
    QQuickItem *askHidden() {
        QList<QQuickItem *> rows;
        collect(view->rootObject(), [](QQuickItem *i) { return i->property("accessibleName").toString() == QStringLiteral("Join a hidden network"); }, rows);
        if (rows.size() != 1) return nullptr;
        rows.first()->setProperty("expanded", true);
        QQuickItem *f = field(QStringLiteral("Password, if"));
        if (!f) return nullptr;
        field(QStringLiteral("Network name"))->setProperty("text", QStringLiteral("Attic"));
        f->setProperty("text", PW);
        QMetaObject::invokeMethod(f, "focusInput");
        return f;
    }

    // Shows an error in the menu and returns the note's close button.
    QQuickItem *failedJoin() {
        nm->denyAdd = true;
        const QString ap = nm->addAp(QStringLiteral("Cafe"), 40, false);
        nm->emitSignal(WIFIDEV, WL, "AccessPointAdded", {opath(ap)});
        if (!QTest::qWaitFor([&] { for (const WifiEntry &e : nmc->networks()->rows()) if (e.ssid == "Cafe") return true; return false; })) return nullptr;
        nmc->connectTo(QStringLiteral("Cafe"));
        QList<QQuickItem *> out;
        if (!QTest::qWaitFor([&] {
                out.clear();
                collect(view->rootObject(), [](QQuickItem *i) { return i->objectName() == "errorNoteDismiss" && i->isVisible(); }, out);
                return out.size() == 1;
            })) return nullptr;
        QTest::qWait(150);
        return out.first();
    }
private slots:
    void initTestCase() {
        QVERIFY2(bus.start(), "dbus-daemon");
        ThemeManager::Options o;
        o.reduceMotion = false;  // the menu stays while it fades out
        static ThemeManager themes(&theme, o);
        QString err;
        QVERIFY2(themes.start(&err), qPrintable(err));
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Theme", &theme);
    }
    void init() {
        static int n = 0;
        ++n;
        fakeBus = bus.connect(QStringLiteral("fake%1").arg(n));
        nm.reset(new FakeNm(fakeBus));
        nm->addWifi(30);
        nm->addAp(QStringLiteral("Neighbour"), 55, true);
        QVERIFY(fakeBus.registerService(NM));
        const QDBusConnection client = bus.connect(QStringLiteral("client%1").arg(n));
        nmc.reset(new NmClient(client));
        bzc.reset(new BluezClient(client));
        host.reset(new MenuHost(nmc.get(), bzc.get(), nullptr));
        network.reset(new Network);
        network->attachNm(nmc.get());
        nmc->start();
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Network", network.get());
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Wifi", nmc.get());
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Bluetooth", bzc.get());
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "MenuHost", host.get());
        view.reset(new QQuickView);
        view->setResizeMode(QQuickView::SizeRootObjectToView);
        view->resize(1000, 800);
        view->setSource(QUrl::fromLocalFile(QStringLiteral(TAOS_BAR_QML_DIR "/NetMenu.qml")));
        QCOMPARE(view->status(), QQuickView::Ready);
        view->show();
        QTRY_VERIFY(!nmc->networks()->rows().isEmpty());
        QTest::qWait(150);
    }
    void cleanup() {
        view.reset();
        host.reset();
        network.reset();
        bzc.reset();
        nmc.reset();
        fakeBus.unregisterService(NM);
        nm.reset();
    }

    // The error note can be dismissed with the keyboard (its button) and by clicking the note itself.
    void error_note_has_a_keyboard_reachable_dismiss_button() {
        QQuickItem *close = failedJoin();
        QVERIFY(close);
        QVERIFY(close->activeFocusOnTab());
        QAccessibleInterface *a = QAccessible::queryAccessibleInterface(close);
        QVERIFY(a);
        QCOMPARE(a->role(), QAccessible::Button);
        QCOMPARE(a->text(QAccessible::Name), QStringLiteral("Dismiss"));
        close->forceActiveFocus(Qt::TabFocusReason);
        QTRY_VERIFY(close->hasActiveFocus());
        QTest::keyClick(view.get(), Qt::Key_Return);
        QTRY_VERIFY(nmc->errorText().isEmpty());
        QTRY_VERIFY(!close->isVisible());
        // The keyboard is still in the menu.
        QVERIFY(view->activeFocusItem() && view->activeFocusItem()->isVisible());
    }
    void clicking_the_error_note_still_dismisses_it() {
        QQuickItem *close = failedJoin();
        QVERIFY(close);
        const QPointF onText = close->parentItem()->mapToScene(QPointF(14, close->parentItem()->height() / 2));
        QTest::mouseClick(view.get(), Qt::LeftButton, {}, onText.toPoint());
        QTRY_VERIFY(nmc->errorText().isEmpty());
    }
    void join_takes_the_password() {
        QQuickItem *f = ask();
        QVERIFY(f);
        QVERIFY(QMetaObject::invokeMethod(f, "send"));
        QCOMPARE(text(f), QString());
        QTRY_COMPARE(nm->lastAdd.value("802-11-wireless-security").value("psk").toString(), PW);
    }
    void escape_drops_it() {
        QQuickItem *f = ask();
        QVERIFY(f);
        QTest::keyClick(view.get(), Qt::Key_Escape);
        QCOMPARE(text(f), QString());
    }
    void closing_the_menu_drops_it() {
        QQuickItem *f = ask();
        QVERIFY(f);
        QVERIFY(QMetaObject::invokeMethod(view->rootObject(), "beginClose"));
        QCOMPARE(text(f), QString());
    }
    void choosing_no_network_drops_it() {
        QQuickItem *f = ask();
        QVERIFY(f);
        nmc->cancelPassword();  // what a click elsewhere in the menu does
        QCOMPARE(text(f), QString());
    }
    void hidden_network_join_takes_the_password() {
        QQuickItem *f = askHidden();
        QVERIFY(f);
        QVERIFY(QMetaObject::invokeMethod(f, "send"));
        QCOMPARE(text(f), QString());
    }
    void hidden_network_escape_drops_it() {
        QQuickItem *f = askHidden();
        QVERIFY(f);
        QTest::keyClick(view.get(), Qt::Key_Escape);
        QCOMPARE(text(f), QString());
    }
    void folding_the_hidden_network_drops_it() {
        QQuickItem *f = askHidden();
        QVERIFY(f);
        QList<QQuickItem *> rows;
        collect(view->rootObject(), [](QQuickItem *i) { return i->property("accessibleName").toString() == QStringLiteral("Join a hidden network"); }, rows);
        rows.first()->setProperty("expanded", false);
        QCOMPARE(text(f), QString());
    }
    void closing_the_menu_drops_the_hidden_password() {
        QQuickItem *f = askHidden();
        QVERIFY(f);
        QVERIFY(QMetaObject::invokeMethod(view->rootObject(), "beginClose"));
        QCOMPARE(text(f), QString());
    }
    // The owner's words: a person never sees anything about who runs a connection.
    static QStringList words(QQuickItem *root) {
        QList<QQuickItem *> out;
        collect(root, [](QQuickItem *i) { return i->isVisible(); }, out);
        QStringList t;
        for (QQuickItem *i : out)
            for (const char *p : {"text", "title", "subtitle"})
                if (const QString s = i->property(p).toString(); !s.isEmpty()) t << s;
        return t;
    }
    void nothingSaysWhoRunsAConnection_data() {
        QTest::addColumn<uint>("wifi");
        QTest::addColumn<uint>("cable");
        QTest::addColumn<bool>("carrier");
        QTest::newRow("cable run elsewhere, plugged in") << 30u << 10u << true;
        QTest::newRow("cable run elsewhere, unplugged") << 30u << 10u << false;
        QTest::newRow("wifi run elsewhere") << 10u << 100u << true;
        QTest::newRow("both run elsewhere") << 10u << 10u << true;
    }
    void nothingSaysWhoRunsAConnection() {
        QFETCH(uint, wifi);
        QFETCH(uint, cable);
        QFETCH(bool, carrier);
        nm->setProp(WIFIDEV, DEV, "State", wifi);
        const QString eth = nm->addEthernet(cable, carrier, 1000, QStringLiteral("enp6s0"));
        nm->emitSignal(ROOT, NM, "DeviceAdded", {opath(eth)});
        QTRY_VERIFY(nmc->ethernetPresent());
        QTest::qWait(200);
        const QStringList shown = words(view->rootObject());
        QVERIFY2(!shown.isEmpty(), "nothing rendered");
        for (const QString &s : shown)
            QVERIFY2(!s.contains(QStringLiteral("manag"), Qt::CaseInsensitive) && !s.contains(QStringLiteral("another program"), Qt::CaseInsensitive)
                     && !s.contains(QStringLiteral("permission"), Qt::CaseInsensitive), qPrintable(s));
    }
    // The bar has one network icon: the Bluetooth page is one named, keyboard-reachable row away, and back again.
    void bluetooth_is_its_own_page_with_its_switch() {
        const auto one = [this](const QString &name) -> QQuickItem * {
            QList<QQuickItem *> out;
            collect(view->rootObject(), [&](QQuickItem *i) { return i->objectName() == name && i->isVisible(); }, out);
            return out.isEmpty() ? nullptr : out.first();
        };
        const auto press = [this](QQuickItem *i) {
            i->forceActiveFocus(Qt::TabFocusReason);
            QTest::keyClick(view.get(), Qt::Key_Return);
        };
        QDBusConnection bzBus = bus.connect(QStringLiteral("bz"));   // each fake owns "/" on its connection
        FakeBluez bz(bzBus);
        QVERIFY(bzBus.registerService(QStringLiteral("org.bluez")));
        bzc->start();
        QTRY_VERIFY(one(QStringLiteral("pageSwitch-wifi")));
        QVERIFY(!one(QStringLiteral("pageSwitch-bluetooth")));
        QTRY_VERIFY(one(QStringLiteral("bluetoothPage")));
        QCOMPARE(QAccessible::queryAccessibleInterface(one(QStringLiteral("bluetoothPage")))->role(), QAccessible::Button);
        press(one(QStringLiteral("bluetoothPage")));
        QTRY_VERIFY(one(QStringLiteral("pageSwitch-bluetooth")));
        QVERIFY(!one(QStringLiteral("pageSwitch-wifi")));
        QQuickItem *back = one(QStringLiteral("panelBack"));
        QVERIFY(back);
        press(back);
        QTRY_VERIFY(one(QStringLiteral("pageSwitch-wifi")));
        bzBus.unregisterService(QStringLiteral("org.bluez"));
    }
    // One row and one switch per cable port, also for a port NetworkManager does not run.
    void every_port_has_a_row_and_a_working_switch_data() {
        QTest::addColumn<uint>("state");
        QTest::newRow("run by NetworkManager") << 100u;
        QTest::newRow("run elsewhere") << 10u;
    }
    void every_port_has_a_row_and_a_working_switch() {
        QFETCH(uint, state);
        nmc->setPortRunner([](const QString &, bool, std::function<void(bool)> done) { done(true); });
        for (const QString &iface : {QStringLiteral("enp6s0"), QStringLiteral("eno2")}) {
            const QString p = nm->addEthernet(state, true, 1000, iface);
            nm->emitSignal(ROOT, NM, "DeviceAdded", {opath(p)});
        }
        QList<QQuickItem *> switches, rows;
        QVERIFY(QTest::qWaitFor([&] {
            switches.clear();
            collect(view->rootObject(), [](QQuickItem *i) { return i->objectName().startsWith("portSwitch-") && i->isVisible(); }, switches);
            return switches.size() == 2;
        }));
        collect(view->rootObject(), [](QQuickItem *i) { return i->objectName().startsWith("portRow-"); }, rows);
        QCOMPARE(rows.size(), 2);
        for (QQuickItem *sw : switches) {
            QVERIFY(sw->isEnabled());
            QVERIFY(sw->activeFocusOnTab());
            QCOMPARE(QAccessible::queryAccessibleInterface(sw)->role(), QAccessible::CheckBox);
        }
        for (QQuickItem *r : rows) QVERIFY(r->activeFocusOnTab());
    }
};

QTEST_MAIN(TestNetMenu)
#include "test_netmenu.moc"
