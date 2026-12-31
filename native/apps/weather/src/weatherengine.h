// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QDateTime>
#include <QJsonObject>
#include <QNetworkAccessManager>
#include <QObject>
#include <QPointer>
#include <QString>
#include <QUrl>
#include <QVariantList>
#include <QVariantMap>
#include <qqmlintegration.h>

#include "taosqt/client.h"
#include "taosqt/session.h"
#include "weathermodel.h"

namespace Taos::Apps {

class WeatherEngine : public QObject
{
    Q_OBJECT
    Q_PROPERTY(bool loading READ loading NOTIFY changed)
    Q_PROPERTY(bool available READ available NOTIFY changed)
    Q_PROPERTY(bool offline READ offline NOTIFY changed)
    Q_PROPERTY(QString cacheDir READ cacheDir WRITE setCacheDir)
    Q_PROPERTY(QString errorText READ errorText NOTIFY changed)
    Q_PROPERTY(QString prefsError READ prefsError NOTIFY changed)
    Q_PROPERTY(QString place READ place NOTIFY changed)
    Q_PROPERTY(QString condition READ condition NOTIFY changed)
    Q_PROPERTY(QString temperature READ temperature NOTIFY changed)
    Q_PROPERTY(QString icon READ icon NOTIFY changed)
    Q_PROPERTY(QString updated READ updated NOTIFY changed)
    Q_PROPERTY(QString fetchedText READ fetchedText NOTIFY changed)
    Q_PROPERTY(QString tempUnit READ tempUnit NOTIFY changed)
    Q_PROPERTY(QString windUnit READ windUnit NOTIFY changed)
    Q_PROPERTY(bool searching READ searching NOTIFY changed)
    Q_PROPERTY(QString searchError READ searchError NOTIFY changed)
    Q_PROPERTY(QVariantList searchResults READ searchResults NOTIFY changed)
    Q_PROPERTY(bool searchResultsReady READ searchResultsReady NOTIFY changed)
    Q_PROPERTY(QString searchAnsweredQuery READ searchAnsweredQuery NOTIFY changed)
    Q_PROPERTY(QVariantList recent READ recent NOTIFY changed)
    Q_PROPERTY(QVariantMap home READ home NOTIFY changed)
    Q_PROPERTY(QVariantMap viewing READ viewing NOTIFY changed)
    Q_PROPERTY(QVariantMap current READ current NOTIFY changed)
    Q_PROPERTY(QVariantList daily READ daily NOTIFY changed)
    Q_PROPERTY(bool signedIn READ signedIn NOTIFY changed)
    Q_PROPERTY(Taos::Session *session READ session WRITE setSession NOTIFY sessionChanged)
    QML_ELEMENT

public:
    explicit WeatherEngine(QObject *parent = nullptr);

    bool loading() const { return m_loading; }
    bool available() const { return m_available; }
    bool offline() const { return m_offline; }
    QString cacheDir() const { return m_cacheDir; }
    QString errorText() const { return m_error; }
    QString prefsError() const { return m_prefsError; }
    QString place() const { return m_place; }
    QString condition() const { return m_condition; }
    QString temperature() const { return m_temperature; }
    QString icon() const { return m_icon; }
    QString updated() const { return m_available ? m_lastUpdated : QString(); }
    QString fetchedText() const { return m_fetchedText; }
    QString tempUnit() const { return m_tempUnit; }
    QString windUnit() const { return m_windUnit; }
    bool searching() const { return m_searching; }
    QString searchError() const { return m_searchError; }
    QVariantList searchResults() const { return m_searchResults; }
    bool searchResultsReady() const { return m_searchResultsReady; }
    QString searchAnsweredQuery() const { return m_searchAnsweredQuery; }
    QVariantList recent() const { return m_recent; }
    QVariantMap home() const { return m_home; }
    QVariantMap viewing() const { return m_viewing; }
    QVariantMap current() const { return m_current; }
    QVariantList daily() const { return m_daily; }
    bool signedIn() const;
    Taos::Session *session() const { return m_session; }
    void setSession(Taos::Session *s);

    Q_INVOKABLE void refresh();
    Q_INVOKABLE void retry() { refresh(); }
    Q_INVOKABLE void search(const QString &query);
    Q_INVOKABLE void openLocation(const QVariantMap &loc);
    Q_INVOKABLE void setAsHome(const QVariantMap &loc);
    Q_INVOKABLE void toggleTempUnit();
    Q_INVOKABLE void toggleWindUnit();
    Q_INVOKABLE void resetState();
    Q_INVOKABLE QString displayTemp(double celsius) const;
    Q_INVOKABLE QString displayWind(double kmh) const;
    Q_INVOKABLE QString windUnitLabel() const;
    Q_INVOKABLE QString dayLabel(const QString &isoDate, int index) const;
    Q_INVOKABLE QString weatherIcon(int code, bool isDay) const;
    Q_INVOKABLE QString windDirectionLabel(int degrees) const;
    Q_INVOKABLE QString conditionLabel(int code) const;
    Q_INVOKABLE QString locationLabel(const QVariantMap &loc) const;
    Q_INVOKABLE bool isHome(const QVariantMap &loc) const;

    static int cToF(double c);
    static int kmhToMph(double kmh);
    static QVariantList parseSearch(const QByteArray &json);
    static QVariantMap parseForecast(const QByteArray &json, QString *error);

    void setCacheDir(const QString &dir);
    void saveCachedForecast(const QVariantMap &loc, const QVariantMap &forecast);
    void loadCachedForecast(const QVariantMap &loc);
    void savePrefsLocal();
    void loadPrefsLocal();

Q_SIGNALS:
    void changed();
    void sessionChanged();

private:
    void followSession();
    void loadPrefs();
    void savePrefs();
    void fetchForecast(const QVariantMap &loc);
    void applyForecast(const QVariantMap &forecast, const QDateTime &fetched, bool fromCache);
    void clearForecast();
    QString cacheFileFor(const QVariantMap &loc) const;
    static bool validCoord(double lat, double lon);
    static QString locationKey(const QVariantMap &loc);

    QString m_who = QStringLiteral("signed-out");  // whose places and units these are
    bool m_localRead = false;
    bool m_loading = true;
    bool m_offline = false;
    QString m_error;
    QString m_prefsError;
    bool m_available = false;
    QString m_place, m_condition, m_temperature, m_icon;
    QString m_lastUpdated;
    QString m_fetchedText;
    QDateTime m_lastGood;

    QString m_tempUnit = QStringLiteral("C");
    QString m_windUnit = QStringLiteral("kmh");
    bool m_searching = false;
    QString m_searchError;
    QVariantList m_searchResults;
    bool m_searchResultsReady = false;
    QString m_searchAnsweredQuery;
    QVariantList m_recent;
    QVariantMap m_home;
    QVariantMap m_viewing;
    QVariantMap m_current;
    QVariantList m_daily;
    QDateTime m_fetchedAt;

    QNetworkAccessManager m_nam;
    QPointer<QNetworkReply> m_searchReply;
    QPointer<QNetworkReply> m_forecastReply;
    int m_searchSeq = 0;
    int m_forecastSeq = 0;
    QString m_cacheDir;
    QPointer<Taos::Session> m_session;
    bool m_prefsLoaded = false;
    bool m_prefsLoadOk = false;
    bool m_prefsDirty = false;
    bool m_prefsLoading = false;
    int m_prefsSeq = 0;
    QString m_pendingSearch;
    QJsonObject m_serverPrefs;
};

} // namespace Taos::Apps
