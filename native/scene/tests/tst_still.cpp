// SPDX-License-Identifier: AGPL-3.0-or-later
// The picture the screensaver gives of itself, through the real socket and from the real window. Under xvfb.
#include "saverwindow.h"
#include "scenedriver.h"
#include "still.h"
#include <QFile>
#include <QGuiApplication>
#include <QLocalSocket>
#include <QQmlEngine>
#include <QTemporaryDir>
#include <QTest>
#include <QTimer>
#include <sys/stat.h>

class TstStill : public QObject {
    Q_OBJECT

    QTemporaryDir dir;
    QString path() const { return dir.filePath(QStringLiteral("s.sock")); }

    static QByteArray ask(const QString &path) {
        QLocalSocket socket;
        QByteArray all;
        socket.connectToServer(path);
        QElapsedTimer time;
        time.start();
        while (socket.state() != QLocalSocket::UnconnectedState && time.elapsed() < 10000) {
            QTest::qWait(5);
            all += socket.readAll();
        }
        return all + socket.readAll();
    }

private Q_SLOTS:
    // The whole picture arrives, point for point, and only this account can open the socket.
    void wholePictureForThisAccountOnly() {
        QImage given(3840, 1200, QImage::Format_RGB32);
        for (int y = 0; y < given.height(); ++y)
            for (int x = 0; x < given.width(); ++x) given.setPixel(x, y, qRgb(x * 7, y * 3, (x ^ y) * 5));
        saver::Still still([&] { return given; });
        QVERIFY(still.listen(path()));
        struct stat s{};
        QVERIFY(!stat(QFile::encodeName(path()), &s));
        QCOMPARE(int(s.st_mode & 077), 0);
        QCOMPARE(QImage::fromData(ask(path()), "PNG").convertToFormat(QImage::Format_RGB32), given);
        QVERIFY(!QImage::fromData(ask(path()), "PNG").isNull());     // and again
    }

    // Several at once: each gets one, in turn.
    void severalAtOnce() {
        QImage given(1920, 1080, QImage::Format_RGB32);
        given.fill(Qt::darkCyan);
        saver::Still still([&] { return given; });
        QVERIFY(still.listen(path()));
        QLocalSocket sockets[4];
        QByteArray got[4];
        for (QLocalSocket &s : sockets) s.connectToServer(path());
        const auto all = [&] {
            bool over = true;
            for (int i = 0; i < 4; ++i) {
                got[i] += sockets[i].readAll();
                over = over && sockets[i].state() == QLocalSocket::UnconnectedState;
            }
            return over;
        };
        QTRY_VERIFY_WITH_TIMEOUT(all(), 10000);
        for (const QByteArray &png : got) QCOMPARE(QImage::fromData(png, "PNG").size(), given.size());
    }

    // Nothing to show: an empty answer, not a black picture somebody takes for the real one.
    void noWindowNoPicture() {
        saver::Still still([] { return QImage(); });
        QVERIFY(still.listen(path()));
        QVERIFY(ask(path()).isEmpty());
    }

    // The file of a program that was killed does not stop the next one.
    void takesOverALeftSocket() {
        { QFile left(path()); QVERIFY(left.open(QIODevice::WriteOnly)); }
        saver::Still still([] { return QImage(8, 8, QImage::Format_RGB32); });
        QVERIFY(still.listen(path()));
        QVERIFY(!ask(path()).isEmpty());
        QVERIFY(!still.listen(QString()));
    }

    // The real window hands out what it draws, with the clock on it, and goes on drawing.
    void theRealWindow() {
        QQmlEngine engine;
        Scene::Worker worker{QByteArray()};
        SaverWindow window(qGuiApp->primaryScreen(), nullptr, &engine, &worker, 7);
        window.resize(1280, 720);
        window.setShow({QStringLiteral("none"), QStringLiteral("none"), false, false});
        // Asking sets it back, so it is remembered here.
        const auto draws = [&window] {
            bool drew = false;
            return QTest::qWaitFor([&] { return drew = drew || window.drewSinceLastAsked(); }, 10000);
        };
        QVERIFY(draws());
        const auto bright = [&window] {
            const QImage image = window.grabWindow();
            int n = 0;
            for (int y = 0; y < image.height(); ++y)
                for (int x = 0; x < image.width(); ++x) n += qGray(image.pixel(x, y)) > 60;
            return n;
        };
        QTRY_VERIFY_WITH_TIMEOUT(bright() > 300, 10000);
        window.drewSinceLastAsked();
        QVERIFY(draws());
    }

    // An orb that is switched off leaves the running picture, and comes back.
    void switchedOffOrbsAreNotDrawn() {
        QQmlEngine engine;
        Scene::Worker worker{QByteArray()};
        const auto measure = [&worker] {   // again and again, as an old reading does not count
            worker.setReadings(R"({"machines":[{"id":"pc","own":true,"orbs":[{"id":"gpu0","kind":"gpu","value":1}]}]})");
        };
        measure();
        QTimer again;
        connect(&again, &QTimer::timeout, this, measure);
        again.start(500);
        SaverWindow window(qGuiApp->primaryScreen(), nullptr, &engine, &worker, 7);
        window.resize(1280, 720);
        Scene::Show show;
        window.setShow(show);
        const auto orange = [&window] {
            const QImage image = window.grabWindow();
            int n = 0;
            for (int y = 0; y < image.height(); ++y)
                for (int x = 0; x < image.width(); ++x) {
                    const QRgb c = image.pixel(x, y);
                    n += qRed(c) > 90 && qRed(c) > qBlue(c) + 60;
                }
            return n;
        };
        QTRY_VERIFY_WITH_TIMEOUT(orange() > 50, 15000);
        show.beams = {{"gpu", false}};
        window.setShow(show);
        QTRY_COMPARE_WITH_TIMEOUT(orange(), 0, 10000);
        show.beams = {{"gpu", true}};
        window.setShow(show);
        QTRY_VERIFY_WITH_TIMEOUT(orange() > 50, 10000);
    }
};

QTEST_MAIN(TstStill)
#include "tst_still.moc"
