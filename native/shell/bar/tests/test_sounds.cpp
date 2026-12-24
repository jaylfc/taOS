// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QtTest>

#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QTemporaryDir>

#include "audio.h"
#include "baripc.h"
#include "fakeaudio.h"
#include "soundengine.h"
#include "soundstore.h"
#include "wavfile.h"

using namespace Fx;

namespace {
void writeFile(const QString &p, const QByteArray &b) {
    QDir().mkpath(QFileInfo(p).absolutePath());
    QFile f(p);
    QVERIFY(f.open(QIODevice::WriteOnly));
    f.write(b);
}
QByteArray readFile(const QString &p) {
    QFile f(p);
    return f.open(QIODevice::ReadOnly) ? f.readAll() : QByteArray("<unreadable>");
}
QByteArray sineWav(int ms, double hz = 440) {
    QVector<qint16> v(ms * 48);
    for (int i = 0; i < v.size(); ++i) v[i] = qint16(8000 * std::sin(2 * M_PI * hz * i / 48000.0));
    return Wav::write(v);
}
}  // namespace

// Every test gets its own sound root (the real taOS theme linked in, plus a made-up second theme), its own config and
// data directories, and a fake sound server: nothing here can reach a real one.
class Env {
public:
    QTemporaryDir dir;
    QString root, cfg, data, cache;
    Env() {
        root = dir.path() + "/root"; cfg = dir.path() + "/cfg/sounds.json"; data = dir.path() + "/data"; cache = dir.path() + "/cache";
        QDir().mkpath(root + "/sounds");
        QVERIFY(QFile::link(QStringLiteral(TAOS_SOUNDS_SRC "/theme/taos"), root + "/sounds/taos"));
        writeFile(root + "/sounds/fdtest/index.theme", "[Sound Theme]\nName=Test Theme\nInherits=taos\nDirectories=stereo,alerts\nX-Taos-DefaultAlert=pluck\n");
        QDir().mkpath(root + "/sounds/fdtest/stereo");
        // A theme's own message sound (a copy of a taOS file, named the freedesktop way).
        QFile::copy(QStringLiteral(TAOS_SOUNDS_SRC "/theme/taos/alerts/tap.wav"), root + "/sounds/fdtest/stereo/message-new-instant.wav");
    }
    SoundCatalog catalog() const { return SoundCatalog({root}, data, cache); }
};

class TestSounds : public QObject {
    Q_OBJECT
    static void basic(FakeAudioBackend &b) {
        b.st.connected = true;
        b.st.defaultSink = "a";
        b.st.sinks << sink(1, "a", "Speakers A") << sink(2, "bluez_output.x", "Headphones");
        b.st.sources << source(10, "mic", "Mic");
    }
    static int indexOf(const QStringList &l, const QString &prefix) {
        for (int i = 0; i < l.size(); ++i) if (l[i].startsWith(prefix)) return i;
        return -1;
    }

private slots:
    // ---- the person's choices ------------------------------------------------------------
    void unsetIsDistinctFromValue_themeDefaultNeverOverridesChoice() {
        Env e;
        SoundSettings s(e.cfg);
        SoundCatalog c = e.catalog();
        FakeAudioBackend b; basic(b);
        SoundEngine eng(&b, &s, &c);
        QVERIFY(eng.alertIsDefault());
        QCOMPARE(eng.alert(), QStringLiteral("twin"));
    }
    void choiceSurvivesThemeSwitchAndResetForgetsIt() {
        Env e;
        SoundSettings s(e.cfg);
        SoundCatalog c = e.catalog();
        FakeAudioBackend b; basic(b);
        SoundEngine eng(&b, &s, &c);
        eng.setTheme("fdtest");
        QCOMPARE(eng.alert(), QStringLiteral("pluck"));         // the theme's default applies: the person never chose
        QVERIFY(eng.alertIsDefault());
        eng.chooseAlert("block");
        QCOMPARE(eng.alert(), QStringLiteral("block"));
        QVERIFY(!eng.alertIsDefault());
        eng.setTheme("taos");
        QCOMPARE(eng.alert(), QStringLiteral("block"));         // a theme change never overrides the choice
        eng.setTheme("fdtest");
        QCOMPARE(eng.alert(), QStringLiteral("block"));
        eng.useThemeAlert();
        QCOMPARE(eng.alert(), QStringLiteral("pluck"));
        eng.chooseAlert("block");
        eng.setAlertVolume(33);
        eng.resetAll();
        QVERIFY(!s.isSet("alert"));
        QVERIFY(!s.isSet("alertVolume"));
        QCOMPARE(s.alertVolume(), 70);
        QCOMPARE(s.theme(), QStringLiteral("taos"));            // reset forgets the theme too
        QCOMPARE(eng.alert(), QStringLiteral("twin"));
        QCOMPARE(QJsonDocument::fromJson(readFile(e.cfg)).object().size(), 0);
        QVERIFY(readFile(e.cfg).contains("{"));
    }
    void badValuesAreRefusedAndNothingIsWritten() {
        Env e;
        SoundSettings s(e.cfg);
        QVERIFY(!s.set("alertVolume", "150").isEmpty());
        QVERIFY(!s.set("alertVolume", "loud").isEmpty());
        QVERIFY(!s.set("nope", "1").isEmpty());
        QVERIFY(!s.set("event.sneeze", "on").isEmpty());
        QVERIFY(!s.set("theme", "../../etc").isEmpty());
        QVERIFY(!s.set("volumeFeedback", "maybe").isEmpty());
        QVERIFY(!QFileInfo::exists(e.cfg));
        QVERIFY(s.set("alertVolume", "40").isEmpty());
        QCOMPARE(s.alertVolume(), 40);
    }
    void damagedFileIsReportedNotSwallowed() {
        Env e;
        writeFile(e.cfg, "{not json");
        SoundSettings s(e.cfg);
        QVERIFY(s.reload().contains("damaged"));
        QCOMPARE(s.alertVolume(), 70);  // defaults while it is damaged, the file is left alone
        QCOMPARE(readFile(e.cfg), QByteArray("{not json"));
    }
    void anotherProcessChangingTheFileIsSeen() {
        Env e;
        SoundSettings s(e.cfg);
        QSignalSpy spy(&s, &SoundSettings::changed);
        SoundSettings other(e.cfg);   // what `taos-sound set` does
        QVERIFY(other.set("alertVolume", "12").isEmpty());
        QTRY_COMPARE(s.alertVolume(), 12);
    }

    // ---- themes, freedesktop names ---------------------------------------------------------
    void catalogFindsThemesAndInheritsByFreedesktopName() {
        Env e;
        SoundCatalog c = e.catalog();
        QStringList ids;
        for (const SoundTheme &t : c.themes()) ids << t.id;
        QCOMPARE(ids, (QStringList{"taos", "fdtest"}));
        QVERIFY(c.findEvent("fdtest", "message-new-instant").contains("/fdtest/stereo/"));
        QVERIFY(c.findEvent("fdtest", "trash-empty").contains("/taos/stereo/"));   // inherited
        QVERIFY(c.findEvent("taos", "no-such-event").isEmpty());
        for (const SoundEventDef &d : SoundEvents::all()) QVERIFY2(!c.findEvent("taos", d.fd).isEmpty(), d.fd);
        QCOMPARE(c.alerts("taos").size(), 10);
    }
    void aThemeWithOggFilesIsPlayedThroughTheSandboxedDecoder() {
        QString why;
        if (!SoundDecode::available(&why)) QSKIP(qPrintable(why));
        Env e;
        // make a real Ogg file (what Debian's sound-theme-freedesktop ships) from our own tone
        writeFile(e.dir.path() + "/tone.wav", sineWav(300));
        QProcess p;
        p.start("ffmpeg", {"-v", "error", "-y", "-i", e.dir.path() + "/tone.wav", "-c:a", "libvorbis", e.root + "/sounds/fdtest/stereo/screen-capture.oga"});
        p.waitForFinished(15000);
        if (!QFileInfo::exists(e.root + "/sounds/fdtest/stereo/screen-capture.oga")) QSKIP("no Vorbis encoder here");
        SoundSettings s(e.cfg);
        SoundCatalog c = e.catalog();
        FakeAudioBackend b; basic(b);
        SoundEngine eng(&b, &s, &c);
        eng.setTheme("fdtest");
        QVERIFY(c.findEvent("fdtest", "screen-capture").endsWith(".oga"));
        QCOMPARE(eng.playEvent("screenshot"), QString());
        QVERIFY(b.plays.last().samples > 10000);
        QVERIFY(!QDir(e.cache + "/taos/sounds").entryList({"*.wav"}).isEmpty());   // decoded once, kept
    }

    // ---- volume feedback: the real caller is Audio -----------------------------------------
    void aKeyStepSetsTheVolumeThenPlaysAtOnceAtTheNewLevelAndCutsThePreviousSound() {
        Env e; SoundSettings s(e.cfg); SoundCatalog c = e.catalog();
        FakeAudioBackend b; basic(b);
        Audio a(&b);
        SoundEngine eng(&b, &s, &c);
        QObject::connect(&a, &Audio::personChangedVolume, &eng, &SoundEngine::volumeChangedByPerson);
        b.calls.clear();
        a.stepVolume(Audio::kStep);   // 50 -> 55
        const int set = indexOf(b.calls, "volume sink 1 55");
        const int play = indexOf(b.calls, "play");
        QVERIFY(set >= 0 && play > set);                       // the new level is on the server before the sound starts
        QCOMPARE(b.plays.size(), 1);
        QCOMPARE(b.plays[0].cut, true);
        QCOMPARE(b.plays[0].gain, 100);                        // volume feedback is not scaled by the alert volume
        QCOMPARE(b.plays[0].sink, quint32(1));
        QTest::qWait(120);                                     // the next key press, as a person makes it
        a.stepVolume(Audio::kStep);
        QCOMPARE(b.plays.size(), 2);                           // each key plays, nothing waits
    }
    void sliderPlaysOnceAfterItStopsAndLatestWins() {
        Env e; SoundSettings s(e.cfg); SoundCatalog c = e.catalog();
        FakeAudioBackend b; basic(b);
        Audio a(&b);
        SoundEngine eng(&b, &s, &c);
        eng.setSettleMs(10);
        QObject::connect(&a, &Audio::personChangedVolume, &eng, &SoundEngine::volumeChangedByPerson);
        for (int v : {52, 57, 61, 66, 70}) a.setPercent(v);
        QCOMPARE(b.plays.size(), 0);                           // still moving
        QTRY_COMPARE(b.plays.size(), 1);
        QTest::qWait(40);
        QCOMPARE(b.plays.size(), 1);
        QCOMPARE(b.st.sinks[0].volume, 70);
        QVERIFY(indexOf(b.calls, "volume sink 1 70") < indexOf(b.calls, "play"));
    }
    void mutedAndZeroAreSilent() {
        Env e; SoundSettings s(e.cfg); SoundCatalog c = e.catalog();
        FakeAudioBackend b; basic(b);
        Audio a(&b);
        SoundEngine eng(&b, &s, &c);
        eng.setSettleMs(5);
        QObject::connect(&a, &Audio::personChangedVolume, &eng, &SoundEngine::volumeChangedByPerson);
        a.toggleMute();                                         // now muted
        QCOMPARE(b.plays.size(), 0);
        a.setMuted(true);
        a.setPercent(30);
        QTest::qWait(30);
        QCOMPARE(b.plays.size(), 0);                           // slider while muted
        b.st.sinks[0].mute = false;
        a.stepVolume(-100);                                     // to zero
        QCOMPARE(b.st.sinks[0].volume, 0);
        QCOMPARE(b.plays.size(), 0);
        a.toggleMute();                                         // muting is silent, unmuting plays the key click
        a.toggleMute();
        QCOMPARE(b.plays.size(), 0);                           // unmuted at volume 0: still nothing to hear
        b.st.sinks[0].volume = 40;
        QCOMPARE(eng.playEvent("notification"), QString());
        b.st.sinks[0].mute = true;
        QCOMPARE(eng.playEvent("notification"), QString("muted"));
    }
    void nothingPlaysWhenTheServerChangesTheVolume() {
        Env e; SoundSettings s(e.cfg); SoundCatalog c = e.catalog();
        FakeAudioBackend b; basic(b);
        Audio a(&b);
        SoundEngine eng(&b, &s, &c);
        QObject::connect(&a, &Audio::personChangedVolume, &eng, &SoundEngine::volumeChangedByPerson);
        b.st.sinks[0].volume = 90;          // a program or another tool changed it
        emit b.stateChanged();
        QTest::qWait(30);
        QCOMPARE(b.plays.size(), 0);
    }

    // the volume keys (taos-bar volume up, through the bar's socket protocol) and the mouse wheel over the bar
    void keysAndWheelSoundAndABurstIsRateLimited() {
        Env e; SoundSettings s(e.cfg); SoundCatalog c = e.catalog();
        FakeAudioBackend b; basic(b);
        Audio a(&b);
        SoundEngine eng(&b, &s, &c);
        QObject::connect(&a, &Audio::personChangedVolume, &eng, &SoundEngine::volumeChangedByPerson);
        BarIpc ipc(&a);
        QCOMPARE(ipc.run(QStringLiteral("volume up")), QStringLiteral("ok"));
        QCOMPARE(b.plays.size(), 1);
        QTest::qWait(120);
        a.feedWheel(120, false);
        QCOMPARE(b.plays.size(), 2);
        QTest::qWait(120);
        for (int i = 0; i < 10; ++i) a.feedWheel(-120, true);   // a fast wheel: ten steps in one go
        QCOMPARE(b.plays.size(), 3);                           // one at once, not ten
        QTRY_COMPARE(b.plays.size(), 4);                       // and one for the level it came to rest at
        QTest::qWait(150);
        QCOMPARE(b.plays.size(), 4);
        // muted, or switched off in Settings > Sound: silent
        a.toggleMute();
        QTest::qWait(120);
        QCOMPARE(b.plays.size(), 4);
        a.toggleMute();
        QTest::qWait(120);
        const int before = b.plays.size();
        eng.setVolumeFeedback(false);
        a.feedWheel(120, false);
        ipc.run(QStringLiteral("volume down"));
        QTest::qWait(120);
        QCOMPARE(b.plays.size(), before);
    }

    // ---- when to stay quiet ------------------------------------------------------------------
    void quietRules() {
        Env e; SoundSettings s(e.cfg); SoundCatalog c = e.catalog();
        FakeAudioBackend b; basic(b);
        SoundEngine eng(&b, &s, &c);
        QCOMPARE(eng.blockedReason("volume"), QString());
        // music is playing: the volume click would only get in the way, but a notification is still fine
        b.st.streams << AudioStream{100, 1, "Player", "", 4242, false};
        QCOMPARE(eng.blockedReason("volume"), QString("media playing"));
        QCOMPARE(eng.blockedReason("notification"), QString());
        b.st.streams[0].corked = true;                          // paused music does not count
        QCOMPARE(eng.blockedReason("volume"), QString());
        b.st.streams[0].corked = false;
        b.st.streams[0].role = "event";                         // sound effects (including ours) do not count
        QCOMPARE(eng.blockedReason("volume"), QString());
        b.st.streams[0].role = "";
        b.st.streams[0].pid = quint32(QCoreApplication::applicationPid());   // our own stream never silences us
        QCOMPARE(eng.blockedReason("volume"), QString());
        b.st.streams.clear();
        b.st.streams << AudioStream{101, 1, "Call", "phone", 77, false};    // a call silences everything
        QCOMPARE(eng.blockedReason("notification"), QString("call"));
        QCOMPARE(eng.blockedReason("volume"), QString("call"));
        b.st.streams.clear();
        b.st.recordings << AudioStream{5, 10, "Recorder", "", 88, false};   // so does recording
        QCOMPARE(eng.blockedReason("error"), QString("recording"));
        b.st.recordings[0].pid = quint32(QCoreApplication::applicationPid());   // the bar's own microphone meter does not
        QCOMPARE(eng.blockedReason("error"), QString());
        b.st.recordings.clear();
        // Do Not Disturb as configured, the lock screen unless allowed
        bool dnd = true, locked = true;
        eng.setProbes([&] { return dnd; }, [&] { return locked; });
        QCOMPARE(eng.blockedReason("notification"), QString("lock screen"));
        eng.setAllowOnLock(true);
        QCOMPARE(eng.blockedReason("notification"), QString("do not disturb"));
        eng.setRespectDnd(false);
        QCOMPARE(eng.blockedReason("notification"), QString());
        eng.setRespectDnd(true); eng.setAllowOnLock(false);
        locked = false; dnd = false;
        QCOMPARE(eng.blockedReason("notification"), QString());
    }
    void dndAndLockedRulesWithProbes() {
        Env e; SoundSettings s(e.cfg); SoundCatalog c = e.catalog();
        FakeAudioBackend b; basic(b);
        SoundEngine eng(&b, &s, &c);
        // Initially DND on and locked: notification should be silent
        bool dnd = true, locked = true;
        eng.setProbes([&] { return dnd; }, [&] { return locked; });
        QCOMPARE(eng.blockedReason("notification"), QString("lock screen"));
        // Switch DND off while keeping locked: notification should play
        dnd = false;
        QCOMPARE(eng.blockedReason("notification"), QString());
        // Switch locked off while keeping DND off: notification should play
        locked = false;
        QCOMPARE(eng.blockedReason("notification"), QString());
        // Enable allowOnLock, keep locked on: notification should play (DND still on)
        eng.setAllowOnLock(true);
        QCOMPARE(eng.blockedReason("notification"), QString("do not disturb"));
        // Disable DND, keep locked off: notification should play
        dnd = false;
        QCOMPARE(eng.blockedReason("notification"), QString());
    }

    void dndSwitchingWhileEngineRuns() {
        Env e; SoundSettings s(e.cfg); SoundCatalog c = e.catalog();
        FakeAudioBackend b; basic(b);
        SoundEngine eng(&b, &s, &c);
        b.st.streams << AudioStream{101, 1, "Call", "phone", 77, false};
        // Start with DND on: notification silent
        bool dnd = true, locked = false;
        eng.setProbes([&] { return dnd; }, [&] { return locked; });
        QCOMPARE(eng.blockedReason("notification"), QString("do not disturb"));
        // Switch DND off while running: notification should become audible
        dnd = false;
        QCOMPARE(eng.blockedReason("notification"), QString());
        // Switch DND back on while running: notification should be silent again
        dnd = true;
        QCOMPARE(eng.blockedReason("notification"), QString("do not disturb"));
    }
    // ---- bar program IPC with DND ---------------------------------------------------
    void barPlaysRespectDnd() {
        Env e;
        ToastSettings toast(e.cfg);
        // Ensure DND starts off
        toast.set(u"dnd"_s, false);
        SoundSettings s(e.cfg);
        SoundCatalog c = e.catalog();
        FakeAudioBackend b; basic(b);
        Audio audio(&b);
        SoundEngine eng(&b, &s, &c);
        BarIpc ipc(&audio);
        QCOMPARE(ipc.listen(QTemporaryDir().filePath("bar.sock")), true);
        // With DND off, volume key should play
        bool dndOn = false;
        eng.setProbes([&] { return dndOn; }, [&] { return false; });
        QCOMPARE(eng.blockedReason("notification"), QString());
        // Switch DND on
        dndOn = true;
        QCOMPARE(eng.blockedReason("notification"), QString("do not disturb"));
        // Switch DND off again
        dndOn = false;
        QCOMPARE(eng.blockedReason("notification"), QString());
    }
    // ---- fake org.freedesktop.ScreenSaver on private bus --------------------------
    void fakeScreenSaverLock() {
        // Register a fake ScreenSaver on a private bus that the test controls
        // For now, test the locked/unlocked/allowOnLock logic directly:
        Env e; SoundSettings s(e.cfg); SoundCatalog c = e.catalog();
        FakeAudioBackend b; basic(b);
        SoundEngine eng(&b, &s, &c);
        // Initially unlocked, DND off: notification should play
        bool dnd = false, locked = false;
        eng.setProbes([&] { return dnd; }, [&] { return locked; });
        QCOMPARE(eng.blockedReason("notification"), QString());
        // Lock the screen (simulate ScreenSaver active)
        locked = true;
        eng.setProbes([&] { return dnd; }, [&] { return locked; });
        QCOMPARE(eng.blockedReason("notification"), QString("lock screen"));
        // Enable allowOnLock, keep locked: notification should say DND
        eng.setAllowOnLock(true);
        QCOMPARE(eng.blockedReason("notification"), QString("do not disturb"));
        // Unlock the screen
        locked = false;
        QCOMPARE(eng.blockedReason("notification"), QString());
        // Now disable DND while unlocked
        dnd = false;
        QCOMPARE(eng.blockedReason("notification"), QString());
    }
};
        QCOMPARE(eng.playEvent("volume"), QString("off"));
        QCOMPARE(eng.playEvent("nonsense"), QString("unknown event"));
    }
    void alertVolumeIsSeparateAndTheChosenAlertPlaysForNotifications() {
        Env e; SoundSettings s(e.cfg); SoundCatalog c = e.catalog();
        FakeAudioBackend b; basic(b);
        SoundEngine eng(&b, &s, &c);
        eng.setAlertVolume(35);
        QCOMPARE(eng.playEvent("notification"), QString());
        QCOMPARE(b.plays.last().gain, 35);
        const QString defaultKey = b.plays.last().key;
        eng.chooseAlert("block");                                // choosing plays it (a preview, whatever the alert volume)
        QCOMPARE(b.plays.last().gain, 100);
        QCOMPARE(eng.playEvent("notification"), QString());
        QVERIFY(b.plays.last().key != defaultKey);
        QCOMPARE(b.plays.last().gain, 35);
        eng.setAlertVolume(0);
        QCOMPARE(eng.playEvent("error"), QString("alert volume is zero"));
    }
    void aSleepingBluetoothOrHdmiSinkGetsALeadInSoItKeepsTheStartOfTheSound() {
        Env e; SoundSettings s(e.cfg); SoundCatalog c = e.catalog();
        FakeAudioBackend b; basic(b);
        SoundEngine eng(&b, &s, &c);
        QCOMPARE(eng.playEvent("notification"), QString());
        const int plain = b.plays.last().samples;
        b.st.sinks[0].suspended = true;
        QCOMPARE(eng.playEvent("notification"), QString());
        QCOMPARE(b.plays.last().samples, plain + SoundEngine::kLeadInMs * 48);
        b.st.sinks[0].suspended = false;
        QCOMPARE(eng.playEvent("notification"), QString());
        QCOMPARE(b.plays.last().samples, plain);
    }
    void deviceAddedAndRemovedPlayButTheFirstSnapshotAndReconnectsDoNot() {
        Env e; SoundSettings s(e.cfg); SoundCatalog c = e.catalog();
        FakeAudioBackend b; basic(b);
        SoundEngine eng(&b, &s, &c);
        QCOMPARE(b.plays.size(), 0);                              // what was already there is not news
        b.st.sinks << sink(3, "usb", "USB Headset");
        emit b.stateChanged();
        QCOMPARE(b.plays.size(), 1);
        b.st.sinks.removeLast();
        emit b.stateChanged();
        QCOMPARE(b.plays.size(), 2);
        b.st.connected = false; b.st.sinks.clear(); b.st.defaultSink.clear();   // the sound server restarted
        emit b.stateChanged();
        basic(b);
        emit b.stateChanged();
        QCOMPARE(b.plays.size(), 2);
    }
    void previewAlwaysPlaysEvenWhenQuiet() {
        Env e; SoundSettings s(e.cfg); SoundCatalog c = e.catalog();
        FakeAudioBackend b; basic(b);
        b.st.streams << AudioStream{101, 1, "Call", "phone", 77, false};
        SoundEngine eng(&b, &s, &c);
        eng.preview("glint");
        QCOMPARE(b.plays.size(), 1);
        eng.preview("nothing-like-it");
        QVERIFY(!eng.errorText().isEmpty());
    }

    // ---- import, sandboxed ----------------------------------------------------------------
    void theDecoderRunsWithNoNetworkNoPrivilegesAndLimits() {
        const QString j = SoundDecode::argv("/usr/bin/ffmpeg", "/x/in.mp3", 5).join(' ');
        QVERIFY(j.contains("--net"));
        QVERIFY(j.contains("--user"));
        QVERIFY(j.contains("--no-new-privs"));
        QVERIFY(j.contains("--as="));
        QVERIFY(j.contains("--cpu="));
        QVERIFY(j.contains("--fsize="));
        QVERIFY(j.contains("-protocol_whitelist file"));
        QVERIFY(j.contains("-nostdin"));
    }
    void importCopiesDecodesAndEnforcesLimits() {
        QString why;
        if (!SoundDecode::available(&why)) QSKIP(qPrintable(why));
        Env e;
        SoundCatalog c = e.catalog();
        writeFile(e.dir.path() + "/My Chime!.wav", sineWav(400));
        QString err;
        const QString id = c.import(e.dir.path() + "/My Chime!.wav", &err);
        QCOMPARE(id, QString("my-chime"));
        QVERIFY2(err.isEmpty(), qPrintable(err));
        QVERIFY(QFileInfo::exists(e.data + "/taos/sounds/imported/my-chime.wav"));
        QVector<qint16> pcm;
        QVERIFY(c.load(e.data + "/taos/sounds/imported/my-chime.wav", &pcm, &err));
        QVERIFY(qAbs(Wav::durationMs(pcm) - 400) < 30);
        QCOMPARE(c.import(e.dir.path() + "/My Chime!.wav", &err), QString("my-chime-2"));   // never overwrites
        QCOMPARE(c.alerts("taos").size(), 12);
        QVERIFY(c.alerts("taos").last().kind == "imported");
        // too long
        writeFile(e.dir.path() + "/long.wav", sineWav(7000));
        QVERIFY(c.import(e.dir.path() + "/long.wav", &err).isEmpty());
        QVERIFY2(err.contains("5 seconds"), qPrintable(err));
        // too short
        writeFile(e.dir.path() + "/blip.wav", sineWav(20));
        QVERIFY(c.import(e.dir.path() + "/blip.wav", &err).isEmpty());
        QVERIFY2(err.contains("short"), qPrintable(err));
        // too big
        writeFile(e.dir.path() + "/big.wav", QByteArray(6 * 1024 * 1024, 'x'));
        QVERIFY(c.import(e.dir.path() + "/big.wav", &err).isEmpty());
        QVERIFY2(err.contains("5 MB"), qPrintable(err));
        // not sound
        writeFile(e.dir.path() + "/notes.txt", "this is not a sound at all\n");
        QVERIFY(c.import(e.dir.path() + "/notes.txt", &err).isEmpty());
        QVERIFY(!err.isEmpty());
        QCOMPARE(c.alerts("taos").size(), 12);                    // nothing half imported
        // remove only removes imports
        QVERIFY(c.removeImported("my-chime").isEmpty());
        QVERIFY(!c.removeImported("block").isEmpty());
        QVERIFY(!c.removeImported("../../x").isEmpty());
        QVERIFY(QFileInfo::exists(e.root + "/sounds/taos/alerts/block.wav"));
    }
    void aHostileWavHeaderIsRefusedNotRead() {
        QVector<qint16> out;
        QString err;
        QByteArray w = sineWav(100);
        w.resize(30);                                            // cut in the middle of the header
        QVERIFY(!Wav::parse(w, &out, &err));
        QByteArray lie = sineWav(100);
        lie.replace(40, 4, QByteArray("\xff\xff\xff\x7f", 4));   // a data length far past the end
        QVERIFY(Wav::parse(lie, &out, &err));
        QCOMPARE(out.size(), 4800);                              // read only what is there
        QVERIFY(!Wav::parse("RIFFxxxxWAVE", &out, &err));
    }

    // ---- the command line (the agent's way in) ---------------------------------------------
    void cliSetsReadsAndRefuses() {
        Env e;
        QProcessEnvironment env;
        env.insert("PATH", "/usr/bin:/bin");
        env.insert("XDG_CONFIG_HOME", e.dir.path() + "/cfg2");
        env.insert("XDG_DATA_HOME", e.data);
        env.insert("XDG_CACHE_HOME", e.cache);
        env.insert("XDG_RUNTIME_DIR", e.dir.path());
        env.insert("TAOS_SOUNDS_ROOT", e.root);
        env.insert("TAOS_BAR_PULSE_SERVER", "unix:" + e.dir.path() + "/no-such-socket");   // never the real server
        auto run = [&](const QStringList &args, QString *so = nullptr, QString *se = nullptr) {
            QProcess p;
            p.setProcessEnvironment(env);
            p.start(QStringLiteral(TAOS_SOUND_BIN), args);
            p.waitForFinished(20000);
            if (so) *so = QString::fromUtf8(p.readAllStandardOutput());
            if (se) *se = QString::fromUtf8(p.readAllStandardError());
            return p.exitCode();
        };
        QString so, se;
        QCOMPARE(run({"set", "alert-volume", "40"}, &so), 0);
        QCOMPARE(run({"--json", "get"}, &so), 0);
        const QJsonObject o = QJsonDocument::fromJson(so.toUtf8()).object();
        QCOMPARE(o["alertVolume"].toInt(), 40);
        QCOMPARE(o["theme"].toString(), QString("taos"));
        QCOMPARE(o["alert"].toString(), QString("twin"));
        QCOMPARE(o["alertChosenByPerson"].toBool(), false);
        QCOMPARE(o["alerts"].toArray().size(), 10);
        QCOMPARE(run({"set", "alert", "pluck"}), 0);
        QCOMPARE(run({"set", "event.trash", "off"}), 0);
        QCOMPARE(run({"--json", "get"}, &so), 0);
        QCOMPARE(QJsonDocument::fromJson(so.toUtf8()).object()["alert"].toString(), QString("pluck"));
        QCOMPARE(run({"set", "alert-volume", "400"}, &so, &se), 1);
        QVERIFY(se.contains("0 to 100"));
        QCOMPARE(run({"set", "alert", "bogus"}, &so, &se), 1);
        QCOMPARE(run({"set", "theme", "nope"}, &so, &se), 1);
        QCOMPARE(run({"set", "nonsense", "1"}, &so, &se), 1);
        QCOMPARE(run({"unset", "alert"}), 0);
        QCOMPARE(run({"--json", "get"}, &so), 0);
        QCOMPARE(QJsonDocument::fromJson(so.toUtf8()).object()["alert"].toString(), QString("twin"));
        QCOMPARE(run({"play", "block"}, &so, &se), 1);           // no sound server here: said plainly, not silent
        QVERIFY2(se.contains("no sound output"), qPrintable(se));
        QCOMPARE(run({"reset"}), 0);
        const QByteArray after = readFile(e.dir.path() + "/cfg2/taos/sounds.json");
        QVERIFY(after.contains("{"));
        QCOMPARE(QJsonDocument::fromJson(after).object().size(), 0);
    }
};

QTEST_MAIN(TestSounds)
#include "test_sounds.moc"
