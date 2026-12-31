// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QCoreApplication>
#include <QDir>
#include <QFile>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QSignalSpy>
#include <QTemporaryDir>
#include <QUrl>
#include <QtTest>

#include "taosqt/client.h"
#include "taosqt/session.h"
#include "weatherengine.h"

using namespace Taos::Apps;

class TstWeatherForecast : public QObject {
    Q_OBJECT
private:
    QString writeFile(const QString &dir, const QString &name, const QByteArray &body)
    {
        const QString p = dir + QLatin1Char('/') + name;
        QFile f(p);
        if (!f.open(QIODevice::WriteOnly))
            return {};
        f.write(body);
        f.close();
        return p;
    }

private Q_SLOTS:
    void convertsUnits()
    {
        QCOMPARE(WeatherEngine::cToF(0.0), 32);
        QCOMPARE(WeatherEngine::cToF(100.0), 212);
        QCOMPARE(WeatherEngine::kmhToMph(0.0), 0);
        QCOMPARE(WeatherEngine::kmhToMph(16.0), 10);
    }

    void parsesSearchResults()
    {
        const QByteArray json = R"({"results":[
            {"name":"Paris","country":"France","admin1":"Ile-de-France","latitude":48.85,"longitude":2.35},
            {"name":"Bad","country":"X","latitude":"nope","longitude":1},
            {"name":"Nowhere","country":"X","latitude":200,"longitude":1}
        ]})";
        const QVariantList out = WeatherEngine::parseSearch(json);
        QCOMPARE(out.size(), 1);
        const QVariantMap m = out.first().toMap();
        QCOMPARE(m.value(QStringLiteral("name")).toString(), QStringLiteral("Paris"));
        QCOMPARE(m.value(QStringLiteral("country")).toString(), QStringLiteral("France"));
        QCOMPARE(m.value(QStringLiteral("admin1")).toString(), QStringLiteral("Ile-de-France"));
        QCOMPARE(m.value(QStringLiteral("latitude")).toDouble(), 48.85);
    }

    void parsesForecast()
    {
        const QByteArray json = R"({
          "current":{"temperature_2m":7.4,"apparent_temperature":5.1,"is_day":1,
                     "weather_code":2,"relative_humidity_2m":81,
                     "wind_speed_10m":12.6,"wind_direction_10m":225},
          "daily":{"time":["2026-12-30","2026-12-31"],
                   "weather_code":[2,61],
                   "temperature_2m_max":[9.2,6.0],
                   "temperature_2m_min":[1.3,-2.0],
                   "precipitation_sum":[0.0,4.2]}
        })";
        QString err;
        const QVariantMap f = WeatherEngine::parseForecast(json, &err);
        QVERIFY2(err.isEmpty(), qPrintable(err));
        QVERIFY(!f.isEmpty());
        const QVariantMap cur = f.value(QStringLiteral("current")).toMap();
        QCOMPARE(cur.value(QStringLiteral("temperature")).toDouble(), 7.4);
        QCOMPARE(cur.value(QStringLiteral("feelsLike")).toDouble(), 5.1);
        QCOMPARE(cur.value(QStringLiteral("humidity")).toInt(), 81);
        QCOMPARE(cur.value(QStringLiteral("windSpeed")).toDouble(), 12.6);
        QCOMPARE(cur.value(QStringLiteral("windDirection")).toInt(), 225);
        QCOMPARE(cur.value(QStringLiteral("weatherCode")).toInt(), 2);
        QCOMPARE(cur.value(QStringLiteral("isDay")).toBool(), true);
        const QVariantList days = f.value(QStringLiteral("daily")).toList();
        QCOMPARE(days.size(), 2);
        QCOMPARE(days[0].toMap().value(QStringLiteral("date")).toString(), QStringLiteral("2026-12-30"));
        QCOMPARE(days[1].toMap().value(QStringLiteral("precipitation")).toDouble(), 4.2);
    }

    void rejectsBadForecast()
    {
        QString err;
        QVERIFY(WeatherEngine::parseForecast(QByteArray("{"), &err).isEmpty());
        QVERIFY(!err.isEmpty());
        err.clear();
        QVERIFY(WeatherEngine::parseForecast(QByteArray(R"({"current":{},"daily":{}})"), &err).isEmpty());
        QVERIFY(!err.isEmpty());
    }

    void rejectsBadCurrentFields()
    {
        const QByteArray base = R"({
          "current":{"temperature_2m":7.4,"apparent_temperature":5.1,"is_day":1,
                     "weather_code":2,"relative_humidity_2m":81,
                     "wind_speed_10m":12.6,"wind_direction_10m":225},
          "daily":{"time":["2026-12-30"],"weather_code":[2],
                   "temperature_2m_max":[9.2],"temperature_2m_min":[1.3],
                   "precipitation_sum":[0.0]}
        })";
        auto bad = [&](const char *field, const QString &val) {
            QJsonDocument doc = QJsonDocument::fromJson(base);
            QJsonObject root = doc.object();
            QJsonObject cur = root.value(QStringLiteral("current")).toObject();
            QJsonValue v;
            if (val == QStringLiteral("null")) v = QJsonValue::Null;
            else if (val == QStringLiteral("str")) v = QStringLiteral("x");
            else if (val == QStringLiteral("nan")) v = std::numeric_limits<double>::quiet_NaN();
            else if (val == QStringLiteral("inf")) v = std::numeric_limits<double>::infinity();
            else v = val.toDouble();
            cur.insert(QString::fromLatin1(field), v);
            root.insert(QStringLiteral("current"), cur);
            QString err;
            QVERIFY2(WeatherEngine::parseForecast(QJsonDocument(root).toJson(), &err).isEmpty(), field);
        };
        const char *fields[] = {"temperature_2m","apparent_temperature","relative_humidity_2m","wind_speed_10m","wind_direction_10m","weather_code","is_day"};
        for (const char *f : fields) { bad(f, QStringLiteral("null")); bad(f, QStringLiteral("str")); }
        bad("temperature_2m", QStringLiteral("999"));
        bad("relative_humidity_2m", QStringLiteral("101"));
        bad("wind_speed_10m", QStringLiteral("500"));
        bad("wind_direction_10m", QStringLiteral("400"));
        bad("weather_code", QStringLiteral("201"));
    }

    void rejectsBadDailyFields()
    {
        QJsonDocument doc = QJsonDocument::fromJson(R"({
          "current":{"temperature_2m":7.4,"apparent_temperature":5.1,"is_day":1,
                     "weather_code":2,"relative_humidity_2m":81,
                     "wind_speed_10m":12.6,"wind_direction_10m":225},
          "daily":{"time":["2026-12-30"],"weather_code":[2],
                   "temperature_2m_max":[9.2],"temperature_2m_min":[1.3],
                   "precipitation_sum":[0.0]}
        })");
        QJsonObject root = doc.object();
        QJsonObject day = root.value(QStringLiteral("daily")).toObject();
        day.insert(QStringLiteral("weather_code"), QJsonArray{201});
        root.insert(QStringLiteral("daily"), day);
        QString err;
        QVERIFY(WeatherEngine::parseForecast(QJsonDocument(root).toJson(), &err).isEmpty());
        day = doc.object().value(QStringLiteral("daily")).toObject();
        day.insert(QStringLiteral("temperature_2m_max"), QJsonArray{999});
        root = doc.object(); root.insert(QStringLiteral("daily"), day);
        QVERIFY(WeatherEngine::parseForecast(QJsonDocument(root).toJson(), &err).isEmpty());
        day = doc.object().value(QStringLiteral("daily")).toObject();
        day.insert(QStringLiteral("temperature_2m_min"), QJsonArray{-999});
        root = doc.object(); root.insert(QStringLiteral("daily"), day);
        QVERIFY(WeatherEngine::parseForecast(QJsonDocument(root).toJson(), &err).isEmpty());
        day = doc.object().value(QStringLiteral("daily")).toObject();
        day.insert(QStringLiteral("precipitation_sum"), QJsonArray{-1});
        root = doc.object(); root.insert(QStringLiteral("daily"), day);
        QVERIFY(WeatherEngine::parseForecast(QJsonDocument(root).toJson(), &err).isEmpty());
        day = doc.object().value(QStringLiteral("daily")).toObject();
        day.insert(QStringLiteral("precipitation_sum"), QJsonArray{3000});
        root = doc.object(); root.insert(QStringLiteral("daily"), day);
        QVERIFY(WeatherEngine::parseForecast(QJsonDocument(root).toJson(), &err).isEmpty());
    }

    void codeLabelsMatchWeb()
    {
        QCOMPARE(WeatherModel::textForCode(1), QStringLiteral("Mainly clear"));
    }

    void cachesForecastAndLoadsOffline()
    {
        QTemporaryDir dir;
        QVERIFY(dir.isValid());
        WeatherEngine e;
        e.setCacheDir(dir.path());
        QVariantMap loc;
        loc.insert(QStringLiteral("name"), QStringLiteral("Example Town"));
        loc.insert(QStringLiteral("country"), QStringLiteral("Wonderland"));
        loc.insert(QStringLiteral("latitude"), 10.0);
        loc.insert(QStringLiteral("longitude"), 20.0);
        const QVariantMap forecast = WeatherEngine::parseForecast(QByteArray(R"({
          "current":{"temperature_2m":7.4,"apparent_temperature":5.1,"is_day":1,
                     "weather_code":2,"relative_humidity_2m":81,
                     "wind_speed_10m":12.6,"wind_direction_10m":225},
          "daily":{"time":["2026-12-30"],"weather_code":[2],
                   "temperature_2m_max":[9.2],"temperature_2m_min":[1.3],
                   "precipitation_sum":[0.0]}
        })"), nullptr);
        e.saveCachedForecast(loc, forecast);

        WeatherEngine e2;
        e2.setCacheDir(dir.path());
        e2.loadCachedForecast(loc);
        QCOMPARE(e2.place(), QStringLiteral("Example Town"));
        QVERIFY(e2.available());
        QVERIFY(e2.offline());
        QCOMPARE(e2.daily().size(), 1);
        QVERIFY(!e2.fetchedText().isEmpty());
    }
};
QTEST_MAIN(TstWeatherForecast)
#include "tst_weather_forecast.moc"
