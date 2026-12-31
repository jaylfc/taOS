// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QtTest>

#include "weatherengine.h"

using namespace Taos::Apps;

class TstWeatherEngine : public QObject {
    Q_OBJECT
private slots:
    void defaults() {
        WeatherEngine e;
        QVERIFY(!e.available());
        QVERIFY(e.place().isEmpty());
        QVERIFY(e.searchResults().isEmpty());
        QVERIFY(!e.searching());
        QCOMPARE(e.tempUnit(), QStringLiteral("C"));
        QCOMPARE(e.windUnit(), QStringLiteral("kmh"));
    }

    void resetClearsState() {
        WeatherEngine e;
        e.search(QStringLiteral(""));
        e.resetState();
        QVERIFY(!e.available());
        QVERIFY(!e.loading());
        QVERIFY(e.place().isEmpty());
        QVERIFY(e.searchResults().isEmpty());
        QVERIFY(!e.searching());
        QVERIFY(e.searchError().isEmpty());
    }
};
QTEST_MAIN(TstWeatherEngine)
#include "tst_weather_engine.moc"
