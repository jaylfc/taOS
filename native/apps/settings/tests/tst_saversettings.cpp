// SPDX-License-Identifier: AGPL-3.0-or-later
// Settings > Lock and screen > Screensaver: the rows of this computer's account from the hub's own answers, the
// switches that change them, and the states the page shows (no row yet, more than one computer, a refused save).
// A fake controller on 127.0.0.1 (fake_saver_controller.py); nothing touches the real controller.
#include <QCoreApplication>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QSignalSpy>
#include <QTemporaryDir>
#include <QtTest>

#include "apphost.h"
#include "rig.h"
#include "saversettings.h"
#include "taosqt/client.h"

using namespace Qt::StringLiterals;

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
            {u"local_uid"_s, 1000}, {u"shown"_s, 1},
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
        QCOMPARE(s->rows().first().toMap().value(u"this_one"_s).toBool(), found);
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
            {u"local_uid"_s, 1000}, {u"shown"_s, 0},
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
            {u"local_uid"_s, 1000}, {u"shown"_s, 1},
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
};

QTEST_MAIN(TstSaverSettings)
#include "tst_saversettings.moc"