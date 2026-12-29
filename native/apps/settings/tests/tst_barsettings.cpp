// SPDX-License-Identifier: AGPL-3.0-or-later
// Settings > Desktop > Top bar: the two switches and the order of the status icons, written to bar.json.
#include <QtTest>

#include "rig.h"

using namespace TaosSettings;

class TestBarSettings : public QObject {
    Q_OBJECT
private slots:
    void theSwitchesAndTheOrderReachTheBarsFile() {
        Rig r;
        QObject *bar = r.ctx->property("bar").value<QObject *>();
        QVERIFY(bar);
        QCOMPARE(bar->property("globalMenu").toBool(), true);
        QVERIFY(bar->setProperty("globalMenu", false));
        QVERIFY(bar->setProperty("statusOrder", QStringList({"sync", "chat"})));
        QVERIFY(QMetaObject::invokeMethod(bar, "move", Q_ARG(QStringList, QStringList({"sync", "chat"})),
                                          Q_ARG(QString, "chat"), Q_ARG(int, -1)));
        QFile f(r.path("config/taos/bar.json"));
        QVERIFY(f.open(QIODevice::ReadOnly));
        const QJsonObject o = QJsonDocument::fromJson(f.readAll()).object();
        QCOMPARE(o.value("globalMenu").toBool(true), false);
        QCOMPARE(o.value("statusOrder").toArray().first().toString(), QStringLiteral("chat"));
        std::unique_ptr<Catalog> c(Catalog::withBuiltins());
        QStringList ids;
        for (const QVariant &v : c->search("menu bar")) ids << v.toMap()["id"].toString();
        QVERIFY(ids.contains("desktop.barMenus"));
        ids.clear();
        for (const QVariant &v : c->search("tray")) ids << v.toMap()["id"].toString();
        QVERIFY(ids.contains("desktop.statusIcons"));
    }
};

QTEST_MAIN(TestBarSettings)
#include "tst_barsettings.moc"
