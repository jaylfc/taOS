// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QFile>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QProcess>
#include <QTcpSocket>
#include <QTemporaryDir>
#include <QUrl>
#include <QtTest>

#include "apphost.h"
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

class TstWeatherStates : public QObject {
    Q_OBJECT
    FakeWeatherServer *m_srv = nullptr;
    AppHost *m_host = nullptr;
    QQuickWindow *m_win = nullptr;
    QTemporaryDir m_cacheDir;
    int m_run = 0;

    QQuickItem *item(const QString &name) {
        return findItem(m_win->contentItem(), [&](QQuickItem *i) { return i->objectName() == name && i->isVisible(); });
    }
    bool shown(const QString &name) { return waitFor([&] { return item(name) != nullptr; }); }
    void click(const QString &name) {
        QVERIFY2(shown(name), qPrintable(name));
        QMetaObject::invokeMethod(item(name), "clicked");
    }
    void setText(const QString &name, const QString &text) {
        QVERIFY2(shown(name), qPrintable(name));
        auto *i = item(name);
        i->setProperty("text", text);
        QMetaObject::invokeMethod(i, "textEdited");
    }
    QObject *engine() { return m_win->findChild<QObject*>(QStringLiteral("weather")); }

    void openAt(int w, int h) {
        delete m_host; m_host = nullptr; m_win = nullptr;
        m_host = new AppHost(QUrl(QStringLiteral("http://127.0.0.1:1")), QStringLiteral("nobody"), QStringLiteral("nothing"), QStringLiteral("my.taos.weather"));
        m_win = m_host->load(QStringLiteral("qrc:/my.taos.weather/Main.qml"));
        QVERIFY(m_win);
        m_win->resize(w, h);
        QVERIFY(waitFor([&] { return m_win->width() == w && m_win->height() == h; }));
        QSettings st; st.clear(); st.sync();
        const QString cd = m_cacheDir.path() + QStringLiteral("/run-%1").arg(++m_run);
        QDir().mkpath(cd);
        auto *e = engine();
        QMetaObject::invokeMethod(e, "resetState");
        e->setProperty("cacheDir", cd);
        QMetaObject::invokeMethod(e, "refresh");
    }

private slots:
    void initTestCase() {
        QVERIFY(m_cacheDir.isValid());
        QCoreApplication::setOrganizationName(QStringLiteral("taos-test"));
        QCoreApplication::setApplicationName(QStringLiteral("weather-test-%1").arg(QCoreApplication::applicationPid()));
        QSettings::setDefaultFormat(QSettings::IniFormat);
        QSettings::setPath(QSettings::IniFormat, QSettings::UserScope, m_cacheDir.path());
        QSettings s; s.clear(); s.sync();
        m_srv = new FakeWeatherServer();
        QVERIFY2(m_srv->ok(), "fake server did not start");
        qputenv("TAOS_WEATHER_GEO_URL", m_srv->base().toString().toUtf8() + "/v1/search");
        qputenv("TAOS_WEATHER_FORECAST_URL", m_srv->base().toString().toUtf8() + "/v1/forecast");
        qputenv("TAOS_WEATHER_ALLOW_HTTP", "1");
    }
    void cleanupTestCase() { delete m_host; delete m_srv; }

    void emptyAndSignedOutState() {
        QJsonObject cfg;
        cfg.insert(u"search"_s, QJsonArray());
        cfg.insert(u"search_status"_s, 200);
        cfg.insert(u"forecast_status"_s, 200);
        m_srv->set(cfg);
        openAt(1100, 760);
        QVERIFY(shown(QStringLiteral("statusEmpty")));
        QVERIFY(shown(QStringLiteral("statusSignedOut")));
    }

    void searchAndForecastStates() {
        QJsonObject loc;
        loc.insert(u"name"_s, u"Springfield"_s); loc.insert(u"country"_s, u"US"_s);
        loc.insert(u"admin1"_s, u"Illinois"_s); loc.insert(u"latitude"_s, 39.78); loc.insert(u"longitude"_s, -89.65);
        QJsonObject current;
        current.insert(u"temperature_2m"_s, 7.4); current.insert(u"apparent_temperature"_s, 5.1);
        current.insert(u"is_day"_s, 1); current.insert(u"weather_code"_s, 2);
        current.insert(u"relative_humidity_2m"_s, 81); current.insert(u"wind_speed_10m"_s, 12.6);
        current.insert(u"wind_direction_10m"_s, 225);
        QJsonObject daily;
        daily.insert(u"time"_s, QJsonArray{u"2026-12-30"_s,u"2026-12-31"_s,u"2027-01-01"_s,u"2027-01-02"_s,u"2027-01-03"_s,u"2027-01-04"_s,u"2027-01-05"_s});
        daily.insert(u"weather_code"_s, QJsonArray{2,61,3,0,45,71,95});
        daily.insert(u"temperature_2m_max"_s, QJsonArray{9.2,6.0,5.0,4.0,3.0,2.0,1.0});
        daily.insert(u"temperature_2m_min"_s, QJsonArray{1.3,-2.0,-1.0,-2.0,-3.0,-4.0,-5.0});
        daily.insert(u"precipitation_sum"_s, QJsonArray{0.0,4.2,0.0,0.0,0.0,1.0,8.0});
        QJsonObject forecast; forecast.insert(u"current"_s, current); forecast.insert(u"daily"_s, daily);
        QJsonObject cfg; cfg.insert(u"search"_s, QJsonArray{loc}); cfg.insert(u"search_status"_s, 200); cfg.insert(u"forecast"_s, forecast); cfg.insert(u"forecast_status"_s, 200);
        m_srv->set(cfg);
        openAt(1100, 760);
        QVERIFY(shown(QStringLiteral("searchField")));
        setText(QStringLiteral("searchField"), QStringLiteral("Spring"));
        QVERIFY(waitFor([&]{ return engine()->property("searching").toBool() == false && engine()->property("searchResults").toList().size() == 1; }, 3000));
        QMetaObject::invokeMethod(engine(), "openLocation", Q_ARG(QVariantMap, engine()->property("searchResults").toList().first().toMap()));
        QVERIFY(waitFor([&]{ return engine()->property("available").toBool(); }, 3000));
        QVERIFY(shown(QStringLiteral("tempValue")));
        QVERIFY(shown(QStringLiteral("currentIcon")));
        QVERIFY(shown(QStringLiteral("windValue")));
        QVERIFY(shown(QStringLiteral("dailyList")));
        QVERIFY(shown(QStringLiteral("dailyIcon0")));
    }

    void searchFailureAndRetry() {
        QJsonObject cfg; cfg.insert(u"search_status"_s, 500); cfg.insert(u"search"_s, QJsonArray());
        m_srv->set(cfg);
        openAt(1100, 760);
        setText(QStringLiteral("searchField"), QStringLiteral("Failtown"));
        QVERIFY(waitFor([&]{ return engine()->property("searchError").toString().size() > 0; }, 3000));
        QVERIFY(shown(QStringLiteral("searchRetry")));
        QJsonObject cfg2; cfg2.insert(u"search_status"_s, 200); cfg2.insert(u"search"_s, QJsonArray());
        m_srv->set(cfg2);
        click(QStringLiteral("searchRetry"));
        QVERIFY(waitFor([&]{ return engine()->property("searchError").toString().isEmpty() && !engine()->property("searching").toBool(); }, 3000));
    }

    void forecastFailureAndRetry() {
        QJsonObject loc; loc.insert(u"name"_s, u"Paris"_s); loc.insert(u"country"_s, u"France"_s); loc.insert(u"latitude"_s, 48.850001); loc.insert(u"longitude"_s, 2.350001);
        QJsonObject cfg; cfg.insert(u"search_status"_s,200); cfg.insert(u"search"_s,QJsonArray{loc}); cfg.insert(u"forecast_status"_s,500); cfg.insert(u"forecast"_s, QJsonObject());
        m_srv->set(cfg);
        openAt(1100, 760);
        auto *e = engine();
        e->setProperty("available", false);
        e->setProperty("errorText", QString());
        QMetaObject::invokeMethod(e, "openLocation", Q_ARG(QVariantMap, loc.toVariantMap()));
        QVERIFY(waitFor([&]{ return !e->property("loading").toBool(); }, 5000));
        const QString err = e->property("errorText").toString();
        QVERIFY2(err.size() > 0, qPrintable(QStringLiteral("err='%1' avail=%2").arg(err).arg(e->property("available").toBool())));
        QVERIFY(shown(QStringLiteral("retryButton")));
        QJsonObject current; current.insert(u"temperature_2m"_s,10.0); current.insert(u"apparent_temperature"_s,9.0); current.insert(u"is_day"_s,1); current.insert(u"weather_code"_s,1); current.insert(u"relative_humidity_2m"_s,50); current.insert(u"wind_speed_10m"_s,5.0); current.insert(u"wind_direction_10m"_s,90);
        QJsonObject daily; daily.insert(u"time"_s,QJsonArray{u"2026-12-30"_s}); daily.insert(u"weather_code"_s,QJsonArray{1}); daily.insert(u"temperature_2m_max"_s,QJsonArray{12.0}); daily.insert(u"temperature_2m_min"_s,QJsonArray{3.0}); daily.insert(u"precipitation_sum"_s,QJsonArray{0.0});
        QJsonObject forecast; forecast.insert(u"current"_s,current); forecast.insert(u"daily"_s,daily);
        QJsonObject cfg2; cfg2.insert(u"forecast_status"_s,200); cfg2.insert(u"forecast"_s, forecast);
        m_srv->set(cfg2);
        click(QStringLiteral("retryButton"));
        QVERIFY(waitFor([&]{ return e->property("available").toBool(); }, 5000));
    }

    void narrowLayoutBackAndLongName() {
        QJsonObject loc; loc.insert(u"name"_s, QString(120, QLatin1Char('L'))); loc.insert(u"country"_s, u"Wonderland"_s); loc.insert(u"latitude"_s,10.0); loc.insert(u"longitude"_s,20.0);
        QJsonObject current; current.insert(u"temperature_2m"_s,1.0); current.insert(u"apparent_temperature"_s,0.0); current.insert(u"is_day"_s,0); current.insert(u"weather_code"_s,3); current.insert(u"relative_humidity_2m"_s,70); current.insert(u"wind_speed_10m"_s,10.0); current.insert(u"wind_direction_10m"_s,180);
        QJsonObject daily; daily.insert(u"time"_s,QJsonArray{u"2026-12-30"_s}); daily.insert(u"weather_code"_s,QJsonArray{3}); daily.insert(u"temperature_2m_max"_s,QJsonArray{2.0}); daily.insert(u"temperature_2m_min"_s,QJsonArray{-1.0}); daily.insert(u"precipitation_sum"_s,QJsonArray{0.0});
        QJsonObject forecast; forecast.insert(u"current"_s,current); forecast.insert(u"daily"_s,daily);
        QJsonObject cfg; cfg.insert(u"search_status"_s,200); cfg.insert(u"search"_s,QJsonArray{loc}); cfg.insert(u"forecast_status"_s,200); cfg.insert(u"forecast"_s, forecast);
        m_srv->set(cfg);
        openAt(412, 915);
        QVERIFY(shown(QStringLiteral("searchFieldNarrow")));
        setText(QStringLiteral("searchFieldNarrow"), QStringLiteral("L"));
        QVERIFY(waitFor([&]{ return engine()->property("searchResults").toList().size() == 1; }, 3000));
        QMetaObject::invokeMethod(engine(), "openLocation", Q_ARG(QVariantMap, engine()->property("searchResults").toList().first().toMap()));
        QVERIFY(waitFor([&]{ return engine()->property("available").toBool(); }, 3000));
        // showDetail is driven by QML openPlace; invoke window function
        QMetaObject::invokeMethod(m_win, "openPlace", Q_ARG(QVariant, engine()->property("searchResults").toList().first()));
        QVERIFY(waitFor([&]{ return shown(QStringLiteral("backButton")); }, 3000));
        click(QStringLiteral("backButton"));
        QVERIFY(shown(QStringLiteral("searchFieldNarrow")));
    }
};

QTEST_MAIN(TstWeatherStates)
#include "tst_weather_states.moc"
