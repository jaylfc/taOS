// SPDX-License-Identifier: AGPL-3.0-or-later
// The watched `oled` and `beam_*` keys: every change is reported, also the first one.
#include "poweroled.h"
#include <QSaveFile>
#include <QSignalSpy>
#include <QTemporaryDir>
#include <QTest>

class TestPowerOled : public QObject {
    Q_OBJECT
    QTemporaryDir m_dir;
    void write(const QByteArray &json) {
        QSaveFile file(m_dir.filePath("power.json"));   // replaced as a whole, like taos-power does
        QVERIFY(file.open(QIODevice::WriteOnly));
        file.write(json);
        QVERIFY(file.commit());
    }
private slots:
    void initTestCase() { qputenv("TAOS_POWER_CONFIG", m_dir.filePath("power.json").toLocal8Bit()); }

    void offThenOnThenOff() {
        write(R"({"oled": false})");
        saver::PowerOled setting;
        QSignalSpy told(&setting, &saver::PowerOled::oledChanged);
        setting.start();
        QVERIFY(!setting.oled());
        for (const bool on : {true, false, true}) {
            write(on ? R"({"oled": true})" : R"({"oled": false})");
            QTRY_COMPARE(told.size(), 1);
            QCOMPARE(told.takeFirst().at(0).toBool(), on);
            QCOMPARE(setting.oled(), on);
        }
    }

    void aFileThatComesLater() {
        QFile::remove(m_dir.filePath("power.json"));
        saver::PowerOled setting;
        QSignalSpy told(&setting, &saver::PowerOled::oledChanged);
        setting.start();
        QVERIFY(setting.oled());
        write(R"({"oled": false})");
        QTRY_COMPARE(told.size(), 1);
        QVERIFY(!setting.oled());
    }

    // Only what the file says in a way that is understood; the rest keeps the scene's own default.
    void beamsOfTheFile() {
        write(R"({"oled": true, "beam_cpu": "cores", "beam_gpu": false, "beam_ram": "no", "beam_net": true})");
        saver::PowerOled setting;
        QSignalSpy told(&setting, &saver::PowerOled::beamsChanged);
        QSignalSpy oled(&setting, &saver::PowerOled::oledChanged);
        setting.start();
        QCOMPARE(setting.beams(), (QVariantMap{{"cpu", "cores"}, {"gpu", false}, {"net", true}}));
        write(R"({"oled": true, "beam_cpu": "all", "beam_core": false})");
        QTRY_COMPARE(told.size(), 1);
        QCOMPARE(told.takeFirst().at(0).toMap(), (QVariantMap{{"core", false}}));
        QCOMPARE(setting.beams(), (QVariantMap{{"core", false}}));
        QCOMPARE(oled.size(), 0);   // a change of one says nothing about the other
        write("not json");
        QTRY_COMPARE(told.size(), 1);
        QVERIFY(setting.beams().isEmpty());
    }
};

QTEST_GUILESS_MAIN(TestPowerOled)
#include "tst_poweroled.moc"
