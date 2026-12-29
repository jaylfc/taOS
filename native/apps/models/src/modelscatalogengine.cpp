// SPDX-License-Identifier: AGPL-3.0-or-later
#include "modelscatalogengine.h"

#include <QCoreApplication>
#include <QDateTime>
#include <QProcess>
#include <QtQml/qqml.h>

#include "taosqt/api.h"

using namespace Qt::StringLiterals;

namespace Taos::Apps {

namespace {
double nowSeconds() { return double(QDateTime::currentMSecsSinceEpoch()) / 1000.0; }
}

ModelsCatalogEngine::ModelsCatalogEngine(QObject *parent) : QObject(parent)
{
    m_pollTimer.setInterval(1500);
    connect(&m_pollTimer, &QTimer::timeout, this, &ModelsCatalogEngine::pollDownloads);
    m_refreshTimer.setInterval(30000);
    connect(&m_refreshTimer, &QTimer::timeout, this, &ModelsCatalogEngine::refresh);
}

Taos::Client *ModelsCatalogEngine::client() const { return m_session ? m_session->client() : nullptr; }

void ModelsCatalogEngine::on(Taos::Reply *reply, Then then)
{
    const int gen = m_gen;
    reply->then(this, [this, gen, then = std::move(then)](const Taos::Result &r) {
        if (gen == m_gen)
            then(r);
    });
}

void ModelsCatalogEngine::setSession(Taos::Session *s)
{
    if (m_session == s)
        return;
    if (m_session)
        QObject::disconnect(m_session, &Taos::Session::userChanged, this, nullptr);
    m_session = s;
    if (m_session)
        connect(m_session, &Taos::Session::userChanged, this, [this] {
            forget();
            refresh();
        });
    Q_EMIT sessionChanged();
    refresh();
}

void ModelsCatalogEngine::setRunning(bool on)
{
    if (m_running == on)
        return;
    m_running = on;
    Q_EMIT runningChanged();
    syncTimers();
    refresh();
}

void ModelsCatalogEngine::setWindowActive(bool on)
{
    if (m_windowActive == on)
        return;
    m_windowActive = on;
    Q_EMIT windowActiveChanged();
    syncTimers();
}

void ModelsCatalogEngine::syncTimers()
{
    if (m_running && m_windowActive)
        m_refreshTimer.start();
    else
        m_refreshTimer.stop();

    bool hasActive = false;
    for (const auto &d : m_downloads) {
        if (d.status == u"starting"_s || d.status == u"downloading"_s) {
            hasActive = true;
            break;
        }
    }
    if (m_running && hasActive)
        m_pollTimer.start();
    else
        m_pollTimer.stop();
}

void ModelsCatalogEngine::forget()
{
    ++m_gen;
    m_loaded = m_loading = m_forbidden = false;
    m_pendingFetches = 0;
    m_catalogOk = m_workersOk = false;
    m_catalogErr.clear();
    m_errorText.clear();
    m_partialCatalogError.clear();
    m_catalogModels = {};
    m_controllerFiles = {};
    m_workers = {};
    m_downloads.clear();
    m_deleteErrors.clear();
    m_deletingModelId.clear();
    m_pollTimer.stop();
    Q_EMIT changed();
}

bool ModelsCatalogEngine::admin() const
{
    return !m_forbidden && m_session && m_session->user().value(u"is_admin"_s).toBool();
}

void ModelsCatalogEngine::setQuery(const QString &q)
{
    if (m_query == q)
        return;
    m_query = q;
    Q_EMIT changed();
}

void ModelsCatalogEngine::setSourceFilter(const QString &f)
{
    if (m_sourceFilter == f)
        return;
    m_sourceFilter = f;
    m_computerFilter.clear();
    Q_EMIT changed();
}

void ModelsCatalogEngine::setComputerFilter(const QString &c)
{
    if (m_computerFilter == c)
        return;
    m_computerFilter = c;
    Q_EMIT changed();
}

void ModelsCatalogEngine::refresh()
{
    auto *c = client();
    if (!m_running || !c || m_session->state() != Taos::Session::SignedIn)
        return;
    if (!m_machines || m_machines->parent() != c) {
        m_machines = Taos::Machines::of(c);
        connect(m_machines, &Taos::Machines::changed, this, &ModelsCatalogEngine::changed);
    }
    m_machines->refresh();
    if (m_loading)
        return;
    m_loading = true;
    m_pendingFetches = 2;
    m_catalogOk = m_workersOk = false;
    m_catalogErr.clear();
    Q_EMIT changed();

    fetchDownloads();

    on(Taos::Models(c).catalog(), [this](const Taos::Result &r) {
        if (r.ok()) {
            const QJsonObject o = r.value.toObject();
            m_catalogModels = o.value("models"_L1).toArray();
            m_controllerFiles = o.value("downloaded_files"_L1).toArray();
            m_catalogOk = true;
        } else {
            m_catalogErr = r.error.userMessage();
        }
        finishPendingFetch();
    });

    on(Taos::Models(c).workers(), [this](const Taos::Result &r) {
        if (r.ok()) {
            m_workers = r.value.isArray() ? r.value.toArray()
                                          : r.value.toObject().value("workers"_L1).toArray();
            m_workersOk = true;
        }
        finishPendingFetch();
    });
}

void ModelsCatalogEngine::finishPendingFetch()
{
    if (--m_pendingFetches > 0)
        return;
    m_loading = false;
    if (m_catalogOk) {
        m_loaded = true;
        m_errorText.clear();
        m_partialCatalogError.clear();
    } else if (m_workersOk && downloadedCount() > 0) {
        // Main catalogue failed, but worker models are present: keep them and show partial warning.
        m_loaded = true;
        m_errorText.clear();
        m_partialCatalogError = m_catalogErr.isEmpty()
            ? tr("Could not load the model catalogue")
            : m_catalogErr;
    } else if (m_loaded) {
        // Keep the last real list on screen and report the error.
        m_partialCatalogError = m_catalogErr.isEmpty()
            ? tr("Could not refresh models")
            : m_catalogErr;
    } else {
        m_errorText = m_catalogErr.isEmpty()
            ? tr("Could not load models")
            : m_catalogErr;
    }
    Q_EMIT changed();
}

void ModelsCatalogEngine::fetchDownloads()
{
    auto *c = client();
    if (!c)
        return;
    on(Taos::Models(c).downloads(), [this](const Taos::Result &r) {
        if (!r.ok())
            return;
        const QJsonArray arr = r.value.isArray() ? r.value.toArray()
                                                 : r.value.toObject().value("downloads"_L1).toArray();
        bool anyChange = false;
        for (const QJsonValue &v : arr) {
            const QJsonObject d = v.toObject();
            const QString st = d.value("status"_L1).toString();
            if (st != u"starting"_s && st != u"downloading"_s)
                continue;
            const QString dlId = d.value("download_id"_L1).toString(d.value("id"_L1).toString());
            const QString appId = d.value("app_id"_L1).toString(d.value("model_id"_L1).toString());
            const QString key = appId.isEmpty() ? dlId : appId;
            if (key.isEmpty())
                continue;
            DownloadItem item = m_downloads.value(key);
            item.downloadId = dlId;
            item.modelId = appId;
            item.name = d.value("name"_L1).toString(appId.isEmpty() ? dlId : appId);
            item.percent = qBound(0, qRound(d.value("percent"_L1).toDouble()), 100);
            item.status = st;
            item.error.clear();
            if (item.started <= 0)
                item.started = d.value("started_at"_L1).toDouble(nowSeconds());
            m_downloads.insert(key, item);
            anyChange = true;
        }
        if (anyChange) {
            syncTimers();
            Q_EMIT changed();
        }
    });
}

void ModelsCatalogEngine::pollDownloads()
{
    auto *c = client();
    if (!c || !m_running)
        return;
    const QStringList keys = m_downloads.keys();
    for (const QString &key : keys) {
        const auto item = m_downloads.value(key);
        if (item.downloadId.isEmpty() || (item.status != u"starting"_s && item.status != u"downloading"_s))
            continue;
        on(Taos::Models(c).downloadProgress(item.downloadId), [this, key](const Taos::Result &r) {
            if (!m_downloads.contains(key))
                return;
            DownloadItem &it = m_downloads[key];
            if (!r.ok()) {
                if (++it.pollFailures >= 3) {
                    it.status = u"error"_s;
                    it.error = tr("Lost contact with the download");
                    syncTimers();
                    Q_EMIT changed();
                }
                return;
            }
            it.pollFailures = 0;
            const QJsonObject o = r.value.toObject();
            const QString st = o.value("status"_L1).toString();
            it.percent = qBound(0, qRound(o.value("percent"_L1).toDouble(it.percent)), 100);
            if (st == u"complete"_s) {
                m_downloads.remove(key);
                syncTimers();
                Q_EMIT changed();
                refresh();
                return;
            }
            if (st == u"error"_s) {
                it.status = u"error"_s;
                const QString err = o.value("error"_L1).toString();
                it.error = err.isEmpty() ? tr("Download failed") : err;
                syncTimers();
                Q_EMIT changed();
                return;
            }
            it.status = u"downloading"_s;
            Q_EMIT changed();
        });
    }
}

void ModelsCatalogEngine::startDownload(const QString &modelId, const QString &variantId)
{
    if (!admin() || !client())
        return;
    if (variantId.isEmpty()) {
        DownloadItem it = m_downloads.value(modelId);
        it.modelId = modelId;
        it.name = modelId;
        it.status = u"error"_s;
        it.error = tr("No downloadable variant for this model");
        if (it.started <= 0) {
            it.started = nowSeconds();
            it.turn = ++m_turns;
        }
        m_downloads.insert(modelId, it);
        Q_EMIT changed();
        return;
    }
    QString displayName = modelId;
    for (const QJsonValue &v : m_catalogModels) {
        const QJsonObject o = v.toObject();
        if (o.value("id"_L1).toString() == modelId) {
            displayName = o.value("name"_L1).toString(modelId);
            break;
        }
    }
    DownloadItem it = m_downloads.value(modelId); // a retry keeps its place
    if (it.started <= 0) {
        it.started = nowSeconds();
        it.turn = ++m_turns;
    }
    it.downloadId.clear();
    it.error.clear();
    it.pollFailures = 0;
    it.modelId = modelId;
    it.name = displayName;
    it.percent = 0;
    it.status = u"starting"_s;
    m_downloads.insert(modelId, it);
    Q_EMIT changed();

    on(Taos::Models(client()).startDownload(modelId, variantId), [this, modelId](const Taos::Result &r) {
        if (!m_downloads.contains(modelId))
            return;
        if (!r.ok()) {
            if (r.error.httpStatus() == 403)
                m_forbidden = true;
            m_downloads[modelId].status = u"error"_s;
            m_downloads[modelId].error = r.error.userMessage();
            syncTimers();
            Q_EMIT changed();
            return;
        }
        const QString dlId = r.value.toObject().value("download_id"_L1).toString();
        if (dlId.isEmpty()) {
            m_downloads[modelId].status = u"error"_s;
            m_downloads[modelId].error = tr("The download could not be started");
            syncTimers();
            Q_EMIT changed();
            return;
        }
        m_downloads[modelId].downloadId = dlId;
        m_downloads[modelId].status = u"downloading"_s;
        syncTimers();
        Q_EMIT changed();
    });
}

void ModelsCatalogEngine::retryDownload(const QString &modelId)
{
    if (!admin() || !client() || modelId.isEmpty())
        return;
    QString variantId;
    double smallestMb = 0;
    for (const QJsonValue &v : m_catalogModels) {
        const QJsonObject m = v.toObject();
        if (m.value("id"_L1).toString() != modelId)
            continue;
        for (const QJsonValue &vv : m.value("variants"_L1).toArray()) {
            const QJsonObject vo = vv.toObject();
            const double sz = vo.value("size_mb"_L1).toDouble();
            if (variantId.isEmpty() || (sz > 0 && (smallestMb <= 0 || sz < smallestMb))) {
                variantId = vo.value("id"_L1).toString();
                if (sz > 0)
                    smallestMb = sz;
            }
        }
        break;
    }
    startDownload(modelId, variantId);
}

void ModelsCatalogEngine::dismissDownload(const QString &modelId)
{
    if (modelId.isEmpty())
        return;
    bool removed = m_downloads.remove(modelId) > 0;
    if (!removed) {
        for (auto it = m_downloads.begin(); it != m_downloads.end(); ++it) {
            if (it.value().downloadId == modelId || it.value().modelId == modelId) {
                m_downloads.erase(it);
                removed = true;
                break;
            }
        }
    }
    if (removed) {
        syncTimers();
        Q_EMIT changed();
    }
}

void ModelsCatalogEngine::deleteModel(const QString &modelId)
{
    if (!admin() || !client() || modelId.isEmpty())
        return;
    m_deletingModelId = modelId;
    m_deleteErrors.remove(modelId);
    Q_EMIT changed();
    on(Taos::Models(client()).deleteModel(modelId), [this, modelId](const Taos::Result &r) {
        m_deletingModelId.clear();
        if (!r.ok()) {
            if (r.error.httpStatus() == 403)
                m_forbidden = true;
            m_deleteErrors.insert(modelId, r.error.userMessage());
            Q_EMIT changed();
            return;
        }
        Q_EMIT changed();
        refresh();
    });
}

bool ModelsCatalogEngine::openClusterApp()
{
    return QProcess::startDetached(u"taos-cluster"_s, {u"--page"_s, u"machines"_s, u"--sheet"_s, u"add"_s});
}

static void registerModelsCatalogQmlTypes()
{
    qmlRegisterType<ModelsCatalogEngine>("Taos.Data", 1, 0, "ModelsCatalogEngine");
}
Q_COREAPP_STARTUP_FUNCTION(registerModelsCatalogQmlTypes)

} // namespace Taos::Apps
