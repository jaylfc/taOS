// SPDX-License-Identifier: AGPL-3.0-or-later
// Settings > Controller holds no password: it leaves the field as it is sent, and nothing typed stays behind a
// switch, an ended session or leaving the page. A refused switch keeps the address and the username.
#include <QQmlComponent>
#include <QQmlEngine>
#include <QQuickWindow>

#include "apphost.h"
#include "rig.h"
#include "taosqt/qmlregister.h"

using namespace Qt::StringLiterals;
using namespace TaosSettings;

class TstControllerPage : public QObject
{
    Q_OBJECT
    const QString m_password = u"hunter2-secret-pw"_s;
    std::unique_ptr<FakeHost> m_fake;
    std::unique_ptr<Rig> m_rig;
    std::unique_ptr<Taos::Session> m_session;
    std::unique_ptr<Taos::AppContext> m_context;
    std::unique_ptr<QQmlEngine> m_engine;
    std::unique_ptr<QObject> m_root;
    QObject *m_page = nullptr;

    QQuickItem *field(const std::function<bool(QQuickItem *)> &pred)
    {
        return findItem(qobject_cast<QQuickWindow *>(m_root.get())->contentItem(), pred);
    }
    static QString text(QQuickItem *i) { return i->property("text").toString(); }
    QQuickItem *address() { return field([](QQuickItem *i) { return i->property("placeholderText").toString().startsWith(u"http"_s); }); }
    QQuickItem *user() { return field([](QQuickItem *i) { return i->property("placeholderText").toString().startsWith(u"Username"_s); }); }
    QQuickItem *pass() { return field([](QQuickItem *i) { return i->property("echoMode").toInt() == 2 && i->property("placeholderText").isValid(); }); }
    void fill(const QString &password)
    {
        address()->setProperty("text", m_fake->url().toString());
        user()->setProperty("text", u"alex"_s);
        pass()->setProperty("text", password);
    }
    void press() { QVERIFY(QMetaObject::invokeMethod(m_page, "doSwitch")); }
    bool waitState(Taos::Session::State s) { return waitFor([&] { return m_session->state() == s; }, 15000); }

private Q_SLOTS:
    void initTestCase() { Taos::registerQmlTypes(); }
    void init()
    {
        m_fake = std::make_unique<FakeHost>();
        QVERIFY(m_fake->ok());
        m_rig = std::make_unique<Rig>();
        Taos::ClientOptions o;
        o.baseUrl = m_fake->url();
        m_session = std::make_unique<Taos::Session>(o);
        Taos::setDefaultClient(m_session->client());
        m_context = std::make_unique<Taos::AppContext>(m_session.get(), u"my.taos.settings"_s);
        m_context->setStyle(m_rig->ctx->style());
        m_engine = std::make_unique<QQmlEngine>();
        m_context->setEngine(m_engine.get());
        qmlRegisterSingletonInstance("Taos.Settings", 1, 0, "Settings", m_rig->ctx);
        qmlRegisterSingletonInstance("Taos", 1, 0, "Taos", m_context.get());
        m_engine->addImportPath(u"qrc:/taos/qml"_s);
        QQmlComponent c(m_engine.get());
        c.setData("import QtQuick\nimport \".\"\nWindow { width: 800; height: 700; visible: true\n"
                  "    ControllerPage { objectName: \"page\"; anchors.fill: parent } }\n", QUrl(u"qrc:/my.taos.settings/probe.qml"_s));
        m_root.reset(c.create());
        QVERIFY2(m_root, qPrintable(c.errorString()));
        m_page = m_root->findChild<QObject *>(u"page"_s);
        QVERIFY(m_page && address() && user() && pass());
    }
    void cleanup()
    {
        m_root.reset();
        m_engine.reset();
        m_context.reset();
        m_session.reset();
        m_rig.reset();
        m_fake.reset();
    }

    void a_refused_switch_drops_the_password_and_keeps_the_rest()
    {
        fill(u"not-the-password"_s);
        press();
        QCOMPARE(text(pass()), QString()); // gone as it is sent
        QVERIFY(waitFor([&] { return !m_page->property("error").toString().isEmpty(); }, 15000));
        QCOMPARE(text(pass()), QString());
        QCOMPARE(text(user()), u"alex"_s);
        QCOMPARE(text(address()), m_fake->url().toString());
        QVERIFY(!m_page->property("password").isValid()); // no second copy on the page
    }
    void a_switch_leaves_no_name_and_no_password()
    {
        fill(m_password);
        press();
        QCOMPARE(text(pass()), QString());
        QVERIFY(waitState(Taos::Session::SignedIn));
        QCOMPARE(text(user()), QString());
        QCOMPARE(text(pass()), QString());
    }
    void a_session_that_expires_empties_name_and_password()
    {
        fill(m_password);
        press();
        QVERIFY(waitState(Taos::Session::SignedIn));
        fill(u"typed-and-left"_s);
        m_fake->config({{u"expire"_s, true}});
        m_session->client()->http(u"GET"_s, u"/api/notifications"_s);
        QVERIFY(waitState(Taos::Session::SignedOut));
        QCOMPARE(text(user()), QString());
        QCOMPARE(text(pass()), QString());
    }
    void leaving_the_page_drops_a_typed_password()
    {
        fill(u"half-typ"_s);
        m_page->setProperty("visible", false);
        QCOMPARE(text(pass()), QString());
    }
};

QTEST_MAIN(TstControllerPage)
#include "tst_controllerpage.moc"
