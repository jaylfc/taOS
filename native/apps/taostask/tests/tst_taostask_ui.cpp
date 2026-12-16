// SPDX-License-Identifier: AGPL-3.0-or-later
// UI tests + screenshot generator for taOStask across desktop, phone, compact, and ultrawide layouts.
#include <QDir>
#include <QFile>
#include <QImage>
#include <QRegularExpression>
#include <QQmlComponent>
#include <QQmlEngine>
#include <QQuickItem>
#include <QQuickWindow>
#include <QtTest>

#include "apphost.h"
#include "taskengine.h"
#ifdef TAOSQT_WITH_STYLE
#include "glass.h"
#include "theme.h"
#include "thememanager.h"
#endif

using namespace Qt::StringLiterals;
using namespace Taos::TaskApp;

namespace {
void saveShotIfRequested(QQuickWindow *win, const QString &name)
{
    const QString dirPath = qEnvironmentVariable("TAOSTASK_SHOT_DIR");
    if (dirPath.isEmpty() || !win)
        return;
    QDir().mkpath(dirPath);
    QEvent leave(QEvent::Leave);
    QCoreApplication::sendEvent(win, &leave);
    QCoreApplication::processEvents();
    QTest::qWait(80);
    const QImage img = win->grabWindow();
    const QString variant = qEnvironmentVariable("TAOS_THEME_VARIANT", u"dark"_s);
    const QString out = dirPath + u"/"_s + name + u"_"_s + variant + u".png"_s;
    img.save(out);
}
} // namespace

class TstTaskUi : public QObject
{
    Q_OBJECT
    Taos::Session *m_session = nullptr;
    Taos::AppContext *m_ctx = nullptr;
    QQmlEngine *m_engine = nullptr;
    QObject *m_root = nullptr;
#ifdef TAOSQT_WITH_STYLE
    Theme *m_theme = nullptr;
    ThemeManager *m_themeMgr = nullptr;
    Style *m_style = nullptr;
#endif

    QQuickWindow *loadMain(int w, int h)
    {
        unload();
        m_ctx = new Taos::AppContext(m_session, u"my.taos.task"_s);
        QQmlEngine::setObjectOwnership(m_ctx, QQmlEngine::CppOwnership);
#ifdef TAOSQT_WITH_STYLE
        if (m_style)
            m_ctx->setStyle(m_style);
#endif
        g_currentContext = m_ctx;
        m_engine = new QQmlEngine;
        m_ctx->setEngine(m_engine);
        m_engine->addImportPath(u"qrc:/taos/qml"_s);
        QQmlComponent comp(m_engine, QUrl(u"qrc:/my.taos.task/Main.qml"_s));
        m_root = comp.create();
        if (!m_root) {
            qWarning().noquote() << "Main.qml load failed:" << comp.errorString();
            return nullptr;
        }
        auto *win = qobject_cast<QQuickWindow *>(m_root);
        if (win) {
            win->resize(w, h);
            win->show();
            (void)QTest::qWaitForWindowExposed(win);
        }
        return win;
    }

    void unload()
    {
        delete m_root;
        m_root = nullptr;
        delete m_engine;
        m_engine = nullptr;
        delete m_ctx;
        m_ctx = nullptr;
        g_currentContext = nullptr;
    }

    TaskEngine *engineOf(QQuickWindow *w)
    {
        return w ? w->findChild<TaskEngine *>(u"engine"_s) : nullptr;
    }

private Q_SLOTS:
    void initTestCase()
    {
        Taos::ClientOptions opts;
        opts.baseUrl = QUrl(u"http://127.0.0.1:1"_s);
        m_session = new Taos::Session(opts);
        Taos::setDefaultClient(m_session->client());
        Taos::registerQmlTypes();
        qmlRegisterSingletonType<Taos::AppContext>("Taos", 1, 0, "Taos", [](QQmlEngine *, QJSEngine *) -> QObject * {
            return g_currentContext;
        });

#ifdef TAOSQT_WITH_STYLE
        m_theme = new Theme;
        ThemeManager::Options topts;
        topts.pinnedTheme = qEnvironmentVariable("TAOS_THEME");
        topts.pinnedVariant = qEnvironmentVariable("TAOS_THEME_VARIANT", u"dark"_s);
        topts.reduceMotion = true;
        m_themeMgr = new ThemeManager(m_theme, topts);
        QString err;
        m_style = new Style(m_theme);
        if (!m_themeMgr->start(&err))
            qWarning("tst_taostask_ui: theme start warning: %s", qUtf8Printable(err));
#endif
    }

    void cleanupTestCase()
    {
        unload();
#ifdef TAOSQT_WITH_STYLE
        delete m_style;
        delete m_themeMgr;
        delete m_theme;
#endif
        delete m_session;
    }

    void noLiteralColoursInQml()
    {
        const QRegularExpression literalHex(u"#[0-9a-fA-F]{3,8}"_s);
        const QRegularExpression literalRgba(u"\\b(Qt\\.rgba|rgba)\\s*\\("_s);
        const QRegularExpression literalNamed(u"color\\s*:\\s*\"(?!transparent\")[a-zA-Z]+\""_s);

        QStringList files;
        QDir appDir(QStringLiteral(TAOSTASK_SRC_DIR));
        for (const QString &f : appDir.entryList({u"*.qml"_s}, QDir::Files))
            files.append(appDir.filePath(f));
        files.append(QStringLiteral(COMMON_QML_DIR) + u"/PlacementEditor.qml"_s);

        QVERIFY(!files.isEmpty());
        for (const QString &path : files) {
            QFile f(path);
            QVERIFY2(f.open(QIODevice::ReadOnly | QIODevice::Text), qPrintable(path));
            const QString content = QString::fromUtf8(f.readAll());
            QVERIFY2(!literalHex.match(content).hasMatch(), qPrintable(u"Hex colour in "_s + path));
            QVERIFY2(!literalRgba.match(content).hasMatch(), qPrintable(u"rgba colour in "_s + path));
            QVERIFY2(!literalNamed.match(content).hasMatch(), qPrintable(u"Named colour in "_s + path));
            QVERIFY2(!content.contains(QChar(0x2014)) && !content.contains(QChar(0x2013)),
                     qPrintable(u"Em/en dash found in "_s + path));
        }
    }

    void desktopViewsAndLayoutsRenderCleanly()
    {
        QQuickWindow *win = loadMain(1180, 760);
        QVERIFY(win != nullptr);
        TaskEngine *eng = engineOf(win);
        QVERIFY(eng != nullptr);

        // Now swap-starting (t=5s: reservation bar visible on VRAM meter!)
        eng->loadSampleAt(u"swap"_s, 5.0);
        QCOMPARE(eng->activeCount(), 1);
        saveShotIfRequested(win, u"00_desktop_now_swap_reserve"_s);

        // Now busy (mid swap cycle at t=14s: Creating the image, Strata held)
        eng->loadSampleAt(u"swap"_s, 14.0);
        QCOMPARE(eng->activeCount(), 1);
        QCOMPARE(eng->deviceCount(), 2);
        saveShotIfRequested(win, u"01_desktop_now_busy"_s);

        // Now idle (swap cycle finished at t=60s)
        eng->loadSampleAt(u"swap"_s, 60.0);
        QCOMPARE(eng->activeCount(), 0);
        saveShotIfRequested(win, u"02_desktop_now_idle"_s);

        // Tasks + TaskDetail Inspector open
        eng->loadSampleAt(u"swap"_s, 14.0);
        win->setProperty("currentSection", u"tasks"_s);
        win->setProperty("selectedJobId", u"job_fox_001"_s);
        saveShotIfRequested(win, u"03_desktop_tasks_detail"_s);

        // Close inspector, open Priorities
        win->setProperty("selectedJobId", u""_s);
        win->setProperty("currentSection", u"priorities"_s);
        saveShotIfRequested(win, u"04_desktop_priorities"_s);

        // Placement view (shared PlacementEditor)
        win->setProperty("currentSection", u"placement"_s);
        saveShotIfRequested(win, u"05_desktop_placement"_s);

        // Settings view
        win->setProperty("currentSection", u"settings"_s);
        saveShotIfRequested(win, u"06_desktop_settings"_s);

        // Multi-hardware sample scenarios: single AMD, two mixed, CPU-only
        win->setProperty("currentSection", u"now"_s);
        eng->loadSampleAt(u"amd"_s, 8.0);
        saveShotIfRequested(win, u"07_desktop_single_amd"_s);

        eng->loadSampleAt(u"mixed"_s, 8.0);
        saveShotIfRequested(win, u"08_desktop_two_mixed"_s);

        eng->loadSampleAt(u"cpu"_s, 0.0);
        saveShotIfRequested(win, u"09_desktop_cpu_only"_s);

        // Ultrawide layout (>= 2200 px, fixed right ActivityFeed column)
        eng->loadSampleAt(u"swap"_s, 14.0);
        win->resize(2400, 900);
        QTRY_VERIFY_WITH_TIMEOUT(win->property("ultrawide").toBool(), 2000);
        saveShotIfRequested(win, u"10_ultrawide_now"_s);

        // Compact ambient layout
        win->setProperty("compactMode", true);
        win->resize(460, 300);
        QTest::qWait(40);
        saveShotIfRequested(win, u"11_compact_ambient"_s);

        // Phone layout (< 700 px)
        win->setProperty("compactMode", false);
        win->resize(540, 1200);
        QTRY_VERIFY_WITH_TIMEOUT(win->property("narrow").toBool(), 2000);
        win->setProperty("currentSection", u"now"_s);
        saveShotIfRequested(win, u"12_phone_now"_s);

        win->setProperty("currentSection", u"tasks"_s);
        saveShotIfRequested(win, u"13_phone_tasks"_s);

        win->setProperty("currentSection", u"placement"_s);
        saveShotIfRequested(win, u"14_phone_placement"_s);
    }
};

QTEST_MAIN(TstTaskUi)
#include "tst_taostask_ui.moc"
