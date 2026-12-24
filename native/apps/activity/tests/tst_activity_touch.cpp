// SPDX-License-Identifier: AGPL-3.0-or-later
// Activity: every pressable must have a 44 px touch reach in a phone window (../../tests/touchwalk.h).
// Loaded from the QML sources with the same context activity-shots builds.
#include <QDir>
#include <QQmlApplicationEngine>
#include <QtQml/qqml.h>

#include "engine.h"
#include "fakeact.h"
#include "glass.h"
#include "taosqt/appcontext.h"
#include "taosqt/qmlregister.h"
#include "taosqt/session.h"
#include "theme.h"
#include "thememanager.h"
#include "touchwalk.h"
#include "types.h"

using namespace Qt::StringLiterals;
using Taos::Activity::ActivityEngine;

namespace {
// a fresh engine per page: a singleton instance may belong to one engine only, a factory serves them all
Taos::AppContext *g_context = nullptr;
void registerContext()
{
    qmlRegisterSingletonType<Taos::AppContext>("Taos", 1, 0, "Taos", [](QQmlEngine *, QJSEngine *) -> QObject * {
        QQmlEngine::setObjectOwnership(g_context, QQmlEngine::CppOwnership);
        return g_context;
    });
}
} // namespace

class TstActivityTouch : public QObject
{
    Q_OBJECT
    std::unique_ptr<FakeAct> m_fake;
    std::unique_ptr<Taos::Session> m_session;
    std::unique_ptr<Taos::AppContext> m_context;
    std::unique_ptr<Theme> m_theme;
    std::unique_ptr<ThemeManager> m_themes;
    std::unique_ptr<Style> m_style;
    std::unique_ptr<QQmlApplicationEngine> m_engine;
    QQuickWindow *m_win = nullptr;
    ActivityEngine *m_activity = nullptr;

    void open()
    {
        m_engine = std::make_unique<QQmlApplicationEngine>();
        m_context->setEngine(m_engine.get());
        m_engine->addImportPath(u"qrc:/taos/qml"_s);
        m_engine->load(QUrl::fromLocalFile(QDir(u"" ACTIVITY_QML_DIR ""_s).filePath(u"Main.qml"_s)));
        QVERIFY(!m_engine->rootObjects().isEmpty());
        m_win = qobject_cast<QQuickWindow *>(m_engine->rootObjects().first());
        QVERIFY(m_win);
        m_win->show();
        QVERIFY(QTest::qWaitForWindowExposed(m_win));
        touch::toPhone(m_win);
        m_activity = m_win->findChild<ActivityEngine *>(u"engine"_s);
        QVERIFY(m_activity);
    }
    void loaded()
    {
        QTRY_COMPARE_WITH_TIMEOUT(int(m_activity->phase()), int(ActivityEngine::Ready), 15000);
        QTest::qWait(1500);
    }

private Q_SLOTS:
    void initTestCase()
    {
        m_fake = std::make_unique<FakeAct>();
        QVERIFY(m_fake->ok());
        m_session = std::make_unique<Taos::Session>(actOptions(m_fake->url()));
        Taos::setDefaultClient(m_session->client());
        Taos::registerQmlTypes();
        Taos::Activity::registerTypes();
        m_context = std::make_unique<Taos::AppContext>(m_session.get(), u"my.taos.dashboard"_s);
        m_theme = std::make_unique<Theme>();
        ThemeManager::Options options;
        options.pinnedTheme = u"graphite"_s;
        options.pinnedVariant = u"dark"_s;
        options.reduceMotion = true;
        m_themes = std::make_unique<ThemeManager>(m_theme.get(), options);
        QString err;
        m_themes->start(&err);
        m_style = std::make_unique<Style>(m_theme.get());
        m_context->setStyle(m_style.get());
        g_context = m_context.get();
        registerContext();
        m_session->signIn(u"alex"_s, u"hunter2-secret-pw"_s);
        QTRY_COMPARE_WITH_TIMEOUT(m_session->state(), Taos::Session::SignedIn, 15000);
        open();
        const QString error = touch::controls(m_engine.get());
        QVERIFY2(error.isEmpty(), qPrintable(error));
    }
    void cleanupTestCase() { m_engine.reset(); }

    void main_page()
    {
        open();
        loaded();
        TOUCH_PAGE(m_win, "activity", u"main"_s);
    }
    void sub_pages_data()
    {
        QTest::addColumn<QByteArray>("method");
        QTest::newRow("processes") << QByteArray("showProcesses");
        QTest::newRow("model-activity") << QByteArray("showModelActivity");
    }
    void sub_pages()
    {
        QFETCH(QByteArray, method);
        open();
        loaded();
        QVERIFY(QMetaObject::invokeMethod(m_win, method.constData()));
        QTest::qWait(800);
        TOUCH_PAGE(m_win, "activity", QString::fromLatin1(QTest::currentDataTag()));
    }
    void restart_confirm()
    {
        open();
        loaded();
        m_activity->askRestart();
        QTest::qWait(700);
        TOUCH_PAGE(m_win, "activity", u"restart-confirm"_s);
        m_activity->dismissRestart();
    }
    // last: it ends the session
    void signed_out()
    {
        open();
        m_session->signOut();
        QTRY_COMPARE_WITH_TIMEOUT(m_session->state(), Taos::Session::SignedOut, 15000);
        QTest::qWait(400);
        TOUCH_PAGE(m_win, "activity", u"sign-in"_s);
    }
};

TOUCH_MAIN(TstActivityTouch)
#include "tst_activity_touch.moc"
