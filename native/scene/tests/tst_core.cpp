// SPDX-License-Identifier: AGPL-3.0-or-later
// The engine without drawing: the shared core in QJSEngine (design test 12), what the picture is made of
// without a feed, reduced motion, the clock and the load guard.
#include "scenedriver.h"
#include "frameclock.h"
#include "loadguard.h"
#include "motion.h"
#include "scenecore.h"
#include <QElapsedTimer>
#include <QEventLoop>
#include <QFile>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QSignalSpy>
#include <QTemporaryFile>
#include <QTest>
#include <QThread>
#include <QTimer>
#include <QSet>
#include <algorithm>
#include <cmath>
#include <numeric>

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

// A feed whose agents carry a name, so that a readable frame paints their names (a sprite).
static QByteArray named(int agents) {
    QJsonArray nodes;
    for (int i = 0; i < agents; ++i)
        nodes.append(QJsonObject{{"id", QString("agent:%1").arg(i, 3, 10, QChar('0'))}, {"kind", "agent"},
                                 {"name", QString("Worker %1").arg(i)}, {"mood", "working"}, {"activity_shown", true}});
    return QJsonDocument(QJsonObject{{"nodes", nodes}, {"pulses", QJsonArray()}}).toJson();
}

struct Web {
    std::vector<double> x, y;
    std::vector<std::pair<int, int>> links;
};
static const QSize webSizes[] = {{1920, 1080}, {3440, 1440}, {3840, 1200}, {5120, 1440}, {1200, 1920}};

class TstCore : public QObject {
    Q_OBJECT
    Scene::Core core;

    QJSValue webPlaces() {
        return core.engine().importModule(QStringLiteral(":/taosscene/scenes/neurons/web.mjs")).property("places");
    }
    Web webAt(QJSValue &places, double time, QSize size, int seed, bool still = false) {
        QJSValue o = core.engine().newObject();
        o.setProperty("width", size.width());
        o.setProperty("height", size.height());
        o.setProperty("seed", seed);
        o.setProperty("still", still);
        const QJSValue got = places.call({QJSValue(time), o});
        Web web;
        const QJSValue points = got.property("points"), links = got.property("links");
        for (int i = 0, n = points.property("length").toInt(); i < n; ++i) {
            web.x.push_back(points.property(quint32(i)).property("x").toNumber());
            web.y.push_back(points.property(quint32(i)).property("y").toNumber());
        }
        for (int i = 0, n = links.property("length").toInt(); i < n; i += 2)
            web.links.emplace_back(links.property(quint32(i)).toInt(), links.property(quint32(i + 1)).toInt());
        return web;
    }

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
            // The web is a ball: at least 0.6 of the short side both ways, in the middle, clear of the edges.
            const double side = qMin(size.width(), size.height());
            const double across = (maxX - minX) / side, up = (maxY - minY) / side;
            QVERIFY2(across >= 0.6 && up >= 0.6 && across <= 1 && up <= 1,
                     qPrintable(QString("the ball is %1 by %2 of the short side").arg(across).arg(up)));
            const double offX = (minX + maxX - size.width()) / 2 / side, offY = (minY + maxY - size.height()) / 2 / side;
            QVERIFY2(std::abs(offX) <= 0.12 && std::abs(offY) <= 0.12,
                     qPrintable(QString("off the middle by %1, %2 of the short side").arg(offX).arg(offY)));
        }
    }

    void nothingStandsStill() {
        QVERIFY(core.setFeed({}));
        const QList<float> a = floats(at(700, {1920, 1080}).shape), b = floats(at(701, {1920, 1080}).shape);
        const int points = 190 * 9;      // the web's points come first, in the same order (sparks come after)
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

    // The web is one web: every point can be reached from every other, on every shape of screen.
    void oneConnectedWeb() {
        QJSValue places = webPlaces();
        for (const QSize size : webSizes) {
            for (int seed = 1; seed <= 24; ++seed) {
                const Web web = webAt(places, 0, size, seed);
                std::vector<int> group(web.x.size());
                std::iota(group.begin(), group.end(), 0);
                const auto root = [&group](int i) {
                    while (group[i] != i) i = group[i] = group[group[i]];
                    return i;
                };
                for (const auto &[a, b] : web.links) group[root(a)] = root(b);
                int groups = 0;
                for (int i = 0; i < int(group.size()); ++i) groups += root(i) == i;
                QVERIFY2(groups == 1, qPrintable(QString("%1x%2 seed %3: %4 groups")
                                                     .arg(size.width()).arg(size.height()).arg(seed).arg(groups)));
            }
        }
    }

    // No empty band, at any angle of the turn: a horizontal cut anywhere between 15 and 85 percent of the web's
    // height is crossed by at least a fifth of what crosses its middle, and by 8 links or more. The sample's own
    // worst cut has a third of its middle (with a smaller turn and a narrower web); the band this replaces had 1 to
    // 25 links against hundreds. Only links as short as the ones that are seen count, and none runs across.
    void noBandAtAnyAngle() {
        QJSValue places = webPlaces();
        for (const QSize size : webSizes) {
            for (int seed : {1, 2, 3, 7, 8, 9}) {
                for (double t = 0; t < 200; t += 12.5) {     // some five turns
                    const Web web = webAt(places, t, size, seed);
                    const double top = *std::min_element(web.y.begin(), web.y.end()),
                                 bottom = *std::max_element(web.y.begin(), web.y.end()),
                                 longSide = qMax(size.width(), size.height());
                    const auto crossing = [&web, &size](double at) {
                        int n = 0;
                        for (const auto &[a, b] : web.links)
                            if ((web.y[a] - at) * (web.y[b] - at) < 0
                                && std::hypot(web.x[a] - web.x[b], web.y[a] - web.y[b]) < 0.45 * qMin(size.width(), size.height()))
                                ++n;
                        return n;
                    };
                    const int middle = crossing(top + (bottom - top) * 0.5);
                    for (int percent = 15; percent <= 85; percent += 1) {
                        const int here = crossing(top + (bottom - top) * percent / 100.0);
                        QVERIFY2(here * 5 >= middle && here >= 8,
                                 qPrintable(QString("%1x%2 seed %3 t %4: %5 links at %6%, %7 in the middle")
                                                .arg(size.width()).arg(size.height()).arg(seed).arg(t).arg(here)
                                                .arg(percent).arg(middle)));
                    }
                    for (const auto &[a, b] : web.links)
                        QVERIFY2(std::hypot(web.x[a] - web.x[b], web.y[a] - web.y[b]) < 0.3 * longSide, "a long line across");
                }
            }
        }
    }

    // One round ball in the middle: over a turn it is as wide as it is high within 5 percent (the spread of its
    // points about their middle, mean of four seeds), at least 0.6 of the short side at every moment and never far from the
    // middle of the screen it is given.
    void roundBallInTheMiddle() {
        QJSValue places = webPlaces();
        for (const QSize size : webSizes) {
            const double side = qMin(size.width(), size.height());
            double xx = 0, yy = 0, far = 0, least = 1e9, most = 0, narrow = 9, wide = 0;
            for (int seed : {1, 2, 3, 7}) {
                for (double t = 0; t < 200; t += 2.5) {
                    const Web web = webAt(places, t, size, seed);
                    const double n = double(web.x.size());
                    const double mx = std::accumulate(web.x.begin(), web.x.end(), 0.0) / n;
                    const double my = std::accumulate(web.y.begin(), web.y.end(), 0.0) / n;
                    for (size_t i = 0; i < web.x.size(); ++i) {
                        xx += (web.x[i] - mx) * (web.x[i] - mx);
                        yy += (web.y[i] - my) * (web.y[i] - my);
                    }
                    const auto [left, right] = std::minmax_element(web.x.begin(), web.x.end());
                    const auto [top, bottom] = std::minmax_element(web.y.begin(), web.y.end());
                    far = std::max(far, std::hypot(mx - size.width() / 2.0, my - size.height() / 2.0) / side);
                    least = std::min({least, (*right - *left) / side, (*bottom - *top) / side});
                    most = std::max({most, (*right - *left) / side, (*bottom - *top) / side});
                    narrow = std::min(narrow, (*right - *left) / (*bottom - *top));
                    wide = std::max(wide, (*right - *left) / (*bottom - *top));
                }
            }
            const double round = std::sqrt(xx / yy);
            const QString got = QString("%1x%2: across/up %3, %4 to %5 of the short side, middle off by %6")
                                    .arg(size.width()).arg(size.height()).arg(round).arg(least).arg(most).arg(far);
            qInfo("%s", qPrintable(got));
            QVERIFY2(round >= 0.95 && round <= 1.05, qPrintable(got));
            QVERIFY2(least >= 0.6 && most <= 1, qPrintable(got));
            QVERIFY2(far <= 0.12, qPrintable(got));
            // At every moment, not only over a turn: the owner saw a squished ball when it was 0.9.
            QVERIFY2(narrow >= 0.95 && wide <= 1.05, qPrintable(QString("the outline is %1 to %2 as wide as high").arg(narrow).arg(wide)));
        }
    }

    // A pulse in Qt's own engine runs along the web: what it adds to the draw lists in its sender's colour lies
    // on a link, and the orbs are points of the web. The links are the lines of the same moment without the pulse.
    void pulseRunsOnALink() {
        const QJsonArray colours{"#FF2020", "#20FF20", "#2020FF", "#FFE020", "#20FFE0", "#FF20FF"};
        QJsonArray nodes;
        for (int i = 0; i < colours.size(); ++i)
            nodes.append(QJsonObject{{"id", QString("agent:%1").arg(i)}, {"kind", "agent"}, {"mood", "idle"},
                                     {"colour", colours.at(i)}, {"activity_shown", true}});
        nodes.append(QJsonObject{{"id", "a2a"}, {"kind", "a2a"}});
        const auto feed = [&nodes](bool pulse) {
            QJsonArray pulses;
            if (pulse)
                pulses.append(QJsonObject{{"seq", 1}, {"at", 1000.0}, {"from", "agent:0"}, {"via", "a2a"},
                                          {"to", "agent:3"}});
            return QJsonDocument(QJsonObject{{"nodes", nodes}, {"pulses", pulses}}).toJson();
        };
        const auto pale = [](const float *c) { return std::abs(c[0] - c[2]) < 0.2 && std::abs(c[0] - c[1]) < 0.2; };
        const auto red = [](const float *c) { return c[0] - c[1] > 0.2 && c[0] - c[2] > 0.2; };
        // How far the point is from the stretch between the two ends of a line of the draw list.
        const auto off = [](double x, double y, const float *l) {
            const double dx = l[2] - l[0], dy = l[3] - l[1], len = dx * dx + dy * dy;
            const double u = len > 0 ? std::clamp(((x - l[0]) * dx + (y - l[1]) * dy) / len, 0.0, 1.0) : 0;
            return std::hypot(x - l[0] - u * dx, y - l[1] - u * dy);
        };
        for (const QSize size : {QSize(3840, 1200), QSize(1920, 1080), QSize(1200, 1920)}) {
            // The pulse plays 5 seconds after "at" and takes 1.5 seconds or more.
            for (double t : {1005.3, 1005.7, 1006.1, 1006.4}) {
                QVERIFY(core.setFeed(feed(false)));
                const Scene::Frame quiet = at(t, size);
                QVERIFY(core.setFeed(feed(true)));
                const Scene::Frame busy = at(t, size);
                const QList<float> before = floats(quiet.line), after = floats(busy.line), shape = floats(busy.shape);
                QList<const float *> links;   // a link of an orb has the orb's colour, so every line counts
                for (int i = 0; i < before.size(); i += 11) links.append(before.constData() + i);
                int added = 0;
                for (int i = 0; i < after.size(); i += 11) {
                    const float *l = after.constData() + i;
                    if (!red(l + 8)) continue;
                    bool there = false;
                    for (int j = 0; j < before.size() && !there; j += 11)
                        there = std::equal(l, l + 4, before.constData() + j);
                    if (there) continue;
                    ++added;
                    double best = 1e9;
                    for (const float *k : links) best = std::min(best, std::max(off(l[0], l[1], k), off(l[2], l[3], k)));
                    QVERIFY2(best <= 1, qPrintable(QString("%1x%2 t %3: a piece of the pulse from %4,%5 to %6,%7 is %8 px off the web")
                                                       .arg(size.width()).arg(size.height()).arg(t)
                                                       .arg(l[0]).arg(l[1]).arg(l[2]).arg(l[3]).arg(best)));
                }
                QVERIFY2(added > 0, qPrintable(QString("%1x%2 t %3: no pulse on the web").arg(size.width())
                                                   .arg(size.height()).arg(t)));
                // Every agent's ball sits where links of the web end.
                int orbs = 0;
                for (int i = 0; i < shape.size(); i += 9) {
                    const float *c = shape.constData() + i;
                    if (c[8] != 0 || pale(c + 4) || c[2] < 6 * qMin(size.width(), size.height()) / 720.0) continue;
                    ++orbs;
                    int ends = 0;
                    for (const float *k : links)
                        ends += std::hypot(k[0] - c[0], k[1] - c[1]) <= 1 || std::hypot(k[2] - c[0], k[3] - c[1]) <= 1;
                    QVERIFY2(ends >= 1, qPrintable(QString("%1x%2 t %3: an orb at %4,%5 is not on the web")
                                                       .arg(size.width()).arg(size.height()).arg(t).arg(c[0]).arg(c[1])));
                }
                QVERIFY2(orbs >= colours.size(), qPrintable(QString("%1 orbs").arg(orbs)));
            }
        }
        QVERIFY(core.setFeed({}));
    }

    // Few, large triangles, as in the sample the owner chose (190 points).
    void asManyPointsAsTheSample() {
        QJSValue places = webPlaces();
        for (const QSize size : webSizes) {
            const int n = int(webAt(places, 0, size, 2).x.size());
            QVERIFY2(n >= 150 && n <= 220, qPrintable(QString::number(n)));
        }
    }

    // The middle is as full as in the sample the owner chose: the share of points within half of the web's own
    // oval is at least the sample's, its points and view computed with index.html's own formula (lines 66, 67 and
    // 82 to 84) at the same moments. Our share is the mean of four seeds.
    void middleAsFullAsTheSample() {
        QJSValue places = webPlaces();
        QJSValue sample = core.engine().evaluate(QStringLiteral(
            "(function (t, W, H) {"
            "  var seed = 7, rnd = function (a, b) { seed = (seed * 1664525 + 1013904223) >>> 0; return a + (b - a) * seed / 4294967296; };"
            "  var out = [], turn = 0.6 + t * 0.1, tilt = 0.3 * Math.sin(t * 0.09), wide = Math.max(1, Math.min(2.5, W / H * 0.92));"
            "  for (var i = 0; i < 190; i++) {"
            "    var y = 1 - 2 * (i + 0.5) / 190, r = Math.sqrt(1 - y * y), a = i * 2.39996 + rnd(-0.25, 0.25), k = rnd(0.62, 1.06);"
            "    rnd(0, 1);"
            "    var X = Math.cos(a) * r * k, Y = y * k, Z = Math.sin(a) * r * k;"
            "    var x = X * Math.cos(turn) - Z * Math.sin(turn), z = X * Math.sin(turn) + Z * Math.cos(turn);"
            "    var v = Y * Math.cos(tilt) - z * Math.sin(tilt), z2 = Y * Math.sin(tilt) + z * Math.cos(tilt), p = 3.4 / (3.4 - z2);"
            "    out.push(x * wide * p, v * p);"
            "  }"
            "  return out;"
            "})"));
        const auto inner = [](const std::vector<double> &x, const std::vector<double> &y) {
            const auto [left, right] = std::minmax_element(x.begin(), x.end());
            const auto [top, bottom] = std::minmax_element(y.begin(), y.end());
            int n = 0;
            for (size_t i = 0; i < x.size(); ++i)
                n += std::hypot((x[i] - (*left + *right) / 2) / ((*right - *left) / 2),
                                (y[i] - (*top + *bottom) / 2) / ((*bottom - *top) / 2)) < 0.5;
            return double(n) / x.size();
        };
        for (const QSize size : webSizes) {
            for (double t : {700, 750, 800, 0, 23, 61, 97, 133, 171, 260, 345, 512}) {
                const QJSValue flat = sample.call({QJSValue(t), QJSValue(size.width()), QJSValue(size.height())});
                std::vector<double> x, y;
                for (int i = 0; i < 380; i += 2) {
                    x.push_back(flat.property(quint32(i)).toNumber());
                    y.push_back(flat.property(quint32(i + 1)).toNumber());
                }
                double ours = 0;
                for (int seed : {1, 2, 3, 7}) {
                    const Web web = webAt(places, t, size, seed);
                    ours += inner(web.x, web.y) / 4;
                }
                QVERIFY2(ours >= inner(x, y) - 1e-9, qPrintable(QString("%1x%2 t %3: %4 of the points inside, the sample has %5")
                             .arg(size.width()).arg(size.height()).arg(t).arg(ours).arg(inner(x, y))));
            }
        }
    }

    // No point of the web, with its glow (11 pixels at 1200 high), leaves the screen, at any moment of the slow
    // drift. With reduced motion the whole picture is also moved by up to 2 % and 2.5 %, so it keeps that room too.
    void webStaysOnScreen() {
        QJSValue places = webPlaces();
        for (const QSize size : webSizes) {
            for (bool still : {false, true}) {
                const double glow = 11.0 * std::min(size.width(), size.height()) / 1200;
                const double left = glow + (still ? 0.02 * size.width() : 0);
                const double top = glow + (still ? 0.025 * size.height() : 0);
                double worst = -1e9;
                QString where;
                for (int seed : {1, 2, 3, 7}) {
                    for (int step = 0; step <= 400; ++step) {
                        const double t = step == 400 ? 800 : step * 6.5;
                        const Web web = webAt(places, t, size, seed, still);
                        for (size_t i = 0; i < web.x.size(); ++i) {
                            const double over = std::max({left - web.x[i], web.x[i] + left - size.width(),
                                                          top - web.y[i], web.y[i] + top - size.height()});
                            if (over <= worst) continue;
                            worst = over;
                            where = QString("%1x%2 still %3 seed %4 t %5: %6 px off at %7,%8").arg(size.width())
                                        .arg(size.height()).arg(still).arg(seed).arg(t).arg(over)
                                        .arg(web.x[i]).arg(web.y[i]);
                        }
                    }
                }
                QVERIFY2(worst <= 0, qPrintable(where));
            }
        }
    }

    // The load guard reads the graphics chip's busy time from fdinfo: Intel says "render", amdgpu says "gfx".
    void gpuBusyFromFdinfo() {
        QByteArray client;
        QCOMPARE(Scene::engineBusyNs("drm-driver:\ti915\ndrm-client-id:\t7\ndrm-engine-render:\t1500 ns\n"
                                     "drm-engine-copy:\t9 ns\n", &client), qint64(1500));
        QCOMPARE(client, QByteArray("7"));
        QCOMPARE(Scene::engineBusyNs("drm-driver:\tamdgpu\ndrm-client-id:\t41\ndrm-engine-gfx:\t2500000 ns\n"
                                     "drm-engine-compute:\t4 ns\n", &client), qint64(2500000));
        QCOMPARE(client, QByteArray("41"));
        QCOMPARE(Scene::engineBusyNs("drm-driver:\tother\ndrm-client-id:\t2\ndrm-engine-copy:\t9 ns\n", &client),
                 qint64(-1));
        QCOMPARE(Scene::engineBusyNs("pos:\t0\nflags:\t02\n", &client), qint64(-1));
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
            options.setProperty("flights", false);       // as the picture calls it
            QElapsedTimer alone;
            alone.start();
            for (int i = 0; i < 20; ++i) scene.property("pieces").call({feed, QJSValue(999 + i * 0.03), options});
            qInfo("200 nodes, %d comets: %.1f ms a frame (core, web and lists), of which the core alone %.1f ms",
                  comets, ms, alone.nsecsElapsed() / 1e6 / 20);
        }
        // Ten pulses on the web at once, every end of them seated.
        QVERIFY(core.setFeed(crowd(60, 10)));
        at(999, {3840, 1200});
        QElapsedTimer busy;
        busy.start();
        for (int i = 0; i < 20; ++i) at(999 + i * 0.03, {3840, 1200});
        qInfo("60 agents, 10 comets: %.1f ms a frame", busy.nsecsElapsed() / 1e6 / 20);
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

    // The two settings are apart, and both say nothing until somebody sets them.
    void whatIsReadableWhileLockedIsItsOwnValue() {
        Scene::Show show;
        QCOMPARE(show.level(), QStringLiteral("none"));
        show.readable = QStringLiteral("all");
        show.locked = true;
        QCOMPARE(show.level(), QStringLiteral("none"));
        show.whileLocked = QStringLiteral("names");
        QCOMPARE(show.level(), QStringLiteral("names"));
        show.locked = false;
        QCOMPARE(show.level(), QStringLiteral("all"));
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

    // The feed can change while the picture plays (commit 1). A Worker runs the core on its own thread;
    // setFeed is thread safe and is taken up by the next frame. A feed of nobody is no feed at all, and a
    // feed that is not a JSON object is refused.
    void feedChangesWhileItPlays() {
        Scene::Worker worker;
        // Nothing yet: no feed, so no picture of anybody.
        QCOMPARE(renderAgentNames(worker, request(100)), 0);
        // A feed of two named agents, readable: their names are drawn.
        QVERIFY(worker.setFeed(named(2)));
        QCOMPARE(renderAgentNames(worker, request(200, QStringLiteral("all"))), 2);
        // The feed changes while it plays: the next frame shows the new feed, not the old one.
        QVERIFY(worker.setFeed(named(9)));
        QCOMPARE(renderAgentNames(worker, request(300, QStringLiteral("all"))), 9);
        // A feed of nobody is no feed at all: the text goes.
        QVERIFY(worker.setFeed({}));
        QCOMPARE(renderAgentNames(worker, request(400, QStringLiteral("all"))), 0);
        // A feed that is not an object is refused, and the feed before (none) stands.
        QVERIFY(!worker.setFeed("nonsense"));
        QCOMPARE(renderAgentNames(worker, request(500, QStringLiteral("all"))), 0);
    }

    // The level counts in the very next frame (commit 1): with a feed, a frame at "all" carries the names and
    // cards, and the frame after a fall to "none" carries none of them. The text is made from the feed and the
    // level of the frame, so there is no text of the level before left to show.
    void levelCountsInTheVeryNextFrame() {
        Scene::Worker worker;
        QVERIFY(worker.setFeed(named(3)));
        QVERIFY(renderSprites(worker, request(300, QStringLiteral("all"))) > 0);
        // The level falls to none: no text in the very next frame.
        QCOMPARE(renderSprites(worker, request(301, QStringLiteral("none"))), 0);
        // And back up: the feed is still the person's, so the names are drawn again.
        QVERIFY(renderSprites(worker, request(302, QStringLiteral("all"))) > 0);
    }

    static Scene::Request request(double time, const QString &readable = QStringLiteral("none")) {
        Scene::Request r;
        r.time = time;
        r.size = QSize(1920, 1080);
        r.seed = 7;
        r.glow = 1.0;
        r.still = false;
        r.readable = readable;
        return r;
    }

    // Renders one frame on the worker's thread and counts the painted sprites (text) it returns. The frame
    // comes back on this thread (the worker posts it here), so a short event loop waits for it without a race.
    static int renderSprites(Scene::Worker &worker, const Scene::Request &request) {
        int sprites = -1;
        QEventLoop loop;
        QTimer guard;
        guard.setSingleShot(true);
        worker.render(request, &worker, [&](const Scene::Frame &frame) {
            sprites = frame.sprites.size();
            loop.quit();
        });
        QObject::connect(&guard, &QTimer::timeout, &loop, &QEventLoop::quit);
        guard.start(5000);
        loop.exec();
        return sprites;
    }

    // The number of distinct agents whose name is painted in one frame. A name sprite is painted twice (a
    // shade behind it and the name itself), but both carry the same key, so each agent is counted once. The
    // clock is a text sprite too, but its text is a time of day, never an agent name, so it is not counted.
    static int renderAgentNames(Scene::Worker &worker, const Scene::Request &request) {
        QSet<QString> names;
        QEventLoop loop;
        QTimer guard;
        guard.setSingleShot(true);
        worker.render(request, &worker, [&](const Scene::Frame &frame) {
            for (const Scene::Sprite &sprite : frame.sprites)
                if (sprite.key.startsWith(QStringLiteral("text")) && sprite.key.contains(QStringLiteral("Worker ")))
                    names.insert(sprite.key);
            loop.quit();
        });
        QObject::connect(&guard, &QTimer::timeout, &loop, &QEventLoop::quit);
        guard.start(5000);
        loop.exec();
        return names.size();
    }
};

QTEST_MAIN(TstCore)
#include "tst_core.moc"
