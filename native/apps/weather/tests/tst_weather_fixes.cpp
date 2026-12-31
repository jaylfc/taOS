// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QFile>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QProcess>
#include <QTcpSocket>
#include <QTemporaryDir>
#include <QCryptographicHash>
#include <QDir>
#include <QUrl>
#include <QtTest>

#include "weatherengine.h"

using namespace Qt::StringLiterals;

class FakeWeatherServer {
public:
    FakeWeatherServer() {
        m_proc.setProgram(QStringLiteral("python3"));
        m_proc.setArguments({QStringLiteral(WEATHER_FAKE_PY)});
        m_proc.start();
        if (m_proc.waitForReadyRead(5000)) {
            const QByteArray line = m_proc.readLine();
            m_port = line.trimmed().toUShort();
        }
    }
    ~FakeWeatherServer() { m_proc.kill(); m_proc.waitForFinished(2000); }
    bool ok() const { return m_port != 0; }
    QUrl base() const { return QUrl(QStringLiteral("http://127.0.0.1:%1").arg(m_port)); }
    void set(const QJsonObject &o) { post("/__control/set", QJsonDocument(o).toJson(QJsonDocument::Compact)); }
private:
    QByteArray post(const char *path, const QByteArray &body) {
        QTcpSocket s; s.connectToHost(QStringLiteral("127.0.0.1"), m_port);
        if (!s.waitForConnected(2000)) return {};
        s.write(QByteArray("POST ") + path + " HTTP/1.1\r\nHost: x\r\nConnection: close\r\nContent-Length: " + QByteArray::number(body.size()) + "\r\n\r\n" + body);
        s.waitForBytesWritten(2000);
        QByteArray all; while (s.waitForReadyRead(2000)) all += s.readAll(); all += s.readAll();
        return all.mid(all.indexOf("\r\n\r\n") + 4);
    }
    QProcess m_proc; quint16 m_port = 0;
};

static bool waitFor(std::function<bool()> cond, int ms = 5000)
{
    QElapsedTimer t; t.start();
    while (!cond() && t.elapsed() < ms)
        QCoreApplication::processEvents(QEventLoop::AllEvents, 20);
    return cond();
}

class TstWeatherFixes : public QObject {
    Q_OBJECT
    FakeWeatherServer *m_srv = nullptr;
    QTemporaryDir m_cacheDir;

private slots:
    void initTestCase() {
        QVERIFY(m_cacheDir.isValid());
        m_srv = new FakeWeatherServer();
        QVERIFY2(m_srv->ok(), "fake server did not start");
        qputenv("TAOS_WEATHER_GEO_URL", m_srv->base().toString().toUtf8() + "/v1/search");
        qputenv("TAOS_WEATHER_FORECAST_URL", m_srv->base().toString().toUtf8() + "/v1/forecast");
        qputenv("TAOS_WEATHER_ALLOW_HTTP", "1");
    }
    void cleanupTestCase() { delete m_srv; }

    void searchAbortDoesNotShowOldError() {
        QJsonObject loc1; loc1.insert(u"name"_s, u"Alpha"_s); loc1.insert(u"country"_s, u"US"_s); loc1.insert(u"latitude"_s, 1.0); loc1.insert(u"longitude"_s, 1.0);
        QJsonObject loc2; loc2.insert(u"name"_s, u"Beta"_s); loc2.insert(u"country"_s, u"US"_s); loc2.insert(u"latitude"_s, 2.0); loc2.insert(u"longitude"_s, 2.0);
        QJsonObject cfg; cfg.insert(u"search"_s, QJsonArray{loc1}); cfg.insert(u"search_status"_s, 200); cfg.insert(u"search_delay"_s, 2);
        m_srv->set(cfg);
        Taos::Apps::WeatherEngine e;
        e.search(QStringLiteral("Al"));
        QVERIFY(e.searching());
        QJsonObject cfg2; cfg2.insert(u"search"_s, QJsonArray{loc2}); cfg2.insert(u"search_status"_s, 200); cfg2.insert(u"search_delay"_s, 0);
        m_srv->set(cfg2);
        e.search(QStringLiteral("Be"));
        QVERIFY(waitFor([&]{ return !e.searching() && e.searchResults().size() == 1; }, 4000));
        QCOMPARE(e.searchResults().first().toMap().value(u"name"_s).toString(), QStringLiteral("Beta"));
        QVERIFY2(e.searchError().isEmpty(), qPrintable(e.searchError()));
        QElapsedTimer t; t.start();
        while (t.elapsed() < 2500) QCoreApplication::processEvents(QEventLoop::AllEvents, 20);
        QCOMPARE(e.searchResults().first().toMap().value(u"name"_s).toString(), QStringLiteral("Beta"));
        QVERIFY(e.searchError().isEmpty());
    }

    void forecastAbortDoesNotRevertToOldPlace() {
        QJsonObject locA; locA.insert(u"name"_s, u"PlaceA"_s); locA.insert(u"country"_s, u"AA"_s); locA.insert(u"latitude"_s, 10.0); locA.insert(u"longitude"_s, 10.0);
        QJsonObject locB; locB.insert(u"name"_s, u"PlaceB"_s); locB.insert(u"country"_s, u"BB"_s); locB.insert(u"latitude"_s, 20.0); locB.insert(u"longitude"_s, 20.0);
        QJsonObject currentA; currentA.insert(u"temperature_2m"_s, 1.0); currentA.insert(u"apparent_temperature"_s, 0.0); currentA.insert(u"is_day"_s, 1); currentA.insert(u"weather_code"_s, 1); currentA.insert(u"relative_humidity_2m"_s, 50); currentA.insert(u"wind_speed_10m"_s, 5.0); currentA.insert(u"wind_direction_10m"_s, 90);
        QJsonObject dailyA; dailyA.insert(u"time"_s, QJsonArray{u"2026-12-30"_s}); dailyA.insert(u"weather_code"_s, QJsonArray{1}); dailyA.insert(u"temperature_2m_max"_s, QJsonArray{2.0}); dailyA.insert(u"temperature_2m_min"_s, QJsonArray{-1.0}); dailyA.insert(u"precipitation_sum"_s, QJsonArray{0.0});
        QJsonObject forecastA; forecastA.insert(u"current"_s, currentA); forecastA.insert(u"daily"_s, dailyA);
        QJsonObject currentB = currentA; currentB.insert(u"temperature_2m"_s, 30.0);
        QJsonObject forecastB; forecastB.insert(u"current"_s, currentB); forecastB.insert(u"daily"_s, dailyA);

        QJsonObject cfg; cfg.insert(u"forecast"_s, forecastA); cfg.insert(u"forecast_status"_s, 200); cfg.insert(u"forecast_delay"_s, 2);
        m_srv->set(cfg);
        Taos::Apps::WeatherEngine e;
        e.setCacheDir(m_cacheDir.path() + QStringLiteral("/fc-abort"));
        e.openLocation(locA.toVariantMap());
        QVERIFY(e.loading());

        QJsonObject cfg2; cfg2.insert(u"forecast"_s, forecastB); cfg2.insert(u"forecast_status"_s, 200); cfg2.insert(u"forecast_delay"_s, 0);
        m_srv->set(cfg2);
        e.openLocation(locB.toVariantMap());
        QVERIFY(waitFor([&]{ return !e.loading() && e.available(); }, 4000));
        QCOMPARE(e.place(), QStringLiteral("PlaceB"));
        QCOMPARE(e.temperature(), QStringLiteral("30°"));

        QElapsedTimer t; t.start();
        while (t.elapsed() < 2500) QCoreApplication::processEvents(QEventLoop::AllEvents, 20);
        QCOMPARE(e.place(), QStringLiteral("PlaceB"));
        QCOMPARE(e.temperature(), QStringLiteral("30°"));
        QVERIFY(!e.errorText().contains(QStringLiteral("Could not")));
    }

    void changingPlaceShowsCachedOrEmpty() {
        QJsonObject locA; locA.insert(u"name"_s, u"Alpha"_s); locA.insert(u"country"_s, u"AA"_s); locA.insert(u"latitude"_s, 10.0); locA.insert(u"longitude"_s, 10.0);
        QJsonObject locB; locB.insert(u"name"_s, u"Beta"_s); locB.insert(u"country"_s, u"BB"_s); locB.insert(u"latitude"_s, 20.0); locB.insert(u"longitude"_s, 20.0);
        QJsonObject currentA; currentA.insert(u"temperature_2m"_s, 11.0); currentA.insert(u"apparent_temperature"_s, 10.0); currentA.insert(u"is_day"_s, 1); currentA.insert(u"weather_code"_s, 1); currentA.insert(u"relative_humidity_2m"_s, 50); currentA.insert(u"wind_speed_10m"_s, 5.0); currentA.insert(u"wind_direction_10m"_s, 90);
        QJsonObject dailyA; dailyA.insert(u"time"_s, QJsonArray{u"2026-12-30"_s}); dailyA.insert(u"weather_code"_s, QJsonArray{1}); dailyA.insert(u"temperature_2m_max"_s, QJsonArray{12.0}); dailyA.insert(u"temperature_2m_min"_s, QJsonArray{3.0}); dailyA.insert(u"precipitation_sum"_s, QJsonArray{0.0});
        QJsonObject forecastA; forecastA.insert(u"current"_s, currentA); forecastA.insert(u"daily"_s, dailyA);
        QJsonObject cfg; cfg.insert(u"forecast"_s, forecastA); cfg.insert(u"forecast_status"_s, 200); cfg.insert(u"forecast_delay"_s, 0);
        m_srv->set(cfg);
        Taos::Apps::WeatherEngine e;
        e.setCacheDir(m_cacheDir.path() + QStringLiteral("/fc-change"));
        e.openLocation(locB.toVariantMap());
        QVERIFY(waitFor([&]{ return !e.loading() && e.available(); }, 4000));
        QCOMPARE(e.place(), QStringLiteral("Beta"));
        QJsonObject cfg2; cfg2.insert(u"forecast"_s, forecastA); cfg2.insert(u"forecast_status"_s, 200); cfg2.insert(u"forecast_delay"_s, 2);
        m_srv->set(cfg2);
        e.openLocation(locA.toVariantMap());
        QCOMPARE(e.place(), QStringLiteral("Alpha"));
        QVERIFY(!e.available());
        QVERIFY(e.temperature().isEmpty());
        QVERIFY(e.loading());
        QVERIFY(waitFor([&]{ return !e.loading() && e.available(); }, 4000));
        QCOMPARE(e.place(), QStringLiteral("Alpha"));

        QJsonObject currentB = currentA; currentB.insert(u"temperature_2m"_s, 22.0);
        QJsonObject forecastB; forecastB.insert(u"current"_s, currentB); forecastB.insert(u"daily"_s, dailyA);
        QJsonObject cfg3; cfg3.insert(u"forecast"_s, forecastB); cfg3.insert(u"forecast_status"_s, 200); cfg3.insert(u"forecast_delay"_s, 0);
        m_srv->set(cfg3);
        e.openLocation(locB.toVariantMap());
        QVERIFY(waitFor([&]{ return !e.loading() && e.available(); }, 4000));
        QCOMPARE(e.temperature(), QStringLiteral("22°"));

        QJsonObject cfg4; cfg4.insert(u"forecast"_s, forecastA); cfg4.insert(u"forecast_status"_s, 200); cfg4.insert(u"forecast_delay"_s, 2);
        m_srv->set(cfg4);
        e.openLocation(locA.toVariantMap());
        QCOMPARE(e.place(), QStringLiteral("Alpha"));
        QVERIFY(e.available());
        QCOMPARE(e.temperature(), QStringLiteral("11°"));
        QVERIFY(e.offline());
        QVERIFY(e.loading());
    }

    void damagedCacheIgnored() {
        Taos::Apps::WeatherEngine e;
        QTemporaryDir d;
        e.setCacheDir(d.path());
        QVariantMap loc; loc.insert(QStringLiteral("name"), QStringLiteral("X")); loc.insert(QStringLiteral("latitude"), 10.0); loc.insert(QStringLiteral("longitude"), 20.0);
        const QString cf = d.path() + QStringLiteral("/forecast-") + QString::fromLatin1(QCryptographicHash::hash(QStringLiteral("10.000000,20.000000").toUtf8(), QCryptographicHash::Sha1).toHex()) + QStringLiteral(".json");
        QFile f(cf);
        QVERIFY(f.open(QIODevice::WriteOnly));
        f.write("{broken");
        f.close();
        e.loadCachedForecast(loc);
        QVERIFY(!e.available());
        QVERIFY(e.place().isEmpty());
    }
};
QTEST_MAIN(TstWeatherFixes)
#include "tst_weather_fixes.moc"
