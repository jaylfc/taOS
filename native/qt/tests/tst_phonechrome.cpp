// SPDX-License-Identifier: AGPL-3.0-or-later
// Phone chrome (TAOS_PHONE_CHROME=1): a TaosWindow loses its taOS title bar; nothing else changes.
#include <QGuiApplication>
#include <QQmlApplicationEngine>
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

class TstPhoneChrome : public QObject
{
    Q_OBJECT
    Taos::Session *session = nullptr;
    Taos::AppContext *context = nullptr;
    Theme *theme = nullptr;
    ThemeManager *themes = nullptr;
    Style *style = nullptr;

    // a fresh engine per case, holding one TaosWindow (or a plain Window) as its root
    QObject *load(QQmlApplicationEngine &engine, const QByteArray &qml)
    {
        context->setEngine(&engine);
        engine.addImportPath(u"qrc:/taos/qml"_s);
        engine.loadData(qml, QUrl(u"qrc:/phonechrome/Scene.qml"_s));
        return engine.rootObjects().value(0);
    }
    static QByteArray taosWindow()
    {
        return QByteArrayLiteral("import QtQuick\nimport Taos.Style 1.0\n"
                                 "TaosWindow { width: 390; height: 844; title: 'Projects' }\n");
    }

private slots:
    void initTestCase()
    {
        Taos::ClientOptions options;
        session = new Taos::Session(options);
        Taos::registerQmlTypes();
        context = new Taos::AppContext(session, QStringLiteral("my.taos.phonechrome"));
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

    void phoneChromeOnRemovesTheTitleBar()
    {
        qputenv("TAOS_PHONE_CHROME", "1");
        QQmlApplicationEngine engine;
        QObject *root = load(engine, taosWindow());
        QVERIFY(root);
        QCOMPARE(root->property("titleBar").toBool(), true);
        QVERIFY(Taos::applyPhoneChrome(root));
        QCOMPARE(root->property("titleBar").toBool(), false);
        // the header (the title bar item) is gone, so the content starts at the top of the window
        QCOMPARE(root->property("header").value<QObject *>(), nullptr);
        // and the window stays frameless, so the compositor draws no title bar of its own either
        auto *w = qobject_cast<QWindow *>(root);
        QVERIFY(w);
        QVERIFY(w->flags().testFlag(Qt::FramelessWindowHint));
    }

    void unsetLeavesTheTitleBar()
    {
        qunsetenv("TAOS_PHONE_CHROME");
        QQmlApplicationEngine engine;
        QObject *root = load(engine, taosWindow());
        QVERIFY(root);
        QVERIFY(!Taos::applyPhoneChrome(root));
        QCOMPARE(root->property("titleBar").toBool(), true);
        QVERIFY(root->property("header").value<QObject *>() != nullptr);
    }

    void onlyExactlyOneCounts_data()
    {
        QTest::addColumn<QByteArray>("value");
        QTest::newRow("0") << QByteArray("0");
        QTest::newRow("true") << QByteArray("true");
        QTest::newRow("empty") << QByteArray("");
        QTest::newRow("1 with space") << QByteArray(" 1");
    }
    void onlyExactlyOneCounts()
    {
        QFETCH(QByteArray, value);
        qputenv("TAOS_PHONE_CHROME", value);
        QQmlApplicationEngine engine;
        QObject *root = load(engine, taosWindow());
        QVERIFY(root);
        QVERIFY(!Taos::applyPhoneChrome(root));
        QCOMPARE(root->property("titleBar").toBool(), true);
    }

    void aRootWithoutTitleBarIsLeftAlone()
    {
        qputenv("TAOS_PHONE_CHROME", "1");
        QQmlApplicationEngine engine;
        QObject *root = load(engine, QByteArrayLiteral("import QtQuick\nWindow { width: 100; height: 100 }\n"));
        QVERIFY(root);
        QVERIFY(!Taos::applyPhoneChrome(root));
        QVERIFY(!root->property("titleBar").isValid()); // no dynamic property was added
        QVERIFY(!Taos::applyPhoneChrome(nullptr));
    }

    void cleanupTestCase() { qunsetenv("TAOS_PHONE_CHROME"); }
};

QTEST_MAIN(TstPhoneChrome)
#include "tst_phonechrome.moc"
