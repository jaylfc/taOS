// SPDX-License-Identifier: AGPL-3.0-or-later
// Weather: every pressable must have a 44 px touch reach in a phone window (tests/touchwalk.h).
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QProcess>
#include <QTcpSocket>
#include <QTemporaryDir>
#include <QtTest>
#include <memory>

#include "apphost.h"
#include "touchwalk.h"

using namespace Qt::StringLiterals;

class TstWeatherTouch : public QObject
{
    Q_OBJECT
    QProcess m_fake;
    quint16 m_port = 0;
    QTemporaryDir m_dir;
    std::unique_ptr<AppHost> m_host;
    QQuickWindow *m_win = nullptr;
    int m_run = 0;

    bool control(const QJsonObject &o)
    {
        const QByteArray body = QJsonDocument(o).toJson(QJsonDocument::Compact);
        QTcpSocket s;
        s.connectToHost(u"127.0.0.1"_s, m_port);
        if (!s.waitForConnected(3000))
            return false;
        s.write("POST /__control/set HTTP/1.1\r\nHost: x\r\nConnection: close\r\nContent-Length: "
                + QByteArray::number(body.size()) + "\r\n\r\n" + body);
        QByteArray answer;
        while (s.waitForReadyRead(3000))
            answer += s.readAll();
        return answer.contains(" 200 ");
    }
    static QJsonObject place()
    {
        return {{u"name"_s, u"Springfield"_s}, {u"country"_s, u"US"_s}, {u"admin1"_s, u"Illinois"_s},
                {u"latitude"_s, 39.78}, {u"longitude"_s, -89.65}};
    }
    static QJsonObject forecast()
    {
        return {{u"current"_s, QJsonObject{{u"temperature_2m"_s, 7.4}, {u"apparent_temperature"_s, 5.1}, {u"is_day"_s, 1},
                                           {u"weather_code"_s, 2}, {u"relative_humidity_2m"_s, 81},
                                           {u"wind_speed_10m"_s, 12.6}, {u"wind_direction_10m"_s, 225}}},
                {u"daily"_s, QJsonObject{{u"time"_s, QJsonArray{u"2026-12-30"_s, u"2026-12-31"_s}},
                                         {u"weather_code"_s, QJsonArray{2, 61}},
                                         {u"temperature_2m_max"_s, QJsonArray{9.2, 6.0}},
                                         {u"temperature_2m_min"_s, QJsonArray{1.3, -2.0}},
                                         {u"precipitation_sum"_s, QJsonArray{0.0, 4.2}}}}};
    }
    QQuickItem *seen(const QString &name)
    {
        return findItem(m_win->contentItem(), [&](QQuickItem *i) { return i->objectName() == name && i->isVisible(); });
    }
    QObject *engine() { return m_win->findChild<QObject *>(u"weather"_s); }

    void open(int searchStatus, int forecastStatus)
    {
        QVERIFY(control({{u"search"_s, QJsonArray{place()}}, {u"search_status"_s, searchStatus},
                         {u"forecast"_s, forecast()}, {u"forecast_status"_s, forecastStatus}}));
        m_host.reset();
        QSettings().clear();
        m_host = std::make_unique<AppHost>(QUrl(u"http://127.0.0.1:1"_s), u"nobody"_s, u"nothing"_s, u"my.taos.weather"_s);
        m_win = m_host->load(u"qrc:/my.taos.weather/Main.qml"_s);
        QVERIFY(m_win);
        const QString cache = m_dir.filePath(u"run-%1"_s.arg(++m_run));
        QVERIFY(QDir().mkpath(cache));
        QVERIFY(engine());
        QMetaObject::invokeMethod(engine(), "resetState");
        engine()->setProperty("cacheDir", cache);
        touch::toPhone(m_win);
        QVERIFY(waitFor([&] { return seen(u"searchFieldNarrow"_s) != nullptr; }));
    }
    void search()
    {
        QQuickItem *field = seen(u"searchFieldNarrow"_s);
        QVERIFY(field);
        field->setProperty("text", u"Spring"_s);
        QMetaObject::invokeMethod(field, "textEdited");
    }

private Q_SLOTS:
    void initTestCase()
    {
        QVERIFY(m_dir.isValid());
        QCoreApplication::setOrganizationName(u"taos-test"_s);
        QCoreApplication::setApplicationName(u"weather-touch"_s);
        QSettings::setDefaultFormat(QSettings::IniFormat);
        QSettings::setPath(QSettings::IniFormat, QSettings::UserScope, m_dir.path());
        m_fake.start(u"python3"_s, {QStringLiteral(WEATHER_FAKE_PY)});
        QVERIFY2(m_fake.waitForReadyRead(10000), "the stand-in did not start");
        m_port = m_fake.readLine().trimmed().toUShort();
        QVERIFY(m_port != 0);
        const QByteArray base = "http://127.0.0.1:" + QByteArray::number(m_port);
        qputenv("TAOS_WEATHER_GEO_URL", base + "/v1/search");
        qputenv("TAOS_WEATHER_FORECAST_URL", base + "/v1/forecast");
        qputenv("TAOS_WEATHER_ALLOW_HTTP", "1");
    }
    void cleanupTestCase()
    {
        m_host.reset();
        m_fake.kill();
        m_fake.waitForFinished(3000);
    }

    void places()
    {
        open(200, 200);
        search();
        QVERIFY(waitFor([&] {
            QQuickItem *list = seen(u"placesListNarrow"_s);
            return list && list->property("count").toInt() == 1;
        }));
        QTest::qWait(300);
        TOUCH_PAGE(m_win, "weather", u"places"_s);
    }
    void searchFailed()
    {
        open(500, 200);
        search();
        QVERIFY(waitFor([&] { return seen(u"searchRetryNarrow"_s) != nullptr; }));
        QTest::qWait(300);
        TOUCH_PAGE(m_win, "weather", u"search failed"_s);
    }
    void forecastPage()
    {
        open(200, 200);
        QMetaObject::invokeMethod(m_win, "openPlace", Q_ARG(QVariant, QVariant(place().toVariantMap())));
        QVERIFY(waitFor([&] { return seen(u"backButton"_s) && seen(u"tempUnitSegment"_s) && seen(u"dailyList"_s); }));
        QTest::qWait(300);
        TOUCH_PAGE(m_win, "weather", u"forecast"_s);
    }
    void forecastFailed()
    {
        open(200, 500);
        QMetaObject::invokeMethod(m_win, "openPlace", Q_ARG(QVariant, QVariant(place().toVariantMap())));
        QVERIFY(waitFor([&] { return seen(u"retryButton"_s) != nullptr; }));
        QTest::qWait(300);
        TOUCH_PAGE(m_win, "weather", u"forecast failed"_s);
    }
};

TOUCH_MAIN(TstWeatherTouch)
#include "tst_weather_touch.moc"
