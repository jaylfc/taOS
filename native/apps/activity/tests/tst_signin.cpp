// SPDX-License-Identifier: AGPL-3.0-or-later
// Activity's own sign-in form holds nothing of the last person, like the shared one.
#include <QDir>
#include <QQmlComponent>
#include <QQmlEngine>
#include <QQuickItem>
#include <QQuickWindow>
#include <QtTest>

#include "fakeact.h"
#include "taosqt/appcontext.h"
#include "taosqt/qmlregister.h"
#include "taosqt/session.h"

using namespace Qt::StringLiterals;

class TstSignIn : public QObject
{
    Q_OBJECT

    static QQuickItem *button(QQuickItem *root)
    {
        if (root->property("text").toString() == u"Sign in"_s && root->property("prominent").isValid())
            return root;
        for (QQuickItem *c : root->childItems())
            if (QQuickItem *r = button(c))
                return r;
        return nullptr;
    }

    static QQuickItem *field(QQuickItem *root, const QString &placeholder)
    {
        if (root->property("placeholderText").toString() == placeholder)
            return root;
        for (QQuickItem *c : root->childItems())
            if (QQuickItem *r = field(c, placeholder))
                return r;
        return nullptr;
    }

    static bool says(QQuickItem *root, const QString &part)
    {
        if (root->isVisible() && root->property("text").toString().contains(part))
            return true;
        for (QQuickItem *c : root->childItems())
            if (says(c, part))
                return true;
        return false;
    }

private Q_SLOTS:
    void the_password_goes_with_the_attempt_and_both_go_with_the_session()
    {
        FakeAct fake;
        QVERIFY(fake.ok());
        Taos::ClientOptions o;
        o.baseUrl = fake.url();
        Taos::Session session(o);
        Taos::setDefaultClient(session.client());
        Taos::registerQmlTypes();
        Taos::AppContext context(&session, u"my.taos.dashboard"_s);
        qmlRegisterSingletonInstance("Taos", 1, 0, "Taos", &context);
        QQmlEngine engine;
        engine.addImportPath(u"qrc:/taos/qml"_s);
        QQmlComponent c(&engine);
        c.setData("import QtQuick\nimport \".\"\nWindow { width: 390; height: 700; visible: true; SignIn { anchors.fill: parent } }\n",
                  QUrl::fromLocalFile(QDir(u"" ACTIVITY_QML_DIR ""_s).filePath(u"probe.qml"_s)));
        std::unique_ptr<QObject> root(c.create());
        QVERIFY2(root, qPrintable(c.errorString()));
        auto *window = qobject_cast<QQuickWindow *>(root.get());
        QQuickItem *user = field(window->contentItem(), u"Username"_s);
        QQuickItem *pass = field(window->contentItem(), u"Password"_s);
        QVERIFY(user && pass);
        window->requestActivate();
        QQuickItem *go = button(window->contentItem());
        QVERIFY(go);
        const auto click = [&] { QTest::mouseClick(window, Qt::LeftButton, {}, go->mapToScene(QPointF(go->width() / 2, go->height() / 2)).toPoint()); };
        QVERIFY(QTest::qWaitForWindowExposed(window));
        // one person on this taOS needs no name, and the form says so
        QVERIFY(says(window->contentItem(), u"the password is enough"_s));
        pass->setProperty("text", FAKE_PASSWORD_TEXT);
        QTRY_VERIFY(go->isEnabled());
        QTest::qWait(100);
        click();
        QCOMPARE(pass->property("text").toString(), QString());
        QTRY_COMPARE_WITH_TIMEOUT(session.state(), Taos::Session::SignedIn, 15000);
        session.signOut();
        QTest::qWait(400); // the sign-out is answered before the next sign-in
        // the button, refused: the password goes with the attempt, the name stays
        user->setProperty("text", u"alex"_s);
        pass->setProperty("text", u"not-the-password"_s);
        QTRY_VERIFY(go->isEnabled());
        QTest::qWait(100);
        click();
        QCOMPARE(pass->property("text").toString(), QString());
        QTRY_VERIFY_WITH_TIMEOUT(!session.errorText().isEmpty(), 15000);
        QCOMPARE(user->property("text").toString(), u"alex"_s);
        user->setProperty("text", u"alex"_s);
        pass->setProperty("text", FAKE_PASSWORD_TEXT);
        pass->forceActiveFocus(Qt::TabFocusReason);
        QTest::keyClick(window, Qt::Key_Return);
        QCOMPARE(pass->property("text").toString(), QString());
        QTRY_COMPARE_WITH_TIMEOUT(session.state(), Taos::Session::SignedIn, 15000);
        session.signOut();
        QCOMPARE(user->property("text").toString(), QString());
        QCOMPARE(pass->property("text").toString(), QString());
    }
};

QTEST_MAIN(TstSignIn)
#include "tst_signin.moc"
