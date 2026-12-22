// SPDX-License-Identifier: AGPL-3.0-or-later
// The shared sign-in form holds nothing of the last person: the password goes after every attempt, both fields go
// when a session ends for any reason. Driven through the Notifications window and the Store's kind of popover.
#include <QQmlComponent>

#include "apphost.h"

using namespace Qt::StringLiterals;

class TstSignInForm : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    AppHost *m_host = nullptr;
    QQuickWindow *m_window = nullptr;
    const QString m_password = u"hunter2-secret-pw"_s;

    QQuickItem *field(const QString &placeholder)
    {
        return findItem(m_window->contentItem(), [&](QQuickItem *i) { return i->property("placeholderText").toString() == placeholder; });
    }
    QQuickItem *user() { return field(u"Username"_s); }
    QQuickItem *pass() { return field(u"Password"_s); }
    QString text(QQuickItem *i) { return i->property("text").toString(); }
    void fill(const QString &name, const QString &password)
    {
        user()->setProperty("text", name);
        pass()->setProperty("text", password);
    }
    void enter()
    {
        pass()->forceActiveFocus(Qt::TabFocusReason);
        QTest::keyClick(m_window, Qt::Key_Return);
    }
    Taos::Session::State state() { return m_host->session().state(); }
    bool waitState(Taos::Session::State s) { return waitFor([&] { return state() == s; }, 15000); }
    // signed out, the sign-out answered: a sign-in that overtook it would be forgotten with it
    void signOut()
    {
        m_host->session().signOut();
        QTest::qWait(400);
    }

private Q_SLOTS:
    void initTestCase()
    {
        m_fake = new FakeHost;
        QVERIFY(m_fake->ok());
        m_host = new AppHost(m_fake->url(), u"alex"_s, m_password, u"my.taos.notifications"_s);
        QVERIFY(m_host->waitSignedIn());
    }
    void cleanupTestCase()
    {
        delete m_host;
        delete m_fake;
    }
    void init()
    {
        m_fake->config({{u"expire"_s, false}});
        if (state() == Taos::Session::SignedIn)
            signOut();
        m_window = m_host->load(u"qrc:/my.taos.notifications/Main.qml"_s);
        QVERIFY(m_window);
        m_window->requestActivate();
        QVERIFY(waitFor([&] { return user() && pass() && user()->isVisible(); }));
        user()->setProperty("text", QString());
        pass()->setProperty("text", QString());
    }

    void the_form_is_empty_after_signing_in_and_out_with_it()
    {
        fill(u"alex"_s, m_password);
        enter();
        QVERIFY(waitState(Taos::Session::SignedIn));
        QCOMPARE(text(pass()), QString());
        signOut();
        QVERIFY(waitFor([&] { return user()->isVisible(); }));
        QCOMPARE(text(user()), QString());
        QCOMPARE(text(pass()), QString());
    }

    void a_refused_attempt_drops_the_password_and_keeps_the_name()
    {
        user()->setProperty("text", u"alex"_s);
        pass()->forceActiveFocus(Qt::TabFocusReason);
        for (const char c : QByteArray("not-the-password")) // typed, so that there is something to undo
            QTest::keyClick(m_window, c);
        QCOMPARE(text(pass()), u"not-the-password"_s);
        enter();
        QCOMPARE(text(pass()), QString()); // gone as it is sent
        QVERIFY(waitState(Taos::Session::SignedOut));
        QVERIFY(waitFor([&] { return !m_host->session().errorText().isEmpty(); }));
        QCOMPARE(text(pass()), QString());
        QCOMPARE(text(user()), u"alex"_s);
        // and it cannot be brought back with undo
        pass()->forceActiveFocus(Qt::TabFocusReason);
        QTest::keySequence(m_window, QKeySequence::Undo);
        QCOMPARE(text(pass()), QString());
    }

    void the_button_drops_the_password_too()
    {
        fill(u"alex"_s, u"not-the-password"_s);
        QQuickItem *button = findItem(m_window->contentItem(), [](QQuickItem *i) { return i->property("text").toString() == u"Sign in"_s && i->property("variant").isValid(); });
        QVERIFY(button && button->isEnabled());
        QTest::mouseClick(m_window, Qt::LeftButton, {}, button->mapToScene(QPointF(button->width() / 2, button->height() / 2)).toPoint());
        QCOMPARE(text(pass()), QString());
        QVERIFY(waitFor([&] { return !m_host->session().errorText().isEmpty(); }));
        QCOMPARE(text(user()), u"alex"_s);
    }

    void a_session_that_expires_empties_the_form()
    {
        m_host->session().signIn(u"alex"_s, m_password);
        QVERIFY(waitState(Taos::Session::SignedIn));
        fill(u"alex"_s, m_password); // whatever is left in the hidden form
        m_fake->config({{u"expire"_s, true}});
        m_host->session().client()->http(u"GET"_s, u"/api/notifications"_s);
        QVERIFY(waitState(Taos::Session::SignedOut));
        QCOMPARE(text(user()), QString());
        QCOMPARE(text(pass()), QString());
    }

    void signing_in_elsewhere_empties_a_half_filled_form()
    {
        fill(u"alex"_s, u"half-typ"_s);
        m_host->session().signIn(u"alex"_s, m_password); // the desktop's session, not this form
        QVERIFY(waitState(Taos::Session::SignedIn));
        QCOMPARE(text(user()), QString());
        QCOMPARE(text(pass()), QString());
    }

    void the_form_says_the_password_can_be_enough()
    {
        QQuickItem *hint = findItem(m_window->contentItem(), [](QQuickItem *i) { return i->property("text").toString().contains(u"the password is enough"_s); });
        QVERIFY(hint);
        QVERIFY(hint->isVisible());
    }

    void a_password_alone_signs_in_data()
    {
        QTest::addColumn<bool>("button");
        QTest::newRow("button") << true;
        QTest::newRow("return") << false;
    }
    void a_password_alone_signs_in()
    {
        QFETCH(bool, button);
        pass()->setProperty("text", m_password);
        if (button) {
            QQuickItem *go = findItem(m_window->contentItem(), [](QQuickItem *i) { return i->property("text").toString() == u"Sign in"_s && i->property("variant").isValid(); });
            QVERIFY(go && go->isEnabled());
            QTest::mouseClick(m_window, Qt::LeftButton, {}, go->mapToScene(QPointF(go->width() / 2, go->height() / 2)).toPoint());
        } else {
            enter();
        }
        QCOMPARE(text(pass()), QString());
        QVERIFY(waitState(Taos::Session::SignedIn)); // the fake refuses any name but the right one, an empty one too
    }

    void a_closed_popover_forgets_the_password()
    {
        QQmlComponent c(qmlEngine(m_window));
        c.setData("import QtQuick\nimport Taos.Apps 1.0\nSignInPopover { appName: \"probe\" }\n", QUrl());
        std::unique_ptr<QObject> popup(c.createWithInitialProperties({{u"parent"_s, QVariant::fromValue(m_window->contentItem())}}));
        QVERIFY2(popup, qPrintable(c.errorString()));
        QMetaObject::invokeMethod(popup.get(), "open");
        QVERIFY(waitFor([&] { return popup->property("opened").toBool(); }));
        auto *content = popup->property("contentItem").value<QQuickItem *>();
        QQuickItem *secret = findItem(content, [](QQuickItem *i) { return i->property("placeholderText").toString() == u"Password"_s; });
        QVERIFY(secret);
        secret->setProperty("text", m_password);
        QMetaObject::invokeMethod(popup.get(), "close");
        QVERIFY(waitFor([&] { return !popup->property("visible").toBool(); }));
        QCOMPARE(secret->property("text").toString(), QString());
    }
};

QTEST_MAIN(TstSignInForm)
#include "tst_signinform.moc"
