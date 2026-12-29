// SPDX-License-Identifier: AGPL-3.0-or-later
// taOStask: every pressable must have a 44 px touch reach in a phone window (../../tests/touchwalk.h).
#include "apphost.h"
#include "taskengine.h"
#include "touchwalk.h"
#ifdef TAOSQT_WITH_STYLE
#include "glass.h"
#include "theme.h"
#include "thememanager.h"
#endif

using namespace Qt::StringLiterals;
using namespace Taos::TaskApp;

class TstTaskTouch : public QObject
{
    Q_OBJECT
    std::unique_ptr<Taos::Session> m_session;
    std::unique_ptr<Taos::AppContext> m_ctx;
    std::unique_ptr<QQmlEngine> m_engine;
    std::unique_ptr<QObject> m_root;
    QQuickWindow *m_win = nullptr;
    TaskEngine *m_tasks = nullptr;
#ifdef TAOSQT_WITH_STYLE
    std::unique_ptr<Theme> m_theme;
    std::unique_ptr<ThemeManager> m_themes;
    std::unique_ptr<Style> m_style;
#endif

    void unload()
    {
        m_root.reset();
        m_engine.reset();
        m_ctx.reset();
        g_currentContext = nullptr;
    }
    void open(const QString &sample = u"swap"_s, qreal at = 14.0)
    {
        unload();
        m_ctx = std::make_unique<Taos::AppContext>(m_session.get(), u"my.taos.task"_s);
        QQmlEngine::setObjectOwnership(m_ctx.get(), QQmlEngine::CppOwnership);
#ifdef TAOSQT_WITH_STYLE
        m_ctx->setStyle(m_style.get());
#endif
        g_currentContext = m_ctx.get();
        m_engine = std::make_unique<QQmlEngine>();
        m_ctx->setEngine(m_engine.get());
        m_engine->addImportPath(u"qrc:/taos/qml"_s);
        QQmlComponent comp(m_engine.get(), QUrl(u"qrc:/my.taos.task/Main.qml"_s));
        m_root.reset(comp.create());
        QVERIFY2(m_root, qPrintable(comp.errorString()));
        m_win = qobject_cast<QQuickWindow *>(m_root.get());
        QVERIFY(m_win);
        m_win->show();
        QVERIFY(QTest::qWaitForWindowExposed(m_win));
        touch::toPhone(m_win);
        m_tasks = m_win->findChild<TaskEngine *>(u"engine"_s);
        QVERIFY(m_tasks);
        m_tasks->loadSampleAt(sample, at);
        QTest::qWait(400);
    }
    void section(const char *id)
    {
        m_win->setProperty("currentSection", QString::fromLatin1(id));
        QTest::qWait(400);
    }
    QQuickItem *phoneLayout()
    {
        return findItem(m_win->contentItem(), [](QQuickItem *i) { return isType(i, "PhoneLayout"); });
    }

private Q_SLOTS:
    void initTestCase()
    {
        Taos::ClientOptions opts;
        opts.baseUrl = QUrl(u"http://127.0.0.1:1"_s);
        m_session = std::make_unique<Taos::Session>(opts);
        Taos::setDefaultClient(m_session->client());
        Taos::registerQmlTypes();
        qmlRegisterSingletonType<Taos::AppContext>("Taos", 1, 0, "Taos", [](QQmlEngine *, QJSEngine *) -> QObject * {
            return g_currentContext;
        });
#ifdef TAOSQT_WITH_STYLE
        m_theme = std::make_unique<Theme>();
        ThemeManager::Options topts;
        topts.pinnedVariant = u"dark"_s;
        topts.reduceMotion = true;
        m_themes = std::make_unique<ThemeManager>(m_theme.get(), topts);
        m_style = std::make_unique<Style>(m_theme.get());
        QString err;
        m_themes->start(&err);
#endif
        open();
        const QString error = touch::controls(m_engine.get());
        QVERIFY2(error.isEmpty(), qPrintable(error));
    }
    void cleanupTestCase() { unload(); }

    void sections_data()
    {
        QTest::addColumn<QString>("sample");
        QTest::addColumn<QString>("id");
        QTest::newRow("now") << u"swap"_s << u"now"_s;
        QTest::newRow("now-idle") << u"cpu"_s << u"now"_s;
        QTest::newRow("tasks") << u"swap"_s << u"tasks"_s;
        QTest::newRow("placement") << u"swap"_s << u"placement"_s;
        QTest::newRow("settings") << u"swap"_s << u"settings"_s;
    }
    void sections()
    {
        QFETCH(QString, sample);
        QFETCH(QString, id);
        open(sample, sample == u"cpu"_s ? 0.0 : 14.0);
        section(id.toLatin1().constData());
        TOUCH_PAGE(m_win, "taostask", QString::fromLatin1(QTest::currentDataTag()));
    }
    void task_detail()
    {
        open();
        section("tasks");
        m_win->setProperty("selectedJobId", u"job_fox_001"_s);
        QTest::qWait(600);
        TOUCH_SHEET_PAGE(m_win, "taostask", u"task-detail"_s);
    }
    void waiting_sheet()
    {
        open();
        QQuickItem *phone = phoneLayout();
        QVERIFY(phone);
        QVERIFY(phone->setProperty("waitingSheetLane",
                                   QVariantMap{{u"shortName"_s, u"GPU 0"_s},
                                               {u"waiting"_s, QVariantList{QVariantMap{{u"id"_s, u"job_fox_001"_s}, {u"title"_s, u"Waiting job"_s}}}}}));
        QTest::qWait(600);
        TOUCH_SHEET_PAGE(m_win, "taostask", u"waiting-sheet"_s);
    }
};

TOUCH_MAIN(TstTaskTouch)
#include "tst_taostask_touch.moc"
