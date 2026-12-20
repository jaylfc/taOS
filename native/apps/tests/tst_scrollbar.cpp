// SPDX-License-Identifier: AGPL-3.0-or-later
// #4730 review blocker B: `import Taos.Apps 1.0` resolves TaosScrollBar and the
// component instantiates against the shared Look tokens in a plain engine (the
// Taos.style singleton is null here, which every Look token guards for), so this
// test pins the module wiring (qmldir + the CMake resource list) and that the
// component loads and behaves -- not a screenshot.
#include <QQmlComponent>
#include <QQmlEngine>
#include <QtTest>

#include "taosqt/appcontext.h"
#include "taosqt/session.h"

using namespace Qt::StringLiterals;

class TstScrollbar : public QObject
{
    Q_OBJECT
private Q_SLOTS:
    void importResolvesTaosScrollBar()
    {
        Taos::Session session;
        Taos::AppContext ctx(&session, u"my.taos.scrollbar-probe"_s);
        QQmlEngine engine;
        engine.addImportPath(u"qrc:/taos/qml"_s);
        qmlRegisterSingletonInstance("Taos", 1, 0, "Taos", &ctx);

        // The component must resolve through the module import, not a file path.
        QQmlComponent c(&engine);
        c.setData(u"import Taos.Apps 1.0\nTaosScrollBar { objectName: \"sb\" }"_s.toUtf8(),
                  QUrl(u"qrc:/test.qml"_s));
        QVERIFY2(c.isReady(), qPrintable(c.errorString()));
        std::unique_ptr<QObject> sb(c.create());
        QVERIFY2(sb != nullptr, qPrintable(c.errorString()));

        // Default orientation is vertical; policy and size resolve from the base.
        QVERIFY2(sb->property("orientationName").toString() == u"vertical"_s,
                 "default orientationName is vertical");
        QVERIFY(sb->property("orientation").toInt() == Qt::Vertical);
        QVERIFY(sb->property("policy").toInt() == Qt::ScrollBarAsNeeded);
        QVERIFY(sb->property("size").isValid());
    }

    void horizontalOrientation()
    {
        Taos::Session session;
        Taos::AppContext ctx(&session, u"my.taos.scrollbar-probe"_s);
        QQmlEngine engine;
        engine.addImportPath(u"qrc:/taos/qml"_s);
        qmlRegisterSingletonInstance("Taos", 1, 0, "Taos", &ctx);

        QQmlComponent c(&engine);
        c.setData(u"import Taos.Apps 1.0\nTaosScrollBar { orientationName: \"horizontal\" }"_s.toUtf8(),
                  QUrl(u"qrc:/test.qml"_s));
        QVERIFY2(c.isReady(), qPrintable(c.errorString()));
        std::unique_ptr<QObject> sb(c.create());
        QVERIFY2(sb != nullptr, qPrintable(c.errorString()));
        QVERIFY(sb->property("orientation").toInt() == Qt::Horizontal);
    }
};

QTEST_MAIN(TstScrollbar)
#include "tst_scrollbar.moc"
