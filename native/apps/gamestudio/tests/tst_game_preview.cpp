// SPDX-License-Identifier: AGPL-3.0-or-later
// The preview: the moves it may make, the snapshot source, and the Godot runner against a stand-in engine binary
// (fake_godot.sh) that writes frames the way the movie writer does. Also the command-line preview that outlives
// the command, and that stop only ever signals the process it recorded.
#include <QJsonDocument>
#include <QSignalSpy>
#include <QTemporaryDir>
#include <QtTest>

#include <signal.h>

#include "preview.h"

using namespace Qt::StringLiterals;

namespace Taos::Game {

class TstGamePreview : public QObject
{
    Q_OBJECT
    QTemporaryDir m_tmp;
    QString m_frame;

    static bool waitFor(const std::function<bool()> &c, int ms = 8000)
    {
        QElapsedTimer t;
        t.start();
        while (!c() && t.elapsed() < ms)
            QTest::qWait(20);
        return c();
    }
    GodotOptions options(const char *mode)
    {
        qputenv("FAKE_GODOT_MODE", mode);
        qputenv("FAKE_GODOT_FRAME", m_frame.toUtf8());
        GodotOptions o;
        o.program = QStringLiteral(FAKE_GODOT);
        o.firstFrameTimeoutMs = 1500;
        o.pollMs = 40;
        return o;
    }
    QString project(const ProjectStore &store, const QString &title)
    {
        const Outcome r = store.create(title, u"platformer"_s, QString());
        return r.ok ? store.projectDir(r.value.value(u"id"_s).toString()) : QString();
    }

private Q_SLOTS:
    void initTestCase()
    {
        QVERIFY(m_tmp.isValid());
        m_frame = m_tmp.path() + u"/frame.png"_s;
        QImage img(64, 36, QImage::Format_RGB32);
        img.fill(Qt::darkGray);
        QVERIFY(img.save(m_frame));
    }

    void movesAllowed()
    {
        using S = PreviewSource::State;
        const QList<QPair<S, S>> allowed = {
            {S::Idle, S::Loading}, {S::Loading, S::Live}, {S::Loading, S::Error}, {S::Loading, S::Idle},
            {S::Live, S::Paused}, {S::Live, S::Error}, {S::Live, S::Idle}, {S::Paused, S::Live},
            {S::Paused, S::Idle}, {S::Paused, S::Error}, {S::Error, S::Loading}, {S::Error, S::Idle}};
        const QList<S> all = {S::Idle, S::Loading, S::Live, S::Paused, S::Error};
        for (S from : all)
            for (S to : all)
                QCOMPARE(PreviewSource::canMove(from, to), allowed.contains({from, to}));
    }

    void snapshotLifecycle()
    {
        QTemporaryDir data;
        const ProjectStore store(data.path());
        const QString dir = project(store, u"Snap"_s);
        QVERIFY(!dir.isEmpty());
        SnapshotPreviewSource s;
        QSignalSpy states(&s, &PreviewSource::stateChanged);
        QCOMPARE(s.state(), PreviewSource::Idle);
        QCOMPARE(s.stateName(), u"idle"_s);
        QVERIFY(!s.pause());                 // nothing to pause
        QVERIFY(!s.resume());
        QVERIFY(s.start(dir));
        QCOMPARE(s.state(), PreviewSource::Loading);   // loading is a real state the face can show
        QVERIFY(!s.start(dir));              // already starting
        QVERIFY(waitFor([&] { return s.state() == PreviewSource::Live; }));
        QCOMPARE(s.frameCount(), 1);
        QVERIFY(QFile::exists(s.frame().toLocalFile()));
        QVERIFY(!QImage(s.frame().toLocalFile()).isNull());
        QVERIFY(!s.detail().isEmpty());
        QVERIFY(s.pause());
        QCOMPARE(s.state(), PreviewSource::Paused);
        QVERIFY(!s.pause());
        QVERIFY(s.resume());
        QCOMPARE(s.state(), PreviewSource::Live);
        s.stop();
        QCOMPARE(s.state(), PreviewSource::Idle);
        QVERIFY(states.count() >= 5);
    }

    void snapshotErrorAndRecovery()
    {
        QTemporaryDir data;
        const ProjectStore store(data.path());
        const QString dir = project(store, u"Snap"_s);
        SnapshotPreviewSource s;
        QVERIFY(s.start(data.path() + u"/no-such-project"_s));
        QVERIFY(waitFor([&] { return s.state() == PreviewSource::Error; }));
        QVERIFY2(s.errorText().contains(u"game.json"_s), qPrintable(s.errorText()));
        QVERIFY(!s.pause());
        QVERIFY(s.start(dir));               // Error -> Loading is allowed: "Try again"
        QVERIFY(waitFor([&] { return s.state() == PreviewSource::Live; }));
        QVERIFY(s.errorText().isEmpty());
    }

    void godotArguments()
    {
        GodotOptions o;
        o.program = u"/opt/godot"_s;
        const QStringList a = GodotPreviewSource::arguments(o, u"/p"_s, u"/f"_s);
        QVERIFY(a.contains(u"--write-movie"_s));
        QCOMPARE(a.at(a.indexOf(u"--write-movie"_s) + 1), u"/f/frame.png"_s);
        QCOMPARE(a.at(a.indexOf(u"--path"_s) + 1), u"/p"_s);
        QCOMPARE(a.at(a.indexOf(u"--fixed-fps"_s) + 1), u"12"_s);
        QCOMPARE(a.at(a.indexOf(u"--resolution"_s) + 1), u"960x540"_s);
        // the engine draws nothing when told it has no display at all, so that switch is never passed
        QVERIFY(!a.contains(u"--headless"_s));
    }

    void newestFinishedFrame()
    {
        QTemporaryDir d;
        QCOMPARE(GodotPreviewSource::newestFinishedFrame(d.path(), false), QString());
        for (int i = 0; i < 3; ++i)
            QVERIFY(QFile::copy(m_frame, d.path() + u"/frame%1.png"_s.arg(i, 8, 10, QLatin1Char('0'))));
        QVERIFY(QFile::copy(m_frame, d.path() + u"/frame00000003.png.tmp"_s));
        // while the engine runs the newest file may be half written: show the one before it
        QVERIFY(GodotPreviewSource::newestFinishedFrame(d.path(), false).endsWith(u"frame00000001.png"_s));
        QVERIFY(GodotPreviewSource::newestFinishedFrame(d.path(), true).endsWith(u"frame00000002.png"_s));
    }

    void godotLivePauseResumeStop()
    {
        QTemporaryDir data;
        const ProjectStore store(data.path());
        const QString dir = project(store, u"Run"_s);
        GodotPreviewSource g(options("run"));
        QVERIFY(g.start(dir));
        QCOMPARE(g.state(), PreviewSource::Loading);
        const qint64 pid = g.processId();
        QVERIFY(pid > 0);
        QVERIFY(waitFor([&] { return g.state() == PreviewSource::Live; }));
        const int n = g.frameCount();
        QVERIFY(waitFor([&] { return g.frameCount() > n + 2; }));     // it moves
        QVERIFY(QFile::exists(g.frame().toLocalFile()));

        QVERIFY(g.pause());
        QCOMPARE(g.state(), PreviewSource::Paused);
        QTest::qWait(400);                   // let a frame that was mid-write land
        const int paused = g.frameCount();
        const QUrl shown = g.frame();
        const QDir frames(dir + u"/.taos/preview-frames"_s);
        const int written = int(frames.entryList(QDir::Files).size());
        QTest::qWait(600);
        QCOMPARE(g.frameCount(), paused);
        QCOMPARE(g.frame(), shown);
        // frozen: the process itself is stopped (it writes no more frames), not only hidden
        QCOMPARE(int(frames.entryList(QDir::Files).size()), written);

        QVERIFY(g.resume());
        QCOMPARE(g.state(), PreviewSource::Live);
        QVERIFY(waitFor([&] { return g.frameCount() > paused + 1; }));

        g.stop();
        QCOMPARE(g.state(), PreviewSource::Idle);
        QVERIFY2(waitFor([&] { return processStartTicks(pid) == 0; }, 5000), "the engine process is still there after stop");
        // and it can start again
        QVERIFY(g.start(dir));
        QVERIFY(waitFor([&] { return g.state() == PreviewSource::Live; }));
        const qint64 pid2 = g.processId();
        g.stop();
        QVERIFY(waitFor([&] { return processStartTicks(pid2) == 0; }, 5000));
    }

    void godotFailureIsAnErrorWithTheEnginesWords()
    {
        QTemporaryDir data;
        const ProjectStore store(data.path());
        const QString dir = project(store, u"Fail"_s);
        GodotPreviewSource g(options("fail"));
        QVERIFY(g.start(dir));
        QVERIFY(waitFor([&] { return g.state() == PreviewSource::Error; }));
        QVERIFY2(g.errorText().contains(u"Failed loading scene"_s), qPrintable(g.errorText()));
        QVERIFY(!g.pause());
        // Try again works once the cause is gone
        qputenv("FAKE_GODOT_MODE", "run");
        QVERIFY(g.start(dir));
        QVERIFY(waitFor([&] { return g.state() == PreviewSource::Live; }));
        g.stop();
    }

    void godotNoPictureInTimeIsAnError()
    {
        QTemporaryDir data;
        const ProjectStore store(data.path());
        const QString dir = project(store, u"Silent"_s);
        GodotPreviewSource g(options("silent"));
        QVERIFY(g.start(dir));
        const qint64 pid = g.processId();
        QVERIFY(waitFor([&] { return g.state() == PreviewSource::Error; }, 6000));
        QVERIFY2(g.errorText().contains(u"no picture"_s, Qt::CaseInsensitive), qPrintable(g.errorText()));
        QVERIFY2(waitFor([&] { return processStartTicks(pid) == 0; }, 5000), "a runner that gave up must not leave its process");
    }

    void godotEndingByItselfKeepsTheLastPicture()
    {
        QTemporaryDir data;
        const ProjectStore store(data.path());
        const QString dir = project(store, u"Few"_s);
        GodotPreviewSource g(options("few"));
        QVERIFY(g.start(dir));
        QVERIFY(waitFor([&] { return g.state() == PreviewSource::Paused; }));
        QVERIFY(g.frame().toLocalFile().endsWith(u"frame00000002.png"_s));
        QVERIFY(!g.resume());                // nothing to continue: the run is over
        g.stop();
        QCOMPARE(g.state(), PreviewSource::Idle);
    }

    void missingBinaryIsAnError()
    {
        QTemporaryDir data;
        const ProjectStore store(data.path());
        const QString dir = project(store, u"None"_s);
        GodotOptions o;
        o.program = data.path() + u"/not-there"_s;
        GodotPreviewSource g(o);
        QVERIFY(g.start(dir));
        QVERIFY(waitFor([&] { return g.state() == PreviewSource::Error; }));
        QVERIFY(!g.errorText().isEmpty());
    }

    void factoryFallsBackToTheSnapshot()
    {
        qputenv("TAOS_GAME_GODOT", "");
        std::unique_ptr<PreviewSource> s(makePreviewSource(nullptr));
        QCOMPARE(s->kind(), u"snapshot"_s);
        qputenv("TAOS_GAME_GODOT", FAKE_GODOT);
        qputenv("TAOS_GAME_PREVIEW_WRAPPER", "none");
        std::unique_ptr<PreviewSource> g(makePreviewSource(nullptr));
        QCOMPARE(g->kind(), u"godot"_s);
        qunsetenv("TAOS_GAME_PREVIEW_WRAPPER");
        qunsetenv("TAOS_GAME_GODOT");
    }

    void commandLinePreviewOutlivesTheCommandAndStopsOnlyItsOwn()
    {
        QTemporaryDir data;
        const ProjectStore store(data.path());
        QVERIFY(!project(store, u"Cli"_s).isEmpty());
        qputenv("TAOS_GAME_GODOT", FAKE_GODOT);
        qputenv("TAOS_GAME_PREVIEW_WRAPPER", "none");
        qputenv("FAKE_GODOT_MODE", "run");
        qputenv("FAKE_GODOT_FRAME", m_frame.toUtf8());
        const Outcome started = previewStart(store, u"cli"_s);
        QVERIFY2(started.ok, qPrintable(started.error));
        QCOMPARE(started.value.value(u"kind"_s).toString(), u"godot"_s);
        const qint64 pid = qint64(started.value.value(u"pid"_s).toDouble());
        QVERIFY(pid > 0);
        QVERIFY(processStartTicks(pid) != 0);
        QVERIFY(!previewStart(store, u"cli"_s).ok);          // one preview per project
        QVERIFY(waitFor([&] { return previewStatus(store, u"cli"_s).value.value(u"state"_s).toString() == u"live"_s; }));
        QVERIFY(QFile::exists(previewStatus(store, u"cli"_s).value.value(u"frame"_s).toString()));

        // a record whose start time does not match is somebody else's process now: never signalled
        const QString rec = store.projectDir(u"cli"_s) + u"/.taos/preview.json"_s;
        bool ok = false;
        QString err;
        QJsonObject o = readJsonFile(rec, &ok, &err);
        QVERIFY(ok);
        const QJsonValue realStart = o.value(u"startTicks"_s);
        o.insert(u"startTicks"_s, 12345.0);
        QVERIFY(writeJsonAtomic(rec, o, &err));
        const Outcome refused = previewStop(store, u"cli"_s);
        QVERIFY(!refused.ok);
        QVERIFY2(refused.error.contains(u"not the one"_s), qPrintable(refused.error));
        QVERIFY(processStartTicks(pid) != 0);

        o.insert(u"startTicks"_s, realStart);
        QVERIFY(writeJsonAtomic(rec, o, &err));
        const Outcome stopped = previewStop(store, u"cli"_s);
        QVERIFY2(stopped.ok, qPrintable(stopped.error));
        QVERIFY2(waitFor([&] { return processStartTicks(pid) == 0; }, 5000), "the preview process is still there after stop");
        QCOMPARE(previewStatus(store, u"cli"_s).value.value(u"state"_s).toString(), u"idle"_s);
        QVERIFY(previewStop(store, u"cli"_s).ok);            // stopping a stopped preview is fine
        qunsetenv("TAOS_GAME_GODOT");
        qunsetenv("TAOS_GAME_PREVIEW_WRAPPER");
    }
};

} // namespace Taos::Game

QTEST_MAIN(Taos::Game::TstGamePreview)
#include "tst_game_preview.moc"
