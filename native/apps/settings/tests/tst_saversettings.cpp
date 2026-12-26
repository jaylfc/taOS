// SPDX-License-Identifier: AGPL-3.0-or-later
// Settings > Lock and screen > Screensaver: the rows of this computer's account from the hub's own answers, the
// switches that change them, and the states the page shows (no row yet, more than one computer, a refused save).
// A fake controller on 127.0.0.1 (fake_saver_controller.py); nothing touches the real controller.
#include <QCoreApplication>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QQmlApplicationEngine>
#include <QQuickItem>
#include <QQuickWindow>
#include <QSignalSpy>
#include <QTemporaryDir>
#include <QtQml/qqml.h>
#include <QtTest>

#include <memory>
#include <unistd.h>

#include "apphost.h"
#include "rig.h"
#include "saversettings.h"
#include "storeengine.h"
#include "taosqt/appcontext.h"
#include "taosqt/client.h"
#include "taosqt/qmlregister.h"
#include "taosqt/session.h"

using namespace Qt::StringLiterals;

// A row as the hub stores it.
static QJsonObject saverRow(const QString &computer, int uid, const QString &locked = u"none"_s, int seen = 1,
                            const QString &pairing = u"abc"_s)
{
    return {{u"node_did"_s, u"worker:"_s + computer + u":"_s + pairing}, {u"local_uid"_s, uid}, {u"shown"_s, 1},
            {u"open_level"_s, u"all"_s}, {u"locked_level"_s, locked}, {u"last_seen"_s, seen}};
}

// The visible item with this property value.
static QQuickItem *itemWith(QQuickItem *from, const char *name, const QString &value)
{
    if (from->isVisible() && from->property(name).toString() == value)
        return from;
    for (QQuickItem *child : from->childItems())
        if (QQuickItem *found = itemWith(child, name, value))
            return found;
    return nullptr;
}

class TstSaverSettings : public QObject {
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    QTemporaryDir m_tmp;

    TaosSettings::SaverSettings *saver(Taos::Client *client)
    {
        auto *s = new TaosSettings::SaverSettings;
        s->setClient(client);
        return s;
    }

private Q_SLOTS:
    void initTestCase()
    {
        QVERIFY(m_tmp.isValid());
        m_fake = new FakeHost;
        QVERIFY2(m_fake->ok(), "the fake controller did not start");
    }
    void cleanupTestCase() { delete m_fake; }

    // The rows of this computer's account are found by what the hub offers: the row whose `computer` names this
    // machine. When it cannot be known, the rows are listed with their names instead.
    void thisComputersRowIsFound_data()
    {
        QTest::addColumn<QString>("computer");
        QTest::addColumn<bool>("found");
        QTest::newRow("this machine") << QSysInfo::machineHostName() << true;
        QTest::newRow("another machine") << u"some-other-pi"_s << false;
    }
    void thisComputersRowIsFound()
    {
        QFETCH(QString, computer);
        QFETCH(bool, found);
        const QJsonObject row{
            {u"node_did"_s, u"worker:"_s + computer + u":abc123"_s},
            {u"local_uid"_s, int(::getuid())}, {u"shown"_s, 1},
            {u"open_level"_s, u"all"_s}, {u"locked_level"_s, u"none"_s}};
        m_fake->config(QJsonObject{{u"savers"_s, QJsonArray{row}}});
        Taos::Client client(hostOptions(m_fake->url()));
        auto *s = saver(&client);
        s->refresh();
        QVERIFY(QTest::qWaitFor([&] { return s->phase() != u"loading"_s; }, 8000));
        QCOMPARE(s->phase(), u"ready"_s);
        QCOMPARE(s->rows().size(), 1);
        QCOMPARE(s->rows().first().toMap().value(u"computer"_s).toString(), computer);
        // The row is shown only when the hub named this machine; otherwise the list shows, with the names.
        QCOMPARE(s->thisFound(), found);
        if (!found)
            QVERIFY(s->row().isEmpty());   // no face: the list shows, with the names
        delete s;
    }

    // No row yet (the picture never ran): the page says to start the screensaver once, then choose here.
    void noRowYet()
    {
        m_fake->config(QJsonObject{{u"savers"_s, QJsonArray{}}});
        Taos::Client client(hostOptions(m_fake->url()));
        auto *s = saver(&client);
        s->refresh();
        QVERIFY(QTest::qWaitFor([&] { return s->phase() != u"loading"_s; }, 8000));
        QCOMPARE(s->phase(), u"empty"_s);
        QVERIFY(s->message().contains(u"Start the screensaver once"_s));
        delete s;
    }

    // The switches change the row: shown, and the locked level. The answer is the stored row, not the choice.
    void switchesChangeTheRow()
    {
        const QJsonObject row{
            {u"node_did"_s, u"worker:"_s + QSysInfo::machineHostName() + u":abc"_s},
            {u"local_uid"_s, int(::getuid())}, {u"shown"_s, 0},
            {u"open_level"_s, u"all"_s}, {u"locked_level"_s, u"none"_s}};
        m_fake->config(QJsonObject{{u"savers"_s, QJsonArray{row}}});
        Taos::Client client(hostOptions(m_fake->url()));
        auto *s = saver(&client);
        s->refresh();
        QVERIFY(QTest::qWaitFor([&] { return s->phase() == u"ready"_s; }, 8000));
        QCOMPARE(s->row().value(u"shown"_s).toBool(), false);

        QSignalSpy done(s, &TaosSettings::SaverSettings::changed);
        s->set(u"shown"_s, true);
        QVERIFY(done.wait(5000));
        QCOMPARE(s->row().value(u"shown"_s).toBool(), true);
        const QJsonArray calls = m_fake->calls();
        QCOMPARE(calls.size(), 1);
        QCOMPARE(calls.first().toObject().value(u"method"_s).toString(), u"PUT"_s);
        QCOMPARE(calls.first().toObject().value(u"body"_s).toObject().value(u"shown"_s).toBool(), true);

        s->set(u"locked_level"_s, u"names"_s);
        QVERIFY(done.wait(5000));
        QCOMPARE(s->row().value(u"locked_level"_s).toString(), u"names"_s);
        delete s;
    }

    // A refused save shows the error and leaves the stored value.
    void aRefusedSaveShowsTheError()
    {
        const QJsonObject row{
            {u"node_did"_s, u"worker:"_s + QSysInfo::machineHostName() + u":abc"_s},
            {u"local_uid"_s, int(::getuid())}, {u"shown"_s, 1},
            {u"open_level"_s, u"all"_s}, {u"locked_level"_s, u"none"_s}};
        m_fake->config(QJsonObject{{u"savers"_s, QJsonArray{row}}, {u"fail_put"_s, 403}});
        Taos::Client client(hostOptions(m_fake->url()));
        auto *s = saver(&client);
        s->refresh();
        QVERIFY(QTest::qWaitFor([&] { return s->phase() == u"ready"_s; }, 8000));
        QSignalSpy err(s, &TaosSettings::SaverSettings::applyChanged);
        s->set(u"shown"_s, false);
        QVERIFY(err.wait(5000));
        QVERIFY(!s->applyError().isEmpty());
        QCOMPARE(s->row().value(u"shown"_s).toBool(), true);   // the stored value, not the refused choice
        delete s;
    }

    // Two people on one computer, and a computer that was paired twice: the row is the one of this account, and of
    // its rows the one the screensaver used last.
    void theRowIsThisAccountsNewest()
    {
        const QString here = QSysInfo::machineHostName();
        const int me = int(::getuid());
        m_fake->config(QJsonObject{{u"savers"_s, QJsonArray{saverRow(here, me + 1, u"all"_s, 9),
                                                            saverRow(here, me, u"none"_s, 5, u"old"_s),
                                                            saverRow(here, me, u"names"_s, 7, u"new"_s)}}});
        Taos::Client client(hostOptions(m_fake->url()));
        const std::unique_ptr<TaosSettings::SaverSettings> s(saver(&client));
        s->refresh();
        QTRY_COMPARE_WITH_TIMEOUT(s->phase(), u"ready"_s, 8000);
        QCOMPARE(s->row().value(u"local_uid"_s).toInt(), me);
        QCOMPARE(s->row().value(u"node_did"_s).toString(), u"worker:"_s + here + u":new"_s);
    }

    // An account number of seven digits (a company's directory) is written out in the address.
    void aLongAccountNumberIsWrittenOut()
    {
        m_fake->config(QJsonObject{{u"reset"_s, true}});
        m_fake->config(QJsonObject{{u"savers"_s, QJsonArray{saverRow(u"office"_s, 1234567)}}});
        Taos::Client client(hostOptions(m_fake->url()));
        const std::unique_ptr<TaosSettings::SaverSettings> s(saver(&client));
        s->refresh();
        QTRY_COMPARE_WITH_TIMEOUT(s->phase(), u"ready"_s, 8000);
        s->choose(0);
        s->set(u"locked_level"_s, u"all"_s);
        QTRY_COMPARE_WITH_TIMEOUT(s->row().value(u"locked_level"_s).toString(), u"all"_s, 5000);
        QCOMPARE(m_fake->calls().last().toObject().value(u"path"_s).toString(),
                 u"/api/settings/cluster-sso/savers/worker:office:abc/1234567"_s);
    }

    // The real page: this computer is not among the rows, so the person chooses one; the choice changes that row and
    // no other, and a refused save says so on the page.
    void thePageLetsAComputerBeChosen()
    {
        m_fake->config(QJsonObject{{u"reset"_s, true}});
        m_fake->config(QJsonObject{{u"savers"_s, QJsonArray{saverRow(u"kitchen"_s, 1000), saverRow(u"office"_s, 1000)}}});
        Taos::Client client(hostOptions(m_fake->url()));
        Rig rig;
        rig.ctx->saver()->setClient(&client);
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
        w->resize(900, 1000);
        w->show();
        QVERIFY(QTest::qWaitForWindowExposed(w));
        rig.ctx->nav()->navigate(u"lock"_s);
        QTRY_COMPARE_WITH_TIMEOUT(rig.ctx->saver()->phase(), u"ready"_s, 8000);
        QTest::qWait(700);

        QVERIFY(!itemWith(w->contentItem(), "label", u"While locked, show"_s));   // nothing chosen, nothing to switch
        QQuickItem *pick = itemWith(w->contentItem(), "label", u"Computer"_s);
        QVERIFY(pick);
        pick->forceActiveFocus();
        QTest::keyClick(w, Qt::Key_Down);
        QTest::keyClick(w, Qt::Key_Down);
        QCOMPARE(pick->property("displayText").toString(), u"office"_s);
        QQuickItem *level = itemWith(w->contentItem(), "label", u"While locked, show"_s);
        QVERIFY(level);
        QCOMPARE(level->property("displayText").toString(), u"Nothing readable"_s);
        QVERIFY(!itemWith(w->contentItem(), "text", u"Anybody in the room can read it."_s));   // nothing readable
        shot(w, "chosen");

        level->forceActiveFocus();
        QTest::keyClick(w, Qt::Key_Home);
        QTRY_COMPARE_WITH_TIMEOUT(level->property("displayText").toString(), u"Everything"_s, 5000);
        QVERIFY(itemWith(w->contentItem(), "text", u"Anybody in the room can read it."_s));
        QCOMPARE(m_fake->calls().size(), 1);
        QCOMPARE(m_fake->calls().first().toObject().value(u"path"_s).toString(),
                 u"/api/settings/cluster-sso/savers/worker:office:abc/1000"_s);

        m_fake->config(QJsonObject{{u"fail_put"_s, 403}});
        level->forceActiveFocus();
        QTest::keyClick(w, Qt::Key_End);
        QTRY_VERIFY_WITH_TIMEOUT(!rig.ctx->saver()->applyError().isEmpty(), 5000);
        QVERIFY(itemWith(w->contentItem(), "text", rig.ctx->saver()->applyError()));
        QCOMPARE(level->property("displayText").toString(), u"Everything"_s);
        shot(w, "refused");
        w->resize(400, 1000);
        QTest::qWait(300);
        shot(w, "narrow");
        const QRectF at = level->mapRectToScene(QRectF(0, 0, level->width(), level->height()));
        QVERIFY2(at.left() >= 0 && at.right() <= w->width(), "the choice is cut off in a narrow window");
    }

private:
    // SAVER_SHOTS=<folder>: the page as a picture, to look at.
    static void shot(QQuickWindow *w, const char *name)
    {
        const QString dir = qEnvironmentVariable("SAVER_SHOTS");
        if (!dir.isEmpty())
            QVERIFY(w->grabWindow().save(dir + u'/' + QLatin1StringView(name) + u".png"_s));
    }
};

QTEST_MAIN(TstSaverSettings)
#include "tst_saversettings.moc"