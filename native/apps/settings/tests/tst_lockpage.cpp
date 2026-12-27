// SPDX-License-Identifier: AGPL-3.0-or-later
// Lock and screen, the real page: after a save that was refused, every control shows the value in force, not the
// choice that was not stored. Fake engines and temporary folders (rig.h).
#include <QQmlApplicationEngine>
#include <QQuickItem>
#include <QQuickWindow>
#include <QtQml/qqml.h>
#include <QtTest>

#include <fcntl.h>
#include <sys/file.h>
#include <unistd.h>

#include "taosqt/appcontext.h"
#include "taosqt/qmlregister.h"
#include "taosqt/session.h"
#include "rig.h"
#include "storeengine.h"

using namespace Qt::StringLiterals;

static QQuickItem *labelled(QQuickItem *from, const QString &label)
{
    if (from->property("label").toString() == label && from->isVisible())
        return from;
    for (QQuickItem *child : from->childItems())
        if (QQuickItem *found = labelled(child, label))
            return found;
    return nullptr;
}

static QList<QQuickItem *> settingRows(QQuickItem *from)
{
    QList<QQuickItem *> out;
    if (!from->property("settingId").toString().isEmpty())
        out << from;
    for (QQuickItem *child : from->childItems())
        out << settingRows(child);
    return out;
}

class TestLockPage : public QObject {
    Q_OBJECT
private slots:
    void aRefusedSaveLeavesTheControlsShowingTheStoredValues() {
        Rig rig;
        const QString file = rig.path("config/taos/power.json");
        QDir().mkpath(rig.path("config/taos"));
        Taos::Session session{Taos::ClientOptions()};
        Taos::registerQmlTypes();
        Taos::Store::registerStoreQmlTypes();
        Taos::AppContext context(&session, u"my.taos.settings"_s);
        context.setStyle(rig.ctx->style());
        QQmlApplicationEngine engine;
        context.setEngine(&engine);
        qmlRegisterSingletonInstance("Taos", 1, 0, "Taos", &context);
        qmlRegisterSingletonInstance("Taos.Settings", 1, 0, "Settings", rig.ctx);
        engine.addImportPath(u"qrc:/taos/qml"_s);
        engine.load(QUrl(u"qrc:/my.taos.settings/Main.qml"_s));
        QVERIFY(!engine.rootObjects().isEmpty());
        auto *w = qobject_cast<QQuickWindow *>(engine.rootObjects().first());
        QVERIFY(w);
        w->resize(900, 640);
        w->show();
        QVERIFY(QTest::qWaitForWindowExposed(w));
        rig.ctx->nav()->navigate(u"lock"_s, u"lock.dim"_s);
        QTest::qWait(700);
        QQuickItem *off = labelled(w->contentItem(), u"Turn display off after"_s);
        QQuickItem *dim = labelled(w->contentItem(), u"Dim before turning off"_s);
        QVERIFY(off && dim);
        QCOMPARE(off->property("displayText").toString(), u"10 minutes"_s);
        QVERIFY(dim->property("checked").toBool());

        const int fd = ::open(QFile::encodeName(file + u".lock"_s).constData(), O_RDWR | O_CREAT, 0600);
        QVERIFY(fd >= 0);
        QCOMPARE(::flock(fd, LOCK_EX), 0);
        off->forceActiveFocus();
        QTest::keyClick(w, Qt::Key_Down);                 // the next choice in the closed drop down, as a person
        QVERIFY(!rig.ctx->power()->errorText().isEmpty());
        QCOMPARE(off->property("displayText").toString(), u"10 minutes"_s);
        dim->forceActiveFocus();
        QTest::keyClick(w, Qt::Key_Space);
        QCOMPARE(dim->property("checked").toBool(), true);
        ::close(fd);

        off->forceActiveFocus();                          // and a save that works shows the new value
        QTest::keyClick(w, Qt::Key_Down);
        QCOMPARE(rig.ctx->power()->displayOff(), 15);
        QCOMPARE(off->property("displayText").toString(), u"15 minutes"_s);
        dim->forceActiveFocus();
        QTest::keyClick(w, Qt::Key_Space);
        QCOMPARE(rig.ctx->power()->dimBeforeOff(), false);
        QCOMPARE(dim->property("checked").toBool(), false);
    }

    void saverStartWritesFileAndLeavesOtherKeys() {
        Rig rig;
        const QString file = rig.path("config/taos/power.json");
        QDir().mkpath(rig.path("config/taos"));
        QFile f(file);
        QVERIFY(f.open(QIODevice::WriteOnly | QIODevice::Truncate));
        f.write("{\"display_off\":0,\"require_password\":5,\"sleep_ac\":30,\"keep_on_media\":false}");
        f.close();
        Taos::Session session{Taos::ClientOptions()};
        Taos::registerQmlTypes();
        Taos::Store::registerStoreQmlTypes();
        Taos::AppContext context(&session, u"my.taos.settings"_s);
        context.setStyle(rig.ctx->style());
        QQmlApplicationEngine engine;
        context.setEngine(&engine);
        qmlRegisterSingletonInstance("Taos", 1, 0, "Taos", &context);
        qmlRegisterSingletonInstance("Taos.Settings", 1, 0, "Settings", rig.ctx);
        engine.addImportPath(u"qrc:/taos/qml"_s);
        engine.load(QUrl(u"qrc:/my.taos.settings/Main.qml"_s));
        QVERIFY(!engine.rootObjects().isEmpty());
        auto *w = qobject_cast<QQuickWindow *>(engine.rootObjects().first());
        QVERIFY(w);
        w->resize(900, 640);
        w->show();
        QVERIFY(QTest::qWaitForWindowExposed(w));
        rig.ctx->nav()->navigate(u"lock"_s);
        QTest::qWait(700);
        QQuickItem *saver = labelled(w->contentItem(), u"Start screensaver after"_s);
        QVERIFY(saver);
        const int beforeSaver = rig.ctx->power()->saverStart();
        Q_UNUSED(beforeSaver);
        saver->forceActiveFocus();
        QTest::keyClick(w, Qt::Key_Down);   // move to next choice and commit
        QTest::qWait(100);
        QFile r(file);
        QVERIFY(r.open(QIODevice::ReadOnly));
        const QJsonObject o = QJsonDocument::fromJson(r.readAll()).object();
        QVERIFY(o.contains("saver_start"));
        QCOMPARE(o["display_off"].toInt(-1), 0);
        QCOMPARE(o["require_password"].toInt(99), 5);
        QCOMPARE(o["sleep_ac"].toInt(-1), 30);
        QCOMPARE(o["keep_on_media"].toBool(true), false);

        // the orbs with beams, by hand: the processor's drop down and a switch
        QQuickItem *cpu = labelled(w->contentItem(), u"Processor"_s);
        QQuickItem *net = labelled(w->contentItem(), u"Network"_s);
        QVERIFY(cpu && net);
        QCOMPARE(cpu->property("displayText").toString(), u"One orb"_s);
        QVERIFY(!net->property("checked").toBool());
        cpu->forceActiveFocus();
        QTest::keyClick(w, Qt::Key_Down);
        QCOMPARE(rig.ctx->power()->beamCpu(), u"cores"_s);
        QCOMPARE(cpu->property("displayText").toString(), u"Every core"_s);
        net->forceActiveFocus();
        QTest::keyClick(w, Qt::Key_Space);
        QVERIFY(rig.ctx->power()->beamNet());
        QVERIFY(net->property("checked").toBool());

        // every row of the page has an accessible name
        const QList<QQuickItem *> rows = settingRows(w->contentItem());
        QVERIFY(!rows.isEmpty());
        for (QQuickItem *row : rows) {
            const QString name = row->property("title").toString();
            QVERIFY2(!name.isEmpty(), qPrintable(QStringLiteral("row missing accessible name: %1").arg(row->property("settingId").toString())));
        }
    }
};

QTEST_MAIN(TestLockPage)
#include "tst_lockpage.moc"
