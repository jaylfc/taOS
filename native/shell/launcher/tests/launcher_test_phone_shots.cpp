// SPDX-License-Identifier: AGPL-3.0-or-later
// The review pictures of the phone's home screen, from the real program: size, content, camera hole, round corners.
#include <QImage>
#include <QProcess>
#include <QTemporaryDir>
#include <QtTest>

#include "phone_overlay.h"

class TestPhoneShots : public QObject {
    Q_OBJECT
    static QImage render(const QString &out, const QString &variant) {
        QProcess p;
        p.setProcessChannelMode(QProcess::ForwardedErrorChannel);
        p.start(QStringLiteral(TAOS_LAUNCHER_SHOTS_BIN),
                { out, QStringLiteral("graphite"), variant, QStringLiteral("phone"), QStringLiteral("540x1200"), QStringLiteral("--home"),
                  QStringLiteral("--apps"), QStringLiteral(TAOS_LAUNCHER_FIXTURES "/phone-apps") });
        if (!p.waitForFinished(60000) || p.exitStatus() != QProcess::NormalExit || p.exitCode() != 0) return {};
        return QImage(out + QStringLiteral("/phone-home-phone-%1-540x1200.png").arg(variant));
    }

private slots:
    void theHomeScreenIsDrawnInDarkAndLight() {
        QTemporaryDir tmp;
        const QImage dark = render(tmp.path(), QStringLiteral("dark")), light = render(tmp.path(), QStringLiteral("light"));
        for (const QImage &img : { dark, light }) {
            QCOMPARE(img.size(), QSize(540, 1200));
            QCOMPARE(img.pixelColor(57, 34), QColor(Qt::black));        // the camera hole
            QCOMPARE(qAlpha(img.pixel(0, 0)), 0);                       // outside the round corner
            QCOMPARE(qAlpha(img.pixel(270, 0)), 255);
            QVERIFY(phoneshots::isDrawn(img.copy(60, 200, 420, 800)));    // content, not only hole and corners
        }
        QVERIFY(dark != light);
    }
    void aPictureOfNothingCounts() {
        QImage img(20, 20, QImage::Format_ARGB32);
        img.fill(Qt::transparent);
        QVERIFY(!phoneshots::isDrawn(img));
        img.fill(Qt::darkGray);
        QVERIFY(!phoneshots::isDrawn(img));
        QVERIFY(!phoneshots::isDrawn(QImage()));
        img.setPixelColor(19, 19, Qt::white);
        QVERIFY(phoneshots::isDrawn(img));
    }
};

QTEST_MAIN(TestPhoneShots)
#include "launcher_test_phone_shots.moc"
