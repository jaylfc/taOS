// SPDX-License-Identifier: AGPL-3.0-or-later
// The launcher keeps one window and shows it on the focused output: its form factor has to follow.
#include <QtTest>

#include "../../common/tests/twoscreens.h"
#include "host.h"

class TestHost : public QObject {
    Q_OBJECT
    QTemporaryDir tmp;
    void focusOn(const char *output) {   // a stand-in swaymsg that says which output has the focus
        QFile f(tmp.filePath(QStringLiteral("swaymsg")));
        QVERIFY(f.open(QIODevice::WriteOnly));
        f.write("#!/bin/sh\necho '[{\"name\":\"" + QByteArray(output) + "\",\"focused\":true}]'\n");
        f.close();
        QVERIFY(f.setPermissions(QFile::ReadOwner | QFile::WriteOwner | QFile::ExeOwner));
    }
private slots:
    void theFormFactorFollowsTheFocusedOutput() {
        qputenv("PATH", tmp.path().toUtf8() + ":" + qgetenv("PATH"));
        QFile f(tmp.filePath(QStringLiteral("L.qml")));
        QVERIFY(f.open(QIODevice::WriteOnly));
        f.write("import QtQuick\nItem { property string is: FormFactor.surface }\n");
        f.close();
        taos::search::SearchEngine search;
        taos::launcher::Controller c(&search, std::make_shared<taos::search::Frecency>(tmp.filePath(QStringLiteral("frecency.json"))));
        QQmlEngine engine;
        taos::launcher::Host host(&engine, &c);
        QString err;
        QVERIFY2(host.load(QUrl::fromLocalFile(f.fileName()), &err), qPrintable(err));
        for (const char *out : {"phone", "desk", "phone"}) {
            focusOn(out);
            emit c.showWindow();
            QCOMPARE(host.view()->screen()->name(), QLatin1String(out));
            QCOMPARE(host.view()->rootObject()->property("is").toString(), QLatin1String(out) == QLatin1String("desk") ? QStringLiteral("desktop") : QStringLiteral("phone"));
            emit c.hideWindow();
        }
    }
};

int main(int argc, char **argv) {
    QTemporaryDir dir;
    twoscreens::usePlatform(dir);
    QGuiApplication app(argc, argv);
    twoscreens::addTouchScreen();
    TestHost t;
    return QTest::qExec(&t, argc, argv);
}
#include "launcher_test_host.moc"
