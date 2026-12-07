// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QtTest>

#include "menucaps.h"

class tst_menucaps : public QObject {
    Q_OBJECT
private slots:
    void oversizeStringsDepthRowsAndPixmapsAreCutNotCrashed() {
        // overlong label with control chars + html
        QString raw;
        for (int i = 0; i < 400; ++i) raw.append(QChar('a' + (i % 26)));
        raw.prepend(QString::fromUtf8("\x01\x02<script>x</script>"));
        QString s = MenuCaps::sanitizeLabel(raw);
        QCOMPARE(s.size(), MenuCaps::MaxLabelChars);
        QVERIFY(!s.contains(QLatin1Char('<')));
        QVERIFY(!s.contains(QChar(1)));

        // tooltip
        QString tip;
        for (int i = 0; i < 2000; ++i) tip.append('b');
        tip = MenuCaps::sanitizeTooltip(tip);
        QCOMPARE(tip.size(), MenuCaps::MaxTooltipChars);

        // depth constant
        QVERIFY(MenuCaps::MaxMenuDepth == 5);

        // rows overflow count
        QVERIFY(MenuCaps::MaxRowsPerMenu == 200);
        QVERIFY(MenuCaps::MaxTotalRows == 2000);

        // pixmap bytes mismatch / oversize
        QByteArray bad(10, 'x');
        QVERIFY(!MenuCaps::validIconPixmap(2, 2, bad));
        QVERIFY(!MenuCaps::validIconPixmap(257, 1, QByteArray(257 * 1 * 4, 'x')));
        QVERIFY(!MenuCaps::validIconPixmap(1, 257, QByteArray(1 * 257 * 4, 'x')));
        QByteArray good(4 * 4, 'y'); // 2x2
        QVERIFY(MenuCaps::validIconPixmap(2, 2, good));
        // >8 sizes not represented by single helper; cap constant
        QVERIFY(MenuCaps::IconMaxSizes == 8);
        // total >1MiB
        QVERIFY(MenuCaps::IconMaxTotalBytes == 1024 * 1024);

        // icon-data >64KiB and non-png
        QByteArray big(MenuCaps::IconDataMaxBytes + 1, 'z');
        QVERIFY(!MenuCaps::validIconData(big));
        QByteArray nonpng(16, 'a');
        QVERIFY(!MenuCaps::validIconData(nonpng));
        QByteArray png;
        png.append("\x89PNG\r\n\x1a\n", 8);
        png.append(16, 'a');
        QVERIFY(MenuCaps::validIconData(png));

        // icon theme path invalid
        QVERIFY(MenuCaps::validateIconThemePath(QString()).isEmpty());
        QVERIFY(MenuCaps::validateIconThemePath(QStringLiteral("relative/path")).isEmpty());
        QVERIFY(MenuCaps::validateIconThemePath(QStringLiteral("/no/such/dir")).isEmpty());
        // valid temp dir
        QTemporaryDir td;
        QVERIFY(!td.path().isEmpty());
        QString v = MenuCaps::validateIconThemePath(td.path());
        QCOMPARE(v, td.path());
    }
};

QTEST_MAIN(tst_menucaps)
#include "tst_menucaps.moc"
