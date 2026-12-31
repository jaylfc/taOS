// SPDX-License-Identifier: AGPL-3.0-or-later
#include "weatherengine.h"

#include <QCoreApplication>
#include <QDateTime>
#include <QDir>
#include <QFile>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QLocale>
#include <QNetworkReply>
#include <QNetworkRequest>
#include <QSaveFile>
#include <QStandardPaths>
#include <QUrlQuery>
#include <QtQml/qqml.h>
#include <QCryptographicHash>
#include <QSettings>
#include <cmath>

using namespace Qt::StringLiterals;

namespace Taos::Apps {

static QUrl geoBase()
{
    const QString e = qEnvironmentVariable("TAOS_WEATHER_GEO_URL");
    return QUrl(e.isEmpty() ? QStringLiteral("https://geocoding-api.open-meteo.com/v1/search") : e);
}
static QUrl forecastBase()
{
    const QString e = qEnvironmentVariable("TAOS_WEATHER_FORECAST_URL");
    return QUrl(e.isEmpty() ? QStringLiteral("https://api.open-meteo.com/v1/forecast") : e);
}
static bool httpsOk(const QUrl &u) { return u.scheme() == u"https"_s || qEnvironmentVariableIsSet("TAOS_WEATHER_ALLOW_HTTP"); }

WeatherEngine::WeatherEngine(QObject *parent) : QObject(parent)
{
    m_cacheDir = QStandardPaths::writableLocation(QStandardPaths::CacheLocation) + u"/weather"_s;
}

static QString personKey(Taos::Session *s)
{
    const QString name = s ? s->userName().trimmed() : QString();
    if (name.isEmpty()) return QStringLiteral("signed-out");
    return QString::fromLatin1(QCryptographicHash::hash(name.toUtf8(), QCryptographicHash::Sha1).toHex());
}

void WeatherEngine::setSession(Taos::Session *s)
{
    if (m_session == s) return;
    if (m_session)
        QObject::disconnect(m_session, nullptr, this, nullptr);
    m_session = s;
    Q_EMIT sessionChanged();
    if (m_session) {
        connect(m_session, &Taos::Session::stateChanged, this, &WeatherEngine::followSession);
        connect(m_session, &Taos::Session::userChanged, this, &WeatherEngine::followSession);
    }
    followSession();
}

// The session says a lot while it starts and when the connection comes and goes.
// Only another person takes what is on the page away.
void WeatherEngine::followSession()
{
    const QString who = personKey(m_session);
    if (who != m_who || !m_localRead) {
        m_who = who;
        ++m_prefsSeq;
        m_prefsLoading = false;
        resetState();
        loadPrefsLocal();
        if (!m_viewing.isEmpty()) fetchForecast(m_viewing);
    }
    Q_EMIT changed();
    if (!signedIn() || m_prefsLoading) return;
    if (!m_prefsLoaded) loadPrefs();
    else if (m_prefsDirty) savePrefs();  // the connection is back
}
bool WeatherEngine::signedIn() const { return m_session && m_session->state() == Taos::Session::SignedIn; }

void WeatherEngine::setCacheDir(const QString &dir) { m_cacheDir = dir; }

void WeatherEngine::refresh()
{
    if (!m_viewing.isEmpty()) { fetchForecast(m_viewing); return; }
    if (!m_prefsLoaded) { loadPrefs(); return; }
    m_loading = false;
    Q_EMIT changed();
}
static QString s(double v) { return QString::number(v, 'f', 6); }

bool WeatherEngine::validCoord(double lat, double lon)
{
    return std::isfinite(lat) && std::isfinite(lon) && lat >= -90 && lat <= 90 && lon >= -180 && lon <= 180;
}
QString WeatherEngine::locationKey(const QVariantMap &loc)
{
    return s(loc.value(u"latitude"_s).toDouble()) + u","_s + s(loc.value(u"longitude"_s).toDouble());
}

int WeatherEngine::cToF(double c) { return int(std::lround(c * 9.0 / 5.0 + 32.0)); }
int WeatherEngine::kmhToMph(double kmh) { return int(std::lround(kmh * 0.621371)); }

QString WeatherEngine::displayTemp(double celsius) const
{
    const int v = m_tempUnit == u"F"_s ? cToF(celsius) : int(std::lround(celsius));
    return QString::number(v) + QChar(0x00B0);
}
QString WeatherEngine::displayWind(double kmh) const
{
    const int v = m_windUnit == u"mph"_s ? kmhToMph(kmh) : int(std::lround(kmh));
    return QString::number(v);
}
QString WeatherEngine::windUnitLabel() const { return m_windUnit == u"mph"_s ? tr("mph") : tr("km/h"); }
QString WeatherEngine::dayLabel(const QString &isoDate, int index) const
{
    if (index == 0) return tr("Today");
    const QDate d = QDate::fromString(isoDate.left(10), Qt::ISODate);
    if (!d.isValid()) return isoDate;
    return QLocale().toString(d, u"ddd"_s);
}

QString WeatherEngine::weatherIcon(int code, bool isDay) const
{
    QString icon = WeatherModel::iconForCode(code);
    if (icon.isEmpty()) return u"cloudy"_s;
    if (icon == u"clear"_s || icon == u"partly-cloudy"_s)
        return icon + (isDay ? u"-day"_s : u"-night"_s);
    return icon;
}

QString WeatherEngine::windDirectionLabel(int degrees) const
{
    const int d = ((degrees % 360) + 360) % 360;
    if (d < 23 || d >= 338) return tr("north");
    if (d < 68) return tr("north-east");
    if (d < 113) return tr("east");
    if (d < 158) return tr("south-east");
    if (d < 203) return tr("south");
    if (d < 248) return tr("south-west");
    if (d < 293) return tr("west");
    return tr("north-west");
}

QString WeatherEngine::conditionLabel(int code) const
{
    const QString t = WeatherModel::textForCode(code);
    return t.isEmpty() ? tr("Cloudy") : t;
}

QVariantList WeatherEngine::parseSearch(const QByteArray &json)
{
    QVariantList out;
    const QJsonDocument doc = QJsonDocument::fromJson(json);
    if (!doc.isObject()) return out;
    const QJsonArray arr = doc.object().value(u"results"_s).toArray();
    for (const QJsonValue &v : arr) {
        if (!v.isObject()) continue;
        const QJsonObject o = v.toObject();
        const QString name = o.value(u"name"_s).toString().trimmed();
        const QString country = o.value(u"country"_s).toString().trimmed();
        const QJsonValue latV = o.value(u"latitude"_s);
        const QJsonValue lonV = o.value(u"longitude"_s);
        if (!latV.isDouble() || !lonV.isDouble()) continue;
        const double lat = latV.toDouble();
        const double lon = lonV.toDouble();
        if (name.isEmpty() || !validCoord(lat, lon)) continue;
        QVariantMap m;
        m.insert(u"name"_s, name.left(80));
        m.insert(u"country"_s, country.left(80));
        const QString admin1 = o.value(u"admin1"_s).toString().trimmed();
        if (!admin1.isEmpty()) m.insert(u"admin1"_s, admin1.left(80));
        m.insert(u"latitude"_s, lat);
        m.insert(u"longitude"_s, lon);
        out.push_back(m);
        if (out.size() >= 10) break;
    }
    return out;
}

static double num(const QJsonObject &o, const char *k, bool &ok)
{
    const QJsonValue v = o.value(QString::fromLatin1(k));
    if (!v.isDouble()) { ok = false; return 0; }
    const double d = v.toDouble();
    if (!std::isfinite(d)) { ok = false; return 0; }
    return d;
}

static bool inRange(double v, double lo, double hi) { return std::isfinite(v) && v >= lo && v <= hi; }

static bool validCurrentMap(const QVariantMap &cur)
{
    const auto needNum = [&](const char *k, double lo, double hi) {
        if (!cur.contains(QString::fromLatin1(k))) return false;
        bool ok = false;
        const double d = cur.value(QString::fromLatin1(k)).toDouble(&ok);
        return ok && inRange(d, lo, hi);
    };
    if (!needNum("temperature", -100, 80)) return false;
    if (!needNum("feelsLike", -120, 100)) return false;
    if (!needNum("humidity", 0, 100)) return false;
    if (!needNum("windSpeed", 0, 400)) return false;
    if (!needNum("windDirection", -360, 360)) return false;
    if (!needNum("weatherCode", 0, 200)) return false;
    if (!cur.contains(u"isDay"_s)) return false;
    const QVariant v = cur.value(u"isDay"_s);
    if (v.metaType().id() == QMetaType::Bool) return true;
    bool ok = false;
    const int n = v.toInt(&ok);
    return ok && (n == 0 || n == 1);
}

static bool validDailyList(const QVariantList &days)
{
    if (days.isEmpty()) return false;
    for (const QVariant &v : days) {
        const QVariantMap d = v.toMap();
        const QString date = d.value(u"date"_s).toString();
        if (date.size() < 10) return false;
        const auto needNum = [&](const char *k, double lo, double hi) {
            if (!d.contains(QString::fromLatin1(k))) return false;
            bool ok = false;
            const double n = d.value(QString::fromLatin1(k)).toDouble(&ok);
            return ok && inRange(n, lo, hi);
        };
        if (!needNum("weatherCode", 0, 200)) return false;
        if (!needNum("tempMax", -100, 80)) return false;
        if (!needNum("tempMin", -100, 80)) return false;
        if (!needNum("precipitation", 0, 2000)) return false;
    }
    return true;
}

static bool validForecastMap(const QVariantMap &forecast)
{
    const QVariantMap cur = forecast.value(u"current"_s).toMap();
    const QVariantList days = forecast.value(u"daily"_s).toList();
    return validCurrentMap(cur) && validDailyList(days);
}

QVariantMap WeatherEngine::parseForecast(const QByteArray &json, QString *error)
{
    auto bad = [&](const QString &msg) { if (error) *error = msg; return QVariantMap{}; };
    const QJsonDocument doc = QJsonDocument::fromJson(json);
    if (!doc.isObject()) return bad(QStringLiteral("bad json"));
    const QJsonObject root = doc.object();
    const QJsonObject curO = root.value(u"current"_s).toObject();
    const QJsonObject dayO = root.value(u"daily"_s).toObject();
    if (curO.isEmpty() || dayO.isEmpty()) return bad(QStringLiteral("missing fields"));
    bool ok = true;
    const double temp = num(curO, "temperature_2m", ok);
    const double feels = num(curO, "apparent_temperature", ok);
    const double hum = num(curO, "relative_humidity_2m", ok);
    const double wind = num(curO, "wind_speed_10m", ok);
    const double windDir = num(curO, "wind_direction_10m", ok);
    const double code = num(curO, "weather_code", ok);
    const double isDay = num(curO, "is_day", ok);
    if (!ok) return bad(QStringLiteral("bad current"));
    if (!inRange(temp, -100, 80) || !inRange(feels, -120, 100)) return bad(QStringLiteral("range"));
    if (!inRange(hum, 0, 100) || !inRange(wind, 0, 400)) return bad(QStringLiteral("range"));
    if (!inRange(windDir, -360, 360) || !inRange(code, 0, 200)) return bad(QStringLiteral("range"));
    if (!inRange(isDay, 0, 1) || std::floor(isDay) != isDay) return bad(QStringLiteral("range"));
    QVariantMap current;
    current.insert(u"temperature"_s, temp);
    current.insert(u"feelsLike"_s, feels);
    current.insert(u"humidity"_s, int(std::lround(hum)));
    current.insert(u"windSpeed"_s, wind);
    current.insert(u"windDirection"_s, int(std::lround(windDir)));
    current.insert(u"weatherCode"_s, int(std::lround(code)));
    current.insert(u"isDay"_s, int(std::lround(isDay)) != 0);

    const QJsonArray times = dayO.value(u"time"_s).toArray();
    const QJsonArray codes = dayO.value(u"weather_code"_s).toArray();
    const QJsonArray maxs = dayO.value(u"temperature_2m_max"_s).toArray();
    const QJsonArray mins = dayO.value(u"temperature_2m_min"_s).toArray();
    const QJsonArray prec = dayO.value(u"precipitation_sum"_s).toArray();
    const int n = times.size();
    if (n <= 0 || codes.size() != n || maxs.size() != n || mins.size() != n || prec.size() != n)
        return bad(QStringLiteral("bad daily"));
    QVariantList daily;
    for (int i = 0; i < n && i < 10; ++i) {
        const QString date = times.at(i).toString();
        if (date.size() < 10) return bad(QStringLiteral("bad date"));
        if (!codes.at(i).isDouble() || !maxs.at(i).isDouble() || !mins.at(i).isDouble() || !prec.at(i).isDouble())
            return bad(QStringLiteral("bad daily value"));
        const double codeD = codes.at(i).toDouble();
        const double maxD = maxs.at(i).toDouble();
        const double minD = mins.at(i).toDouble();
        const double precD = prec.at(i).toDouble();
        if (!std::isfinite(codeD) || !std::isfinite(maxD) || !std::isfinite(minD) || !std::isfinite(precD))
            return bad(QStringLiteral("bad daily value"));
        if (!inRange(codeD, 0, 200)) return bad(QStringLiteral("range"));
        if (!inRange(maxD, -100, 80) || !inRange(minD, -100, 80)) return bad(QStringLiteral("range"));
        if (!inRange(precD, 0, 2000)) return bad(QStringLiteral("range"));
        QVariantMap d;
        d.insert(u"date"_s, date.left(10));
        d.insert(u"weatherCode"_s, int(std::lround(codeD)));
        d.insert(u"tempMax"_s, maxD);
        d.insert(u"tempMin"_s, minD);
        d.insert(u"precipitation"_s, precD);
        daily.push_back(d);
    }
    QVariantMap out;
    out.insert(u"current"_s, current);
    out.insert(u"daily"_s, daily);
    if (!validForecastMap(out)) return bad(QStringLiteral("invalid forecast"));
    if (error) error->clear();
    return out;
}


void WeatherEngine::search(const QString &query)
{
    m_pendingSearch = query.trimmed();
    if (m_pendingSearch.isEmpty()) {
        const int seq = ++m_searchSeq;
        QPointer<QNetworkReply> old = m_searchReply;
        m_searchReply = nullptr;
        if (old) old->abort();
        Q_UNUSED(seq);
        m_searching = false; m_searchError.clear(); m_searchResults.clear(); m_searchResultsReady = false; m_searchAnsweredQuery.clear();
        Q_EMIT changed(); return;
    }
    QUrl u = geoBase();
    if (!httpsOk(u)) { m_searchError = tr("Search is not available."); m_searching = false; m_searchResultsReady = false; Q_EMIT changed(); return; }
    QUrlQuery q;
    q.addQueryItem(u"name"_s, m_pendingSearch);
    q.addQueryItem(u"count"_s, u"10"_s);
    q.addQueryItem(u"language"_s, u"en"_s);
    q.addQueryItem(u"format"_s, u"json"_s);
    u.setQuery(q);
    m_searching = true; m_searchError.clear(); m_searchResultsReady = false; Q_EMIT changed();
    const int seq = ++m_searchSeq;
    QPointer<QNetworkReply> old = m_searchReply;
    m_searchReply = nullptr;
    if (old) old->abort();
    QNetworkRequest req(u);
    req.setHeader(QNetworkRequest::UserAgentHeader, QStringLiteral("taos-weather/1.0"));
    req.setTransferTimeout(15000);
    req.setAttribute(QNetworkRequest::RedirectPolicyAttribute, QNetworkRequest::NoLessSafeRedirectPolicy);
    req.setMaximumRedirectsAllowed(2);
    QNetworkReply *r = m_nam.get(req);
    m_searchReply = r;
    connect(r, &QNetworkReply::finished, this, [this, seq, r] {
        const QByteArray body = r->read(1024 * 1024 + 1);
        const auto err = r->error();
        r->deleteLater();
        if (seq != m_searchSeq) return;
        m_searchReply = nullptr;
        m_searching = false;
        if (err != QNetworkReply::NoError || body.size() > 1024 * 1024) {
            m_searchResults.clear();
            m_searchError = tr("Could not search for places.");
            m_searchResultsReady = false;
            m_searchAnsweredQuery.clear();
            Q_EMIT changed(); return;
        }
        m_searchResults = parseSearch(body);
        m_searchError.clear();
        m_searchResultsReady = true;
        m_searchAnsweredQuery = m_pendingSearch;
        Q_EMIT changed();
    });
}

void WeatherEngine::clearForecast()
{
    m_available = false; m_offline = false; m_error.clear(); m_condition.clear();
    m_temperature.clear(); m_icon.clear(); m_current = {}; m_daily = {}; m_fetchedText.clear(); m_lastUpdated.clear();
}

void WeatherEngine::resetState()
{
    ++m_searchSeq;
    ++m_forecastSeq;
    QPointer<QNetworkReply> sr = m_searchReply;
    QPointer<QNetworkReply> fr = m_forecastReply;
    m_searchReply = nullptr;
    m_forecastReply = nullptr;
    if (sr) sr->abort();
    if (fr) fr->abort();
    m_loading = false;
    m_searching = false;
    m_searchError.clear();
    m_searchResults.clear();
    m_searchResultsReady = false;
    m_searchAnsweredQuery.clear();
    m_recent.clear();
    m_home = {};
    m_viewing = {};
    m_tempUnit = u"C"_s;
    m_windUnit = u"kmh"_s;
    m_place.clear();
    m_prefsLoaded = false;
    m_prefsLoadOk = false;
    m_prefsDirty = false;
    m_serverPrefs = {};
    m_error.clear();
    m_prefsError.clear();
    clearForecast();
    Q_EMIT changed();
}

void WeatherEngine::openLocation(const QVariantMap &loc)
{
    if (loc.isEmpty()) return;
    const double lat = loc.value(u"latitude"_s).toDouble();
    const double lon = loc.value(u"longitude"_s).toDouble();
    if (!validCoord(lat, lon)) return;
    const QString newKey = locationKey(loc);
    const QString oldKey = locationKey(m_viewing);
    const bool same = !m_viewing.isEmpty() && newKey == oldKey;
    m_viewing = loc;
    m_place = loc.value(u"name"_s).toString().trimmed().left(48);
    m_error.clear();
    if (!same) {
        // Show last kept forecast for the new place if there is one, else empty values and waiting state.
        clearForecast();
        loadCachedForecast(loc);
        if (!m_available) {
            m_loading = true;
        }
    }
    // same place: keep old values while loading (reload)
    QVariantList next;
    next.push_back(loc);
    for (const QVariant &v : m_recent) {
        const QVariantMap m = v.toMap();
        if (locationKey(m) == newKey) continue;
        next.push_back(m);
        if (next.size() >= 8) break;
    }
    m_recent = next;
    savePrefsLocal();
    Q_EMIT changed();
    fetchForecast(loc);
}

void WeatherEngine::setAsHome(const QVariantMap &loc)
{
    if (loc.isEmpty()) return;
    m_home = loc;
    openLocation(loc);
    savePrefs();
}

void WeatherEngine::toggleTempUnit()
{
    m_tempUnit = (m_tempUnit == u"C"_s) ? u"F"_s : u"C"_s;
    Q_EMIT changed();
    savePrefs();
}
void WeatherEngine::toggleWindUnit()
{
    m_windUnit = (m_windUnit == u"kmh"_s) ? u"mph"_s : u"kmh"_s;
    Q_EMIT changed();
    savePrefs();
}

void WeatherEngine::loadPrefs()
{
    loadPrefsLocal();
    Q_EMIT changed();
    if (!m_session || !signedIn()) {
        m_loading = false;
        if (!m_viewing.isEmpty()) fetchForecast(m_viewing);
        else Q_EMIT changed();
        return;
    }
    auto *c = m_session->client();
    if (!c) { m_loading = false; Q_EMIT changed(); return; }
    const int seq = ++m_prefsSeq;
    m_prefsLoading = true;
    c->http(u"GET"_s, u"/api/preferences/weather"_s)->then(this, [this, seq](const Taos::Result &r) {
        if (seq != m_prefsSeq) return;
        m_prefsLoading = false;
        if (!r.ok()) {
            m_prefsLoaded = false; m_prefsLoadOk = false;
            if (!m_viewing.isEmpty()) fetchForecast(m_viewing); else { m_loading = false; Q_EMIT changed(); }
            return;
        }
        m_prefsLoaded = true;
        m_prefsLoadOk = true;
        m_serverPrefs = r.value.toObject();
        const QJsonObject o = m_serverPrefs;
        if (!m_prefsDirty) {
            const QJsonObject h = o.value(u"home"_s).toObject();
            if (!h.isEmpty()) {
                QVariantMap hm = h.toVariantMap();
                if (validCoord(hm.value(u"latitude"_s).toDouble(), hm.value(u"longitude"_s).toDouble())) {
                    m_home = hm;
                    if (m_viewing.isEmpty()) m_viewing = m_home;
                    bool has = false;
                    for (const QVariant &v : m_recent) if (locationKey(v.toMap()) == locationKey(m_home)) { has = true; break; }
                    if (!has) m_recent.prepend(m_home);
                }
            }
            const QString tu = o.value(u"tempUnit"_s).toString();
            if (tu == u"C"_s || tu == u"F"_s) m_tempUnit = tu;
            const QString wu = o.value(u"windUnit"_s).toString();
            if (wu == u"kmh"_s || wu == u"mph"_s) m_windUnit = wu;
        } else {
            // Keep local changes; merge into the server record on save.
            const QJsonObject h = o.value(u"home"_s).toObject();
            if (m_home.isEmpty() && !h.isEmpty()) {
                QVariantMap hm = h.toVariantMap();
                if (validCoord(hm.value(u"latitude"_s).toDouble(), hm.value(u"longitude"_s).toDouble())) {
                    m_home = hm;
                    if (m_viewing.isEmpty()) m_viewing = m_home;
                }
            }
        }
        savePrefsLocal();
        Q_EMIT changed();
        if (m_prefsDirty) savePrefs();
        if (!m_viewing.isEmpty()) fetchForecast(m_viewing);
        else { m_loading = false; Q_EMIT changed(); }
    });
}

void WeatherEngine::savePrefs()
{
    savePrefsLocal();
    if (!m_session || !signedIn()) return;
    if (!m_prefsLoadOk) { m_prefsDirty = true; Q_EMIT changed(); return; }
    QJsonObject body = m_serverPrefs;
    if (!m_home.isEmpty()) body.insert(u"home"_s, QJsonObject::fromVariantMap(m_home));
    else body.remove(u"home"_s);
    body.insert(u"tempUnit"_s, m_tempUnit);
    body.insert(u"windUnit"_s, m_windUnit);
    const int seq = m_prefsSeq;
    m_session->client()->http(u"PUT"_s, u"/api/preferences/weather"_s, {}, body)->then(this, [this, seq, body](const Taos::Result &r) {
        if (seq != m_prefsSeq) return;
        if (!r.ok()) {
            m_prefsError = tr("Kept on this computer only. Could not save it on taOS.");
            m_prefsDirty = true;
            Q_EMIT changed();
            return;
        }
        m_prefsDirty = false;
        m_prefsError.clear();
        m_serverPrefs = body;
        Q_EMIT changed();
    });
}
void WeatherEngine::fetchForecast(const QVariantMap &loc)
{
    if (loc.isEmpty()) { m_loading = false; Q_EMIT changed(); return; }
    m_place = loc.value(u"name"_s).toString().trimmed().left(48);
    QUrl u = forecastBase();
    if (!httpsOk(u)) { m_error = tr("Could not load the forecast."); m_loading = false; loadCachedForecast(loc); Q_EMIT changed(); return; }
    QUrlQuery q;
    q.addQueryItem(u"latitude"_s, QString::number(loc.value(u"latitude"_s).toDouble(), 'f', 6));
    q.addQueryItem(u"longitude"_s, QString::number(loc.value(u"longitude"_s).toDouble(), 'f', 6));
    q.addQueryItem(u"current"_s, u"temperature_2m,apparent_temperature,is_day,weather_code,relative_humidity_2m,wind_speed_10m,wind_direction_10m"_s);
    q.addQueryItem(u"daily"_s, u"weather_code,temperature_2m_max,temperature_2m_min,precipitation_sum"_s);
    q.addQueryItem(u"timezone"_s, u"auto"_s);
    q.addQueryItem(u"forecast_days"_s, u"7"_s);
    u.setQuery(q);
    m_loading = true; m_error.clear(); Q_EMIT changed();
    const int seq = ++m_forecastSeq;
    QPointer<QNetworkReply> old = m_forecastReply;
    m_forecastReply = nullptr;
    if (old) old->abort();
    QNetworkRequest req(u);
    req.setHeader(QNetworkRequest::UserAgentHeader, QStringLiteral("taos-weather/1.0"));
    req.setTransferTimeout(15000);
    req.setAttribute(QNetworkRequest::RedirectPolicyAttribute, QNetworkRequest::NoLessSafeRedirectPolicy);
    req.setMaximumRedirectsAllowed(2);
    QNetworkReply *r = m_nam.get(req);
    m_forecastReply = r;
    const QVariantMap reqLoc = loc;
    connect(r, &QNetworkReply::finished, this, [this, seq, reqLoc, r] {
        const QByteArray body = r->read(1024 * 1024 + 1);
        const auto err = r->error();
        const int status = r->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt();
        r->deleteLater();
        if (seq != m_forecastSeq) return;
        m_forecastReply = nullptr;
        if (err != QNetworkReply::NoError || status < 200 || status >= 300 || body.size() > 1024 * 1024) {
            m_loading = false;
            loadCachedForecast(reqLoc);
            if (!m_available) m_error = tr("Could not load the forecast.");
            else m_error.clear();
            Q_EMIT changed(); return;
        }
        QString perr;
        const QVariantMap forecast = parseForecast(body, &perr);
        if (forecast.isEmpty()) {
            m_loading = false;
            loadCachedForecast(reqLoc);
            if (!m_available) m_error = tr("Could not load the forecast.");
            Q_EMIT changed(); return;
        }
        m_loading = false;
        applyForecast(forecast, QDateTime::currentDateTimeUtc(), false);
        saveCachedForecast(reqLoc, forecast);
        Q_EMIT changed();
    });
}

void WeatherEngine::applyForecast(const QVariantMap &forecast, const QDateTime &fetched, bool fromCache)
{
    m_current = forecast.value(u"current"_s).toMap();
    m_daily = forecast.value(u"daily"_s).toList();
    const int code = m_current.value(u"weatherCode"_s).toInt();
    const bool isDay = m_current.value(u"isDay"_s).toBool();
    m_condition = WeatherModel::textForCode(code);
    QString icon = WeatherModel::iconForCode(code);
    if (icon == u"clear"_s || icon == u"partly-cloudy"_s) icon = icon + (isDay ? u"-day"_s : u"-night"_s);
    m_icon = icon;
    m_temperature = QString::number(int(std::lround(m_current.value(u"temperature"_s).toDouble()))) + QChar(0x00B0);
    m_available = !m_current.isEmpty();
    m_offline = fromCache;
    m_fetchedAt = fetched;
    m_lastUpdated = fetched.isValid() ? fetched.toString(Qt::ISODate) : QString();
    m_fetchedText = (fromCache && fetched.isValid()) ? tr("No new forecast right now. This one is from %1, %2.")
              .arg(QLocale().toString(fetched.toLocalTime().date(), u"ddd d MMM"_s),
                   QLocale().toString(fetched.toLocalTime().time(), QLocale::ShortFormat)) : QString();
    m_error.clear();
}

QString WeatherEngine::cacheFileFor(const QVariantMap &loc) const
{
    const QString key = locationKey(loc);
    const QByteArray hash = QCryptographicHash::hash(key.toUtf8(), QCryptographicHash::Sha1).toHex();
    return m_cacheDir + u"/forecast-"_s + QString::fromLatin1(hash) + u".json"_s;
}

void WeatherEngine::saveCachedForecast(const QVariantMap &loc, const QVariantMap &forecast)
{
    QDir().mkpath(m_cacheDir);
    QJsonObject root;
    root.insert(u"location"_s, QJsonObject::fromVariantMap(loc));
    root.insert(u"fetched"_s, QDateTime::currentDateTimeUtc().toString(Qt::ISODate));
    root.insert(u"forecast"_s, QJsonObject::fromVariantMap(forecast));
    QSaveFile f(cacheFileFor(loc));
    if (!f.open(QIODevice::WriteOnly)) return;
    f.write(QJsonDocument(root).toJson(QJsonDocument::Compact));
    f.setPermissions(QFileDevice::ReadOwner | QFileDevice::WriteOwner);
    f.commit();
}



void WeatherEngine::loadCachedForecast(const QVariantMap &loc)
{
    const QString cf = cacheFileFor(loc);
    QFile f(cf);
    if (!f.open(QIODevice::ReadOnly)) return;
    const QByteArray body = f.readAll();
    f.close();
    if (body.size() > 1024 * 1024) return;
    const QJsonDocument doc = QJsonDocument::fromJson(body);
    if (!doc.isObject()) return;
    const QJsonObject root = doc.object();
    const QJsonObject fo = root.value(u"forecast"_s).toObject();
    if (fo.isEmpty()) return;
    const QVariantMap forecast = fo.toVariantMap();
    if (!validForecastMap(forecast)) return;
    const QDateTime fetched = QDateTime::fromString(root.value(u"fetched"_s).toString(), Qt::ISODate);
    if (!fetched.isValid()) return;
    m_place = loc.value(u"name"_s).toString().trimmed().left(48);
    m_viewing = loc;
    applyForecast(forecast, fetched, true);
}


QString WeatherEngine::locationLabel(const QVariantMap &loc) const
{
    QStringList bits;
    const QString name = loc.value(u"name"_s).toString().trimmed();
    const QString admin1 = loc.value(u"admin1"_s).toString().trimmed();
    const QString country = loc.value(u"country"_s).toString().trimmed();
    if (!name.isEmpty()) bits << name;
    if (!admin1.isEmpty()) bits << admin1;
    if (!country.isEmpty()) bits << country;
    return bits.join(u", "_s);
}

bool WeatherEngine::isHome(const QVariantMap &loc) const
{
    if (m_home.isEmpty() || loc.isEmpty()) return false;
    return locationKey(m_home) == locationKey(loc);
}

void WeatherEngine::savePrefsLocal()
{
    QSettings s;
    s.beginGroup(u"weather"_s);
    s.beginGroup(m_who);
    s.setValue(u"tempUnit"_s, m_tempUnit);
    s.setValue(u"windUnit"_s, m_windUnit);
    s.setValue(u"home"_s, QJsonDocument(QJsonObject::fromVariantMap(m_home)).toJson(QJsonDocument::Compact));
    QJsonArray arr;
    for (const QVariant &v : m_recent) arr.push_back(QJsonObject::fromVariantMap(v.toMap()));
    s.setValue(u"recent"_s, QJsonDocument(arr).toJson(QJsonDocument::Compact));
    s.endGroup();
    s.endGroup();
}

void WeatherEngine::loadPrefsLocal()
{
    m_localRead = true;
    QSettings s;
    s.beginGroup(u"weather"_s);
    s.beginGroup(m_who);
    const QString tu = s.value(u"tempUnit"_s).toString();
    if (tu == u"C"_s || tu == u"F"_s) m_tempUnit = tu;
    const QString wu = s.value(u"windUnit"_s).toString();
    if (wu == u"kmh"_s || wu == u"mph"_s) m_windUnit = wu;
    const QByteArray homeB = s.value(u"home"_s).toByteArray();
    const QJsonObject homeO = QJsonDocument::fromJson(homeB).object();
    if (!homeO.isEmpty()) {
        const QVariantMap hm = homeO.toVariantMap();
        const double lat = hm.value(u"latitude"_s).toDouble();
        const double lon = hm.value(u"longitude"_s).toDouble();
        if (hm.contains(u"latitude"_s) && hm.contains(u"longitude"_s) && validCoord(lat, lon)) {
            m_home = hm;
            if (m_viewing.isEmpty()) m_viewing = m_home;
        }
    }
    const QByteArray recentB = s.value(u"recent"_s).toByteArray();
    const QJsonArray arr = QJsonDocument::fromJson(recentB).array();
    QVariantList rec;
    for (const QJsonValue &v : arr) {
        const QVariantMap m = v.toObject().toVariantMap();
        const double lat = m.value(u"latitude"_s).toDouble();
        const double lon = m.value(u"longitude"_s).toDouble();
        if (m.contains(u"latitude"_s) && m.contains(u"longitude"_s) && validCoord(lat, lon)) rec.push_back(m);
        if (rec.size() >= 8) break;
    }
    if (!rec.isEmpty()) m_recent = rec;
    else if (!m_home.isEmpty() && m_recent.isEmpty()) m_recent.push_back(m_home);
    s.endGroup();
    s.endGroup();
}

static void registerWeatherQmlTypes()
{
    qmlRegisterType<WeatherEngine>("Taos.Data", 1, 0, "WeatherEngine");
}
Q_COREAPP_STARTUP_FUNCTION(registerWeatherQmlTypes)

} // namespace Taos::Apps
