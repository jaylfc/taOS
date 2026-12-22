// SPDX-License-Identifier: AGPL-3.0-or-later
// The overview keeps one window and shows it on whichever output is asked for: its form factor has to follow.
#include <QtTest>

#include "../../common/tests/twoscreens.h"
#include "appinfo.h"
#include "overlayhost.h"

class TestOverlayHost : public QObject {
    Q_OBJECT
    QTemporaryDir tmp;
private slots:
    void theFormFactorFollowsTheOutputItOpensOn() {
        QFile f(tmp.filePath(QStringLiteral("O.qml")));
        QVERIFY(f.open(QIODevice::WriteOnly));
        f.write("import QtQuick\nItem { property string is: FormFactor.surface }\n");
        f.close();
        AppInfo apps;
        Controller c(&apps);
        QQmlEngine engine;
        OverlayHost host(&engine, &c);
        QString err;
        QVERIFY2(host.load(QUrl::fromLocalFile(f.fileName()), &err), qPrintable(err));
        QQuickView *v = nullptr;
        for (QWindow *w : QGuiApplication::allWindows())
            if (auto *q = qobject_cast<QQuickView *>(w)) v = q;
        QVERIFY(v);
        for (const char *out : {"phone", "desk", "phone"}) {
            emit c.showWindow(QLatin1String(out));
            QCOMPARE(v->screen()->name(), QLatin1String(out));
            QCOMPARE(v->rootObject()->property("is").toString(), QLatin1String(out) == QLatin1String("desk") ? QStringLiteral("desktop") : QStringLiteral("phone"));
            emit c.hideWindow();
        }
    }
};

int main(int argc, char **argv) {
    QTemporaryDir dir;
    twoscreens::usePlatform(dir);
    QGuiApplication app(argc, argv);
    twoscreens::addTouchScreen();
    TestOverlayHost t;
    return QTest::qExec(&t, argc, argv);
}
#include "test_overlayhost.moc"
