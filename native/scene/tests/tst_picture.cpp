// SPDX-License-Identifier: AGPL-3.0-or-later
// The picture in pixels, drawn by the real renderer on software OpenGL: black stays black, glow ends at 0,
// circles are round, the web is a ball in the middle, and design test 15 (one hour, nothing bright rests).
#include "offscreen.h"
#include <QDir>
#include <QElapsedTimer>
#include <QFile>
#include <QGuiApplication>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QScopeGuard>
#include <QTest>
#include <vector>

namespace {

struct Look {
    double black = 0;       // share of pixels exactly 0,0,0
    QRect lit;              // everything that is not
};

Look look(const QImage &image) {
    qint64 black = 0;
    int x0 = image.width(), y0 = image.height(), x1 = -1, y1 = -1;
    for (int y = 0; y < image.height(); ++y) {
        const QRgb *row = reinterpret_cast<const QRgb *>(image.constScanLine(y));
        for (int x = 0; x < image.width(); ++x) {
            if (!(row[x] & 0x00ffffff)) { ++black; continue; }
            x0 = qMin(x0, x); x1 = qMax(x1, x); y0 = qMin(y0, y); y1 = qMax(y1, y);
        }
    }
    return {double(black) / (double(image.width()) * image.height()), QRect(QPoint(x0, y0), QPoint(x1, y1))};
}

Scene::Frame one(QSize size, const QList<float> &instance, bool glow) {
    Scene::Frame frame;
    frame.size = size;
    (glow ? frame.glow : frame.shape) =
        QByteArray(reinterpret_cast<const char *>(instance.constData()), instance.size() * 4);
    return frame;
}

constexpr int Seen = 12;      // the grey an OLED shows as more than black in a dark room
const QSize sizes[] = {{1920, 1080}, {3440, 1440}, {3840, 1200}, {5120, 1440}, {1200, 1920}};

}

class TstPicture : public QObject {
    Q_OBJECT
    Offscreen screen;
    Scene::Core core;
    QByteArray testFeed, tokenFeed, full;   // tokenFeed: the same with a token count; full: two machines at full load

    static int seed() { return qEnvironmentVariableIsSet("TAOS_SEED") ? qEnvironmentVariableIntValue("TAOS_SEED") : 7; }
    Scene::Frame at(double time, QSize size, const char *readable = "none", double shown = 0) {
        Scene::Request request{time, size, seed(), 1.0, false};
        request.readable = QString::fromLatin1(readable);
        request.shown = shown;
        request.clockTime = QStringLiteral("20:33");
        request.clockDate = QStringLiteral("Friday 25 December");
        return core.render(request);
    }

private Q_SLOTS:
    void initTestCase() {
        QString error;
        QVERIFY2(screen.create(&error), qPrintable(error));
        QVERIFY(screen.openGl());
        qInfo("drawing with %s", qPrintable(screen.device()));
        QVERIFY2(core.load(&error), qPrintable(error));
        QFile f(QStringLiteral(TESTFEED));
        QVERIFY(f.open(QIODevice::ReadOnly));
        testFeed = f.readAll();
        QJsonObject counted = QJsonDocument::fromJson(testFeed).object();
        counted["tokens"] = QJsonObject{{"rate", 1000}};
        tokenFeed = QJsonDocument(counted).toJson(QJsonDocument::Compact);
        QFile r(QStringLiteral(FIXTURES "/readings-full.json"));
        QVERIFY(r.open(QIODevice::ReadOnly));
        full = r.readAll();
    }

    // A circle is as wide as it is high, on every shape of screen, and lands where it was asked for.
    void circlesAreRound() {
        for (const QSize size : sizes) {
            const float x = size.width() * 0.3f, y = size.height() * 0.2f;
            for (const float kind : {0.f, 1.f}) {
                const QImage image = screen.render(one(size, {x, y, 41, 3, 1, 1, 1, 1, kind}, false));
                QCOMPARE(image.size(), size);
                const QRect lit = look(image).lit;
                QVERIFY2(std::abs(lit.width() - lit.height()) <= 1, "not round");
                QVERIFY2(std::abs(lit.width() - 80) <= 2 && std::abs(lit.center().x() - x) <= 2
                             && std::abs(lit.center().y() - y) <= 2, "not where or as big as asked");
            }
        }
    }

    // Glow ends at exactly 0 inside its square: no square edge, no veil.
    void glowEndsAtZero() {
        const QSize size(800, 600);
        const QImage image = screen.render(one(size, {400, 300, 100, 0, 1, 1, 1, 1, 0}, true));
        const QRect lit = look(image).lit;
        QVERIFY(lit.width() > 100);                            // it is there
        QVERIFY2(lit.width() < 200 && lit.height() < 200, "glow reaches its square's edge");
        for (const QPoint corner : {QPoint(320, 220), QPoint(479, 379), QPoint(320, 379), QPoint(479, 220)})
            QCOMPARE(image.pixel(corner) & 0x00ffffff, 0u);
        QCOMPARE(std::abs(lit.width() - lit.height()) <= 1, true);
    }

    void mostlyBlackWithTheBallInTheMiddle() {
        QVERIFY(core.setFeed({}));
        for (const QSize size : sizes) {
            Scene::Frame frame = at(812.4, size);
            const QImage with = screen.render(frame);
            const Look all = look(with);
            QVERIFY2(all.black >= 0.6, qPrintable(QString("black %1").arg(all.black)));
            QVERIFY2(all.black <= 0.99, "nothing is drawn");
            for (int i = 0; i < 3; ++i) frame.dust[4 * i + 3] = 0;   // the web alone
            const QRect lit = look(screen.render(frame)).lit;
            // The web is a ball: at least 0.6 of the short side both ways, and in the middle. Lit pixels take in the glow.
            const double side = qMin(size.width(), size.height());
            const double across = lit.width() / side, up = lit.height() / side;
            const QString got = QString("%1x%2: lit %3 by %4 of the short side, middle off by %5, %6")
                                    .arg(size.width()).arg(size.height()).arg(across).arg(up)
                                    .arg((lit.center().x() - size.width() / 2.0) / side)
                                    .arg((lit.center().y() - size.height() / 2.0) / side);
            qInfo("%s", qPrintable(got));
            QVERIFY2(across >= 0.6 && up >= 0.6 && across <= 1 && up <= 1, qPrintable(got));
            QVERIFY2(std::abs(lit.center().x() - size.width() / 2.0) <= 0.12 * side
                         && std::abs(lit.center().y() - size.height() / 2.0) <= 0.12 * side, qPrintable(got));
        }
    }

    // Everything at full load, on every shape of screen, also with an orb for each core: the beams are really there,
    // and still most of the picture is black.
    void beamsLeaveMostOfItBlack() {
        const auto done = qScopeGuard([this] { core.setReadings({}); core.setFeed({}); });
        for (const QSize size : sizes) {
            for (const char *cpu : {"one", "cores"}) {
                QVERIFY(core.setFeed(tokenFeed) && core.setReadings(full));
                Scene::Request request{812.4, size, seed(), 1.0, false};
                request.readable = QStringLiteral("all");
                request.shown = 1;
                request.beams = {{"cpu", QString::fromLatin1(cpu)}, {"net", true}};
                Scene::Frame frame = core.render(request);
                const int orbs = int(frame.beam.size() / (Scene::Frame::QuadFloats * sizeof(float)));
                QVERIFY2(orbs >= (qstrcmp(cpu, "one") ? 20 : 6), qPrintable(QString("only %1 orbs").arg(orbs)));
                const Look with = look(screen.render(frame));
                frame.beam.clear();
                const Look without = look(screen.render(frame));
                const QString got = QString("%1x%2 %3: black %4, %5 without beams").arg(size.width()).arg(size.height())
                                        .arg(cpu).arg(with.black).arg(without.black);
                qInfo("%s", qPrintable(got));
                QVERIFY2(with.black >= 0.6, qPrintable(got));
                QVERIFY2(with.black <= without.black - 0.02, qPrintable(got));
            }
        }
    }

    // The background without anything on it is 0,0,0 and dust is really there.
    void blackGroundAndDust() {
        Scene::Frame empty;
        empty.size = {640, 400};
        QCOMPARE(look(screen.render(empty)).black, 1.0);
        QVERIFY(core.setFeed({}));
        Scene::Frame frame = at(100, {1920, 1080});
        frame.glow.clear(); frame.shape.clear(); frame.line.clear();
        const Look dust = look(screen.render(frame));
        QVERIFY2(dust.black < 0.99999 && dust.black > 0.99, qPrintable(QString("dust: black %1").arg(dust.black)));
    }

    // Sparse dust, as in the sample (260 specks on the whole picture): 300 to 500 that can be seen at
    // 3840x1200, faint, on true black.
    void fewDustSpecks() {
        QVERIFY(core.setFeed({}));
        for (const double t : {100.0, 700.0, 2500.0}) {
            Scene::Frame frame = at(t, {3840, 1200});
            frame.glow.clear(); frame.shape.clear(); frame.line.clear();
            QImage image = screen.render(frame).convertToFormat(QImage::Format_Grayscale8);
            int specks = 0, brightest = 0;
            qint64 black = 0;
            std::vector<QPoint> todo;
            for (int y = 0; y < image.height(); ++y)
                for (int x = 0; x < image.width(); ++x) {
                    const int v = image.constScanLine(y)[x];
                    black += v == 0;
                    brightest = qMax(brightest, v);
                    if (v < Seen) continue;
                    ++specks;                               // a new one: rub it out whole
                    todo.assign(1, {x, y});
                    while (!todo.empty()) {
                        const QPoint p = todo.back();
                        todo.pop_back();
                        if (!image.rect().contains(p) || image.constScanLine(p.y())[p.x()] < Seen) continue;
                        image.scanLine(p.y())[p.x()] = 0;
                        for (int dx = -1; dx <= 1; ++dx)
                            for (int dy = -1; dy <= 1; ++dy) todo.push_back(p + QPoint(dx, dy));
                    }
                }
            const double share = double(black) / (double(image.width()) * image.height());
            QVERIFY2(specks >= 300 && specks <= 500, qPrintable(QString("%1 specks").arg(specks)));
            QVERIFY2(brightest <= 160, qPrintable(QString("a speck of %1").arg(brightest)));
            QVERIFY2(share >= 0.995, qPrintable(QString("black %1").arg(share)));
        }
    }

    // Design test 15: one hour of picture time, one frame every 10 seconds. No pixel brighter than half in
    // more than 10 percent of the frames; the black share on the same frames.
    // Names, cards and the clock are painted and drawn; "names" paints no written word, "none" paints nothing.
    // Reported: the core with 20 agents, names, two news cards, and the clock, letters painted.
    void timingWords() {
        QJsonArray nodes, cards;
        for (int i = 0; i < 20; ++i)
            nodes.append(QJsonObject{{"id", QString("agent:%1").arg(i)}, {"kind", "agent"}, {"mood", "working"},
                                     {"name", QString("test data %1").arg(i)}, {"activity_shown", true}});
        for (int i = 0; i < 2; ++i)
            cards.append(QJsonObject{{"seq", 90 + i}, {"at", 980 + 10 * i}, {"node", QString("agent:%1").arg(i)},
                                     {"kind", i ? "asks" : "did"}, {"text", "test data card"}});
        QVERIFY(core.setFeed(QJsonDocument(QJsonObject{{"nodes", nodes}, {"cards", cards}}).toJson()));
        QElapsedTimer timer;
        timer.start();
        for (int i = 0; i < 100; ++i) QVERIFY(at(999 + i / 30.0, {3840, 1200}, "all", 1).sprites.size() > 20);
        qInfo("20 agents, 2 cards, names and clock at 3840x1200: core and letters %.1f ms a frame",
              timer.nsecsElapsed() / 1e6 / 100);
    }

    void lettersAndCards() {
        QVERIFY(core.setFeed(testFeed));
        const QSize size(3840, 1200);
        const auto words = [](const Scene::Frame &f) {
            QString all;
            for (const auto &s : f.sprites) all += s.key + QLatin1Char('\n');
            return all;
        };
        const Scene::Frame none = at(812.4, size), named = at(812.4, size, "names"), full = at(812.4, size, "all");
        QVERIFY2(none.sprites.isEmpty(), "letters at level none");
        QVERIFY(words(full).contains(QLatin1String("card")) && words(full).contains(QLatin1String("Test ")));
        QVERIFY(words(full).contains(QLatin1String("Test tool")));
        QVERIFY(words(named).contains(QLatin1String("card")));
        for (const char *secret : {"Finished", "rebuild", "Writing", "Saved", "Test tool", "test-machine", "bold"})
            QVERIFY2(!words(named).contains(QLatin1String(secret)), secret);
        const Scene::Frame clock = at(812.4, size, "none", 1);
        QVERIFY(words(clock).contains(QLatin1String("20:33")));
        QVERIFY(!words(clock).contains(QLatin1String("working")));
        QImage with = screen.render(full);
        Scene::Frame bare = full;
        bare.sprites.clear();
        const QImage without = screen.render(bare);
        for (const auto &s : full.sprites) {
            // Black on black, see namesHideTheWeb and cardsHideTheWeb.
            if (s.key.startsWith(QLatin1String("shade")) || s.key.startsWith(QLatin1String("cover"))) continue;
            const QRect at(QPoint(int(s.x), int(s.y)), s.image.size());
            QVERIFY2(with.copy(at) != without.copy(at), qPrintable("not drawn: " + s.key.left(40)));
        }
    }

    // A line of the web right through a name: beside the letters it is dark, far from them it is untouched.
    void namesHideTheWeb() {
        QVERIFY(core.setFeed(testFeed));
        Scene::Frame frame = at(812.4, {3840, 1200}, "names"), bare;
        frame.glow.clear(); frame.shape.clear(); frame.line.clear();
        for (int i = 0; i < 3; ++i) frame.dust[4 * i + 3] = 0;
        int seen = 0;
        for (const auto &s : frame.sprites) {
            if (!s.key.startsWith(QLatin1String("shade"))) continue;
            ++seen;
            Scene::Frame one = frame;
            one.sprites = {s};
            const float y = s.y + s.image.height() / 2.f;
            const float line[] = {s.x - 40, y, s.x + s.image.width() + 40, y, 2, 2, 1, 1, 1, 1, 1};
            one.line = QByteArray(reinterpret_cast<const char *>(line), sizeof line);
            const QImage image = screen.render(one);
            int dark = 0;
            for (int x = 0; x < s.image.width(); ++x) dark += qRed(image.pixel(int(s.x) + x, int(y))) < 60;
            QVERIFY2(qRed(image.pixel(int(s.x) - 20, int(y))) > 100, "no line beside the name");
            QVERIFY2(dark > s.image.width() * 0.6, qPrintable(QString("%1 of %2 dark").arg(dark).arg(s.image.width())));
        }
        QVERIFY(seen > 10);
    }

    // Nor through a card, the pale one before the newest included.
    void cardsHideTheWeb() {
        QVERIFY(core.setFeed(testFeed));
        int cards = 0, pale = 0;
        for (const double time : {817., 1500., 2100.}) {
            Scene::Frame frame = at(time, {3840, 1200}, "all");
            frame.glow.clear(); frame.shape.clear();
            for (int i = 0; i < 3; ++i) frame.dust[4 * i + 3] = 0;
            const QList<Scene::Sprite> all = frame.sprites;
            for (const auto &s : all) {
                if (!s.key.startsWith(QLatin1String("card")) || s.alpha < 0.3f) continue;
                ++cards;
                pale += s.alpha < 0.9f;
                frame.line.clear();
                const QImage without = screen.render(frame);
                const float y = s.y + s.image.height() / 2.f;
                const float line[] = {s.x - 40, y, s.x + s.image.width() + 40, y, 2, 2, 1, 1, 1, 1, 1};
                frame.line = QByteArray(reinterpret_cast<const char *>(line), sizeof line);
                const QImage with = screen.render(frame);
                QVERIFY2(qRed(with.pixel(int(s.x) - 20, int(y))) > 100, "no line beside the card");
                int most = 0;
                for (int x = 40; x < s.image.width() - 40; ++x)
                    most = qMax(most, qRed(with.pixel(int(s.x) + x, int(y))) - qRed(without.pixel(int(s.x) + x, int(y))));
                QVERIFY2(most < 40, qPrintable(QString("card at alpha %1: the line shines through by %2").arg(s.alpha).arg(most)));
            }
        }
        QVERIFY(cards >= 3 && pale >= 1);
    }

    void oneHour_data() {
        QTest::addColumn<bool>("feed");
        QTest::addColumn<QByteArray>("readable");
        QTest::addColumn<bool>("beams");
        QTest::newRow("without a feed") << false << QByteArray("none") << false;
        QTest::newRow("test data") << true << QByteArray("none") << false;
        QTest::newRow("test data, names and cards") << true << QByteArray("all") << false;
        QTest::newRow("beams at full load") << true << QByteArray("none") << true;
    }
    void oneHour() {
        QFETCH(bool, feed);
        QFETCH(QByteArray, readable);
        QFETCH(bool, beams);
        const auto done = qScopeGuard([this] { core.setReadings({}); });
        QVERIFY(core.setFeed(beams ? tokenFeed : feed ? testFeed : QByteArray()) && core.setReadings(beams ? full : QByteArray()));
        const QSize size(3840, 1200);
        std::vector<quint16> bright(size_t(size.width()) * size.height(), 0);
        double worstBlack = 1;
        constexpr int Frames = 360;
        QElapsedTimer timer;
        timer.start();
        for (int f = 0; f < Frames; ++f) {
            const QImage image = screen.render(at(f * 10 + 0.3, size, readable.constData()));
            qint64 black = 0;
            for (int y = 0; y < size.height(); ++y) {
                const QRgb *row = reinterpret_cast<const QRgb *>(image.constScanLine(y));
                for (int x = 0; x < size.width(); ++x) {
                    const QRgb p = row[x];
                    if (!(p & 0x00ffffff)) ++black;
                    else if (qMax(qRed(p), qMax(qGreen(p), qBlue(p))) > 127) ++bright[size_t(y) * size.width() + x];
                }
            }
            worstBlack = qMin(worstBlack, double(black) / (double(size.width()) * size.height()));
        }
        int worst = 0;
        qint64 over = 0;
        QImage where(size, QImage::Format_Grayscale8);      // for a person, when the test fails
        where.fill(0);
        for (size_t i = 0; i < bright.size(); ++i) {
            const int n = bright[i];
            worst = qMax(worst, n);
            over += n > Frames / 10;
            where.scanLine(int(i / size.width()))[i % size.width()] = uchar(qMin(255, n * 2 + (n > Frames / 10 ? 180 : 0)));
        }
        if (over) where.save(QDir::tempPath() + QStringLiteral("/taos-bright.png"));
        qInfo("%d frames in %lld s: least black %.3f, brightest pixel above half in %d frames, pixels over 10%%: %lld",
              Frames, timer.elapsed() / 1000, worstBlack, worst, over);
        QVERIFY(worstBlack >= 0.6);
        QVERIFY2(worst > 0, "nothing bright was ever drawn: the test proves nothing");
        QVERIFY2(over == 0, "a bright thing rests in one place");
    }
};

QTEST_MAIN(TstPicture)
#include "tst_picture.moc"
