// SPDX-License-Identifier: AGPL-3.0-or-later
// Engine tests for the unified Models app: ModelsCatalogEngine (On your computers)
// and OfflineModelEngine (Offline model).
#include "apphost.h"
#include "modelscatalogengine.h"
#include "offlinemodelengine.h"
#include "providersengine.h"

using namespace Qt::StringLiterals;
using Taos::Apps::ModelsCatalogEngine;
using Taos::Apps::OfflineModelEngine;
using Taos::Apps::ProvidersEngine;

class TstModelsEngine : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    std::unique_ptr<AppHost> m_host;
    std::unique_ptr<ModelsCatalogEngine> m_catalog;
    std::unique_ptr<OfflineModelEngine> m_offline;
    std::unique_ptr<ProvidersEngine> m_providers;

    void open(const QJsonObject &config = {})
    {
        m_catalog.reset();
        m_offline.reset();
        m_providers.reset();
        m_host.reset();
        m_fake->config({{u"reset"_s, true}});
        m_fake->config({{u"seed"_s, u"design"_s}, {u"member"_s, false}, {u"fail"_s, QJsonValue()}, {u"delay_ms"_s, 0}});
        if (!config.isEmpty())
            m_fake->config(config);
        m_host = std::make_unique<AppHost>(m_fake->url(), u"alex"_s, u"hunter2-secret-pw"_s, u"my.taos.models"_s);
        QVERIFY(m_host->waitSignedIn());
        m_catalog = std::make_unique<ModelsCatalogEngine>();
        m_catalog->setSession(&m_host->session());
        m_catalog->setRunning(true);
        m_offline = std::make_unique<OfflineModelEngine>();
        m_offline->setSession(&m_host->session());
        m_offline->setRunning(true);
        m_providers = std::make_unique<ProvidersEngine>();
        m_providers->setSession(&m_host->session());
        m_providers->setRunning(true);
    }

private Q_SLOTS:
    void initTestCase()
    {
        m_fake = new FakeHost;
        QVERIFY(m_fake->ok());
    }
    void cleanupTestCase()
    {
        m_catalog.reset();
        m_offline.reset();
        m_providers.reset();
        m_host.reset();
        delete m_fake;
    }

    void loadsCatalogAndRealComputerNames()
    {
        open();
        QVERIFY(waitFor([this] { return m_catalog->loaded() && !m_catalog->loading(); }));
        QVERIFY(m_catalog->errorText().isEmpty());
        QVERIFY(m_catalog->partialCatalogError().isEmpty());
        // Real computer names from /api/cluster/workers, never raw IP addresses.
        const QStringList names = m_catalog->computerNames();
        QVERIFY(names.contains(u"Studio PC"_s));
        QVERIFY(names.contains(u"Lab Mac"_s));
        for (const QString &n : names)
            QVERIFY(!n.contains(u"192.168"_s));
        QCOMPARE(m_catalog->downloadedModels().size(), 3);
        QCOMPARE(m_catalog->availableModels().size(), 2);
    }

    void restoresRunningDownloadsOnOpen()
    {
        QJsonObject activeDl{
            {u"dl-running"_s, QJsonObject{
                {u"id"_s, u"dl-running"_s},
                {u"percent"_s, 42},
                {u"status"_s, u"downloading"_s},
            }}
        };
        open({{u"downloads"_s, activeDl}});
        QVERIFY(waitFor([this] { return m_catalog->loaded() && !m_catalog->activeDownloads().isEmpty(); }));
        const QVariantMap dl = m_catalog->activeDownloads().first().toMap();
        QCOMPARE(dl.value(u"downloadId"_s).toString(), u"dl-running"_s);
        QCOMPARE(dl.value(u"percent"_s).toInt(), 42);
    }

    void partialFailureShowsWorkersAndNoSampleDataOnTotalFailure()
    {
        // Only /api/models fails: workers still load and partialCatalogError is set.
        open({{u"fail"_s, QJsonObject{{u"path"_s, u"/api/models"_s}, {u"status"_s, 500}, {u"times"_s, 10}}}});
        QVERIFY(waitFor([this] { return m_catalog->loaded() && !m_catalog->loading(); }));
        QVERIFY(!m_catalog->partialCatalogError().isEmpty());
        QCOMPARE(m_catalog->downloadedModels().size(), 2); // 2 worker models
        QCOMPARE(m_catalog->availableModels().size(), 0);  // NEVER mock/sample data

        // Empty workers + failing /api/models: errorText set, zero sample data.
        open({{u"workers"_s, QJsonArray()},
              {u"fail"_s, QJsonObject{{u"path"_s, u"/api/models"_s}, {u"status"_s, 500}, {u"times"_s, 10}}}});
        QVERIFY(waitFor([this] { return !m_catalog->loading() && !m_catalog->errorText().isEmpty(); }));
        QVERIFY(!m_catalog->loaded());
        QCOMPARE(m_catalog->availableModels().size(), 0);
    }

    void offlineModelLicenceGateAndToggle()
    {
        open();
        QVERIFY(waitFor([this] { return m_offline->loaded(); }));
        QVERIFY(m_offline->available());
        QVERIFY(m_offline->needsLicence());
        QVERIFY(!m_offline->enabled());

        // Switching on while licence unaccepted is blocked.
        m_offline->setEnabled(true);
        QVERIFY(!m_offline->enabled());

        // Accept licence, then enable.
        m_offline->acceptLicence();
        QVERIFY(waitFor([this] { return !m_offline->busy() && !m_offline->needsLicence(); }));
        m_offline->setEnabled(true);
        QVERIFY(waitFor([this] { return !m_offline->busy() && m_offline->enabled() && m_offline->modelRunning(); }));
    }

    void localEngineShowsNotRequiredKeyTextAndGroupsSplit()
    {
        open();
        QVERIFY(waitFor([this] { return m_providers->loaded() && !m_providers->loading(); }));
        QCOMPARE(m_providers->row(u"Ollama"_s).value(u"keyWords"_s).toString(), u"Not required"_s);
        QCOMPARE(m_providers->cloudGroups().size(), 1);
        QCOMPARE(m_providers->computerGroups().size(), 2);
    }

    void controllerNameUsesRealMachineNameNotThisComputerWhenRemote()
    {
        // Desktop sits on another machine ("DeskPC"), controller is "Hearth".
        open({{u"this_computer"_s, QJsonObject{
            {u"device_id"_s, u"dev-desk"_s},
            {u"device_name"_s, u"DeskPC"_s},
            {u"controller"_s, QJsonObject{
                {u"device_id"_s, u"dev-pi"_s},
                {u"device_name"_s, u"Hearth"_s},
                {u"is_controller"_s, true},
            }},
        }}});
        QVERIFY(waitFor([this] { return m_catalog->loaded() && m_catalog->controllerName().contains(u"Hearth"_s); }));
        QVERIFY(!m_catalog->controllerName().contains(u"this computer"_s, Qt::CaseInsensitive));
        QVERIFY(!m_catalog->downloadedModels().first().toMap().value(u"computer"_s).toString().contains(u"this computer"_s, Qt::CaseInsensitive));
    }

    void retryDownloadWorksWhileSearchHidesModelAndDismissClearsFailed()
    {
        open();
        QVERIFY(waitFor([this] { return m_catalog->loaded() && !m_catalog->loading(); }));
        // Force a failed download on qwen3-8b, then filter search so availableModels is empty.
        m_fake->config({{u"fail"_s, QJsonObject{{u"path"_s, u"/api/models/download"_s}, {u"status"_s, 500}, {u"times"_s, 1}}}});
        m_catalog->startDownload(u"qwen3-8b"_s, u"q4_k_m"_s);
        QVERIFY(waitFor([this] {
            return !m_catalog->activeDownloads().isEmpty()
                && m_catalog->activeDownloads().first().toMap().value(u"status"_s).toString() == u"error"_s;
        }));

        // Type a search that hides qwen3-8b from availableModels.
        m_catalog->setQuery(u"zzz-nothing"_s);
        QCOMPARE(m_catalog->availableModels().size(), 0);

        // retryDownload must still find qwen3-8b in the unfiltered catalogue and start it.
        m_catalog->retryDownload(u"qwen3-8b"_s);
        QVERIFY(waitFor([this] {
            return !m_catalog->activeDownloads().isEmpty()
                && m_catalog->activeDownloads().first().toMap().value(u"status"_s).toString() == u"downloading"_s;
        }));

        // dismissDownload removes it from activeDownloads.
        m_catalog->dismissDownload(u"qwen3-8b"_s);
        QCOMPARE(m_catalog->activeDownloads().size(), 0);
    }

    void providerPriorityIsExposedAndEditableInPlace()
    {
        open();
        QVERIFY(waitFor([this] { return m_providers->loaded() && !m_providers->loading(); }));
        QCOMPARE(m_providers->row(u"OpenRouter"_s).value(u"priority"_s).toInt(), 99);
        QSignalSpy spy(m_providers.get(), &ProvidersEngine::done);
        m_providers->setPriority(u"OpenRouter"_s, 5);
        QVERIFY(waitFor([&] { return !spy.isEmpty(); }));
        QVERIFY(spy.first().at(1).toBool());
        QCOMPARE(m_providers->row(u"OpenRouter"_s).value(u"priority"_s).toInt(), 5);
    }
};

QTEST_MAIN(TstModelsEngine)
#include "tst_models_engine.moc"
