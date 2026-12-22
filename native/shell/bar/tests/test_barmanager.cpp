// SPDX-License-Identifier: AGPL-3.0-or-later
// BarManager on two outputs, with a stand-in for the bar's QML: every surface reads its own output's form factor.
#include <QtTest>

#include "../../common/tests/twoscreens.h"
#include "barmanager.h"
#include "menuhost.h"

class TestBarManager : public QObject {
    Q_OBJECT
    QTemporaryDir tmp;
private slots:
    void eachOutputKeepsItsOwnFormFactor() {
        QFile f(tmp.filePath(QStringLiteral("B.qml")));
        QVERIFY(f.open(QIODevice::WriteOnly));
        f.write("import QtQuick\nItem { property int barHeight; property string barEdge; property string outputName; property real anchorRight\n"
                "property string is: FormFactor.surface }\n");
        f.close();
        BarManager::Options o;
        o.qmlUrl = o.networkMenuUrl = QUrl::fromLocalFile(f.fileName()).toString();
        BarManager mgr(o);
        mgr.start();
        QCOMPARE(mgr.barCount(), 2);
        auto surfaces = [] {
            QMap<QString, QString> m;   // output and window title -> what its QML read
            for (QWindow *w : QGuiApplication::allWindows())
                if (auto *v = qobject_cast<QQuickView *>(w); v && v->rootObject())
                    m.insert(v->screen()->name() + QLatin1Char(' ') + v->title(), v->rootObject()->property("is").toString());
            return m;
        };
        QCOMPARE(surfaces().value(QStringLiteral("desk taos-bar")), QStringLiteral("desktop"));
        QCOMPARE(surfaces().value(QStringLiteral("phone taos-bar")), QStringLiteral("phone"));
        mgr.openMenu(QStringLiteral("network"), QStringLiteral("phone"), 0);   // the menu too, not only the bar
        QCOMPARE(surfaces().value(QStringLiteral("phone taos-menu")), QStringLiteral("phone"));
        mgr.closeMenu();

        QVERIFY(twoscreens::unplugDesk());
        QCOMPARE(mgr.barCount(), 1);
        QCOMPARE(surfaces().value(QStringLiteral("phone taos-bar")), QStringLiteral("phone"));
    }
};

int main(int argc, char **argv) {
    QTemporaryDir dir;
    twoscreens::usePlatform(dir);
    QGuiApplication app(argc, argv);
    TestBarManager t;
    return QTest::qExec(&t, argc, argv);
}
#include "test_barmanager.moc"
