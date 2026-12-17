// SPDX-License-Identifier: AGPL-3.0-or-later
// Native theme P0: the shared TaosButton is 34 px tall (26 px compact) and
// GlassPanel never falls back to the ground colour (strong lifts to raised).
// Loaded through `import Taos.Apps 1.0` in a plain engine, as tst_scrollbar does.
#include <QQmlComponent>
#include <QQmlEngine>
#include <QtTest>

#include "taosqt/appcontext.h"
#include "taosqt/session.h"

using namespace Qt::StringLiterals;

class TstTaosButton : public QObject
{
    Q_OBJECT

    static std::unique_ptr<QObject> make(QQmlEngine &engine, const QString &qml)
    {
        QQmlComponent c(&engine);
        c.setData((u"import Taos.Apps 1.0\n"_s + qml).toUtf8(), QUrl(u"qrc:/test.qml"_s));
        if (!c.isReady())
            qWarning("%s", qPrintable(c.errorString()));
        return std::unique_ptr<QObject>(c.create());
    }

private Q_SLOTS:
    void heights()
    {
        Taos::Session session;
        Taos::AppContext ctx(&session, u"my.taos.button-probe"_s);
        QQmlEngine engine;
        engine.addImportPath(u"qrc:/taos/qml"_s);
        qmlRegisterSingletonInstance("Taos", 1, 0, "Taos", &ctx);

        auto regular = make(engine, u"TaosButton { text: \"Save\" }"_s);
        QVERIFY(regular);
        QCOMPARE(regular->property("implicitHeight").toReal(), 34.0);
        auto compact = make(engine, u"TaosButton { text: \"Save\"; compact: true }"_s);
        QVERIFY(compact);
        QCOMPARE(compact->property("implicitHeight").toReal(), 26.0);
    }

    void glassPanelNeverUsesGround()
    {
        Taos::Session session;
        Taos::AppContext ctx(&session, u"my.taos.button-probe"_s);
        QQmlEngine engine;
        engine.addImportPath(u"qrc:/taos/qml"_s);
        qmlRegisterSingletonInstance("Taos", 1, 0, "Taos", &ctx);

        auto look = make(engine, u"import QtQuick\nQtObject { property color g: Look.ground; property color s: Look.surface; property color r: Look.raised }"_s);
        QVERIFY(look);
        auto plain = make(engine, u"GlassPanel {}"_s);
        auto strong = make(engine, u"GlassPanel { strong: true }"_s);
        QVERIFY(plain && strong);
        QCOMPARE(plain->property("color").value<QColor>(), look->property("s").value<QColor>());
        QCOMPARE(strong->property("color").value<QColor>(), look->property("r").value<QColor>());
        QVERIFY(strong->property("color").value<QColor>() != look->property("g").value<QColor>());
    }
};

QTEST_MAIN(TstTaosButton)
#include "tst_taosbutton.moc"
