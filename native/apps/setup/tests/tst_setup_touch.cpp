// SPDX-License-Identifier: AGPL-3.0-or-later
// taOS Setup: every pressable must have a 44 px touch reach in a phone window (../../tests/touchwalk.h).
// Like tst_setup, the pages are driven through the wizard's own properties; no controller is reached.
#include <QQmlApplicationEngine>
#include <QtQml/qqml.h>

#include "taosqt/appcontext.h"
#include "taosqt/qmlregister.h"
#include "taosqt/session.h"
#include "touchwalk.h"

using namespace Qt::StringLiterals;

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

class TstSetupTouch : public QObject
{
    Q_OBJECT
    std::unique_ptr<Taos::Session> m_session;
    std::unique_ptr<Taos::AppContext> m_context;
    std::unique_ptr<QQmlApplicationEngine> m_engine;
    QQuickWindow *m_win = nullptr;

    void open()
    {
        m_engine = std::make_unique<QQmlApplicationEngine>();
        m_context->setEngine(m_engine.get());
        m_engine->addImportPath(u"qrc:/taos/qml"_s);
        m_engine->load(QUrl(u"qrc:/my.taos.setup/Main.qml"_s));
        QVERIFY(!m_engine->rootObjects().isEmpty());
        m_win = qobject_cast<QQuickWindow *>(m_engine->rootObjects().first());
        QVERIFY(m_win);
        m_win->show();
        QVERIFY(QTest::qWaitForWindowExposed(m_win));
        touch::toPhone(m_win);
    }

private Q_SLOTS:
    void initTestCase()
    {
        m_session = std::make_unique<Taos::Session>(Taos::ClientOptions());
        Taos::registerQmlTypes();
        m_context = std::make_unique<Taos::AppContext>(m_session.get(), u"my.taos.setup"_s);
        g_context = m_context.get();
        registerContext();
        open();
        const QString error = touch::controls(m_engine.get());
        QVERIFY2(error.isEmpty(), qPrintable(error));
    }
    void cleanupTestCase() { m_engine.reset(); }

    void pages_data()
    {
        QTest::addColumn<QVariantMap>("state");
        const auto page = [](const char *name, const QVariantMap &state) { QTest::newRow(name) << state; };
        page("welcome", {{u"page"_s, u"welcome"_s}});
        page("role", {{u"page"_s, u"role"_s}});
        page("account", {{u"role"_s, u"controller"_s}, {u"page"_s, u"account"_s}});
        page("join", {{u"role"_s, u"join"_s}, {u"page"_s, u"join"_s}});
        page("pairing", {{u"role"_s, u"join"_s}, {u"pairingCode"_s, u"ABCD2345"_s}, {u"pairingStatus"_s, u"awaiting_approval"_s},
                         {u"workerUrl"_s, u"http://192.0.2.1"_s}, {u"page"_s, u"join"_s}});
        page("paired", {{u"role"_s, u"join"_s}, {u"pairingCode"_s, u"ABCD2345"_s}, {u"pairingStatus"_s, u"paired"_s},
                        {u"page"_s, u"join"_s}});
        page("done", {{u"page"_s, u"done"_s}});
    }
    void pages()
    {
        QFETCH(QVariantMap, state);
        open();
        for (const char *key : {"role", "pairingCode", "pairingStatus", "workerUrl", "page"})
            if (state.contains(QString::fromLatin1(key)))
                QVERIFY(m_win->setProperty(key, state.value(QString::fromLatin1(key))));
        QTest::qWait(600);
        TOUCH_PAGE(m_win, "setup", QString::fromLatin1(QTest::currentDataTag()));
    }
};

TOUCH_MAIN(TstSetupTouch)
#include "tst_setup_touch.moc"
