// SPDX-License-Identifier: AGPL-3.0-or-later
// TaskEngine integration tests against fake_gpu_controller.py + all 4 sample scenarios.
#include <QFile>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QTcpSocket>
#include <QtTest>

#include "apphost.h"
#include "taskengine.h"

using namespace Qt::StringLiterals;
using namespace Taos::TaskApp;

namespace {
QByteArray httpRaw(quint16 port, const char *method, const QByteArray &path, const QByteArray &body = {})
{
    QTcpSocket s;
    s.connectToHost(u"127.0.0.1"_s, port);
    if (!s.waitForConnected(3000))
        return {};
    s.write(QByteArray(method) + " " + path + " HTTP/1.1\r\nHost: x\r\nConnection: close\r\nContent-Length: "
            + QByteArray::number(body.size()) + "\r\n\r\n" + body);
    s.waitForBytesWritten(3000);
    QByteArray all;
    while (s.waitForReadyRead(3000))
        all += s.readAll();
    all += s.readAll();
    return all.mid(all.indexOf("\r\n\r\n") + 4);
}
} // namespace

class TstTaskEngine : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    quint16 m_port = 0;

    QJsonObject control(const QJsonObject &o)
    {
        return QJsonDocument::fromJson(
                   httpRaw(m_port, "POST", "/__fake/gpu", QJsonDocument(o).toJson(QJsonDocument::Compact)))
            .object();
    }
    QJsonObject fakeState()
    {
        return QJsonDocument::fromJson(httpRaw(m_port, "GET", "/__fake/gpu")).object();
    }
    int countReqs(const QString &method, const QString &path)
    {
        int n = 0;
        for (const QJsonValue &v : fakeState().value(u"reqs"_s).toArray()) {
            const QJsonObject o = v.toObject();
            if (o.value(u"method"_s).toString() == method && o.value(u"path"_s).toString() == path)
                ++n;
        }
        return n;
    }

private Q_SLOTS:
    void initTestCase()
    {
        m_fake = new FakeHost;
        QVERIFY2(m_fake->ok(), "fake gpu controller did not start");
        m_port = m_fake->url().port();
    }

    void cleanupTestCase()
    {
        delete m_fake;
        m_fake = nullptr;
    }

    void init()
    {
        control({{u"reset"_s, true}});
    }

    void sseEventUpdatesLaneAndReconnectRefetches()
    {
        Taos::Client client(hostOptions(m_fake->url()));
        client.setBearerToken(u"test-token"_s);
        TaskEngine eng;
        eng.setClientForTests(&client);
        eng.setWindowVisible(true);
        eng.setRunning(true);

        QTRY_VERIFY_WITH_TIMEOUT(eng.live() && eng.deviceCount() == 2 && eng.waitingCount() == 3, 5000);
        const int devicesBefore = countReqs(u"GET"_s, u"/api/gpu/devices"_s);

        // Push an unloading event over SSE -> job_fox_001 becomes active on lane 0
        control({{u"push"_s, QJsonObject{
            {u"event"_s, u"event"_s},
            {u"data"_s, QJsonObject{
                {u"id"_s, 9101}, {u"ts"_s, 1765836000.0}, {u"job_id"_s, u"job_fox_001"_s},
                {u"state"_s, u"unloading"_s},
                {u"detail"_s, QJsonObject{{u"engine"_s, u"strata"_s}, {u"label"_s, u"Strata"_s}, {u"device"_s, u"GPU-3090-0001"_s}}}}}}}});

        QTRY_VERIFY_WITH_TIMEOUT(eng.activeCount() == 1, 5000);
        const QVariantMap lane0 = eng.lanes().at(0).toMap();
        QVERIFY(lane0.value(u"hasActive"_s).toBool());
        QCOMPARE(lane0.value(u"activeJob"_s).toMap().value(u"id"_s).toString(), u"job_fox_001"_s);

        // Drop SSE stream -> reconnect must trigger refetch
        control({{u"drop_streams"_s, true}});
        QTRY_VERIFY_WITH_TIMEOUT(countReqs(u"GET"_s, u"/api/gpu/devices"_s) > devicesBefore, 5000);
    }

    void optimisticBumpRollsBackOn403WithInlineMessage()
    {
        control({{u"bump_status"_s, 403}});
        Taos::Client client(hostOptions(m_fake->url()));
        client.setBearerToken(u"test-token"_s);
        TaskEngine eng;
        eng.setClientForTests(&client);
        eng.setWindowVisible(true);
        eng.setRunning(true);

        QTRY_VERIFY_WITH_TIMEOUT(eng.deviceCount() == 2 && eng.waitingCount() == 3, 5000);
        // Initially job_fox_001 is first, job_boat_003 is third
        QCOMPARE(eng.lanes().at(0).toMap().value(u"waiting"_s).toList().at(0).toMap().value(u"id"_s).toString(),
                 u"job_fox_001"_s);

        eng.bumpToFront(u"job_boat_003"_s);
        // Optimistically moved to front
        QCOMPARE(eng.lanes().at(0).toMap().value(u"waiting"_s).toList().at(0).toMap().value(u"id"_s).toString(),
                 u"job_boat_003"_s);

        // Server returns 403 -> rolls back and sets inline message
        QTRY_VERIFY_WITH_TIMEOUT(!eng.actionError().isEmpty(), 5000);
        QCOMPARE(eng.actionError(), u"You can only move your own tasks."_s);
        QCOMPARE(eng.lanes().at(0).toMap().value(u"waiting"_s).toList().at(0).toMap().value(u"id"_s).toString(),
                 u"job_fox_001"_s);
    }

    void optimisticRollbackPreservesConcurrentSseUpdate()
    {
        control({{u"bump_status"_s, 403}, {u"hold_bump"_s, true}});
        Taos::Client client(hostOptions(m_fake->url()));
        client.setBearerToken(u"test-token"_s);
        TaskEngine eng;
        eng.setClientForTests(&client);
        eng.setWindowVisible(true);
        eng.setRunning(true);

        QTRY_VERIFY_WITH_TIMEOUT(eng.live() && eng.deviceCount() == 2 && eng.waitingCount() == 3, 5000);

        // Start optimistic bump on job_boat_003 while the 403 response is held
        eng.bumpToFront(u"job_boat_003"_s);
        QCOMPARE(eng.lanes().at(0).toMap().value(u"waiting"_s).toList().at(0).toMap().value(u"id"_s).toString(),
                 u"job_boat_003"_s);

        // While bump is in flight, SSE marks job_fox_001 active on lane 0
        control({{u"push"_s, QJsonObject{
            {u"event"_s, u"event"_s},
            {u"data"_s, QJsonObject{
                {u"id"_s, 9201}, {u"ts"_s, 1765836001.0}, {u"job_id"_s, u"job_fox_001"_s},
                {u"state"_s, u"unloading"_s},
                {u"detail"_s, QJsonObject{{u"engine"_s, u"strata"_s}, {u"label"_s, u"Strata"_s}, {u"device"_s, u"GPU-3090-0001"_s}}}}}}}});
        QTRY_VERIFY_WITH_TIMEOUT(eng.activeCount() == 1, 5000);

        // Release the 403 response -> rollback must NOT clobber job_fox_001's active state
        control({{u"release_bump"_s, true}});
        QTRY_VERIFY_WITH_TIMEOUT(!eng.actionError().isEmpty(), 5000);
        QCOMPARE(eng.activeCount(), 1);
        QCOMPARE(eng.lanes().at(0).toMap().value(u"activeJob"_s).toMap().value(u"id"_s).toString(),
                 u"job_fox_001"_s);
    }

    void missingStreamFallsBackToQueueEndpoints()
    {
        control({{u"fallback_404"_s, true}});
        Taos::Client client(hostOptions(m_fake->url()));
        client.setBearerToken(u"test-token"_s);
        TaskEngine eng;
        eng.setClientForTests(&client);
        eng.setWindowVisible(true);
        eng.setRunning(true);

        QTRY_VERIFY_WITH_TIMEOUT(eng.fallbackMode() && eng.deviceCount() == 2, 5000);
        QVERIFY(countReqs(u"GET"_s, u"/api/gpu/queue"_s) >= 1);
    }

    void sampleScenariosCoverCpuSingleAmdMixedAndSwap()
    {
        TaskEngine eng;

        // 0-GPU CPU-only case
        eng.loadSampleAt(u"cpu"_s, 0.0);
        QVERIFY(eng.sampleMode());
        QCOMPARE(eng.deviceCount(), 0);
        QCOMPARE(eng.allJobs().size(), 1);
        QCOMPARE(eng.headerSummary(), u"No graphics card found"_s);

        // Single AMD card case
        eng.loadSampleAt(u"amd"_s, 8.0);
        QCOMPARE(eng.deviceCount(), 1);
        QCOMPARE(eng.lanes().at(0).toMap().value(u"shortName"_s).toString(), u"RX 7900 XTX"_s);
        QCOMPARE(eng.activeCount(), 1);
        QCOMPARE(eng.waitingCount(), 1);

        // Two mixed cards case (AMD + Intel + waiting for any card)
        eng.loadSampleAt(u"mixed"_s, 8.0);
        QCOMPARE(eng.deviceCount(), 2);
        QCOMPARE(eng.lanes().at(0).toMap().value(u"shortName"_s).toString(), u"RX 7800 XT"_s);
        QCOMPARE(eng.lanes().at(1).toMap().value(u"shortName"_s).toString(), u"A770"_s);
        QCOMPARE(eng.waitingAnyCard().size(), 1);

        // Swap cycle demo fixture mid-run
        eng.loadSampleAt(u"swap"_s, 14.0);
        QCOMPARE(eng.deviceCount(), 2);
        QCOMPARE(eng.activeCount(), 1);
        QCOMPARE(eng.lanes().at(0).toMap().value(u"activeJob"_s).toMap().value(u"activeStepLabel"_s).toString(),
                 u"Creating the image"_s);
    }
};

QTEST_MAIN(TstTaskEngine)
#include "tst_taostask_engine.moc"
