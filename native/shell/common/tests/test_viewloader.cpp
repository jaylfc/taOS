// SPDX-License-Identifier: AGPL-3.0-or-later
// taos::loadView: each window's QML reads the FormFactor of the screen that window is on.
#include <QtTest>

#include "twoscreens.h"
#include "viewloader.h"

class TestViewLoader : public QObject {
    Q_OBJECT
    QTemporaryDir tmp;
    QUrl qml(const char *name, const char *text) {
        QFile f(tmp.filePath(QLatin1String(name)));
        if (f.open(QIODevice::WriteOnly)) f.write(text);
        return QUrl::fromLocalFile(f.fileName());
    }
private slots:
    void eachWindowReadsItsOwnScreen() {
        QScreen *desk = twoscreens::named("desk"), *phone = twoscreens::named("phone");
        QVERIFY(desk && phone);
        QCOMPARE(QGuiApplication::primaryScreen(), desk);   // control: the primary must not answer for the phone
        const QUrl url = qml("W.qml", "import QtQuick\nItem { property string label; property string is: label + FormFactor.surface }\n");
        QQmlEngine engine;
        QQuickView a(&engine, nullptr), b(&engine, nullptr);
        a.setScreen(desk);
        b.setScreen(phone);
        QVERIFY(taos::loadView(&a, url, "test", {{"label", "a:"}}));
        QVERIFY(taos::loadView(&b, url, "test", {{"label", "b:"}}));
        QCOMPARE(a.rootObject()->property("is").toString(), QStringLiteral("a:desktop"));
        QCOMPARE(b.rootObject()->property("is").toString(), QStringLiteral("b:phone"));
        // a window kept hidden and shown on another screen, as the launcher and the overview do
        a.setScreen(phone);
        QCOMPARE(a.rootObject()->property("is").toString(), QStringLiteral("a:phone"));
        a.setScreen(desk);
        QCOMPARE(a.rootObject()->property("is").toString(), QStringLiteral("a:desktop"));
        // the screen it left no longer moves it
        emit phone->geometryChanged(phone->geometry());
        QCOMPARE(a.rootObject()->property("is").toString(), QStringLiteral("a:desktop"));
    }
    // With no output left Qt moves every window to a 0x0 stand-in: that is no screen, not a tiny one.
    void theLastOutputGoingChangesNothing_data() {
        QTest::addColumn<bool>("desk");
        QTest::addColumn<QSize>("size");
        QTest::addColumn<QString>("surface");
        QTest::newRow("the only monitor") << true << QSize(1920, 1080) << "desktop";
        QTest::newRow("the only phone screen") << false << QSize(390, 844) << "phone";
    }
    void theLastOutputGoingChangesNothing() {
        QFETCH(bool, desk);
        QFETCH(QSize, size);
        QFETCH(QString, surface);
        QVERIFY(twoscreens::plug(desk, !desk));
        const QUrl url = qml("S.qml", "import QtQuick\nItem {}\n");
        QQmlEngine engine;
        QQuickView a(&engine, nullptr);
        a.setScreen(twoscreens::named(desk ? "desk" : "phone"));
        QVERIFY(taos::loadView(&a, url, "test"));
        FormFactor *ff = twoscreens::of(&a);
        QVERIFY(ff);
        const QString sizeClass = ff->sizeClass();
        QSignalSpy changed(ff, &FormFactor::changed);

        QPlatformScreen *standIn = twoscreens::lastOutputGone();
        QVERIFY(standIn);
        QVERIFY(a.screen() && a.screen()->geometry().isEmpty());   // control: there is a screen, and it has no size
        QCOMPARE(ff->size(), size);
        QCOMPARE(ff->sizeClass(), sizeClass);
        QCOMPARE(ff->surface(), surface);
        QCOMPARE(changed.count(), 0);
        // one made now never had a value: it is a desktop
        QQuickView c(&engine, nullptr);
        QVERIFY(taos::loadView(&c, url, "test"));
        QCOMPARE(twoscreens::of(&c)->size(), QSize(1920, 1080));
        QCOMPARE(twoscreens::of(&c)->sizeClass(), QStringLiteral("expanded"));

        QVERIFY(twoscreens::outputsBack(standIn, desk, !desk));
        QCOMPARE(ff->size(), size);
        QCOMPARE(changed.count(), 0);
    }
    void aBrokenFileIsReported() {
        QQmlEngine engine;
        QQuickView v(&engine, nullptr);
        QString errors;
        const QUrl bad = qml("Bad.qml", "import QtQuick\nItem { nonsense: 1 }\n"), notItem = qml("NotItem.qml", "import QtQml\nQtObject {}\n");
        QVERIFY(!taos::loadView(&v, bad, "test", {}, &errors));
        QVERIFY2(errors.contains(QLatin1String("nonsense")), qPrintable(errors));
        QVERIFY(!taos::loadView(&v, notItem, "test", {}, &errors));
        QVERIFY2(errors.contains(QLatin1String("not an Item")), qPrintable(errors));
    }
};

int main(int argc, char **argv) {
    QTemporaryDir dir;
    twoscreens::usePlatform(dir);
    QGuiApplication app(argc, argv);
    twoscreens::addTouchScreen();
    TestViewLoader t;
    return QTest::qExec(&t, argc, argv);
}
#include "test_viewloader.moc"
