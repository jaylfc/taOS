// SPDX-License-Identifier: AGPL-3.0-or-later
// Settings > Desktop > Top bar: the two switches and the order of the status icons, written to bar.json.
#include <QQmlApplicationEngine>
#include <QQuickItem>
#include <QQuickWindow>
#include <QtQml/qqml.h>
#include <QtTest>

#include "apphost.h"

#include "rig.h"

using namespace TaosSettings;

static bool titled(QQuickItem *at, const QString &title) {
    if (at->property("title").toString() == title) return true;
    for (QQuickItem *c : at->childItems())
        if (titled(c, title)) return true;
    return false;
}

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
        // Other programs' menus are a choice of their own, off until made, with a sentence that says what it costs.
        QCOMPARE(bar->property("foreignMenus").toBool(), false);
        QVERIFY(c->description("desktop.foreignMenus").contains("6.10"));
        QVERIFY(bar->setProperty("foreignMenus", true));
        QCOMPARE(bar->property("foreignMenus").toBool(), true);
        QVERIFY(QMetaObject::invokeMethod(bar, "remember", Q_ARG(QVariantMap, QVariantMap({{"chat", "Messages"}}))));
        QCOMPARE(bar->property("statusNames").toMap().value("chat").toString(), QStringLiteral("Messages"));

        // The page itself: a row of the order is titled with the program's name, or its id where none is known.
        QQmlApplicationEngine engine;
        qmlRegisterSingletonInstance("Taos.Settings", 1, 0, "Settings", r.ctx);
        engine.addImportPath(QStringLiteral("qrc:/taos/qml"));
        Taos::Session session{Taos::ClientOptions()};
        Taos::registerQmlTypes();
        Taos::AppContext context(&session, QStringLiteral("my.taos.settings"));
        context.setStyle(r.ctx->style());
        context.setEngine(&engine);
        qmlRegisterSingletonInstance("Taos", 1, 0, "Taos", &context);
        engine.load(QUrl(QStringLiteral("qrc:/my.taos.settings/Main.qml")));
        QVERIFY(!engine.rootObjects().isEmpty());
        auto *w = qobject_cast<QQuickWindow *>(engine.rootObjects().first());
        w->show();
        QVERIFY(r.ctx->nav()->navigate(QStringLiteral("desktop")));
        QTRY_VERIFY(titled(w->contentItem(), QStringLiteral("Messages")));
        QVERIFY(titled(w->contentItem(), QStringLiteral("sync")));
    }
};

QTEST_MAIN(TestBarSettings)
#include "tst_barsettings.moc"
