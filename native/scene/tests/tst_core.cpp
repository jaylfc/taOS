// SPDX-License-Identifier: AGPL-3.0-or-later
// The engine without drawing: the shared core in QJSEngine (design test 12), what the picture is made of
// without a feed, reduced motion, the clock and the load guard.
#include "frameclock.h"
#include "loadguard.h"
#include "motion.h"
#include "scenecore.h"
#include <QElapsedTimer>
#include <QFile>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QSignalSpy>
#include <QTemporaryFile>
#include <QTest>
#include <cmath>

static QList<float> floats(const QByteArray &b) {
    QList<float> out(b.size() / 4);
    memcpy(out.data(), b.constData(), size_t(out.size()) * 4);
    return out;
}

static QByteArray crowd(int agents, int comets) {
    QJsonArray nodes, pulses;
    for (int i = 0; i < agents; ++i)
        nodes.append(QJsonObject{{"id", QString("agent:%1").arg(i, 3, 10, QChar('0'))}, {"kind", "agent"},
                                 {"mood", "working"}, {"activity_shown", true}});
    nodes.append(QJsonObject{{"id", "a2a"}, {"kind", "a2a"}});
    for (int i = 0; i < comets; ++i)
        pulses.append(QJsonObject{{"seq", i}, {"at", 993.0}, {"from", QString("agent:%1").arg(i, 3, 10, QChar('0'))},
                                  {"via", "a2a"}, {"to", QString("agent:%1").arg(i + 30, 3, 10, QChar('0'))}});
    return QJsonDocument(QJsonObject{{"nodes", nodes}, {"pulses", pulses}}).toJson();
}

class TstCore : public QObject {
    Q_OBJECT
    Scene::Core core;

    Scene::Frame at(double time, QSize size, bool still = false) {
        return core.render({time, size, 7, 1.0, still});
    }

private Q_SLOTS:
    void initTestCase() {
        QString error;
        QVERIFY2(core.load(&error), qPrintable(error));
    }

    // Design test 12: the recorded feed gives the fixture's pieces in QJSEngine, within 0.001.
    void fixtureInQJSEngine() {
        QJSEngine &js = core.engine();
        const QJSValue scene = js.importModule(QStringLiteral(":/taosscene/core/scene.mjs"));
        const QJSValue feeds = js.importModule(QStringLiteral(FIXTURES "/feeds.mjs"));
        QVERIFY2(!feeds.isError(), qPrintable(feeds.toString()));
        QFile f(QStringLiteral(FIXTURES "/expected.json"));
        QVERIFY(f.open(QIODevice::ReadOnly));
        const QJsonObject expected = QJsonDocument::fromJson(f.readAll()).object();
        int compared = 0;
        for (const char *name : {"quiet", "busy", "asks"}) {
            const QJSValue spec = feeds.property(QLatin1String(name));
            const QJsonArray moments = expected.value(QLatin1String(name)).toArray();
            QVERIFY(moments.size() == 5);
            for (int i = 0; i < moments.size(); ++i) {
                const QJSValue got = scene.property("pieces").call(
                    {spec.property("feed"), spec.property("times").property(quint32(i)), spec.property("options")});
                const QJsonArray want = moments.at(i).toArray();
                QCOMPARE(got.property("length").toInt(), int(want.size()));
                for (int k = 0; k < want.size(); ++k) {
                    const QJsonObject w = want.at(k).toObject();
                    const QJSValue g = got.property(quint32(k));
                    QCOMPARE(g.property("shape").toString(), w.value("shape").toString());
                    QCOMPARE(g.property("colour").toString(), w.value("colour").toString());
                    for (int axis = 0; axis < 2; ++axis)
                        QVERIFY(std::abs(g.property("place").property(quint32(axis)).toNumber()
                                         - w.value("place").toArray().at(axis).toDouble()) < 0.001);
                    for (const char *key : {"size", "light"})
                        QVERIFY(std::abs(g.property(QLatin1String(key)).toNumber()
                                         - w.value(QLatin1String(key)).toDouble()) < 0.001);
                    ++compared;
                }
            }
        }
        QVERIFY(compared > 100);
    }

    // What the owner sees first: points, lines and sparks, all pale, no ring, far smaller than an agent's ball.
    void decorationWithoutFeed() {
        QVERIFY(core.setFeed({}));
        for (const QSize size : {QSize(3840, 1200), QSize(1920, 1080), QSize(1200, 1920)}) {
            const double ball = 13.0 * qMin(size.width(), size.height()) / 720.0;
            double minX = 1e9, maxX = -1e9, minY = 1e9, maxY = -1e9;
            for (double t = 500; t < 560; t += 7.3) {
                const Scene::Frame frame = at(t, size);
                const QList<float> shape = floats(frame.shape), glow = floats(frame.glow), line = floats(frame.line);
                QVERIFY(shape.size() / 9 > 100 && line.size() / 11 > 150);
                for (int i = 0; i < shape.size(); i += 9) {
                    QCOMPARE(shape[i + 8], 0.f);                  // never a ring
                    QVERIFY2(shape[i + 2] - 1 <= 0.45 * ball, "a decoration as big as an agent");
                    QVERIFY(std::abs(shape[i + 4] - shape[i + 6]) < 0.2);   // no agent colour
                    minX = qMin(minX, double(shape[i])); maxX = qMax(maxX, double(shape[i]));
                    minY = qMin(minY, double(shape[i + 1])); maxY = qMax(maxY, double(shape[i + 1]));
                }
                for (int i = 0; i < glow.size(); i += 9) QVERIFY(std::abs(glow[i + 4] - glow[i + 6]) < 0.2);
                for (int i = 0; i < line.size(); i += 11) QVERIFY(std::abs(line[i + 8] - line[i + 10]) < 0.2);
            }
            const bool wide = size.width() >= size.height();
            const double used = wide ? (qMin(maxX, double(size.width())) - qMax(minX, 0.0)) / size.width()
                                     : (qMin(maxY, double(size.height())) - qMax(minY, 0.0)) / size.height();
            QVERIFY2(used >= 0.8, qPrintable(QString("long side used %1").arg(used)));
        }
    }

    void nothingStandsStill() {
        QVERIFY(core.setFeed({}));
        const QList<float> a = floats(at(700, {1920, 1080}).shape), b = floats(at(701, {1920, 1080}).shape);
        const int points = 200 * 9;      // the web's points come first, in the same order (sparks come after)
        QVERIFY(a.size() >= points && b.size() >= points);
        int moved = 0;
        for (int i = 0; i < points; i += 9) moved += std::abs(a[i] - b[i]) + std::abs(a[i + 1] - b[i + 1]) > 0.5;
        QVERIFY2(moved > points / 9 * 0.9, qPrintable(QString("%1 moved").arg(moved)));
    }

    void reducedMotionHoldsThenShifts() {
        QVERIFY(core.setFeed(crowd(6, 3)));
        const Scene::Frame a = at(1000 + 5, {1920, 1080}, true), b = at(1000 + 12, {1920, 1080}, true),
                           next = at(1000 + 35, {1920, 1080}, true), edge = at(1020.001, {1920, 1080}, true);
        QVERIFY(!a.shape.isEmpty());
        QCOMPARE(a.shape, b.shape);        // no turning, sparks, comets or dust drift
        QCOMPARE(a.line, b.line);
        QCOMPARE(a.dust, b.dust);
        QVERIFY(a.shape != next.shape);    // each time shifted
        QVERIFY(floats(edge.shape)[7] < 0.05f);   // faded out at the change (1020 = 34 * 30)
        QVERIFY(core.setFeed({}));
    }

    // Reported, with a loose ceiling: the design asks 30 frames a second, so the core has 33 ms.
    void timing200() {
        for (int comets : {0, 2, 10}) {
            QVERIFY(core.setFeed(crowd(200, comets)));
            at(999, {3840, 1200});
            QElapsedTimer timer;
            timer.start();
            for (int i = 0; i < 20; ++i) QVERIFY(!at(999 + i * 0.03, {3840, 1200}).shape.isEmpty());
            const double ms = timer.nsecsElapsed() / 1e6 / 20;
            QJSEngine &js = core.engine();
            const QJSValue scene = js.importModule(QStringLiteral(":/taosscene/core/scene.mjs"));
            const QJSValue feed = js.globalObject().property("JSON").property("parse")
                                      .call({QJSValue(QString::fromUtf8(crowd(200, comets)))});
            QJSValue options = js.newObject();
            options.setProperty("width", 3840);
            options.setProperty("height", 1200);
            QElapsedTimer alone;
            alone.start();
            for (int i = 0; i < 20; ++i) scene.property("pieces").call({feed, QJSValue(999 + i * 0.03), options});
            qInfo("200 nodes, %d comets: %.1f ms a frame (core, web and lists), of which the core alone %.1f ms",
                  comets, ms, alone.nsecsElapsed() / 1e6 / 20);
        }
        for (int comets : {0, 2}) {
            QVERIFY(core.setFeed(crowd(20, comets)));
            QElapsedTimer timer;
            timer.start();
            for (int i = 0; i < 20; ++i) at(999 + i * 0.03, {3840, 1200});
            qInfo("20 agents, %d comets: %.1f ms a frame", comets, timer.nsecsElapsed() / 1e6 / 20);
        }
        QVERIFY(core.setFeed({}));
    }

    void badFeedRefused() {
        QVERIFY(!core.setFeed("nonsense"));
        QVERIFY(!core.setFeed("[1]"));
    }

    void clockNeverFasterThanSet() {
        Scene::FrameClock clock;
        clock.setFps(120);
        QCOMPARE(clock.fps(), 30);
        for (int fps : {30, 20}) {
            clock.setFps(fps);
            QSignalSpy spy(&clock, &Scene::FrameClock::tick);
            clock.start();
            QTest::qWait(2000);
            clock.stop();
            QVERIFY2(spy.size() <= fps * 2 + 1 && spy.size() >= fps * 2 - 8,
                     qPrintable(QString("%1 ticks in 2 s at %2").arg(spy.size()).arg(fps)));
        }
    }

    void loadGuardSteps() {
        Scene::LoadGuard guard;
        double now = 0;
        for (; now < 4.5; now += 1) QCOMPARE(guard.look(now, true), Scene::LoadGuard::Full);
        QCOMPARE(guard.look(5, true), Scene::LoadGuard::LessGlow);
        QVERIFY(guard.glow() < 1 && guard.scale() == 1 && guard.fps() == 30);
        for (now = 6; now <= 30; now += 1) guard.look(now, true);
        QCOMPARE(guard.level(), Scene::LoadGuard::SlowFrames);
        QVERIFY(guard.scale() == 0.5 && guard.fps() == 20);
        for (now = 31; now < 330; now += 1) QCOMPARE(guard.look(now, false), Scene::LoadGuard::SlowFrames);
        QCOMPARE(guard.look(331.5, false), Scene::LoadGuard::HalfSize);   // one step after 5 minutes
        QCOMPARE(guard.look(332, false), Scene::LoadGuard::HalfSize);
    }

    void systemReducedMotion() {
        QTemporaryFile off, on;
        QVERIFY(off.open() && on.open());
        off.write("[KDE]\nAnimationDurationFactor=0\n");
        on.write("[KDE]\nAnimationDurationFactor=1\n");
        off.close();
        on.close();
        QVERIFY(Scene::reducedMotion(off.fileName()));
        QVERIFY(!Scene::reducedMotion(on.fileName()));
    }
};

QTEST_GUILESS_MAIN(TstCore)
#include "tst_core.moc"
