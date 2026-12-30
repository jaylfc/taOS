// SPDX-License-Identifier: AGPL-3.0-or-later
// Who draws the frame of a TaosWindow: the taOS desktop session (KWin), or the app itself.
#include <QGuiApplication>
#include <QQmlApplicationEngine>
#include <QQuickItem>
#include <QQuickWindow>
#include <QtTest>
#include <QtQml/qqml.h>

#include "glass.h"
#include "taosqt/appcontext.h"
#include "taosqt/qmlapp.h"
#include "taosqt/qmlregister.h"
#include "theme.h"
#include "thememanager.h"

using namespace Qt::StringLiterals;

class TstWindowFrame : public QObject
{
    Q_OBJECT
    Taos::Session *m_session = nullptr;
    Taos::AppContext *context = nullptr;
    Theme *theme = nullptr;
    ThemeManager *themes = nullptr;
    Style *style = nullptr;

    // a fresh engine per case, holding one TaosWindow (or a plain Window) as its root
    QObject *load(QQmlApplicationEngine &engine, const QByteArray &qml)
    {
        context->setEngine(&engine);
        engine.addImportPath(u"qrc:/taos/qml"_s);
        engine.loadData(qml, QUrl(u"qrc:/windowframe/Scene.qml"_s));
        return engine.rootObjects().value(0);
    }
    static QByteArray taosWindow()
    {
        return QByteArrayLiteral("import QtQuick\nimport Taos.Style 1.0\n"
                                 "TaosWindow { width: 390; height: 844; title: 'Projects' }\n");
    }

    static void session(const char *name, const char *forced = nullptr, const char *phone = nullptr)
    {
        for (const auto &[key, value] : {std::pair{"XDG_SESSION_DESKTOP", name}, {"TAOS_WINDOW_FRAME", forced},
                                         {"TAOS_PHONE_CHROME", phone}}) {
            if (value) qputenv(key, value);
            else qunsetenv(key);
        }
    }

private slots:
    void initTestCase()
    {
        Taos::ClientOptions options;
        m_session = new Taos::Session(options);
        Taos::registerQmlTypes();
        context = new Taos::AppContext(m_session, QStringLiteral("my.taos.windowframe"));
        theme = new Theme;
        ThemeManager::Options o;
        o.watch = false;
        themes = new ThemeManager(theme, o);
        style = new Style(theme);
        QString err;
        QVERIFY2(themes->start(&err), qPrintable(err));
        context->setStyle(style);
        qmlRegisterSingletonInstance("Taos", 1, 0, "Taos", context);
    }

    void init() { session(nullptr); }
    void cleanup() { session(nullptr); }

    void theDesktopsFrameReplacesTheTitleBar()
    {
        session("taos-kwin", "desktop"); // by hand: this test has no Wayland window
        QQmlApplicationEngine engine;
        auto *w = qobject_cast<QQuickWindow *>(load(engine, taosWindow()));
        QVERIFY(w);
        QCOMPARE(w->property("titleBar").toBool(), false);
        QVERIFY(!w->flags().testFlag(Qt::FramelessWindowHint));
        // the one menu export is the window's; its row takes no room at first (the top bar may show the menus)
        auto *row = w->property("header").value<QQuickItem *>();
        QVERIFY(row);
        QCOMPARE(row->height(), 0.0);
        QVERIFY(row->findChild<QObject *>(u"serverMenu"_s)->property("item").value<QObject *>());
        // no bar here: after a moment the menus are reachable in the window, above the page
        QTRY_COMPARE_WITH_TIMEOUT(row->height(), 32.0, 4000);
    }

    void theAppKeepsItsTitleBar_data()
    {
        QTest::addColumn<QByteArray>("name");
        QTest::addColumn<QByteArray>("forced");
        QTest::newRow("no session") << QByteArray() << QByteArray();
        QTest::newRow("another desktop") << QByteArray("gnome") << QByteArray();
        QTest::newRow("taOS session, no Wayland window") << QByteArray("taos-kwin") << QByteArray();
        QTest::newRow("by hand") << QByteArray("taos-kwin") << QByteArray("app");
    }
    void theAppKeepsItsTitleBar()
    {
        QFETCH(QByteArray, name);
        QFETCH(QByteArray, forced);
        session(name.isNull() ? nullptr : name.constData(), forced.isNull() ? nullptr : forced.constData());
        QVERIFY(!Taos::desktopDrawsFrame());
        QQmlApplicationEngine engine;
        auto *w = qobject_cast<QQuickWindow *>(load(engine, taosWindow()));
        QVERIFY(w);
        QCOMPARE(w->property("titleBar").toBool(), true);
        QVERIFY(w->flags().testFlag(Qt::FramelessWindowHint));
    }

    void thePhoneHasNeither()
    {
        session("taos-kwin", "desktop", "1");
        QVERIFY(!Taos::desktopDrawsFrame());
        QQmlApplicationEngine engine;
        auto *w = qobject_cast<QQuickWindow *>(load(engine, taosWindow()));
        QVERIFY(w);
        QVERIFY(Taos::applyPhoneChrome(w));
        QCOMPARE(w->property("titleBar").toBool(), false);
        QVERIFY(w->flags().testFlag(Qt::FramelessWindowHint));
    }
};
QTEST_MAIN(TstWindowFrame)
#include "tst_windowframe.moc"
