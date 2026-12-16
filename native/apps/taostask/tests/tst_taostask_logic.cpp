// SPDX-License-Identifier: AGPL-3.0-or-later
// Binding reducer test suite for taOStask (design spec section 6).
#include <QFile>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QtTest>

#include "tasklogic.h"

using namespace Qt::StringLiterals;
using namespace Taos::TaskApp;

namespace {
QJsonObject loadFixture()
{
    QFile f(QStringLiteral(TAOSTASK_FIXTURE_PATH));
    if (!f.open(QIODevice::ReadOnly))
        return {};
    return QJsonDocument::fromJson(f.readAll()).object();
}
const TimelineStep *findStep(const JobInfo &j, const QString &key)
{
    for (const auto &s : j.steps)
        if (s.key == key)
            return &s;
    return nullptr;
}
} // namespace

class TstTaskLogic : public QObject
{
    Q_OBJECT
private slots:
    void devicesFrameBuildsTwoIdleLanesInIndexOrder()
    {
        State st;
        const QJsonObject dev1{{u"uuid"_s, u"GPU-b"_s}, {u"index"_s, 1}, {u"name"_s, u"NVIDIA GeForce RTX 3060"_s},
                               {u"total_mb"_s, 12288}, {u"used_mb"_s, 0}, {u"free_mb"_s, 12288}};
        const QJsonObject dev0{{u"uuid"_s, u"GPU-a"_s}, {u"index"_s, 0}, {u"name"_s, u"NVIDIA GeForce RTX 3090"_s},
                               {u"total_mb"_s, 24576}, {u"used_mb"_s, 24034}, {u"free_mb"_s, 542},
                               {u"resident"_s, QJsonArray{QJsonObject{{u"engine"_s, u"strata"_s},
                                                                      {u"label"_s, u"Strata"_s},
                                                                      {u"model"_s, u"Qwen4"_s},
                                                                      {u"vram_mb"_s, 24034},
                                                                      {u"state"_s, u"ready"_s}}}}};
        st = TaskLogic::reduce(st, {u"devices"_s, QJsonObject{{u"devices"_s, QJsonArray{dev1, dev0}}}});
        QCOMPARE(st.devices.size(), 2);
        QCOMPARE(st.devices[0].index, 0);
        QCOMPARE(st.devices[1].index, 1);
        QCOMPARE(TaskLogic::shortCardName(st.devices[0]), u"RTX 3090"_s);
        QCOMPARE(TaskLogic::shortCardName(st.devices[1]), u"RTX 3060"_s);
        QVERIFY(TaskLogic::laneSentence(st.devices[0], nullptr, 100.0).contains(u"is ready"_s));
        QCOMPARE(TaskLogic::laneSentence(st.devices[1], nullptr, 100.0), u"Free and ready for work"_s);
    }

    void queuedJobAppearsInWaitingLineOnlyOnTargetCard()
    {
        const QJsonObject fx = loadFixture();
        QVERIFY(!fx.isEmpty());
        State st;
        st = TaskLogic::reduce(st, {u"devices"_s, QJsonObject{{u"devices"_s, fx.value(u"devices"_s)}}});
        st = TaskLogic::reduce(st, {u"job"_s, QJsonObject{{u"job"_s, fx.value(u"jobs"_s).toArray().at(0)}}});

        const auto w0 = TaskLogic::orderedWaiting(st, u"GPU-3090-0001"_s);
        const auto w1 = TaskLogic::orderedWaiting(st, u"GPU-3060-0002"_s);
        QCOMPARE(w0.size(), 1);
        QCOMPARE(w0[0].id, u"job_fox_001"_s);
        QCOMPARE(w0[0].position, 1);
        QCOMPARE(w1.size(), 0);
    }

    void unloadingPromotesJobInsertsSwapStepsAndHoldsResident()
    {
        const QJsonObject fx = loadFixture();
        State st;
        st = TaskLogic::reduce(st, {u"devices"_s, QJsonObject{{u"devices"_s, fx.value(u"devices"_s)}}});
        st = TaskLogic::reduce(st, {u"job"_s, QJsonObject{{u"job"_s, fx.value(u"jobs"_s).toArray().at(0)}}});
        const QJsonObject ev = fx.value(u"events"_s).toArray().at(1).toObject();
        st = TaskLogic::reduce(st, {u"event"_s, ev});

        QVERIFY(st.jobs.contains(u"job_fox_001"_s));
        const JobInfo &j = st.jobs[u"job_fox_001"_s];
        QVERIFY(j.hadSwap);
        QCOMPARE(j.status, u"starting"_s);
        const TimelineStep *sUnload = findStep(j, u"unload"_s);
        const TimelineStep *sReload = findStep(j, u"reload"_s);
        QVERIFY(sUnload != nullptr);
        QVERIFY(sReload != nullptr);
        QCOMPARE(sUnload->state, u"active"_s);
        QCOMPARE(st.devices[0].residents.size(), 1);
        QCOMPARE(st.devices[0].residents[0].state, u"held"_s);
    }

    void vramFreeCompletesUnloadWithDurationAndStartsEngineStep()
    {
        const QJsonObject fx = loadFixture();
        State st;
        st = TaskLogic::reduce(st, {u"devices"_s, QJsonObject{{u"devices"_s, fx.value(u"devices"_s)}}});
        st = TaskLogic::reduce(st, {u"job"_s, QJsonObject{{u"job"_s, fx.value(u"jobs"_s).toArray().at(0)}}});
        const QJsonArray evs = fx.value(u"events"_s).toArray();
        st = TaskLogic::reduce(st, {u"event"_s, evs.at(0).toObject()});
        st = TaskLogic::reduce(st, {u"event"_s, evs.at(1).toObject()});
        st = TaskLogic::reduce(st, {u"event"_s, evs.at(2).toObject()});

        const JobInfo &j = st.jobs[u"job_fox_001"_s];
        const TimelineStep *sUnload = findStep(j, u"unload"_s);
        const TimelineStep *sStart = findStep(j, u"start"_s);
        QVERIFY(sUnload && sStart);
        QCOMPARE(sUnload->state, u"done"_s);
        QCOMPARE(sUnload->durationS, 2.0);
        QCOMPARE(sStart->state, u"active"_s);
    }

    void fullFixtureReplayMatchesMeasuredDurationsAndFinishesIdle()
    {
        const QJsonObject fx = loadFixture();
        State st;
        st = TaskLogic::reduce(st, {u"devices"_s, QJsonObject{{u"devices"_s, fx.value(u"devices"_s)}}});
        st = TaskLogic::reduce(st, {u"job"_s, QJsonObject{{u"job"_s, fx.value(u"jobs"_s).toArray().at(0)}}});
        for (const QJsonValue &v : fx.value(u"events"_s).toArray())
            st = TaskLogic::reduce(st, {u"event"_s, v.toObject()});

        const JobInfo &j = st.jobs[u"job_fox_001"_s];
        QCOMPARE(j.status, u"done"_s);
        QCOMPARE(findStep(j, u"unload"_s)->durationS, 2.0);
        QCOMPARE(findStep(j, u"start"_s)->durationS, 10.0);
        QCOMPARE(findStep(j, u"run"_s)->durationS, 5.0);
        QCOMPARE(findStep(j, u"cleanup"_s)->durationS, 3.0);
        QCOMPARE(findStep(j, u"reload"_s)->durationS, 37.0);
        QCOMPARE(st.devices[0].residents[0].state, u"ready"_s);
        QCOMPARE(st.devices[0].usedMb, 24034.0);
        QVERIFY(TaskLogic::orderedWaiting(st, u"GPU-3090-0001"_s).isEmpty());
    }

    void failureAtStepFourLeavesLaterStepsHollowWithPlainReason()
    {
        const QJsonObject fx = loadFixture();
        State st;
        st = TaskLogic::reduce(st, {u"devices"_s, QJsonObject{{u"devices"_s, fx.value(u"devices"_s)}}});
        st = TaskLogic::reduce(st, {u"job"_s, QJsonObject{{u"job"_s, fx.value(u"jobs"_s).toArray().at(0)}}});
        const QJsonArray evs = fx.value(u"events"_s).toArray();
        for (int i = 0; i <= 5; ++i)
            st = TaskLogic::reduce(st, {u"event"_s, evs.at(i).toObject()});
        st = TaskLogic::reduce(st, {u"event"_s, QJsonObject{
            {u"id"_s, 2001}, {u"ts"_s, 1765836015.0}, {u"job_id"_s, u"job_fox_001"_s},
            {u"state"_s, u"failed"_s}, {u"detail"_s, QJsonObject{{u"error"_s, u"comfyui did not return an image"_s}}}}});

        const JobInfo &j = st.jobs[u"job_fox_001"_s];
        QCOMPARE(j.status, u"failed"_s);
        QCOMPARE(findStep(j, u"run"_s)->state, u"failed"_s);
        QCOMPARE(findStep(j, u"cleanup"_s)->state, u"waiting"_s);
        const PlainFailure pf = TaskLogic::plainFailure(j.error);
        QCOMPARE(pf.sentence, u"The image engine finished without a picture."_s);
        QCOMPARE(pf.action, u"retry"_s);
    }

    void fatalPlacementRefusalSetsPlacementReasonAndAction()
    {
        State st;
        st = TaskLogic::reduce(st, {u"job"_s, QJsonObject{{u"job"_s, QJsonObject{
            {u"id"_s, u"j_ref"_s}, {u"kind"_s, u"image"_s}, {u"status"_s, u"queued"_s},
            {u"title"_s, u"sunset"_s}, {u"created_at"_s, 100.0}}}}});
        st = TaskLogic::reduce(st, {u"event"_s, QJsonObject{
            {u"id"_s, 3001}, {u"ts"_s, 101.0}, {u"job_id"_s, u"j_ref"_s}, {u"state"_s, u"blocked"_s},
            {u"detail"_s, QJsonObject{{u"fatal"_s, true},
                                      {u"reason"_s, u"ComfyUI is limited to RTX 3060, but its engine runs on RTX 3090"_s}}}}});
        st = TaskLogic::reduce(st, {u"event"_s, QJsonObject{
            {u"id"_s, 3002}, {u"ts"_s, 101.1}, {u"job_id"_s, u"j_ref"_s}, {u"state"_s, u"failed"_s},
            {u"detail"_s, QJsonObject{{u"error"_s, u"ComfyUI is limited to RTX 3060, but its engine runs on RTX 3090"_s}}}}});

        const JobInfo &j = st.jobs[u"j_ref"_s];
        QCOMPARE(j.status, u"failed"_s);
        const PlainFailure pf = TaskLogic::plainFailure(j.error);
        QVERIFY(pf.sentence.contains(u"where things are allowed to run"_s));
        QCOMPARE(pf.action, u"placement"_s);
    }

    void waitingJobsOrderByBandPriorityCreatedAtAndPositionOverride()
    {
        State st;
        auto add = [&](const QString &id, int band, int prio, double created, int pos = -1) {
            QJsonObject j{{u"id"_s, id}, {u"kind"_s, u"image"_s}, {u"status"_s, u"queued"_s},
                          {u"device"_s, u"GPU-1"_s}, {u"band"_s, band}, {u"priority"_s, prio},
                          {u"created_at"_s, created}};
            if (pos >= 0) j.insert(u"position"_s, pos);
            st = TaskLogic::reduce(st, {u"job"_s, QJsonObject{{u"job"_s, j}}});
        };
        add(u"b3"_s, 3, 0, 10.0);
        add(u"b1_late"_s, 1, 0, 20.0);
        add(u"b1_hi"_s, 1, -1, 30.0);
        add(u"b0"_s, 0, 0, 40.0);

        const auto ordered = TaskLogic::orderedWaiting(st, u"GPU-1"_s);
        QCOMPARE(ordered.size(), 4);
        QCOMPARE(ordered[0].id, u"b0"_s);
        QCOMPARE(ordered[1].id, u"b1_hi"_s);
        QCOMPARE(ordered[2].id, u"b1_late"_s);
        QCOMPARE(ordered[3].id, u"b3"_s);

        // When explicit server position is present, position wins
        State stPos;
        auto addPos = [&](const QString &id, int band, int pos) {
            stPos = TaskLogic::reduce(stPos, {u"job"_s, QJsonObject{{u"job"_s, QJsonObject{
                {u"id"_s, id}, {u"status"_s, u"queued"_s}, {u"device"_s, u"GPU-1"_s},
                {u"band"_s, band}, {u"position"_s, pos}, {u"created_at"_s, 10.0}}}}});
        };
        addPos(u"second"_s, 0, 2);
        addPos(u"first"_s, 3, 1);
        const auto posOrd = TaskLogic::orderedWaiting(stPos, u"GPU-1"_s);
        QCOMPARE(posOrd[0].id, u"first"_s);
        QCOMPARE(posOrd[1].id, u"second"_s);
    }

    void jobsWithoutBandOrderFlatAndReportNoBandMetadata()
    {
        State st;
        st = TaskLogic::reduce(st, {u"job"_s, QJsonObject{{u"job"_s, QJsonObject{
            {u"id"_s, u"j2"_s}, {u"status"_s, u"queued"_s}, {u"device"_s, u"GPU-1"_s}, {u"created_at"_s, 20.0}}}}});
        st = TaskLogic::reduce(st, {u"job"_s, QJsonObject{{u"job"_s, QJsonObject{
            {u"id"_s, u"j1"_s}, {u"status"_s, u"queued"_s}, {u"device"_s, u"GPU-1"_s}, {u"created_at"_s, 10.0}}}}});
        const auto list = TaskLogic::orderedWaiting(st, u"GPU-1"_s);
        QCOMPARE(list.size(), 2);
        QCOMPARE(list[0].id, u"j1"_s);
        QCOMPARE(list[1].id, u"j2"_s);
        QVERIFY(!TaskLogic::hasBandMetadata(list));
    }

    void nullVramMarksMemoryUnknownNeverZero()
    {
        const QJsonObject fx = loadFixture();
        State st;
        st = TaskLogic::reduce(st, {u"devices"_s, QJsonObject{{u"devices"_s, fx.value(u"devices"_s)}}});
        QCOMPARE(st.devices.size(), 2);
        QVERIFY(st.devices[0].memoryKnown);
        st = TaskLogic::reduce(st, {u"event"_s, QJsonObject{
            {u"id"_s, 4001}, {u"ts"_s, 100.0}, {u"job_id"_s, u"job_fox_001"_s},
            {u"state"_s, u"vram_baseline_unknown"_s}, {u"vram"_s, QJsonValue::Null}}});
        QVERIFY(!st.devices[0].memoryKnown);
        QCOMPARE(TaskLogic::formatMemoryLine(st.devices[0]), u"Memory use unknown"_s);
    }

    void duplicateEventIdIsIdempotent()
    {
        const QJsonObject fx = loadFixture();
        State st;
        st = TaskLogic::reduce(st, {u"devices"_s, QJsonObject{{u"devices"_s, fx.value(u"devices"_s)}}});
        st = TaskLogic::reduce(st, {u"job"_s, QJsonObject{{u"job"_s, fx.value(u"jobs"_s).toArray().at(0)}}});
        const QJsonObject ev = fx.value(u"events"_s).toArray().at(0).toObject();
        st = TaskLogic::reduce(st, {u"event"_s, ev});
        QVERIFY(st.jobs.contains(u"job_fox_001"_s));
        const int feedBefore = st.feed.size();
        const int eventsBefore = st.jobs[u"job_fox_001"_s].events.size();
        QVERIFY(feedBefore > 0);
        QVERIFY(eventsBefore > 0);
        st = TaskLogic::reduce(st, {u"event"_s, ev});
        QCOMPARE(st.feed.size(), feedBefore);
        QCOMPARE(st.jobs[u"job_fox_001"_s].events.size(), eventsBefore);
    }

    void holdRenewedCreatesNoFeedRowAndChangesNoStep()
    {
        const QJsonObject fx = loadFixture();
        State st;
        st = TaskLogic::reduce(st, {u"devices"_s, QJsonObject{{u"devices"_s, fx.value(u"devices"_s)}}});
        st = TaskLogic::reduce(st, {u"job"_s, QJsonObject{{u"job"_s, fx.value(u"jobs"_s).toArray().at(0)}}});
        st = TaskLogic::reduce(st, {u"event"_s, fx.value(u"events"_s).toArray().at(0).toObject()});
        st = TaskLogic::reduce(st, {u"event"_s, fx.value(u"events"_s).toArray().at(1).toObject()});
        QVERIFY(st.jobs.contains(u"job_fox_001"_s));
        const int feedBefore = st.feed.size();
        QVERIFY(feedBefore > 0);
        st = TaskLogic::reduce(st, {u"event"_s, QJsonObject{
            {u"id"_s, 5001}, {u"ts"_s, 1765836005.0}, {u"job_id"_s, u"job_fox_001"_s},
            {u"state"_s, u"hold_renewed"_s}, {u"detail"_s, QJsonObject{}}}});
        QCOMPARE(st.feed.size(), feedBefore);
        const auto *sUnload = findStep(st.jobs[u"job_fox_001"_s], u"unload"_s);
        QVERIFY(sUnload != nullptr);
        QCOMPARE(sUnload->state, u"active"_s);
    }

    void payloadBuildersMatchContract()
    {
        JobInfo j1; j1.id = u"j1"_s; j1.kind = u"image"_s; j1.band = 1; j1.priority = 5;
        JobInfo j2; j2.id = u"j2"_s; j2.kind = u"image"_s; j2.band = 1; j2.priority = 2;
        const QJsonObject bump = TaskLogic::bumpToFrontPayload(j1, {j1, j2});
        QCOMPARE(bump.value(u"priority"_s).toInt(), 1);
        QCOMPARE(TaskLogic::cancelPath(j1), u"/api/images/jobs/j1"_s);

        const QJsonObject anyP = TaskLogic::placementPayload(true, {}, -1);
        QCOMPARE(anyP.value(u"gpus"_s).toString(), u"any"_s);
        QVERIFY(anyP.value(u"ram_limit_mib"_s).isNull());

        const QJsonObject pinP = TaskLogic::placementPayload(false, {u"GPU-a"_s}, 8192);
        QCOMPARE(pinP.value(u"gpus"_s).toArray().size(), 1);
        QCOMPARE(pinP.value(u"gpus"_s).toArray().at(0).toString(), u"GPU-a"_s);
        QCOMPARE(pinP.value(u"ram_limit_mib"_s).toInt(), 8192);
    }

    void anotherPersonsJobHidesTitleAndDisablesNonAdminActions()
    {
        const JobInfo other = TaskLogic::normaliseJob(QJsonObject{
            {u"id"_s, u"other_1"_s}, {u"kind"_s, u"image"_s}, {u"status"_s, u"queued"_s}, {u"mine"_s, false}});
        QCOMPARE(TaskLogic::displayJobTitle(other), u"Another person's task"_s);
        QVERIFY(!TaskLogic::canActOnJob(other, false));
        QVERIFY(TaskLogic::canActOnJob(other, true));
    }

    void placementEffectSentencesCoverAllCases()
    {
        DeviceInfo d0; d0.uuid = u"GPU-3090"_s; d0.index = 0; d0.name = u"NVIDIA GeForce RTX 3090"_s; d0.connected = true;
        DeviceInfo d1; d1.uuid = u"GPU-3060"_s; d1.index = 1; d1.name = u"NVIDIA GeForce RTX 3060"_s; d1.connected = true;
        QCOMPARE(TaskLogic::placementEffectSentence(u"ComfyUI"_s, true, {}, {d0, d1}),
                 u"ComfyUI can use any graphics card. taOS picks one with room."_s);
        QCOMPARE(TaskLogic::placementEffectSentence(u"ComfyUI"_s, false, {u"GPU-3060"_s}, {d0, d1}),
                 u"ComfyUI will only run on RTX 3060. If that card is busy, its tasks wait."_s);
        QCOMPARE(TaskLogic::placementEffectSentence(u"ComfyUI"_s, false, {u"GPU-3090"_s, u"GPU-3060"_s}, {d0, d1}),
                 u"ComfyUI can use RTX 3090 or RTX 3060, whichever has room first."_s);
    }

    void genericEngineEventsAndReservationWorkWithoutLiterals()
    {
        State st;
        st = TaskLogic::reduce(st, {u"devices"_s, QJsonObject{{u"devices"_s, QJsonArray{
            QJsonObject{{u"uuid"_s, u"GPU-X"_s}, {u"index"_s, 0}, {u"name"_s, u"Card X"_s},
                        {u"total_mb"_s, 16384}, {u"used_mb"_s, 1000}, {u"free_mb"_s, 15384}}}}}});
        st = TaskLogic::reduce(st, {u"job"_s, QJsonObject{{u"job"_s, QJsonObject{
            {u"id"_s, u"j_gen"_s}, {u"kind"_s, u"image"_s}, {u"status"_s, u"queued"_s},
            {u"device"_s, u"GPU-X"_s}, {u"engine"_s, u"gen-img"_s}, {u"created_at"_s, 10.0}}}}});
        st = TaskLogic::reduce(st, {u"event"_s, QJsonObject{
            {u"id"_s, 6001}, {u"ts"_s, 12.0}, {u"job_id"_s, u"j_gen"_s}, {u"state"_s, u"engine_starting"_s},
            {u"detail"_s, QJsonObject{{u"engine"_s, u"gen-img"_s}, {u"label"_s, u"Studio Engine"_s}, {u"reserved_mb"_s, 4096}}}}});

        QCOMPARE(st.devices[0].reservedMb, 4096.0);
        const auto *sWait = findStep(st.jobs[u"j_gen"_s], u"wait"_s);
        const auto *sStart = findStep(st.jobs[u"j_gen"_s], u"start"_s);
        QVERIFY(sWait && sStart);
        QCOMPARE(sWait->doneLabel, u"Waited"_s);
        QCOMPARE(sWait->durationS, 2.0);
        QCOMPARE(sStart->label, u"Starting Studio Engine"_s);

        st = TaskLogic::reduce(st, {u"event"_s, QJsonObject{
            {u"id"_s, 6002}, {u"ts"_s, 17.0}, {u"job_id"_s, u"j_gen"_s}, {u"state"_s, u"engine_ready"_s},
            {u"detail"_s, QJsonObject{{u"engine"_s, u"gen-img"_s}, {u"label"_s, u"Studio Engine"_s}}}}});
        QCOMPARE(st.devices[0].reservedMb, 0.0);
        QCOMPARE(findStep(st.jobs[u"j_gen"_s], u"start"_s)->state, u"done"_s);
        QCOMPARE(findStep(st.jobs[u"j_gen"_s], u"start"_s)->durationS, 5.0);
        QVERIFY(st.feed.first().text.contains(u"Studio Engine ready in 5 s"_s));

        st = TaskLogic::reduce(st, {u"event"_s, QJsonObject{
            {u"id"_s, 6003}, {u"ts"_s, 17.0}, {u"job_id"_s, u"j_gen"_s}, {u"state"_s, u"running"_s}}});
        st = TaskLogic::reduce(st, {u"event"_s, QJsonObject{
            {u"id"_s, 6004}, {u"ts"_s, 22.0}, {u"job_id"_s, u"j_gen"_s}, {u"state"_s, u"engine_stopping"_s}}});
        QCOMPARE(findStep(st.jobs[u"j_gen"_s], u"run"_s)->durationS, 5.0);
        QCOMPARE(findStep(st.jobs[u"j_gen"_s], u"cleanup"_s)->state, u"active"_s);
    }
};

QTEST_GUILESS_MAIN(TstTaskLogic)
#include "tst_taostask_logic.moc"
