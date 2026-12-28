// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QtTest>

#include "units.h"

using namespace taos::search;

class TestUnits : public QObject {
    Q_OBJECT
private slots:
    void conversions_data() {
        QTest::addColumn<QString>("in");
        QTest::addColumn<QString>("out");
        QTest::newRow("feet and inches") << "5 ft 11 in cm" << "180.34 cm";
        QTest::newRow("feet and inches with separator") << "5 ft 11 in in cm" << "180.34 cm";
        QTest::newRow("feet and inches marks") << "5'11\" in cm" << "180.34 cm";
        QTest::newRow("stone and pounds") << "11 st 4 lb in kg" << "71.667594 kg";   // 71.66759446 kg, 6 decimals
        QTest::newRow("celsius to fahrenheit") << "20 C in F" << "68 F";
        QTest::newRow("minus forty") << "-40 F in C" << "-40 C";
        QTest::newRow("absolute zero") << "0 K in C" << "-273.15 C";
        QTest::newRow("decimal gigabytes") << "3 GB in MB" << "3000 MB";
        QTest::newRow("binary gibibytes") << "3 GiB in MiB" << "3072 MiB";
        QTest::newRow("miles per hour") << "60 mph in km/h" << "96.56064 km/h";
        QTest::newRow("minutes to hours") << "90 min in h" << "1.5 h";
        QTest::newRow("expression amount") << "(2+3) km in m" << "5000 m";
        QTest::newRow("degree signs") << QString::fromUtf8("20 °C in °F") << "68 F";
        QTest::newRow("degree sign fahrenheit") << QString::fromUtf8("20 °F in °C") << QString::fromUtf8("-6.666667 C");
        QTest::newRow("superscript two") << QString::fromUtf8("5 m² in ft2") << "53.819552 ft2";
        QTest::newRow("superscript two both") << QString::fromUtf8("5 m² in ft²") << QString::fromUtf8("53.819552 ft2");
        QTest::newRow("square feet sign") << QString::fromUtf8("10 ft² in m²") << "0.92903 m2";
        QTest::newRow("minus covers the whole amount") << "-5 ft 11 in cm" << "-180.34 cm";
        QTest::newRow("minus covers stone and pounds") << "-11 st 4 lb in kg" << "-71.667594 kg";
    }
    void conversions() {
        QFETCH(QString, in);
        QFETCH(QString, out);
        const UnitResult r = convert(in);
        QVERIFY2(r.ok, qPrintable(in));
        QCOMPARE(r.text, out);
    }
    void separatorsAndInch() {
        QCOMPARE(convert("10 in in cm").text, QString("25.4 cm"));
        QCOMPARE(convert("10 cm in in").text, QString("3.937008 in"));
        QCOMPARE(convert("10 in to cm").text, QString("25.4 cm"));
        QCOMPARE(convert("10 inches as cm").text, QString("25.4 cm"));
        QCOMPARE(convert("10 in = cm").text, QString("25.4 cm"));
        QCOMPARE(convert("2 + 3 km in m").text, QString("5000 m"));
        QCOMPARE(convert("5 feet 11 inches in centimetres").text, QString("180.34 cm"));
        QCOMPARE(convert("1 mile in km").text, QString("1.609344 km"));
        QCOMPARE(convert("1 UK pint in ml").text, QString("568.26125 ml"));
        QCOMPARE(convert("1 US cup in ml").text, QString("236.588237 ml"));
        QCOMPARE(convert("1 acre in m2").text, QString("4046.856422 m2"));
        QCOMPARE(convert("1 GiB in MB").text, QString("1073.741824 MB"));
        QCOMPARE(convert("100 C in K").text, QString("373.15 K"));
        QCOMPARE(convert("3 GB in GiB").text, QString("2.793968 GiB"));
    }
    void fromAndAlso() {
        const UnitResult r = convert("5 ft 11 in cm");
        QCOMPARE(r.from, QString("5 ft 11 in"));
        QCOMPARE(r.also, QString("1.8034 m"));
        QCOMPARE(convert("5 ft 11 in in cm").from, QString("5 ft 11 in"));
        QVERIFY(qAbs(convert("11 st 4 lb in kg").value - 71.66759446) < 1e-6);
    }
    void notOk_data() {
        QTest::addColumn<QString>("in");
        for (const char *s : { "kg in cm", "come in", "log in to", "", "   ", "5 ft", "in cm", "5 kg in", "5 parsecs in km",
                               "3 gb in mb", "5 ft 11 kg in cm", "hello world",
                               "5 ft -11 in cm", "5 ft -11 in", "5 ft +11 in cm", "11 st -4 lb in kg" })
            QTest::newRow(s) << QString::fromUtf8(s);
        QTest::newRow("300 characters") << QString(300, QLatin1Char('1'));
    }
    void notOk() {
        QFETCH(QString, in);
        const UnitResult r = convert(in);
        QVERIFY2(!r.ok, qPrintable(in + " => " + r.text));
        QVERIFY(r.text.isEmpty());
    }
};
QTEST_APPLESS_MAIN(TestUnits)
#include "launcher_test_units.moc"
