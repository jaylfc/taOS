// SPDX-License-Identifier: AGPL-3.0-or-later
// The parser of /proc/bus/input/devices: is a keyboard one can type on attached?
#include <QtTest>

#include <linux/input-event-codes.h>

#include "inputdevices.h"
#include "inputfixtures.h"

using TaosSettings::hasTypingKeyboard;

class TstInputDevices : public QObject
{
    Q_OBJECT

    // Every letter key, less `missing`, as one word of the KEY bitmap.
    static QByteArray letters(int missing = 0)
    {
        quint64 word = 0;
        const auto range = [&](int from, int to) {
            for (int k = from; k <= to; ++k)
                if (k != missing)
                    word |= quint64(1) << k;
        };
        range(KEY_Q, KEY_P);
        range(KEY_A, KEY_L);
        range(KEY_Z, KEY_M);
        return QByteArray::number(word, 16);
    }
    static QByteArray device(const QByteArray &key) { return "N: Name=\"x\"\nH: Handlers=kbd event9\nB: KEY=" + key + "\n\n"; }

private Q_SLOTS:
    void noKeyboard_data()
    {
        QTest::addColumn<QByteArray>("text");
        QTest::newRow("empty") << QByteArray();
        QTest::newRow("blank lines") << QByteArray("\n\n\n");
        QTest::newRow("garbage in KEY") << device("zz zz");
        QTest::newRow("garbage beside the letters") << device("qq " + letters());
        QTest::newRow("a word too long") << device("0" + QByteArray(16, 'f'));
        QTest::newRow("a long word beside the letters") << device("1ffffffffffffffff " + letters());
        QTest::newRow("a sign") << device("-1");
        QTest::newRow("empty KEY") << device("");
        QTest::newRow("no KEY line") << QByteArray("N: Name=\"x\"\nH: Handlers=kbd event0\nB: EV=3\n\n");
        QTest::newRow("cut off") << QByteArray("N: Name=\"x\"\nB: KE");
        QTest::newRow("a phone") << InputFixtures::Phone;
        QTest::newRow("Q missing") << device(letters(KEY_Q));
        QTest::newRow("L missing") << device(letters(KEY_L));
        QTest::newRow("M missing") << device(letters(KEY_M));
        QTest::newRow("letters in a higher word") << device(letters() + " 0");
        QTest::newRow("letters split over two devices") << device(letters(KEY_Q)) + device(letters(KEY_M));
    }
    void noKeyboard()
    {
        QFETCH(QByteArray, text);
        QVERIFY(!hasTypingKeyboard(text));
    }
    void keyboard_data()
    {
        QTest::addColumn<QByteArray>("text");
        QTest::newRow("letters only") << device(letters());
        QTest::newRow("a full keyboard") << InputFixtures::Keyboard;
        QTest::newRow("a phone with a keyboard") << InputFixtures::Phone + InputFixtures::Keyboard;
        QTest::newRow("after a broken device") << device("zz") + device(letters());
        QTest::newRow("no empty line at the end") << "B: KEY=" + letters();
    }
    void keyboard()
    {
        QFETCH(QByteArray, text);
        QVERIFY(hasTypingKeyboard(text));
    }
    void missingFileIsNoKeyboard()
    {
        QTemporaryDir dir;
        QVERIFY(!hasTypingKeyboard(TaosSettings::readInputDevices(dir.filePath(QStringLiteral("nothing")))));
    }
    // procfs says its files are empty; they are read to the end all the same (not the device list: no test reads it)
    void procFileIsRead()
    {
        QVERIFY(TaosSettings::readInputDevices(QStringLiteral("/proc/self/status")).startsWith("Name:"));
    }
    void fileIsReadWhole()
    {
        QTemporaryDir dir;
        QFile f(dir.filePath(QStringLiteral("devices")));
        QVERIFY(f.open(QIODevice::WriteOnly));
        f.write(InputFixtures::Phone + InputFixtures::Keyboard);
        f.close();
        QVERIFY(hasTypingKeyboard(TaosSettings::readInputDevices(f.fileName())));
    }
};

QTEST_GUILESS_MAIN(TstInputDevices)
#include "tst_inputdevices.moc"
