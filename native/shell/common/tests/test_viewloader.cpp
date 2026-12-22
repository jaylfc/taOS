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
    TestViewLoader t;
    return QTest::qExec(&t, argc, argv);
}
#include "test_viewloader.moc"
