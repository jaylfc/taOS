// SPDX-License-Identifier: AGPL-3.0-or-later
// The two switches of the phone's panel that belong to KWin, without the panel: what they ask for, what they believe.
#include <QSignalSpy>
#include <QTemporaryDir>
#include <QtTest>

#include "fakekwin.h"

using namespace Qt::StringLiterals;

class TestQuickSwitch : public QObject {
    Q_OBJECT
    QTemporaryDir tmp;
    FakeKwin kwin;
    const QuickSwitch::HasProgram all = [](const QString &) { return true; };
private slots:
    void init() {
        kwin = FakeKwin();
        kwin.file = tmp.path() + u"/kwinoutputconfig.json"_s;
        kwin.setTurns("Never");
    }
    void theLastOfQuickTapsWins() {
        NightLight n(kwin.runner(this), all);
        n.refresh();
        QTRY_VERIFY(n.available());
        n.set(true);
        n.set(false);
        n.set(true);
        n.set(false);
        QTRY_VERIFY(!kwin.night && !n.on());
        QTest::qWait(50);
        QVERIFY(!kwin.night && !n.on() && n.errorText().isEmpty());
        QCOMPARE(kwin.writes.size(), 3);   // on (two lines) and off once, not every tap
    }
    void aNotificationKwinMissedIsSentAgain() {
        kwin.missesOne = true;
        NightLight n(kwin.runner(this), all);
        n.refresh();
        QTRY_VERIFY(n.available());
        QSignalSpy said(&n, &QuickSwitch::announcement);
        for (const bool on : {true, false}) {
            n.set(on);
            QTRY_COMPARE(said.count(), on ? 1 : 2);
            QCOMPARE(kwin.night, on);
            QCOMPARE(n.on(), on);
            QVERIFY(n.errorText().isEmpty());
        }
        QCOMPARE(kwin.told, 2);
    }
    void aKwinThatHeardIsNotToldTwice() {
        NightLight n(kwin.runner(this), all);
        n.refresh();
        QTRY_VERIFY(n.available());
        n.set(true);
        QTRY_VERIFY(kwin.night && n.on());
        QTest::qWait(50);
        QCOMPARE(kwin.told, 0);
    }
    void aTapDuringALookIsNotLost() {
        AutoRotation r(kwin.file, kwin.runner(this), all);
        r.refresh();
        NightLight n(kwin.runner(this), all);
        n.refresh();
        QTRY_VERIFY(n.available());
        n.refresh();
        n.set(true);
        QTRY_VERIFY(kwin.night && n.on());
    }
    void withoutItsProgramsThereIsNoSwitch_data() {
        QTest::addColumn<QString>("missing");
        for (const char *p : {"kwriteconfig6", "busctl", "kscreen-doctor"}) QTest::newRow(p) << QString::fromLatin1(p);
    }
    void withoutItsProgramsThereIsNoSwitch() {
        QFETCH(QString, missing);
        const auto has = [missing](const QString &p) { return p != missing; };
        NightLight n(kwin.runner(this), has);
        AutoRotation r(kwin.file, kwin.runner(this), has);
        n.refresh();
        r.refresh();
        QTest::qWait(50);
        QCOMPARE(n.available(), missing == u"kscreen-doctor"_s);
        QCOMPARE(r.available(), missing != u"kscreen-doctor"_s);
        n.set(true);
        r.set(true);
        QTest::qWait(50);
        QCOMPARE(kwin.night, missing == u"kscreen-doctor"_s);
    }
    void aComputerWithoutAnOwnScreenDoesNotTurn_data() {
        QTest::addColumn<QByteArray>("file");
        QTest::newRow("a monitor only") << QByteArray(R"([{"name":"outputs","data":[{"connectorName":"HDMI-A-1","autoRotation":"Always"}]}])");
        QTest::newRow("an older KWin") << QByteArray(R"([{"name":"outputs","data":[{"connectorName":"DSI-1"}]}])");
        QTest::newRow("half a file") << QByteArray("[{\"name\":\"outputs\",\"data\":[{\"connec");
        QTest::newRow("empty") << QByteArray();
    }
    void aComputerWithoutAnOwnScreenDoesNotTurn() {
        QFETCH(QByteArray, file);
        QFile f(kwin.file);
        QVERIFY(f.open(QIODevice::WriteOnly));
        f.write(file);
        f.close();
        AutoRotation r(kwin.file, kwin.runner(this), all);
        r.refresh();
        QVERIFY(!r.available());
    }
    void aChangeThatTookIsNoErrorWhateverTheProgramSaid() {
        kwin.angry = true;
        AutoRotation r(kwin.file, kwin.runner(this), all);
        r.refresh();
        QVERIFY(r.available());
        QSignalSpy said(&r, &QuickSwitch::announcement);
        r.set(true);
        QTRY_COMPARE(said.count(), 1);
        QVERIFY(r.on());
        QCOMPARE(r.errorText(), QString());
        QCOMPARE(said.first().first().toString(), u"The screen turns with the phone"_s);
    }
    void aRealProgramAnswersOnceHoweverItEnds_data() {
        QTest::addColumn<QString>("line");
        QTest::addColumn<bool>("ok");
        QTest::newRow("good") << u"echo b true"_s << true;
        QTest::newRow("bad") << u"echo wrong >&2; exit 3"_s << false;
        QTest::newRow("crash") << u"kill -SEGV $$"_s << false;
    }
    void aRealProgramAnswersOnceHoweverItEnds() {
        QFETCH(QString, line);
        QFETCH(bool, ok);
        int answers = 0;
        bool good = !ok;
        QByteArray text;
        QuickSwitch::processRunner(this)(u"sh"_s, {u"-c"_s, line}, [&](bool k, const QByteArray &out) { ++answers; good = k; text = out; });
        QTRY_COMPARE(answers, 1);
        QTest::qWait(100);
        QCOMPARE(answers, 1);
        QCOMPARE(good, ok);
        if (line.contains(u"wrong"_s)) QCOMPARE(text, QByteArray("wrong\n"));   // its errors are heard too
    }
    void aProgramThatIsNotThereAnswersToo() {
        int answers = 0;
        QuickSwitch::processRunner(this)(u"/nowhere/at/all"_s, {}, [&](bool ok, const QByteArray &) { answers += ok ? 100 : 1; });
        QTRY_COMPARE(answers, 1);
    }
    void aProgramThatHangsIsEnded() {
        int answers = 0;
        QuickSwitch::processRunner(this)(u"sleep"_s, {u"60"_s}, [&](bool ok, const QByteArray &) { answers += ok ? 100 : 1; });
        QTRY_COMPARE_WITH_TIMEOUT(answers, 1, 8000);
    }
};

QTEST_GUILESS_MAIN(TestQuickSwitch)
#include "test_quickswitch.moc"
