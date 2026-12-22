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
    // One monitor, unplugged and plugged in again: nothing is made on Qt's stand-in, the level flash that
    // survives keeps its value.
    void theOnlyOutputGoesAndComesBack() {
        QVERIFY(twoscreens::plug(true, false));
        BarManager::Options o;
        o.qmlUrl = o.osdUrl = QUrl::fromLocalFile(tmp.filePath(QStringLiteral("B.qml"))).toString();
        BarManager mgr(o);
        mgr.start();
        mgr.showOsd(QStringLiteral("volume"), 50, false);
        QCOMPARE(mgr.barCount(), 1);
        FormFactor *osd = nullptr;
        for (QWindow *w : QGuiApplication::allWindows())
            if (w->title() == QLatin1String("taos-osd")) osd = twoscreens::of(qobject_cast<QQuickView *>(w));
        QVERIFY(osd);
        QSignalSpy changed(osd, &FormFactor::changed);

        QPlatformScreen *standIn = twoscreens::lastOutputGone();
        QVERIFY(standIn);
        QCOMPARE(mgr.barCount(), 0);
        QCOMPARE(twoscreens::windows("taos-bar"), 0);
        QCOMPARE(osd->sizeClass(), QStringLiteral("expanded"));
        QCOMPARE(osd->surface(), QStringLiteral("desktop"));
        QCOMPARE(changed.count(), 0);

        QVERIFY(twoscreens::outputsBack(standIn, true, false));
        QCOMPARE(mgr.barCount(), 1);
        QCOMPARE(twoscreens::windows("taos-bar"), 1);
        QCOMPARE(changed.count(), 0);
    }
};

int main(int argc, char **argv) {
    QTemporaryDir dir;
    twoscreens::usePlatform(dir);
    QGuiApplication app(argc, argv);
    twoscreens::addTouchScreen();
    TestBarManager t;
    return QTest::qExec(&t, argc, argv);
}
#include "test_barmanager.moc"
