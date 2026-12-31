// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QCryptographicHash>
#include <QDir>
#include <QFile>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QProcess>
#include <QSettings>
#include <QTcpSocket>
#include <QTemporaryDir>
#include <QUrl>
#include <QtTest>

#include "apphost.h"
#include "taosqt/session.h"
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

static bool waitUntil(std::function<bool()> cond, int ms = 5000)
{
    QElapsedTimer t; t.start();
    while (!cond() && t.elapsed() < ms)
        QCoreApplication::processEvents(QEventLoop::AllEvents, 20);
    return cond();
}

static QByteArray baseForecastJson()
{
    return QByteArray(R"({
      "current":{"temperature_2m":7.4,"apparent_temperature":5.1,"is_day":1,
                 "weather_code":2,"relative_humidity_2m":81,
                 "wind_speed_10m":12.6,"wind_direction_10m":225},
      "daily":{"time":["2026-12-30"],"weather_code":[2],
               "temperature_2m_max":[9.2],"temperature_2m_min":[1.3],
               "precipitation_sum":[0.0]}
    })");
}

class TstWeatherReview : public QObject {
    Q_OBJECT
    FakeWeatherServer *m_srv = nullptr;
    QTemporaryDir m_cacheDir;

private slots:
    void initTestCase() {
        QVERIFY(m_cacheDir.isValid());
        QCoreApplication::setOrganizationName(QStringLiteral("taos-test"));
        QCoreApplication::setApplicationName(QStringLiteral("weather-review-%1").arg(QCoreApplication::applicationPid()));
        QSettings::setDefaultFormat(QSettings::IniFormat);
        QSettings::setPath(QSettings::IniFormat, QSettings::UserScope, m_cacheDir.path());
        QSettings s; s.clear(); s.sync();
        m_srv = new FakeWeatherServer();
        QVERIFY2(m_srv->ok(), "fake server did not start");
        qputenv("TAOS_WEATHER_GEO_URL", m_srv->base().toString().toUtf8() + "/v1/search");
        qputenv("TAOS_WEATHER_FORECAST_URL", m_srv->base().toString().toUtf8() + "/v1/forecast");
        qputenv("TAOS_WEATHER_ALLOW_HTTP", "1");
    }
    void cleanupTestCase() { delete m_srv; }

    void isDayRangeRejected() {
        QJsonDocument doc = QJsonDocument::fromJson(baseForecastJson());
        QJsonObject root = doc.object();
        QJsonObject cur = root.value(u"current"_s).toObject();
        cur.insert(u"is_day"_s, 5);
        root.insert(u"current"_s, cur);
        QString err;
        const QVariantMap out = Taos::Apps::WeatherEngine::parseForecast(QJsonDocument(root).toJson(), &err);
        QVERIFY2(out.isEmpty(), "is_day=5 must be rejected");
        QVERIFY(!err.isEmpty());
    }

    void badCurrentFieldRejectedOneByOne() {
        const struct { const char *field; double bad; } cases[] = {
            {"temperature_2m", 999}, {"apparent_temperature", 999}, {"relative_humidity_2m", 101},
            {"wind_speed_10m", 999}, {"wind_direction_10m", 999}, {"weather_code", 999}, {"is_day", 2}
        };
        for (const auto &c : cases) {
            QJsonDocument doc = QJsonDocument::fromJson(baseForecastJson());
            QJsonObject root = doc.object();
            QJsonObject cur = root.value(u"current"_s).toObject();
            cur.insert(QString::fromLatin1(c.field), c.bad);
            root.insert(u"current"_s, cur);
            QString err;
            QVERIFY2(Taos::Apps::WeatherEngine::parseForecast(QJsonDocument(root).toJson(), &err).isEmpty(), c.field);
        }
    }

    // Writes one kept forecast and says whether the app takes it.
    bool takesCache(const QVariantMap &forecast) {
        QTemporaryDir d;
        Taos::Apps::WeatherEngine e;
        e.setCacheDir(d.path());
        const QVariantMap loc{{u"name"_s, u"X"_s}, {u"latitude"_s, 10.0}, {u"longitude"_s, 20.0}};
        e.saveCachedForecast(loc, forecast);
        e.loadCachedForecast(loc);
        return e.available();
    }

    void damagedCacheIsNoCache() {
        QString err;
        const QVariantMap good = Taos::Apps::WeatherEngine::parseForecast(baseForecastJson(), &err);
        QVERIFY2(takesCache(good), "an undamaged file is taken");
        for (const QString &field : good.value(u"current"_s).toMap().keys()) {
            QVariantMap bad = good, cur = good.value(u"current"_s).toMap();
            cur.remove(field);
            bad.insert(u"current"_s, cur);
            QVERIFY2(!takesCache(bad), qPrintable(field));
        }
        for (const QString &field : good.value(u"daily"_s).toList().first().toMap().keys()) {
            QVariantMap bad = good, day = good.value(u"daily"_s).toList().first().toMap();
            day.insert(field, field == u"date"_s ? QVariant(u"x"_s) : QVariant(5000.0));
            bad.insert(u"daily"_s, QVariantList{day});
            QVERIFY2(!takesCache(bad), qPrintable(field));
        }
    }

    void nextPersonStartsWithPlainUnits() {
        QSettings s; s.clear(); s.sync();
        Taos::Apps::WeatherEngine e;
        e.toggleTempUnit();
        e.toggleWindUnit();
        QCOMPARE(e.tempUnit(), u"F"_s);
        e.resetState();
        QCOMPARE(e.tempUnit(), u"C"_s);
        QCOMPARE(e.windUnit(), u"kmh"_s);
    }

    void aSessionThatOnlyRepeatsItselfTakesNothingAway() {
        m_srv->set(QJsonObject{{u"forecast"_s, QJsonDocument::fromJson(baseForecastJson()).object()},
                               {u"forecast_status"_s, 200}, {u"forecast_delay"_s, 0}});
        QSettings st; st.clear();
        st.setValue(u"weather/signed-out/home"_s,
                    QByteArray(R"({"name":"Springfield","country":"US","latitude":39.78,"longitude":-89.65})"));
        st.sync();
        Taos::Session session;
        Taos::Apps::WeatherEngine e;
        e.setCacheDir(m_cacheDir.path() + QStringLiteral("/fc-session"));
        e.setSession(&session);
        QVERIFY2(waitUntil([&]{ return e.property("available").toBool(); }), "the home place is fetched by itself");
        QCOMPARE(e.property("place").toString(), u"Springfield"_s);
        Q_EMIT session.stateChanged(Taos::Session::SignedOut);
        Q_EMIT session.userChanged();
        QVERIFY2(e.property("available").toBool(), "the same person: the forecast stays");
        QCOMPARE(e.property("place").toString(), u"Springfield"_s);
        QVERIFY(!e.property("viewing").toMap().isEmpty());
        st.clear(); st.sync();
    }

    void phoneStartsOnTheForecastOfHome() {
        m_srv->set(QJsonObject{{u"forecast"_s, QJsonDocument::fromJson(baseForecastJson()).object()},
                               {u"forecast_status"_s, 200}, {u"forecast_delay"_s, 0}});
        QSettings s; s.clear();
        s.setValue(u"weather/signed-out/home"_s,
                   QByteArray(R"({"name":"Springfield","country":"US","latitude":39.78,"longitude":-89.65})"));
        s.sync();
        AppHost host(QUrl(QStringLiteral("http://127.0.0.1:1")), QStringLiteral("nobody"), QStringLiteral("nothing"), QStringLiteral("my.taos.weather"));
        QQuickWindow *win = host.load(QStringLiteral("qrc:/my.taos.weather/Main.qml"));
        QVERIFY(win);
        win->resize(412, 915);
        QObject *eng = win->findChild<QObject*>(QStringLiteral("weather"));
        QVERIFY(waitUntil([&]{ return win->width() == 412 && eng->property("available").toBool(); }, 5000));
        const auto seen = [&](const QString &name) {
            return findItem(win->contentItem(), [&](QQuickItem *i){ return i->objectName() == name && i->isVisible(); });
        };
        QVERIFY(waitUntil([&]{ return seen(u"tempValue"_s) != nullptr; }));
        const auto right = [&](const QString &name) {
            QQuickItem *i = seen(name);
            return i ? qRound(i->mapToScene(QPointF(i->width(), 0)).x()) : -1;
        };
        QVERIFY(waitUntil([&]{ return right(u"dailyLow0"_s) > 0; }));
        QCOMPARE(right(u"lowHead"_s), right(u"dailyLow0"_s));
        QCOMPARE(right(u"highHead"_s), right(u"dailyHigh0"_s));
        QVERIFY2(!seen(u"dailyWords0"_s)->property("truncated").toBool(), "Partly cloudy fits on a phone");
        QQuickItem *wind = seen(u"windValue"_s);
        win->resize(320, 640);
        QVERIFY(waitUntil([&]{ return win->contentItem()->width() == 320 && right(u"windValue"_s) <= 320 - 32; }));
        QVERIFY(wind->isVisible());
        win->resize(412, 915);
        QVERIFY(waitUntil([&]{ return win->contentItem()->width() == 412; }));
        QQuickItem *back = seen(u"backButton"_s);
        QVERIFY(back);
        QTest::mouseClick(win, Qt::LeftButton, Qt::NoModifier,
                          back->mapToScene(QPointF(back->width() / 2, back->height() / 2)).toPoint());
        QVERIFY(waitUntil([&]{ return seen(u"searchFieldNarrow"_s) != nullptr; }));
        QMetaObject::invokeMethod(eng, "refresh");
        QVERIFY(waitUntil([&]{ return !eng->property("loading").toBool(); }, 5000));
        QVERIFY2(seen(u"searchFieldNarrow"_s), "a fresh forecast does not take the list away");
        s.clear(); s.sync();
    }

    void windDirectionWords() {
        Taos::Apps::WeatherEngine e;
        QCOMPARE(e.windDirectionLabel(0), QStringLiteral("north"));
        QCOMPARE(e.windDirectionLabel(45), QStringLiteral("north-east"));
        QCOMPARE(e.windDirectionLabel(90), QStringLiteral("east"));
        QCOMPARE(e.windDirectionLabel(225), QStringLiteral("south-west"));
        QVERIFY(!e.windDirectionLabel(180).isEmpty());
    }

    void recentPersistedOnOpen() {
        QSettings s; s.clear(); s.sync();
        Taos::Apps::WeatherEngine e;
        e.setCacheDir(m_cacheDir.path() + QStringLiteral("/fc-recent"));
        QVariantMap loc; loc.insert(u"name"_s, u"Town"_s); loc.insert(u"country"_s, u"X"_s); loc.insert(u"latitude"_s, 10.0); loc.insert(u"longitude"_s, 20.0);
        // openLocation will fetch; we don't care about result, just recent persistence
        QJsonObject current; current.insert(u"temperature_2m"_s, 1.0); current.insert(u"apparent_temperature"_s, 0.0); current.insert(u"is_day"_s, 1); current.insert(u"weather_code"_s, 1); current.insert(u"relative_humidity_2m"_s, 50); current.insert(u"wind_speed_10m"_s, 5.0); current.insert(u"wind_direction_10m"_s, 90);
        QJsonObject daily; daily.insert(u"time"_s, QJsonArray{u"2026-12-30"_s}); daily.insert(u"weather_code"_s, QJsonArray{1}); daily.insert(u"temperature_2m_max"_s, QJsonArray{2.0}); daily.insert(u"temperature_2m_min"_s, QJsonArray{-1.0}); daily.insert(u"precipitation_sum"_s, QJsonArray{0.0});
        QJsonObject forecast; forecast.insert(u"current"_s, current); forecast.insert(u"daily"_s, daily);
        QJsonObject cfg; cfg.insert(u"forecast"_s, forecast); cfg.insert(u"forecast_status"_s, 200); cfg.insert(u"forecast_delay"_s, 0);
        m_srv->set(cfg);
        e.openLocation(loc);
        QVERIFY(waitUntil([&]{ return e.available(); }, 4000));
        QCOMPARE(e.recent().size(), 1);
        // new engine reads local prefs
        Taos::Apps::WeatherEngine e2;
        e2.setCacheDir(m_cacheDir.path() + QStringLiteral("/fc-recent2"));
        e2.loadPrefsLocal();
        QVERIFY2(!e2.recent().isEmpty(), "recent place should be persisted locally");
        QCOMPARE(e2.recent().first().toMap().value(u"name"_s).toString(), QStringLiteral("Town"));
    }

    void realMouseClickOpensPlace() {
        QJsonObject loc; loc.insert(u"name"_s, u"Paris"_s); loc.insert(u"country"_s, u"France"_s);
        loc.insert(u"admin1"_s, u"Ile-de-France"_s); loc.insert(u"latitude"_s, 48.8566); loc.insert(u"longitude"_s, 2.3522);
        QJsonObject current; current.insert(u"temperature_2m"_s, 10.0); current.insert(u"apparent_temperature"_s, 9.0);
        current.insert(u"is_day"_s, 1); current.insert(u"weather_code"_s, 1); current.insert(u"relative_humidity_2m"_s, 50);
        current.insert(u"wind_speed_10m"_s, 5.0); current.insert(u"wind_direction_10m"_s, 90);
        QJsonObject daily; daily.insert(u"time"_s, QJsonArray{u"2026-12-30"_s}); daily.insert(u"weather_code"_s, QJsonArray{1});
        daily.insert(u"temperature_2m_max"_s, QJsonArray{12.0}); daily.insert(u"temperature_2m_min"_s, QJsonArray{3.0}); daily.insert(u"precipitation_sum"_s, QJsonArray{0.0});
        QJsonObject forecast; forecast.insert(u"current"_s, current); forecast.insert(u"daily"_s, daily);
        QJsonObject cfg; cfg.insert(u"search"_s, QJsonArray{loc}); cfg.insert(u"search_status"_s, 200); cfg.insert(u"forecast"_s, forecast); cfg.insert(u"forecast_status"_s, 200); cfg.insert(u"forecast_delay"_s, 0); cfg.insert(u"search_delay"_s, 0);
        m_srv->set(cfg);

        QSettings st; st.clear(); st.sync();
        AppHost host(QUrl(QStringLiteral("http://127.0.0.1:1")), QStringLiteral("nobody"), QStringLiteral("nothing"), QStringLiteral("my.taos.weather"));
        QQuickWindow *win = host.load(QStringLiteral("qrc:/my.taos.weather/Main.qml"));
        QVERIFY(win);
        win->resize(1100, 760);
        QVERIFY(waitUntil([&]{ return win->width() == 1100; }));
        QObject *eng = win->findChild<QObject*>(QStringLiteral("weather"));
        QVERIFY(eng);
        QMetaObject::invokeMethod(eng, "resetState");
        eng->setProperty("cacheDir", m_cacheDir.path() + QStringLiteral("/fc-click"));
        QMetaObject::invokeMethod(eng, "refresh");

        auto *search = findItem(win->contentItem(), [&](QQuickItem *i){ return i->objectName() == QStringLiteral("searchField") && i->isVisible(); });
        QVERIFY2(waitUntil([&]{ search = findItem(win->contentItem(), [&](QQuickItem *i){ return i->objectName() == QStringLiteral("searchField") && i->isVisible(); }); return search != nullptr; }), "search field visible");
        search->forceActiveFocus();
        QVERIFY(waitUntil([&]{ return search->hasActiveFocus(); }));
        for (const QChar &ch : QStringLiteral("Paris")) QTest::keyClick(win, ch.toLatin1());
        QVERIFY(waitUntil([&]{ return eng->property("searching").toBool() == false && eng->property("searchResults").toList().size() == 1; }, 5000));

        QQuickItem *row = nullptr;
        QVERIFY(waitUntil([&]{
            row = findItem(win->contentItem(), [&](QQuickItem *i){
                return i->isVisible() && i->inherits("QQuickAbstractButton") && i->property("title").toString().contains(QStringLiteral("Paris"));
            });
            return row != nullptr;
        }, 3000));
        const QPoint center = row->mapToScene(QPointF(row->width() / 2, row->height() / 2)).toPoint();
        QTest::mouseClick(win, Qt::LeftButton, Qt::NoModifier, center);
        QVERIFY(waitUntil([&]{ return eng->property("available").toBool() && eng->property("place").toString() == QStringLiteral("Paris"); }, 5000));
    }

    void realClickAndKeysDriveUi() {
        QJsonObject loc; loc.insert(u"name"_s, u"Springfield"_s); loc.insert(u"country"_s, u"US"_s);
        loc.insert(u"admin1"_s, u"Illinois"_s); loc.insert(u"latitude"_s, 39.78); loc.insert(u"longitude"_s, -89.65);
        QJsonObject current; current.insert(u"temperature_2m"_s, 7.4); current.insert(u"apparent_temperature"_s, 5.1);
        current.insert(u"is_day"_s, 1); current.insert(u"weather_code"_s, 2); current.insert(u"relative_humidity_2m"_s, 81);
        current.insert(u"wind_speed_10m"_s, 12.6); current.insert(u"wind_direction_10m"_s, 225);
        QJsonObject daily; daily.insert(u"time"_s, QJsonArray{u"2026-12-30"_s}); daily.insert(u"weather_code"_s, QJsonArray{2});
        daily.insert(u"temperature_2m_max"_s, QJsonArray{9.2}); daily.insert(u"temperature_2m_min"_s, QJsonArray{1.3}); daily.insert(u"precipitation_sum"_s, QJsonArray{0.0});
        QJsonObject forecast; forecast.insert(u"current"_s, current); forecast.insert(u"daily"_s, daily);
        QJsonObject cfg; cfg.insert(u"search"_s, QJsonArray{loc}); cfg.insert(u"search_status"_s, 200); cfg.insert(u"forecast"_s, forecast); cfg.insert(u"forecast_status"_s, 200); cfg.insert(u"forecast_delay"_s, 0); cfg.insert(u"search_delay"_s, 0);
        m_srv->set(cfg);

        QSettings st; st.clear(); st.sync();
        AppHost host(QUrl(QStringLiteral("http://127.0.0.1:1")), QStringLiteral("nobody"), QStringLiteral("nothing"), QStringLiteral("my.taos.weather"));
        QQuickWindow *win = host.load(QStringLiteral("qrc:/my.taos.weather/Main.qml"));
        QVERIFY(win);
        win->resize(1100, 760);
        QVERIFY(waitUntil([&]{ return win->width() == 1100; }));
        QObject *eng = win->findChild<QObject*>(QStringLiteral("weather"));
        QVERIFY(eng);
        QMetaObject::invokeMethod(eng, "resetState");
        eng->setProperty("cacheDir", m_cacheDir.path() + QStringLiteral("/fc-realinput"));
        QMetaObject::invokeMethod(eng, "refresh");

        auto *search = findItem(win->contentItem(), [&](QQuickItem *i){ return i->objectName() == QStringLiteral("searchField") && i->isVisible(); });
        QVERIFY2(waitUntil([&]{ search = findItem(win->contentItem(), [&](QQuickItem *i){ return i->objectName() == QStringLiteral("searchField") && i->isVisible(); }); return search != nullptr; }), "search field visible");
        search->forceActiveFocus();
        QVERIFY(waitUntil([&]{ return search->hasActiveFocus(); }));
        for (const QChar &ch : QStringLiteral("Spring")) QTest::keyClick(win, ch.toLatin1());
        QVERIFY(waitUntil([&]{ return eng->property("searching").toBool() == false && eng->property("searchResults").toList().size() == 1; }, 5000));

        // Down moves focus to list, Enter opens.
        QTest::keyClick(win, Qt::Key_Down);
        auto *list = findItem(win->contentItem(), [&](QQuickItem *i){ return i->objectName() == QStringLiteral("placesList") && i->isVisible(); });
        QVERIFY(list);
        QVERIFY(waitUntil([&]{ return list->hasActiveFocus(); }, 2000));
        QTest::keyClick(win, Qt::Key_Return);
        QVERIFY(waitUntil([&]{ return eng->property("available").toBool(); }, 5000));
        QCOMPARE(eng->property("place").toString(), QStringLiteral("Springfield"));
    }
};
QTEST_MAIN(TstWeatherReview)
#include "tst_weather_review.moc"

