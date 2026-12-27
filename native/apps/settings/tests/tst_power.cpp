// SPDX-License-Identifier: AGPL-3.0-or-later
// Lock and screen: the settings the page shows and writes (power.json, shared with the taos-power service).
#include <QJsonDocument>
#include <QProcess>
#include <QScopeGuard>
#include <QJsonObject>
#include <QSignalSpy>
#include <QTemporaryDir>
#include <QtTest>

#include <fcntl.h>
#include <sys/file.h>
#include <sys/prctl.h>
#include <unistd.h>

#include "filesettings.h"
#include "powersettings.h"

using namespace TaosSettings;

static QJsonObject readJson(const QString &p)
{
    QFile f(p);
    return f.open(QIODevice::ReadOnly) ? QJsonDocument::fromJson(f.readAll()).object() : QJsonObject();
}
static void writeText(const QString &p, const QByteArray &t)
{
    QDir().mkpath(QFileInfo(p).absolutePath());
    QFile f(p);
    QVERIFY(f.open(QIODevice::WriteOnly | QIODevice::Truncate));
    f.write(t);
}

class TestPower : public QObject {
    Q_OBJECT
private slots:
    void defaultsMatchTheService() {
        QTemporaryDir d;
        PowerSettings p(d.path() + "/power.json", false, d.path() + "/none");
        QCOMPARE(p.displayOff(), 10);
        QCOMPARE(p.requirePassword(), 0);
        QCOMPARE(p.saverStart(), 0);
        QCOMPARE(p.sleepAc(), 0);
        QCOMPARE(p.sleepBattery(), 0);
        QVERIFY(p.keepOnMedia());
        QVERIFY(p.dimBeforeOff());
        QVERIFY(!p.hasBattery());
    }
    void setWritesTheKeysTheServiceReadsAndKeepsOthers() {
        QTemporaryDir d;
        const QString file = d.path() + "/config/power.json";
        writeText(file, "{\"future_key\":[1,2]}");
        PowerSettings p(file, false, d.path() + "/none");
        QVERIFY(p.set("display_off", 0));            // never
        QVERIFY(p.set("require_password", -1));      // never
        QVERIFY(p.set("sleep_ac", 30));
        QVERIFY(p.set("keep_on_media", false));
        const QJsonObject o = readJson(file);
        QCOMPARE(o["display_off"].toInt(-5), 0);
        QCOMPARE(o["require_password"].toInt(), -1);
        QCOMPARE(o["sleep_ac"].toInt(), 30);
        QCOMPARE(o["keep_on_media"].toBool(true), false);
        QCOMPARE(o["future_key"].toArray().size(), 2);
        QCOMPARE(p.displayOff(), 0);
        QCOMPARE(p.requirePassword(), -1);
        QVERIFY(!p.keepOnMedia());
    }
    void theOrbsWithBeams() {
        QTemporaryDir d;
        const QString file = d.path() + "/power.json";
        PowerSettings p(file, false, d.path() + "/none");
        QCOMPARE(p.beamCpu(), QString("one"));
        QVERIFY(p.beamGpu() && p.beamRam() && p.beamDisk() && p.beamCore());
        QVERIFY(!p.beamNet());
        QVERIFY(!p.set("beam_cpu", "all"));
        QVERIFY(!QFile::exists(file));
        QVERIFY(p.set("beam_cpu", "cores"));
        QCOMPARE(p.beamCpu(), QString("cores"));
        const auto check = [&](const QString &key, bool (PowerSettings::*read)() const) {
            for (const bool on : {false, true}) {
                QVERIFY(p.set(key, on));
                QCOMPARE((p.*read)(), on);
                QCOMPARE(readJson(file)[key].toBool(!on), on);
            }
        };
        check("beam_gpu", &PowerSettings::beamGpu);
        check("beam_ram", &PowerSettings::beamRam);
        check("beam_disk", &PowerSettings::beamDisk);
        check("beam_net", &PowerSettings::beamNet);
        check("beam_core", &PowerSettings::beamCore);
        writeText(file, "{\"beam_cpu\":3,\"beam_gpu\":\"off\"}");   // not understood: the default
        PowerSettings again(file, false, d.path() + "/none");
        QCOMPARE(again.beamCpu(), QString("one"));
        QVERIFY(again.beamGpu());
    }
    void badValuesAreRefusedAndWriteNothing() {
        QTemporaryDir d;
        const QString file = d.path() + "/power.json";
        PowerSettings p(file, false, d.path() + "/none");
        QVERIFY(!p.set("display_off", -1));
        QVERIFY(!p.set("display_off", 1441));
        QVERIFY(!p.set("display_off", "soon"));
        QVERIFY(!p.set("require_password", -2));
        QVERIFY(!p.set("nope", 1));
        QVERIFY(!QFile::exists(file));
    }
    void aWrongValueInTheFileReadsAsTheDefault() {
        QTemporaryDir d;
        const QString file = d.path() + "/power.json";
        writeText(file, "{\"display_off\":\"ten\",\"sleep_ac\":99999,\"dim_before_off\":3,\"require_password\":15}");
        PowerSettings p(file, false, d.path() + "/none");
        QCOMPARE(p.displayOff(), 10);
        QCOMPARE(p.sleepAc(), 0);
        QVERIFY(p.dimBeforeOff());
        QCOMPARE(p.requirePassword(), 15);
    }
    // The same table as tests/session/test_taos_power_saver.py: the page shows what the service does.
    void withAScreensaverTheValuesMatchTheService_data() {
        QTest::addColumn<QByteArray>("text");
        QTest::addColumn<int>("saver");
        QTest::addColumn<int>("password");
        QTest::addColumn<int>("off");
        QTest::newRow("no saver key") << QByteArray("{\"display_off\":5}") << 0 << 0 << 5;
        QTest::newRow("saver off") << QByteArray("{\"saver_start\":0}") << 0 << 0 << 10;
        QTest::newRow("saver on") << QByteArray("{\"saver_start\":10}") << 10 << 5 << 0;
        QTest::newRow("delay set") << QByteArray("{\"saver_start\":10,\"require_password\":0}") << 10 << 0 << 0;
        QTest::newRow("display set") << QByteArray("{\"saver_start\":10,\"display_off\":30}") << 10 << 5 << 30;
        QTest::newRow("broken delay") << QByteArray("{\"saver_start\":10,\"require_password\":\"soon\"}") << 10 << 0 << 0;
        QTest::newRow("broken display") << QByteArray("{\"saver_start\":10,\"display_off\":-1}") << 10 << 5 << 10;
        QTest::newRow("broken saver") << QByteArray("{\"saver_start\":\"ten\",\"display_off\":0}") << 10 << 0 << 0;
        QTest::newRow("negative saver") << QByteArray("{\"saver_start\":-1}") << 10 << 0 << 10;
        QTest::newRow("huge saver") << QByteArray("{\"saver_start\":99999}") << 10 << 0 << 10;
        QTest::newRow("whole float saver") << QByteArray("{\"saver_start\":10.0}") << 10 << 5 << 0;
        QTest::newRow("half minute saver") << QByteArray("{\"saver_start\":10.5,\"display_off\":0}") << 10 << 0 << 0;
        QTest::newRow("unreadable") << QByteArray("not json") << 0 << 0 << 10;
    }
    void withAScreensaverTheValuesMatchTheService() {
        QFETCH(QByteArray, text);
        QFETCH(int, saver);
        QFETCH(int, password);
        QFETCH(int, off);
        QTemporaryDir d;
        writeText(d.path() + "/power.json", text);
        PowerSettings p(d.path() + "/power.json", false, d.path() + "/none");
        QCOMPARE(p.saverStart(), saver);
        QCOMPARE(p.requirePassword(), password);
        QCOMPARE(p.displayOff(), off);
    }
    void saverNoteTellsTheRealLockTime() {
        QTemporaryDir d;
        const QByteArray before = qgetenv("XDG_RUNTIME_DIR");
        qputenv("XDG_RUNTIME_DIR", QFile::encodeName(d.path()));
        QCOMPARE(::prctl(PR_SET_NAME, "a) (b 1 2"), 0);
        const auto restore = qScopeGuard([&] { qputenv("XDG_RUNTIME_DIR", before); ::prctl(PR_SET_NAME, "tst_power"); });
        QFile stat(QStringLiteral("/proc/self/stat"));
        QVERIFY(stat.open(QIODevice::ReadOnly));
        const QByteArray line = stat.readAll();
        const QByteArray start = line.mid(line.lastIndexOf(')') + 2).split(' ').value(19);
        const auto writeState = [&](const QByteArray &tmpl) {
            if (tmpl.isEmpty()) { QFile::remove(d.path() + "/taos-power/state.json"); return; }
            writeText(d.path() + "/taos-power/state.json",
                      QByteArray(tmpl).replace("%1", QByteArray::number(QCoreApplication::applicationPid())).replace("%2", start));
        };
        const QByteArray good = "{\"pid\":%1,\"start\":%2,\"rules\":3,\"engine\":\"running\"}";
        writeState(good);

        // saver 10 + password 5 + display never gives 15
        writeText(d.path() + "/power.json", "{\"saver_start\":10,\"require_password\":5,\"display_off\":0}");
        {
            PowerSettings p(d.path() + "/power.json", false, d.path() + "/none");
            QCOMPARE(p.property("saverNote").toString(), QStringLiteral("Your password is needed after 15 minutes without use."));
        }
        // saver 10 + password 5 + display 3 gives 8
        writeText(d.path() + "/power.json", "{\"saver_start\":10,\"require_password\":5,\"display_off\":3}");
        {
            PowerSettings p(d.path() + "/power.json", false, d.path() + "/none");
            QCOMPARE(p.property("saverNote").toString(), QStringLiteral("Your password is needed after 8 minutes without use."));
        }
        // password at once with saver 10 gives 10
        writeText(d.path() + "/power.json", "{\"saver_start\":10,\"require_password\":0,\"display_off\":0}");
        {
            PowerSettings p(d.path() + "/power.json", false, d.path() + "/none");
            QCOMPARE(p.property("saverNote").toString(), QStringLiteral("Your password is needed after 10 minutes without use."));
        }
        // password never gives the other sentence
        writeText(d.path() + "/power.json", "{\"saver_start\":10,\"require_password\":-1,\"display_off\":0}");
        {
            PowerSettings p(d.path() + "/power.json", false, d.path() + "/none");
            QCOMPARE(p.property("saverNote").toString(), QStringLiteral("Your password is not asked for."));
        }
        // service that does not count gives an empty note
        writeState(QByteArray(good).replace("running", "waiting for the compositor"));
        writeText(d.path() + "/power.json", "{\"saver_start\":10,\"require_password\":5,\"display_off\":0}");
        {
            PowerSettings p(d.path() + "/power.json", false, d.path() + "/none");
            QVERIFY(p.property("saverNote").toString().isEmpty());
        }
    }
    void turningTheScreensaverOnWritesOnlyThatKey() {
        QTemporaryDir d;
        const QString file = d.path() + "/power.json";
        PowerSettings p(file, false, d.path() + "/none");
        QVERIFY(p.set("saver_start", 10));
        QCOMPARE(readJson(file), (QJsonObject{{"saver_start", 10}}));
        QCOMPARE(p.requirePassword(), 5);
        QCOMPARE(p.displayOff(), 0);
        QVERIFY(p.set("saver_start", 0));
        QCOMPARE(p.requirePassword(), 0);
        QCOMPARE(p.displayOff(), 10);
        QVERIFY(!p.set("saver_start", -1));
        QVERIFY(!p.set("saver_start", 1441));
    }
    void turningItOnOverAnUnreadableFileKeepsTheImmediatePassword() {
        QTemporaryDir d;
        const QString file = d.path() + "/power.json";
        writeText(file, "{broken");
        PowerSettings p(file, false, d.path() + "/none");
        QVERIFY(p.set("saver_start", 10));
        QCOMPARE(p.requirePassword(), 0);
    }
    // ---- a lost require_password must never mean a later lock ----
    void aChangeThePageHasNotSeenSurvives() {
        QTemporaryDir d;
        const QString file = d.path() + "/power.json";
        PowerSettings p(file, false, d.path() + "/none");          // no watcher: its copy is as old as can be
        writeText(file, "{\"require_password\":0}");              // `taos-power set require_password immediately`
        QVERIFY(p.set("saver_start", 10));
        QCOMPARE(readJson(file), (QJsonObject{{"require_password", 0}, {"saver_start", 10}}));
        QCOMPARE(p.requirePassword(), 0);
    }
    void aBrokenFileThenAnotherKeyThenTheScreensaverLocksAtOnce() {
        QTemporaryDir d;
        const QString file = d.path() + "/power.json";
        writeText(file, "{broken");
        PowerSettings p(file, false, d.path() + "/none");
        QVERIFY(p.set("display_off", 30));
        QCOMPARE(readJson(file), (QJsonObject{{"display_off", 30}, {"require_password", 0}}));
        QVERIFY(p.set("saver_start", 10));
        QCOMPARE(p.requirePassword(), 0);
        writeText(file, "[1]");                                    // broken after the page read it
        QVERIFY(p.set("keep_on_media", false));
        QCOMPARE(readJson(file), (QJsonObject{{"keep_on_media", false}, {"require_password", 0}}));
    }
    void thePageAndTheCommandLineAtTheSameTimeBothKeepTheirKeys() {
        QTemporaryDir d;
        const QString file = d.path() + "/power.json";
        writeText(file, "{}");
        PowerSettings p(file, false, d.path() + "/none");
        QProcess other;
        other.setProcessChannelMode(QProcess::ForwardedErrorChannel);
        other.start("python3", {"-B", "-c",
            "import sys, time; sys.path.insert(0, sys.argv[1]); from taos_power import settings\n"
            "print('go', flush=True)\n"
            "for i in range(300): settings.store('other%d' % i, i, sys.argv[2]); time.sleep(0.02)",
            QStringLiteral(TAOS_POWER_LIB), file});
        QVERIFY(other.waitForReadyRead(30000));
        int rounds = 0;
        do {
            // A polled lock is not fair: a save may be refused after its second. Refused is allowed, lost is not.
            bool saved = false;
            for (int t = 0; t < 10 && !saved; ++t)
                saved = p.set("sleep_ac", 1 + rounds % 100);
            QVERIFY2(saved, qPrintable(p.errorText()));
            ++rounds;
            other.waitForFinished(1);     // false once it has ended, so the state is what ends the loop
        } while ((other.state() != QProcess::NotRunning || rounds < 300) && rounds < 20000);
        QCOMPARE(other.state(), QProcess::NotRunning);
        QCOMPARE(other.exitCode(), 0);
        const QJsonObject o = readJson(file);
        QCOMPARE(o["sleep_ac"].toInt(), 1 + (rounds - 1) % 100);
        int kept = 0;
        for (int i = 0; i < 300; ++i)
            kept += o.contains(QStringLiteral("other%1").arg(i)) ? 1 : 0;
        QCOMPARE(kept, 300);
    }
    void aLockNobodyGivesBackIsAVisibleErrorAndNothingIsWritten() {
        QTemporaryDir d;
        const QString file = d.path() + "/power.json";
        writeText(file, "{\"require_password\":0}");
        PowerSettings p(file, true, d.path() + "/none");
        const int fd = ::open(QFile::encodeName(file + ".lock").constData(), O_RDWR | O_CREAT, 0600);
        QVERIFY(fd >= 0);
        QCOMPARE(::flock(fd, LOCK_EX), 0);
        QElapsedTimer t;
        t.start();
        QVERIFY(!p.set("saver_start", 10));
        QVERIFY(t.elapsed() < 5000);
        QVERIFY(!p.errorText().isEmpty());
        QCOMPARE(readJson(file), (QJsonObject{{"require_password", 0}}));
        ::close(fd);
        writeText(d.path() + "/unrelated", "x");                  // the folder watch must not wipe the message
        QTest::qWait(300);
        QVERIFY(!p.errorText().isEmpty());
        QVERIFY(p.set("saver_start", 10));
        QVERIFY(p.errorText().isEmpty());
        QVERIFY(!QFile::exists(file + ".lock"));
    }
    void theRuleIsForThePowerFileOnly() {
        QTemporaryDir d;
        const QString file = d.path() + "/dock.json";
        writeText(file, "{broken");
        DockSettings dock(file, false);
        QVERIFY(dock.set("autohide", true));
        QCOMPARE(readJson(file), (QJsonObject{{"autohide", true}}));
        QVERIFY(!QFile::exists(file + ".lock"));
    }
    // The service from before an update ignores saver_start: the page must not hide its warning for it.
    void theNotesPromiseAScreensaverLockOnlyFromAServiceThatKnowsIt_data() {
        QTest::addColumn<QByteArray>("state");        // state.json; %1 is this process, %2 its start time
        QTest::addColumn<bool>("counts");
        QTest::addColumn<QString>("says");
        const QString signIn = QStringLiteral("Sign out and in once"), off = QStringLiteral("screen timer is not connected");
        const QByteArray good = "{\"pid\":%1,\"start\":%2,\"rules\":3,\"engine\":\"running\"}";
        QTest::newRow("knows the rule") << good << true << QString();
        QTest::newRow("not connected") << QByteArray(good).replace("running", "waiting for the compositor") << false << off;
        QTest::newRow("another start time") << QByteArray(good).replace("%2", "1") << false << signIn;
        QTest::newRow("no start time") << QByteArray(good).replace(",\"start\":%2", "") << false << signIn;
        QTest::newRow("old service") << QByteArray("{\"pid\":%1,\"engine\":\"running\"}") << false << signIn;
        QTest::newRow("15 minute service") << QByteArray(good).replace("\"rules\":3", "\"rules\":2") << false << signIn;
        QTest::newRow("dead service") << QByteArray(good).replace("%1", "999999999") << false << signIn;
        QTest::newRow("no service") << QByteArray() << false << signIn;
    }
    void theNotesPromiseAScreensaverLockOnlyFromAServiceThatKnowsIt() {
        QFETCH(QByteArray, state);
        QFETCH(bool, counts);
        QFETCH(QString, says);
        QTemporaryDir d;
        const QByteArray before = qgetenv("XDG_RUNTIME_DIR");
        qputenv("XDG_RUNTIME_DIR", QFile::encodeName(d.path()));
        QCOMPARE(::prctl(PR_SET_NAME, "a) (b 1 2"), 0);        // the start time is found after the LAST bracket
        const auto restore = qScopeGuard([&] { qputenv("XDG_RUNTIME_DIR", before); ::prctl(PR_SET_NAME, "tst_power"); });
        QFile stat(QStringLiteral("/proc/self/stat"));
        QVERIFY(stat.open(QIODevice::ReadOnly));
        const QByteArray line = stat.readAll();
        const QByteArray start = line.mid(line.lastIndexOf(')') + 2).split(' ').value(19);
        if (!state.isEmpty())
            writeText(d.path() + "/taos-power/state.json",
                      state.replace("%1", QByteArray::number(QCoreApplication::applicationPid())).replace("%2", start));
        writeText(d.path() + "/power.json", "{\"saver_start\":10,\"display_off\":0}");
        PowerSettings p(d.path() + "/power.json", false, d.path() + "/none");
        const QString display = p.property("displayNote").toString();
        const QString lock = p.property("lockNote").toString();
        QCOMPARE(display.contains("never locks by itself"), !counts);
        QCOMPARE(display.contains("Sign out and in once"), says.startsWith("Sign"));
        QCOMPARE(display.contains("screen timer is not connected"), says.startsWith("screen"));
        QCOMPARE(lock.contains("screensaver starts"), counts);
        writeText(d.path() + "/plain.json", "{\"display_off\":0}");           // no screensaver: as before
        PowerSettings plain(d.path() + "/plain.json", false, d.path() + "/none");
        QVERIFY(plain.property("displayNote").toString().contains("never locks by itself"));
        QVERIFY(!plain.property("displayNote").toString().contains("Sign out"));
    }
    void followsTheCommandLine() {
        QTemporaryDir d;
        const QString file = d.path() + "/power.json";
        PowerSettings p(file, true, d.path() + "/none");
        QSignalSpy sp(&p, &PowerSettings::changed);
        writeText(file, "{\"display_off\":2}");           // `taos-power set display_off 2` from an agent
        QTRY_COMPARE_WITH_TIMEOUT(p.displayOff(), 2, 5000);
        QVERIFY(!sp.isEmpty());
        writeText(file, "not json");
        QTRY_VERIFY_WITH_TIMEOUT(!p.errorText().isEmpty(), 5000);
        QCOMPARE(p.displayOff(), 10);
    }
    void batteryRowsOnlyWhenABatteryExists() {
        QTemporaryDir d;
        QDir().mkpath(d.path() + "/ps/AC");
        writeText(d.path() + "/ps/AC/type", "Mains\n");
        PowerSettings desktop(d.path() + "/a.json", false, d.path() + "/ps");
        QVERIFY(!desktop.hasBattery());
        QDir().mkpath(d.path() + "/ps/BAT0");
        writeText(d.path() + "/ps/BAT0/type", "Battery\n");
        PowerSettings laptop(d.path() + "/b.json", false, d.path() + "/ps");
        QVERIFY(laptop.hasBattery());
        QDir().mkpath(d.path() + "/ps2/hidpp_battery_0");     // a mouse's battery is not the computer's
        writeText(d.path() + "/ps2/hidpp_battery_0/type", "Battery\n");
        writeText(d.path() + "/ps2/hidpp_battery_0/scope", "Device\n");
        PowerSettings mouse(d.path() + "/c.json", false, d.path() + "/ps2");
        QVERIFY(!mouse.hasBattery());
    }
    void lockNowRunsTheLockCommand() {
        QTemporaryDir d;
        const QString marker = d.path() + "/locked";
        PowerSettings p(d.path() + "/power.json", false, d.path() + "/none", {"touch", marker});
        p.lockNow();
        QTRY_VERIFY_WITH_TIMEOUT(QFile::exists(marker), 5000);
    }
};

QTEST_GUILESS_MAIN(TestPower)
#include "tst_power.moc"
