// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// Engine for the "On your computers" page of the native Models app:
// downloaded models (controller + cluster workers by real computer name),
// active downloads (restored on open from GET /api/models/downloads), and
// the shared model catalogue + installer (GET /api/models, POST /api/models/download).
#include <QHash>
#include <QJsonArray>
#include <QJsonObject>
#include <QObject>
#include <QPointer>
#include <QTimer>
#include <QVariantList>
#include <QVariantMap>
#include <functional>

#include "taosqt/client.h"
#include "taosqt/machines.h"
#include "taosqt/session.h"

namespace Taos::Apps {

class ModelsCatalogEngine : public QObject
{
    Q_OBJECT
    Q_PROPERTY(Taos::Session *session READ session WRITE setSession NOTIFY sessionChanged)
    Q_PROPERTY(bool running READ running WRITE setRunning NOTIFY runningChanged)
    Q_PROPERTY(bool windowActive READ windowActive WRITE setWindowActive NOTIFY windowActiveChanged)
    Q_PROPERTY(bool loaded READ loaded NOTIFY changed)
    Q_PROPERTY(bool loading READ loading NOTIFY changed)
    Q_PROPERTY(QString errorText READ errorText NOTIFY changed)
    Q_PROPERTY(QString partialCatalogError READ partialCatalogError NOTIFY changed)
    Q_PROPERTY(bool admin READ admin NOTIFY changed)
    Q_PROPERTY(QString query READ query WRITE setQuery NOTIFY changed)
    Q_PROPERTY(QString sourceFilter READ sourceFilter WRITE setSourceFilter NOTIFY changed)
    Q_PROPERTY(QString computerFilter READ computerFilter WRITE setComputerFilter NOTIFY changed)
    Q_PROPERTY(QString controllerName READ controllerName NOTIFY changed)
    Q_PROPERTY(QStringList computerNames READ computerNames NOTIFY changed)
    Q_PROPERTY(QVariantList downloadedModels READ downloadedModels NOTIFY changed)
    Q_PROPERTY(QVariantList activeDownloads READ activeDownloads NOTIFY changed)
    Q_PROPERTY(QVariantList availableModels READ availableModels NOTIFY changed)
    Q_PROPERTY(int downloadedCount READ downloadedCount NOTIFY changed)

public:
    explicit ModelsCatalogEngine(QObject *parent = nullptr);

    Taos::Session *session() const { return m_session; }
    void setSession(Taos::Session *s);
    bool running() const { return m_running; }
    void setRunning(bool on);
    bool windowActive() const { return m_windowActive; }
    void setWindowActive(bool on);

    bool loaded() const { return m_loaded; }
    bool loading() const { return m_loading; }
    QString errorText() const { return m_errorText; }
    QString partialCatalogError() const { return m_partialCatalogError; }
    bool admin() const;

    QString query() const { return m_query; }
    void setQuery(const QString &q);
    QString sourceFilter() const { return m_sourceFilter; }
    void setSourceFilter(const QString &f);
    QString computerFilter() const { return m_computerFilter; }
    void setComputerFilter(const QString &c);

    QString controllerName() const;
    QStringList computerNames() const;
    QVariantList downloadedModels() const;
    QVariantList activeDownloads() const;
    QVariantList availableModels() const;
    int downloadedCount() const;

    Q_INVOKABLE void refresh();
    Q_INVOKABLE void startDownload(const QString &modelId, const QString &variantId);
    Q_INVOKABLE void retryDownload(const QString &modelId);
    Q_INVOKABLE void dismissDownload(const QString &modelId);
    Q_INVOKABLE void deleteModel(const QString &modelId);
    Q_INVOKABLE bool openClusterApp();

Q_SIGNALS:
    void sessionChanged();
    void runningChanged();
    void windowActiveChanged();
    void changed();

private:
    using Then = std::function<void(const Taos::Result &)>;

    Taos::Client *client() const;
    void forget();
    void on(Taos::Reply *reply, Then then);
    void fetchDownloads();
    void pollDownloads();
    void syncTimers();
    void finishPendingFetch();

    struct DownloadItem {
        QString downloadId;
        QString modelId;
        QString name;
        int percent = 0;
        QString status; // starting, downloading, complete, error
        QString error;
        int pollFailures = 0;
        double started = 0; // seconds since 1970, the controller's own where it says
        int turn = 0;       // the order among those started here
    };

    QPointer<Taos::Session> m_session;
    QPointer<Taos::Machines> m_machines;
    bool m_running = false, m_windowActive = false;
    bool m_loaded = false, m_loading = false, m_forbidden = false;
    int m_pendingFetches = 0;
    bool m_catalogOk = false;
    bool m_workersOk = false;
    QString m_catalogErr;
    QString m_errorText, m_partialCatalogError;
    QString m_query, m_sourceFilter = QStringLiteral("all"), m_computerFilter;
    QJsonArray m_catalogModels, m_controllerFiles, m_workers;
    QHash<QString, DownloadItem> m_downloads; // keyed by modelId (or downloadId)
    QHash<QString, QString> m_deleteErrors;   // keyed by modelId
    QString m_deletingModelId;
    QTimer m_pollTimer;
    QTimer m_refreshTimer;
    int m_gen = 0;
    int m_turns = 0;
};

} // namespace Taos::Apps
