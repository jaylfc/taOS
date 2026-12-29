// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QtTest>

#include "audio.h"
#include "paharness.h"
#include "pulsebackend.h"
#include "pwharness.h"
#include "soundengine.h"

// Live tests against a private PipeWire (with WirePlumber and pipewire-pulse)
// started here. They are skipped, loudly, when those tools are not on PATH.
class TestPulseBackend : public QObject {
    Q_OBJECT
    std::unique_ptr<PrivatePipeWire> pw;
    std::unique_ptr<PulseBackend> be;
    std::unique_ptr<Audio> audio;

    static const AudioDevice *dev(const AudioState &s, bool sink, const QString &name) {
        for (const AudioDevice &d : sink ? s.sinks : s.sources) if (d.name == name) return &d;
        return nullptr;
    }
private slots:
    void initTestCase() {
        if (!PrivatePipeWire::toolsPresent()) QSKIP("pipewire, wireplumber, pipewire-pulse, pw-cli, pw-dump and pacat are not all on PATH");
        pw.reset(new PrivatePipeWire);
        QVERIFY2(pw->start(), "private PipeWire did not start");
        QVERIFY(pw->createNode("tt-sink-a", "Test Speakers A", false) > 0);
        QVERIFY(pw->createNode("tt-sink-b", "Test Speakers B", false) > 0);
        pw->startVirtualMic("tt-mic", "Test Microphone");
        be.reset(new PulseBackend(pw->server()));
        audio.reset(new Audio(be.get()));
        QTRY_VERIFY_WITH_TIMEOUT(be->connected() && dev(be->state(), true, "tt-sink-b") && dev(be->state(), false, "tt-mic"), 15000);
    }
    void cleanupTestCase() {
        audio.reset();
        be.reset();
        pw.reset();
    }

    void listsVirtualDevicesAndHidesMonitors() {
        QStringList out, in;
        for (const auto &c : audio->outputs()->rows()) out << c.deviceName;
        for (const auto &c : audio->inputs()->rows()) in << c.deviceName;
        QVERIFY(out.contains("tt-sink-a") && out.contains("tt-sink-b"));
        QVERIFY(in.contains("tt-mic"));
        for (const QString &n : in) QVERIFY2(!n.endsWith(".monitor"), qPrintable(n));  // monitors are not microphones
        QVERIFY(audio->available());
    }
    void volumeAndMuteRoundTrip() {
        const AudioDevice *d = dev(be->state(), true, "tt-sink-a");
        QVERIFY(d);
        be->setDefault(true, "tt-sink-a");
        QTRY_COMPARE_WITH_TIMEOUT(be->state().defaultSink, QStringLiteral("tt-sink-a"), 5000);
        // A virtual sink only applies volume while something plays through it (hardware sinks do not care).
        std::unique_ptr<QProcess> player(pw->startPlayer());
        QTRY_VERIFY_WITH_TIMEOUT(!be->state().streams.isEmpty(), 8000);
        QTest::qWait(500);
        audio->setPercent(37);
        QTRY_COMPARE_WITH_TIMEOUT(audio->percent(), 37, 5000);
        audio->setMuted(true);
        QTRY_VERIFY_WITH_TIMEOUT(audio->muted(), 5000);
        QCOMPARE(audio->level(), QStringLiteral("muted"));
        audio->setMuted(false);
        QTRY_VERIFY_WITH_TIMEOUT(!audio->muted(), 5000);
        audio->setPercent(100);
        QTRY_COMPARE_WITH_TIMEOUT(audio->percent(), 100, 5000);
        audio->stepVolume(5);  // capped
        QTest::qWait(300);
        QCOMPARE(audio->percent(), 100);
        audio->stepVolume(-5);
        QTRY_COMPARE_WITH_TIMEOUT(audio->percent(), 95, 5000);
        player->terminate();
        player->waitForFinished(3000);
    }
    void changingTheDefaultMovesAPlayingStream() {
        be->setDefault(true, "tt-sink-a");
        QTRY_COMPARE_WITH_TIMEOUT(be->state().defaultSink, QStringLiteral("tt-sink-a"), 5000);
        std::unique_ptr<QProcess> player(pw->startPlayer());
        QVERIFY(player->state() == QProcess::Running);
        QTRY_VERIFY_WITH_TIMEOUT(!be->state().streams.isEmpty(), 8000);
        const quint32 a = dev(be->state(), true, "tt-sink-a")->index, b = dev(be->state(), true, "tt-sink-b")->index;
        QTRY_COMPARE_WITH_TIMEOUT(be->state().streams.first().device, a, 8000);
        QString id;
        for (const auto &c : audio->outputs()->rows()) if (c.deviceName == "tt-sink-b") id = c.id;
        audio->selectOutput(id);
        QTRY_COMPARE_WITH_TIMEOUT(be->state().defaultSink, QStringLiteral("tt-sink-b"), 5000);
        QTRY_COMPARE_WITH_TIMEOUT(be->state().streams.first().device, b, 8000);  // the stream followed
        for (const auto &c : audio->outputs()->rows()) QCOMPARE(c.active, c.deviceName == "tt-sink-b");
        player->terminate();
        player->waitForFinished(3000);
    }
    void devicesAppearAndDisappearLive() {
        QSignalSpy changed(be.get(), &AudioBackend::stateChanged);
        const int id = pw->createNode("tt-sink-c", "Test Headset", false);
        QVERIFY(id > 0);
        QTRY_VERIFY_WITH_TIMEOUT(dev(be->state(), true, "tt-sink-c") != nullptr, 8000);
        bool listed = false;
        for (const auto &c : audio->outputs()->rows()) listed |= c.deviceName == "tt-sink-c";
        QVERIFY(listed);
        QVERIFY(changed.count() >= 1);
        pw->destroyNode(id);
        QTRY_VERIFY_WITH_TIMEOUT(dev(be->state(), true, "tt-sink-c") == nullptr, 8000);
        for (const auto &c : audio->outputs()->rows()) QVERIFY(c.deviceName != "tt-sink-c");
    }
    void profileSwitchOnAMissingCardFailsInPlainWords() {
        // A private PipeWire has no sound card with profiles, so this checks the call is made and its refusal reported.
        QSignalSpy failed(be.get(), &AudioBackend::failed);
        be->setCardProfile(4242, "output:hdmi-stereo");
        QTRY_VERIFY_WITH_TIMEOUT(failed.count() == 1, 5000);
        QVERIFY(failed.at(0).at(0).toString().startsWith("switch profile"));
        QVERIFY(audio->errorText().startsWith("Sound did not change"));
    }
    void micMeterRunsOnlyWhileOpen() {
        be->setDefault(false, "tt-mic");
        QTRY_COMPARE_WITH_TIMEOUT(be->state().defaultSource, QStringLiteral("tt-mic"), 5000);
        QSignalSpy level(be.get(), &AudioBackend::meterLevel);
        QTest::qWait(600);
        QCOMPARE(level.count(), 0);  // closed: no meter stream, no samples
        audio->setMenuOpen(true);
        QTRY_VERIFY_WITH_TIMEOUT(level.count() > 0, 6000);
        audio->setMenuOpen(false);
        QTest::qWait(500);
        const int n = level.count();
        QTest::qWait(800);
        QCOMPARE(level.count(), n);  // stopped
    }
    void nothingAsksTheServerWhileIdle() {
        // Let the server's own late events (idle sinks suspending after the last test's streams) pass.
        for (int i = 0, last = -1, quiet = 0; i < 250 && quiet < 75; ++i) {
            QTest::qWait(100);
            quiet = be->queryCount() == last ? quiet + 1 : 0;
            last = be->queryCount();
        }
        const int q = be->queryCount();
        QSignalSpy changed(be.get(), &AudioBackend::stateChanged);
        QTest::qWait(2500);
        QCOMPARE(be->queryCount(), q);
        QCOMPARE(changed.count(), 0);
        QVERIFY(!be->retryTimerActive());
        const auto timers = be->findChildren<QTimer *>();
        for (QTimer *t : timers) QVERIFY2(!t->isActive(), "a timer is running while idle");
    }
};

class TestNoServer : public QObject {
    Q_OBJECT
private slots:
    void missingServerSaysSoAndRetriesQuietly() {
        QTemporaryDir d;
        PulseBackend be(QStringLiteral("unix:") + d.filePath("nothing"));
        Audio a(&be);
        QTRY_VERIFY_WITH_TIMEOUT(be.retryTimerActive(), 5000);
        QVERIFY(!a.available());
        QCOMPARE(a.message(), QStringLiteral("Sound is not available on this computer"));
        QCOMPARE(a.description(), QStringLiteral("Sound is not available"));
    }
};

// The system sounds, against a private PulseAudio: the server says a stream played and its monitor carried it.
class TestPulseSounds : public QObject {
    Q_OBJECT
    std::unique_ptr<PrivatePulse> pa;
    std::unique_ptr<PulseBackend> be;

    static QVector<qint16> tone(int ms) {
        QVector<qint16> v(ms * 48);
        for (int i = 0; i < v.size(); ++i) v[i] = qint16(9000 * std::sin(i * 2 * 3.14159265 * 440 / 48000));
        return v;
    }
    bool hasSink() const { return be->connected() && be->state().defaultSinkDevice(); }
    quint32 sink() const { return be->state().defaultSinkDevice()->index; }
    bool asleep() const { return hasSink() && be->state().defaultSinkDevice()->suspended; }

private slots:
    void initTestCase() {
        if (!PrivatePulse::toolsPresent()) {
            qWarning("NOT TESTED: the system sounds were not played on any sound server (pulseaudio, pactl or parec missing)");
            QSKIP("pulseaudio, pactl and parec are not all on PATH");
        }
    }
    void init() {
        pa = std::make_unique<PrivatePulse>();
        QVERIFY2(pa->start(), "private PulseAudio did not start");
        be = std::make_unique<PulseBackend>(pa->server());
        QTRY_VERIFY_WITH_TIMEOUT(hasSink(), 8000);
    }
    void cleanup() { be.reset(); pa.reset(); }

    void aPreparedSoundReallyPlays() {
        auto watch = pa->watch();
        auto rec = pa->recordMonitor();
        QByteArray events, heard;
        const QVector<qint16> pcm = tone(400);
        be->prepareSample("prepared", pcm);
        QVERIFY(be->playSample("prepared", pcm, sink(), 100, true));
        QTRY_VERIFY_WITH_TIMEOUT(PrivatePulse::streamsStarted(watch.get(), &events) >= 1, 5000);
        QTRY_VERIFY2_WITH_TIMEOUT(PrivatePulse::peak(rec.get(), &heard) > 2000, "the monitor carried only silence", 5000);
    }
    void playWithoutPrepareOnAFreshConnectionPlays() {
        auto watch = pa->watch();
        auto rec = pa->recordMonitor();
        QByteArray events, heard;
        QVERIFY(be->playSample("unprepared", tone(400), sink(), 100, true));
        QTRY_VERIFY_WITH_TIMEOUT(PrivatePulse::streamsStarted(watch.get(), &events) >= 1, 5000);
        QTRY_VERIFY2_WITH_TIMEOUT(PrivatePulse::peak(rec.get(), &heard) > 2000, "the monitor carried only silence", 5000);
    }
    void tenQuickPlaysDuringTheUploadDoNotMakeTenSounds() {
        auto watch = pa->watch();
        QByteArray events;
        const QVector<qint16> pcm = tone(3000);
        for (int i = 0; i < 10; ++i) QVERIFY(be->playSample("burst", pcm, sink(), 100, false));
        QTRY_VERIFY_WITH_TIMEOUT(PrivatePulse::streamsStarted(watch.get(), &events) >= 1, 5000);
        QTest::qWait(1500);
        const int n = PrivatePulse::streamsStarted(watch.get(), &events);
        QVERIFY2(n <= 2, qPrintable(QStringLiteral("%1 sounds").arg(n)));
    }
    void theSoundPlaysAgainAfterTheServerRestarts() {
        const QVector<qint16> pcm = tone(400);
        {
            auto watch = pa->watch();
            QByteArray events;
            QVERIFY(be->playSample("restart", pcm, sink(), 100, true));
            QTRY_VERIFY_WITH_TIMEOUT(PrivatePulse::streamsStarted(watch.get(), &events) >= 1, 5000);
        }
        pa->stop();
        QTRY_VERIFY_WITH_TIMEOUT(!be->connected(), 8000);
        QVERIFY(!be->playSample("restart", pcm, 0, 100, true));  // no server: nothing could be started, and says so
        QVERIFY2(pa->start(), "private PulseAudio did not start again");
        QTRY_VERIFY_WITH_TIMEOUT(hasSink(), 12000);
        auto watch = pa->watch();
        auto rec = pa->recordMonitor();
        QByteArray events, heard;
        QVERIFY(be->playSample("restart", pcm, sink(), 100, true));
        QTRY_VERIFY_WITH_TIMEOUT(PrivatePulse::streamsStarted(watch.get(), &events) >= 1, 5000);
        QTRY_VERIFY2_WITH_TIMEOUT(PrivatePulse::peak(rec.get(), &heard) > 2000, "the monitor carried only silence", 5000);
    }

    // The real engine, the shipped theme and the real backend: what a person does at the volume control.
    void aVolumeChangeByAPersonMakesASound_data() {
        QTest::addColumn<QString>("action");
        QTest::newRow("volume key") << "key";
        QTest::newRow("slider") << "slider";
        QTest::newRow("key that unmutes") << "unmute-key";
        QTest::newRow("mute key, second press") << "unmute-toggle";
    }
    void aVolumeChangeByAPersonMakesASound() {
        QFETCH(QString, action);
        QTemporaryDir home;
        QVERIFY(QDir(home.path()).mkpath("root/sounds"));
        QVERIFY(QFile::link(QStringLiteral(TAOS_SOUNDS_SRC "/theme/taos"), home.filePath("root/sounds/taos")));
        SoundSettings settings(home.filePath("sounds.json"));  // untouched: the defaults a new person has
        SoundCatalog catalog({home.filePath("root")}, home.filePath("data"), home.filePath("cache"));
        Audio audio(be.get());
        SoundEngine engine(be.get(), &settings, &catalog);
        connect(&audio, &Audio::personChangedVolume, &engine, &SoundEngine::volumeChangedByPerson);
        audio.setPercent(60);
        if (action.startsWith("unmute")) be->setMute(true, sink(), true);
        QTRY_VERIFY_WITH_TIMEOUT(audio.percent() == 60 && audio.muted() == action.startsWith("unmute"), 5000);
        QTRY_VERIFY2_WITH_TIMEOUT(asleep(), "the idle sink did not go to sleep", 8000);
        auto watch = pa->watch();
        QByteArray events;
        double loudest = 0;
        connect(be.get(), &AudioBackend::meterLevel, this, [&](double l) { loudest = qMax(loudest, l); });
        be->startMeter("tt-null.monitor");  // our own stream: the engine does not take it for a recording
        QTest::qWait(500);                  // let it connect; it wakes the sink, which then goes back to sleep
        QTRY_VERIFY2_WITH_TIMEOUT(asleep(), "the idle sink did not go back to sleep", 8000);
        QSignalSpy played(&engine, &SoundEngine::played);
        if (action == "slider") audio.setPercent(80);
        else if (action == "unmute-toggle") audio.toggleMute();
        else audio.stepVolume(Audio::kStep);
        QTRY_COMPARE_WITH_TIMEOUT(played.count(), 1, 3000);
        QTRY_VERIFY_WITH_TIMEOUT(PrivatePulse::streamsStarted(watch.get(), &events) >= 1, 5000);
        QTRY_VERIFY2_WITH_TIMEOUT(loudest > 0.02, "the monitor carried only silence", 5000);
        if (action != "key") return;
        // The next press finds the sink awake: the plain sound, without the lead-in.
        QTest::qWait(300);
        QVERIFY2(!asleep(), "the sink was expected to be awake still");
        loudest = 0;
        audio.stepVolume(Audio::kStep);
        QTRY_COMPARE_WITH_TIMEOUT(played.count(), 2, 3000);
        QTRY_VERIFY_WITH_TIMEOUT(PrivatePulse::streamsStarted(watch.get(), &events) >= 2, 5000);
        QTRY_VERIFY2_WITH_TIMEOUT(loudest > 0.02, "the second press was silent on the monitor", 5000);
    }
};

int main(int argc, char **argv) {
    QGuiApplication app(argc, argv);
    int rc = 0;
    // Qt 6.12 runs no test of a later object once an initTestCase() here has skipped, so do not start what cannot run.
    if (PrivatePipeWire::toolsPresent()) { TestPulseBackend t; rc |= QTest::qExec(&t, argc, argv); }
    else qWarning("NOT TESTED on PipeWire: pipewire, wireplumber, pipewire-pulse, pw-cli, pw-dump and pacat are not all on PATH");
    { TestNoServer t; rc |= QTest::qExec(&t, argc, argv); }
    { TestPulseSounds t; rc |= QTest::qExec(&t, argc, argv); }  // last: it moves this process to a private home
    return rc;
}
#include "test_pulsebackend.moc"
