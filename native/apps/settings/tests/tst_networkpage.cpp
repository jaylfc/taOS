// SPDX-License-Identifier: AGPL-3.0-or-later
// Settings > Network keeps no Wi-Fi password: it leaves the field on Join, Cancel, Escape, leaving the page and hiding
// the window. NetworkManager is a scripted one on a private bus.
#include <QQmlComponent>
#include <QQmlEngine>
#include <QQuickWindow>

#include "apphost.h"
#include "fakebluez.h"
#include "fakenm.h"
#include "rig.h"
#include "taosqt/qmlregister.h"

using namespace Qt::StringLiterals;

class TstNetworkPage : public QObject
{
    Q_OBJECT
    const QString m_password = u"hunter2-secret-pw"_s;
    PrivateBus m_bus;
    QDBusConnection m_fakeBus{u"none"_s};
    std::unique_ptr<FakeNm> m_nm;
    std::unique_ptr<Rig> m_rig;
    std::unique_ptr<Taos::Session> m_session;
    std::unique_ptr<Taos::AppContext> m_context;
    std::unique_ptr<QQmlEngine> m_engine;
    std::unique_ptr<QObject> m_root;
    QQuickWindow *m_win = nullptr;
    int m_n = 0;

    QQuickItem *item(const std::function<bool(QQuickItem *)> &pred) { return findItem(m_win->contentItem(), pred); }
    QQuickItem *pass()
    {
        return item([](QQuickItem *i) { return i->property("echoMode").toInt() == 2 && i->property("placeholderText").isValid() && i->isVisible(); });
    }
    void press(const QString &label)
    {
        QQuickItem *b = item([&](QQuickItem *i) {
            return i->isVisible() && i->property("text").toString() == label && i->metaObject()->indexOfSignal("clicked()") >= 0
                   && i->parentItem() == pass()->parentItem();
        });
        QVERIFY2(b, qPrintable(label));
        QVERIFY(QMetaObject::invokeMethod(b, "clicked"));
    }
    QQuickItem *ask()
    {
        QVariant wifi = m_rig->ctx->property("wifi");
        if (!waitFor([&] { return item([](QQuickItem *i) { return i->property("ssid").toString() == u"Neighbour"_s; }) != nullptr; }, 5000))
            return nullptr;
        QMetaObject::invokeMethod(wifi.value<QObject *>(), "connectTo", Q_ARG(QString, u"Neighbour"_s));
        if (!waitFor([&] { return pass() != nullptr; }, 5000))
            return nullptr;
        QTest::qWait(100);
        pass()->setProperty("text", m_password);
        return pass();
    }

private Q_SLOTS:
    void initTestCase()
    {
        QVERIFY2(m_bus.start(), "dbus-daemon");
        Taos::registerQmlTypes();
    }
    void init()
    {
        ++m_n;
        m_fakeBus = m_bus.connect(u"nm%1"_s.arg(m_n));
        m_nm = std::make_unique<FakeNm>(m_fakeBus);
        m_nm->addWifi(30);
        m_nm->addAp(u"Neighbour"_s, 55, true);
        QVERIFY(m_fakeBus.registerService(NM));
        m_rig = std::make_unique<Rig>(u"owner.json"_s, true, m_bus.address());
        m_session = std::make_unique<Taos::Session>(Taos::ClientOptions());
        m_context = std::make_unique<Taos::AppContext>(m_session.get(), u"my.taos.settings"_s);
        m_context->setStyle(m_rig->ctx->style());
        m_engine = std::make_unique<QQmlEngine>();
        m_context->setEngine(m_engine.get());
        qmlRegisterSingletonInstance("Taos.Settings", 1, 0, "Settings", m_rig->ctx);
        qmlRegisterSingletonInstance("Taos", 1, 0, "Taos", m_context.get());
        m_engine->addImportPath(u"qrc:/taos/qml"_s);
        QQmlComponent c(m_engine.get());
        c.setData("import QtQuick\nimport \".\"\nWindow { width: 800; height: 700; visible: true\n"
                  "    NetworkPage { objectName: \"page\"; anchors.fill: parent } }\n", QUrl(u"qrc:/my.taos.settings/probe.qml"_s));
        m_root.reset(c.create());
        QVERIFY2(m_root, qPrintable(c.errorString()));
        m_win = qobject_cast<QQuickWindow *>(m_root.get());
        QVERIFY(m_win);
    }
    void cleanup()
    {
        m_root.reset();
        m_engine.reset();
        m_context.reset();
        m_session.reset();
        m_rig.reset();
        m_fakeBus.unregisterService(NM);
        m_nm.reset();
    }

    void join_takes_the_password_data()
    {
        QTest::addColumn<QString>("how");
        QTest::newRow("button") << u"Join"_s;
        QTest::newRow("return") << u""_s;
    }
    void join_takes_the_password()
    {
        QFETCH(QString, how);
        QQuickItem *f = ask();
        QVERIFY(f);
        if (how.isEmpty())
            QVERIFY(QMetaObject::invokeMethod(f, "accepted"));
        else
            press(how);
        QCOMPARE(f->property("text").toString(), QString());
        QTRY_COMPARE(m_nm->lastAdd.value(u"802-11-wireless-security"_s).value(u"psk"_s).toString(), m_password);
    }
    void cancel_drops_it()
    {
        QQuickItem *f = ask();
        QVERIFY(f);
        press(u"Cancel"_s);
        QCOMPARE(f->property("text").toString(), QString());
    }
    void escape_drops_it()
    {
        QQuickItem *f = ask();
        QVERIFY(f);
        f->forceActiveFocus();
        QTest::keyClick(m_win, Qt::Key_Escape);
        QCOMPARE(f->property("text").toString(), QString());
        QTRY_VERIFY(!f->isVisible());
    }
    void leaving_the_page_drops_it()
    {
        QQuickItem *f = ask();
        QVERIFY(f);
        m_root->findChild<QQuickItem *>(u"page"_s)->setVisible(false);
        QCOMPARE(f->property("text").toString(), QString());
    }
    void hiding_the_window_drops_it()
    {
        QQuickItem *f = ask();
        QVERIFY(f);
        m_win->hide();
        QTRY_COMPARE(f->property("text").toString(), QString());
    }
    // One switch per cable port, also for a port NetworkManager does not run.
    // Desktop width: a network row is 48 high, and the Wi-Fi group must hold all of it.
    void the_wifi_group_is_as_high_as_its_rows()
    {
        m_win->resize(800, 800);
        const auto neighbour = [](QQuickItem *i) { return i->property("ssid").toString() == u"Neighbour"_s; };
        QVERIFY(waitFor([&] { return item(neighbour) != nullptr; }, 5000));
        QTest::qWait(200);
        QQuickItem *net = item(neighbour);
        for (QQuickItem *child : net->childItems())
            if (child->isVisible())
                QVERIFY2(child->y() + child->height() <= net->height(), qPrintable(u"a row of %1 in %2"_s.arg(child->height()).arg(net->height())));
        QQuickItem *box = net->parentItem()->parentItem();
        QVERIFY(net->mapToItem(box, QPointF(0, net->height())).y() <= box->height());
    }

    // BlueZ says no: the switch goes on showing what is true.
    void a_refused_bluetooth_change_is_not_shown()
    {
        QDBusConnection conn = m_bus.connect(u"bz%1"_s.arg(m_n));
        FakeBluez bz(conn);
        bz.methods[u"Properties.Set"_s] = [&bz](const QDBusMessage &m) { bz.error(m, u"org.bluez.Error.NotAuthorized"_s); };
        QVERIFY(conn.registerService(BZ));
        const auto bluetooth = [](QQuickItem *i) { return i->isVisible() && i->property("label").toString() == u"Bluetooth"_s
                                                          && i->property("checked").isValid(); };
        QVERIFY(waitFor([&] { return item(bluetooth) != nullptr && item(bluetooth)->property("checked").toBool(); }, 5000));
        QQuickItem *sw = item(bluetooth);
        QTest::qWait(200);
        QTest::mouseClick(m_win, Qt::LeftButton, {}, sw->mapToScene(QPointF(sw->width() / 2, sw->height() / 2)).toPoint());
        QVERIFY(waitFor([&] { return bz.called(u"Properties.Set"_s); }, 5000));
        QTest::qWait(500);
        QCOMPARE(item(bluetooth)->property("checked").toBool(), true);
        conn.unregisterService(BZ);
    }

    void an_accepted_bluetooth_change_is_shown()
    {
        QDBusConnection conn = m_bus.connect(u"bzok%1"_s.arg(m_n));
        FakeBluez bz(conn);
        QVERIFY(conn.registerService(BZ));
        const auto bluetooth = [](QQuickItem *i) { return i->isVisible() && i->property("label").toString() == u"Bluetooth"_s
                                                          && i->property("checked").isValid(); };
        QVERIFY(waitFor([&] { return item(bluetooth) != nullptr && item(bluetooth)->property("checked").toBool(); }, 5000));
        QQuickItem *sw = item(bluetooth);
        QTest::qWait(200);
        QTest::mouseClick(m_win, Qt::LeftButton, {}, sw->mapToScene(QPointF(sw->width() / 2, sw->height() / 2)).toPoint());
        QVERIFY(waitFor([&] { return !item(bluetooth)->property("checked").toBool(); }, 5000));
        conn.unregisterService(BZ);
    }

    // A row for each port says how the cable is: the separate connection row is only for what no row says.
    void the_connection_is_said_once()
    {
        const QString p = m_nm->addEthernet(100u, true, 1000, u"enp6s0"_s);
        m_nm->emitSignal(ROOT, NM, "DeviceAdded", {opath(p)});
        const auto status = [](QQuickItem *i) { return i->isVisible() && i->property("settingId").toString() == u"network.status"_s
                                                       && i->property("title").toString() == u"Connection"_s; };
        QVERIFY(waitFor([&] { return item([](QQuickItem *i) { return i->objectName() == u"portSwitch-enp6s0"_s; }) != nullptr; }, 5000));
        QVERIFY(waitFor([&] { return item(status) == nullptr; }, 5000));
    }
    void no_connection_at_all_is_still_said()
    {
        const auto says = [](QQuickItem *i) { return i->isVisible() && i->property("settingId").toString() == u"network.status"_s
                                                     && i->property("description").toString() == u"Not connected"_s; };
        QVERIFY(waitFor([&] { return item(says) != nullptr; }, 5000));
    }
    // The second line says the state, not the name again; a screen reader still gets the name.
    void a_network_row_does_not_repeat_its_name()
    {
        const auto neighbour = [](QQuickItem *i) { return i->property("ssid").toString() == u"Neighbour"_s; };
        QVERIFY(waitFor([&] { return item(neighbour) != nullptr; }, 5000));
        QQuickItem *net = item(neighbour);
        QStringList texts;
        std::function<void(QQuickItem *)> walk = [&](QQuickItem *i) {
            if (i->inherits("QQuickText") && i->isVisible())
                texts << i->property("text").toString();
            for (QQuickItem *c : i->childItems())
                walk(c);
        };
        walk(net);
        QCOMPARE(texts.filter(u"Neighbour"_s).size(), 1);
        QVERIFY2(texts.contains(u"Signal fair, secured"_s), qPrintable(texts.join(u" | "_s)));
    }

    void every_cable_port_has_a_working_switch()
    {
        for (const auto &[state, iface] : {std::pair<uint, QString>{100u, u"enp6s0"_s}, std::pair<uint, QString>{10u, u"eno2"_s}}) {
            const QString p = m_nm->addEthernet(state, true, 1000, iface);
            m_nm->emitSignal(ROOT, NM, "DeviceAdded", {opath(p)});
        }
        for (const QString &name : {u"portSwitch-enp6s0"_s, u"portSwitch-eno2"_s}) {
            QQuickItem *sw = nullptr;
            QVERIFY2(waitFor([&] { sw = item([&](QQuickItem *i) { return i->objectName() == name; }); return sw && sw->isVisible(); }, 5000),
                     qPrintable(name));
            QVERIFY(sw->isEnabled());
        }
    }

    // ---- the on-screen keyboard makes the window lower (1104 -> 788 on the phone) ------------------

    void phone_widths()
    {
        QTest::addColumn<int>("width");
        QTest::newRow("540") << 540;
        QTest::newRow("393") << 393;
    }
    /// Twenty-one networks in a phone window, so that the page is clearly higher than it whatever the font;
    /// scrolled as asked. The Flickable, or null.
    QQuickItem *phonePage(int width, bool atEnd)
    {
        for (int i = 0; i < 20; ++i)
            m_nm->emitSignal(WIFIDEV, WL, "AccessPointAdded", {opath(m_nm->addAp(u"Net %1"_s.arg(i), i == 0 ? 95 : 60, true))});
        m_win->resize(width, 1104);
        QQuickItem *fl = item([](QQuickItem *i) { return i->inherits("QQuickFlickable"); });
        const auto range = [&] { return fl->property("contentHeight").toDouble() - fl->height(); };
        if (!fl || !waitFor([&] { return item([](QQuickItem *i) { return i->property("ssid").toString() == u"Net 19"_s; }) != nullptr && range() > 0; }, 5000))
            return nullptr;
        QTest::qWait(200);
        fl->setProperty("contentY", atEnd ? range() : 0.0);
        return fl;
    }
    bool inWindow(QQuickItem *i) const
    {
        const double top = i->mapToScene(QPointF(0, 0)).y();
        return top >= 0 && top + i->height() <= m_win->height();
    }

    void the_password_stays_above_the_keyboard_data() { phone_widths(); }
    void the_password_stays_above_the_keyboard()
    {
        QFETCH(int, width);
        QQuickItem *fl = phonePage(width, true);
        QVERIFY(fl);
        QQuickItem *f = ask(); // Neighbour: the weakest, so the last one of the list
        QVERIFY(f);
        fl->setProperty("contentY", fl->property("contentHeight").toDouble() - fl->height());
        f->forceActiveFocus();
        QTest::qWait(100);
        QVERIFY2(inWindow(f), "not even without the keyboard");
        QVERIFY2(f->mapToScene(QPointF(0, f->height())).y() > 788, "the keyboard would not cover it: this proves nothing");
        m_win->resize(width, 788);
        QTRY_VERIFY2(inWindow(f), qPrintable(QString::number(f->mapToScene(QPointF(0, 0)).y())));
        QVERIFY(f->hasActiveFocus());
        m_win->resize(width, 1104);
        QTest::qWait(200);
        const double y = fl->property("contentY").toDouble();
        QVERIFY(y >= 0 && y <= fl->property("contentHeight").toDouble() - fl->height() + 1);
    }
    void a_field_that_is_in_sight_does_not_move_the_page_data() { phone_widths(); }
    void a_field_that_is_in_sight_does_not_move_the_page()
    {
        QFETCH(int, width);
        QQuickItem *fl = phonePage(width, false);
        QVERIFY(fl);
        QMetaObject::invokeMethod(m_rig->ctx->property("wifi").value<QObject *>(), "connectTo", Q_ARG(QString, u"Net 0"_s));
        QVERIFY(waitFor([&] { return pass() != nullptr; }, 5000)); // the strongest: the first one of the list
        pass()->forceActiveFocus();
        QTest::qWait(200);
        const double before = fl->property("contentY").toDouble();
        QVERIFY2(pass()->mapToScene(QPointF(0, pass()->height())).y() < 740, "not near the top");
        m_win->resize(width, 788);
        QTest::qWait(300);
        QCOMPARE(fl->property("contentY").toDouble(), before);
    }
    void a_pairing_question_comes_into_sight_data() { phone_widths(); }
    void a_pairing_question_comes_into_sight()
    {
        QFETCH(int, width);
        QDBusConnection conn = m_bus.connect(u"bzask%1"_s.arg(m_n));
        FakeBluez bz(conn);
        bz.addDevice("01", "Headphones", false, false);
        const QString device = HCI + u"/dev_01"_s;
        QVERIFY(conn.registerService(BZ));
        QQuickItem *fl = phonePage(width, false);
        QVERIFY(fl);
        QObject *bt = m_rig->ctx->property("bluetooth").value<QObject *>();
        QVERIFY(bt);
        QVERIFY(waitFor([&] { return bt->property("powered").toBool(); }, 5000));
        const double before = fl->property("contentY").toDouble();
        QVERIFY(waitFor([&] {
            if (bt->property("requestKind").toInt() == 0)
                QMetaObject::invokeMethod(bt, "pair", Q_ARG(QString, device));
            return bt->property("requestKind").toInt() != 0;
        }, 5000));
        const auto yes = [](QQuickItem *i) { return i->isVisible() && i->property("text").toString() == u"Pair"_s
                                                    && i->property("variant").toString() == u"primary"_s; };
        QTRY_VERIFY(item(yes) && inWindow(item(yes)));
        QVERIFY2(fl->property("contentY").toDouble() > before, "it was in sight already: this proves nothing");
        conn.unregisterService(BZ);
    }
};

int main(int argc, char *argv[])
{
    QGuiApplication app(argc, argv);
    TstNetworkPage t;
    return QTest::qExec(&t, argc, argv);
}

#include "tst_networkpage.moc"
