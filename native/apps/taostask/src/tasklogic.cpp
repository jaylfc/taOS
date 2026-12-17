// SPDX-License-Identifier: AGPL-3.0-or-later
#include "tasklogic.h"

#include <algorithm>
#include <cmath>

using namespace Qt::StringLiterals;

namespace Taos::TaskApp {

namespace {

QString titleCaseWord(const QString &raw)
{
    if (raw.isEmpty())
        return {};
    QString out = raw.trimmed();
    if (!out.isEmpty())
        out[0] = out[0].toUpper();
    return out;
}

double jsonNumber(const QJsonObject &obj, const QString &key, double fallback = 0.0)
{
    const QJsonValue v = obj.value(key);
    if (v.isDouble())
        return v.toDouble();
    if (v.isString()) {
        bool ok = false;
        const double d = v.toString().toDouble(&ok);
        if (ok)
            return d;
    }
    return fallback;
}

int jsonInt(const QJsonObject &obj, const QString &key, int fallback = -1)
{
    const QJsonValue v = obj.value(key);
    if (v.isDouble())
        return qRound(v.toDouble());
    if (v.isString()) {
        bool ok = false;
        const int n = v.toString().toInt(&ok);
        if (ok)
            return n;
    }
    return fallback;
}

TimelineStep makeStep(const QString &key, const QString &label,
                      const QString &activeSentence, const QString &doneLabel,
                      const QString &state = u"waiting"_s)
{
    TimelineStep s;
    s.key = key;
    s.label = label;
    s.activeSentence = activeSentence;
    s.doneLabel = doneLabel;
    s.state = state;
    return s;
}

QList<TimelineStep> buildBaseSteps(const JobInfo &job)
{
    QList<TimelineStep> steps;
    steps.append(makeStep(u"wait"_s, u"Waiting"_s,
                          u"Waiting for its turn"_s, u"Waited"_s));
    steps.append(makeStep(u"start"_s, u"Starting the image engine"_s,
                          u"Starting the image engine"_s, u"Engine started"_s));
    steps.append(makeStep(u"run"_s, u"Creating the image"_s,
                          u"Creating the image"_s, u"Image made"_s));
    steps.append(makeStep(u"cleanup"_s, u"Cleaning up"_s,
                          u"Cleaning up and giving the memory back"_s, u"Cleaned up"_s));
    if (!job.chatRef.isEmpty()) {
        steps.append(makeStep(u"post"_s, u"Sending to chat"_s,
                              u"Sending the image to the chat"_s, u"Sent to chat"_s));
    }
    steps.append(makeStep(u"done"_s, u"Done"_s,
                          u"Done"_s, u"Done"_s));
    return steps;
}

TimelineStep *findStepMut(JobInfo &job, const QString &key)
{
    for (auto &s : job.steps) {
        if (s.key == key)
            return &s;
    }
    return nullptr;
}

const TimelineStep *findStepConst(const JobInfo &job, const QString &key)
{
    for (const auto &s : job.steps) {
        if (s.key == key)
            return &s;
    }
    return nullptr;
}

void ensureSteps(JobInfo &job)
{
    if (!job.steps.isEmpty())
        return;
    job.steps = buildBaseSteps(job);
    if (job.status == u"queued"_s || job.status == u"blocked"_s) {
        if (auto *w = findStepMut(job, u"wait"_s)) {
            w->state = u"active"_s;
            w->startedAt = job.createdAt;
        }
    } else if (job.status == u"done"_s) {
        for (auto &s : job.steps)
            s.state = u"done"_s;
    }
}

void ensureSwapSteps(JobInfo &job, const QString &engineLabel)
{
    ensureSteps(job);
    const QString label = engineLabel.isEmpty() ? u"Model"_s : engineLabel;
    job.hadSwap = true;
    job.swappedEngineLabel = label;

    if (auto *u = findStepMut(job, u"unload"_s)) {
        u->activeSentence = u"Making room: %1 is stepping aside"_s.arg(label);
    } else {
        int insertAt = 1;
        for (int i = 0; i < job.steps.size(); ++i) {
            if (job.steps[i].key == u"wait"_s) {
                insertAt = i + 1;
                break;
            }
        }
        job.steps.insert(insertAt, makeStep(u"unload"_s, u"Making room"_s,
                                            u"Making room: %1 is stepping aside"_s.arg(label),
                                            u"Made room"_s));
    }

    if (auto *r = findStepMut(job, u"reload"_s)) {
        r->label = u"Bringing %1 back"_s.arg(label);
        r->activeSentence = u"Bringing %1 back"_s.arg(label);
        r->doneLabel = u"%1 is back"_s.arg(label);
    } else {
        int insertAt = job.steps.size() - 1;
        for (int i = 0; i < job.steps.size(); ++i) {
            if (job.steps[i].key == u"cleanup"_s) {
                insertAt = i + 1;
                break;
            }
        }
        job.steps.insert(insertAt, makeStep(u"reload"_s,
                                            u"Bringing %1 back"_s.arg(label),
                                            u"Bringing %1 back"_s.arg(label),
                                            u"%1 is back"_s.arg(label)));
    }
}

void finishStep(State &st, JobInfo &job, const QString &key, double ts,
                const QString &overrideDoneLabel = {})
{
    auto *s = findStepMut(job, key);
    if (!s || s->state == u"done"_s)
        return;
    s->state = u"done"_s;
    s->finishedAt = ts;
    if (s->startedAt > 0.0 && ts >= s->startedAt) {
        s->durationS = ts - s->startedAt;
        if (!job.engine.isEmpty())
            st.stepDurationHistory.insert(u"%1:%2"_s.arg(job.engine, key), s->durationS);
        if (key == u"reload"_s && s->durationS > 0.0)
            st.lastReloadS = s->durationS;
    } else if (s->durationS < 0.0) {
        s->durationS = 0.0;
    }
    if (!overrideDoneLabel.isEmpty())
        s->doneLabel = overrideDoneLabel;
}

void startStep(JobInfo &job, const QString &key, double ts)
{
    auto *s = findStepMut(job, key);
    if (!s)
        return;
    if (s->state == u"active"_s || s->state == u"done"_s)
        return;
    s->state = u"active"_s;
    if (s->startedAt <= 0.0)
        s->startedAt = ts;
}

int findDeviceIndex(const State &st, const QString &deviceRef)
{
    if (deviceRef.isEmpty())
        return -1;
    for (int i = 0; i < st.devices.size(); ++i) {
        const auto &d = st.devices[i];
        if (d.uuid == deviceRef || QString::number(d.index) == deviceRef)
            return i;
    }
    return -1;
}

void pushFeed(State &st, const QString &id, double ts, const QString &text,
              const QString &cardName, const QString &tone = u"neutral"_s)
{
    if (text.isEmpty())
        return;
    FeedEntry e;
    e.id = id;
    e.ts = ts;
    e.text = text;
    e.cardName = cardName;
    e.tone = tone;
    st.feed.prepend(e);
    while (st.feed.size() > 100)
        st.feed.removeLast();
}

bool deviceMatchesJob(const DeviceInfo &dev, const JobInfo &job)
{
    if (job.device.isEmpty())
        return false;
    return dev.uuid == job.device || QString::number(dev.index) == job.device;
}

} // namespace

DeviceInfo TaskLogic::normaliseDevice(const QJsonObject &obj)
{
    DeviceInfo d;
    d.uuid = obj.value(u"uuid"_s).toString();
    d.index = jsonInt(obj, u"index"_s, 0);
    d.name = obj.value(u"name"_s).toString();
    d.totalMb = jsonNumber(obj, u"total_mb"_s, 0.0);
    d.reservedMb = jsonNumber(obj, u"reserved_mb"_s, 0.0);
    const QJsonValue usedVal = obj.value(u"used_mb"_s);
    if (usedVal.isNull() || obj.value(u"memory_known"_s).toBool(true) == false) {
        d.memoryKnown = false;
    } else {
        d.memoryKnown = true;
        d.usedMb = jsonNumber(obj, u"used_mb"_s, 0.0);
        if (obj.contains(u"free_mb"_s) && !obj.value(u"free_mb"_s).isNull())
            d.freeMb = jsonNumber(obj, u"free_mb"_s, 0.0);
        else
            d.freeMb = std::max(0.0, d.totalMb - d.usedMb);
    }
    d.connected = obj.value(u"connected"_s).toBool(true);
    d.temperatureC = jsonInt(obj, u"temperature_c"_s, -1);
    d.powerW = jsonInt(obj, u"power_w"_s, -1);
    d.powerLimitW = jsonInt(obj, u"power_limit_w"_s, -1);
    d.utilizationPct = jsonInt(obj, u"utilization_pct"_s, -1);
    d.holderJobId = obj.value(u"holder_job_id"_s).toString();

    const QJsonArray residents = obj.value(u"resident"_s).toArray();
    for (const QJsonValue &rv : residents) {
        const QJsonObject ro = rv.toObject();
        ResidentInfo r;
        r.engine = ro.value(u"engine"_s).toString();
        r.label = ro.value(u"label"_s).toString();
        if (r.label.isEmpty())
            r.label = titleCaseWord(r.engine);
        r.model = ro.value(u"model"_s).toString();
        r.vramMb = ro.contains(u"vram_mb"_s) && !ro.value(u"vram_mb"_s).isNull()
                       ? jsonNumber(ro, u"vram_mb"_s, -1.0)
                       : -1.0;
        r.state = ro.value(u"state"_s).toString(u"ready"_s);
        r.exclusive = ro.value(u"exclusive"_s).toBool(false);
        r.heldBy = ro.value(u"held_by"_s).toString();
        r.etaS = jsonInt(ro, u"eta_s"_s, -1);
        r.waiting = jsonInt(ro, u"waiting"_s, -1);
        d.residents.append(r);
    }
    return d;
}

JobInfo TaskLogic::normaliseJob(const QJsonObject &obj)
{
    JobInfo j;
    j.id = obj.value(u"id"_s).toString();
    j.kind = obj.value(u"kind"_s).toString(u"image"_s);
    j.status = obj.value(u"status"_s).toString(u"queued"_s);
    j.title = obj.value(u"title"_s).toString();
    j.prompt = obj.value(u"prompt"_s).toString();
    j.size = obj.value(u"size"_s).toString();

    if (obj.contains(u"band"_s) && !obj.value(u"band"_s).isNull()) {
        j.band = jsonInt(obj, u"band"_s, -1);
        j.hasBand = (j.band >= 0);
    }
    j.aged = obj.value(u"aged"_s).toBool(false);
    j.priority = jsonInt(obj, u"priority"_s, 0);
    if (obj.contains(u"position"_s) && !obj.value(u"position"_s).isNull())
        j.position = jsonInt(obj, u"position"_s, -1);

    j.device = obj.value(u"device"_s).toString();
    if (j.device.isEmpty() && obj.value(u"device"_s).isDouble())
        j.device = QString::number(qRound(obj.value(u"device"_s).toDouble()));
    j.engine = obj.value(u"engine"_s).toString();
    j.model = obj.value(u"model"_s).toString();

    if (obj.value(u"requester"_s).isObject()) {
        const QJsonObject req = obj.value(u"requester"_s).toObject();
        j.requesterKind = req.value(u"kind"_s).toString();
        j.requesterId = req.value(u"id"_s).toString();
        j.requesterName = req.value(u"name"_s).toString();
    } else if (obj.contains(u"requester_name"_s)) {
        j.requesterName = obj.value(u"requester_name"_s).toString();
    }
    j.mine = obj.value(u"mine"_s).toBool(false);
    j.chatRef = obj.value(u"chat_ref"_s).toString();
    j.error = obj.value(u"error"_s).toString();
    j.resultUrl = obj.value(u"result_url"_s).toString();
    j.createdAt = jsonNumber(obj, u"created_at"_s, 0.0);
    j.startedAt = jsonNumber(obj, u"started_at"_s, 0.0);
    j.finishedAt = jsonNumber(obj, u"finished_at"_s, 0.0);
    j.updatedAt = jsonNumber(obj, u"updated_at"_s, j.createdAt);

    ensureSteps(j);
    return j;
}

JobEvent TaskLogic::normaliseEvent(const QJsonObject &obj, const QString &fallbackJobId)
{
    JobEvent ev;
    ev.id = static_cast<qint64>(jsonNumber(obj, u"id"_s, 0.0));
    ev.ts = jsonNumber(obj, u"ts"_s, 0.0);
    ev.jobId = obj.value(u"job_id"_s).toString(fallbackJobId);
    ev.state = obj.value(u"state"_s).toString();
    ev.detail = obj.value(u"detail"_s).toObject();
    if (obj.contains(u"vram"_s)) {
        ev.hasVram = true;
        if (obj.value(u"vram"_s).isNull())
            ev.vramNull = true;
        else if (obj.value(u"vram"_s).isArray())
            ev.vram = obj.value(u"vram"_s).toArray();
    }
    return ev;
}

QueueConfig TaskLogic::normaliseConfig(const QJsonObject &obj)
{
    const QJsonObject src = obj.value(u"config"_s).isObject() ? obj.value(u"config"_s).toObject() : obj;
    QueueConfig c;
    c.agingAfterS = jsonInt(src, u"aging_after_s"_s, c.agingAfterS);
    c.agingAfterMaintenanceS = jsonInt(src, u"aging_after_maintenance_s"_s, c.agingAfterMaintenanceS);
    c.maxWaitS = jsonInt(src, u"max_wait_s"_s, c.maxWaitS);
    c.bundleMaxJobs = jsonInt(src, u"bundle_max_jobs"_s, c.bundleMaxJobs);
    c.bundleMaxS = jsonInt(src, u"bundle_max_s"_s, c.bundleMaxS);
    c.baselineMarginMb = jsonInt(src, u"baseline_margin_mb"_s, c.baselineMarginMb);
    if (src.contains(u"gpu_image_engine"_s))
        c.gpuImageEngine = src.value(u"gpu_image_engine"_s).toString(c.gpuImageEngine);
    if (src.value(u"image_engines"_s).isArray()) {
        c.imageEngines.clear();
        for (const QJsonValue &v : src.value(u"image_engines"_s).toArray()) {
            const QString s = v.toString();
            if (!s.isEmpty())
                c.imageEngines.append(s);
        }
        if (c.imageEngines.isEmpty())
            c.imageEngines = {c.gpuImageEngine};
    }
    return c;
}

PlacementRecord TaskLogic::normalisePlacement(const QJsonObject &obj)
{
    PlacementRecord p;
    p.kind = obj.value(u"kind"_s).toString(u"engine"_s);
    p.id = obj.value(u"id"_s).toString();
    p.name = obj.value(u"name"_s).toString();
    if (p.name.isEmpty())
        p.name = titleCaseWord(p.id);
    const QJsonValue gpusVal = obj.value(u"gpus"_s);
    if (gpusVal.isArray()) {
        p.anyCard = false;
        for (const QJsonValue &v : gpusVal.toArray()) {
            if (v.isString())
                p.gpus.append(v.toString());
            else if (v.isDouble())
                p.gpus.append(QString::number(qRound(v.toDouble())));
        }
        if (p.gpus.isEmpty())
            p.anyCard = true;
    } else {
        p.anyCard = true;
    }
    if (obj.contains(u"ram_limit_mib"_s) && !obj.value(u"ram_limit_mib"_s).isNull())
        p.ramLimitMib = jsonInt(obj, u"ram_limit_mib"_s, -1);
    return p;
}

State TaskLogic::reduce(const State &prev, const Frame &frame)
{
    State st = prev;

    if (frame.type == u"devices"_s) {
        const QJsonArray arr = frame.payload.value(u"devices"_s).toArray();
        QList<DeviceInfo> next;
        QSet<QString> seenUuids;
        for (const QJsonValue &v : arr) {
            DeviceInfo d = normaliseDevice(v.toObject());
            seenUuids.insert(d.uuid);
            // Preserve active holderJobId if omitted by snapshot
            for (const auto &old : prev.devices) {
                if (old.uuid == d.uuid && d.holderJobId.isEmpty() && !old.holderJobId.isEmpty()) {
                    const auto it = st.jobs.constFind(old.holderJobId);
                    if (it != st.jobs.constEnd()
                        && (it->status == u"starting"_s || it->status == u"running"_s))
                        d.holderJobId = old.holderJobId;
                }
            }
            next.append(d);
        }
        // Keep previously connected cards that disappeared as dimmed disconnected lanes (Section 8)
        for (DeviceInfo old : prev.devices) {
            if (!old.uuid.isEmpty() && !seenUuids.contains(old.uuid)) {
                old.connected = false;
                next.append(old);
            }
        }
        std::sort(next.begin(), next.end(), [](const DeviceInfo &a, const DeviceInfo &b) {
            return a.index < b.index;
        });
        st.devices = next;
        return st;
    }

    if (frame.type == u"jobs"_s) {
        const QJsonArray arr = frame.payload.value(u"jobs"_s).toArray();
        for (const QJsonValue &v : arr)
            st = reduce(st, {u"job"_s, QJsonObject{{u"job"_s, v.toObject()}}});
        return st;
    }

    if (frame.type == u"job"_s) {
        const QJsonObject jObj = frame.payload.value(u"job"_s).isObject()
                                     ? frame.payload.value(u"job"_s).toObject()
                                     : frame.payload;
        JobInfo incoming = normaliseJob(jObj);
        if (incoming.id.isEmpty())
            return st;

        if (st.jobs.contains(incoming.id)) {
            JobInfo &cur = st.jobs[incoming.id];
            cur.kind = incoming.kind;
            cur.status = incoming.status;
            if (!incoming.title.isEmpty()) cur.title = incoming.title;
            if (!incoming.prompt.isEmpty()) cur.prompt = incoming.prompt;
            if (!incoming.size.isEmpty()) cur.size = incoming.size;
            if (incoming.hasBand) {
                cur.band = incoming.band;
                cur.hasBand = true;
            }
            cur.aged = incoming.aged;
            cur.priority = incoming.priority;
            if (incoming.position >= 0) cur.position = incoming.position;
            if (!incoming.device.isEmpty()) cur.device = incoming.device;
            if (!incoming.engine.isEmpty()) cur.engine = incoming.engine;
            if (!incoming.model.isEmpty()) cur.model = incoming.model;
            if (!incoming.requesterName.isEmpty()) {
                cur.requesterKind = incoming.requesterKind;
                cur.requesterId = incoming.requesterId;
                cur.requesterName = incoming.requesterName;
            }
            cur.mine = cur.mine || incoming.mine;
            if (!incoming.chatRef.isEmpty() && cur.chatRef.isEmpty()) {
                cur.chatRef = incoming.chatRef;
                if (!findStepMut(cur, u"post"_s)) {
                    int doneIdx = cur.steps.size() - 1;
                    if (doneIdx >= 0) {
                        cur.steps.insert(doneIdx, makeStep(u"post"_s, u"Sending to chat"_s,
                                                           u"Sending the image to the chat"_s,
                                                           u"Sent to chat"_s));
                    }
                }
            }
            if (!incoming.error.isEmpty()) cur.error = incoming.error;
            if (!incoming.resultUrl.isEmpty()) cur.resultUrl = incoming.resultUrl;
            if (incoming.createdAt > 0.0 && cur.createdAt <= 0.0) cur.createdAt = incoming.createdAt;
            if (incoming.startedAt > 0.0) cur.startedAt = incoming.startedAt;
            if (incoming.finishedAt > 0.0) cur.finishedAt = incoming.finishedAt;
            if (incoming.updatedAt > 0.0) cur.updatedAt = incoming.updatedAt;
        } else {
            st.jobs.insert(incoming.id, incoming);
        }

        // Attach embedded events if present in job detail
        if (jObj.value(u"events"_s).isArray()) {
            for (const QJsonValue &ev : jObj.value(u"events"_s).toArray()) {
                QJsonObject eo = ev.toObject();
                if (!eo.contains(u"job_id"_s))
                    eo.insert(u"job_id"_s, incoming.id);
                st = reduce(st, {u"event"_s, eo});
            }
        }
        return st;
    }

    if (frame.type == u"config"_s) {
        st.config = normaliseConfig(frame.payload);
        return st;
    }

    if (frame.type == u"placements"_s) {
        const QJsonArray arr = frame.payload.value(u"placements"_s).isArray()
                                   ? frame.payload.value(u"placements"_s).toArray()
                                   : frame.payload.value(u"items"_s).toArray();
        st.placements.clear();
        for (const QJsonValue &v : arr)
            st.placements.append(normalisePlacement(v.toObject()));
        return st;
    }

    if (frame.type == u"event"_s) {
        const JobEvent ev = normaliseEvent(frame.payload);
        if (ev.id > 0 && st.seenEventIds.contains(ev.id))
            return prev;
        if (ev.id > 0)
            st.seenEventIds.insert(ev.id);

        // Apply VRAM snapshot (or null -> memory unknown)
        if (ev.vramNull || ev.state == u"vram_baseline_unknown"_s) {
            int targetIdx = -1;
            const QString detailDev = ev.detail.value(u"device"_s).toString();
            if (!detailDev.isEmpty())
                targetIdx = findDeviceIndex(st, detailDev);
            if (targetIdx < 0 && st.jobs.contains(ev.jobId))
                targetIdx = findDeviceIndex(st, st.jobs[ev.jobId].device);
            if (targetIdx >= 0) {
                st.devices[targetIdx].memoryKnown = false;
            } else {
                for (auto &d : st.devices)
                    d.memoryKnown = false;
            }
        } else if (ev.hasVram && !ev.vram.isEmpty()) {
            for (const QJsonValue &vv : ev.vram) {
                const QJsonObject vo = vv.toObject();
                const QString uuid = vo.value(u"uuid"_s).toString();
                const int idx = jsonInt(vo, u"index"_s, -1);
                for (auto &d : st.devices) {
                    if ((!uuid.isEmpty() && d.uuid == uuid) || (idx >= 0 && d.index == idx)) {
                        d.memoryKnown = true;
                        const double tot = jsonNumber(vo, u"total_mb"_s, d.totalMb);
                        if (tot > 0.0)
                            d.totalMb = tot;
                        d.usedMb = jsonNumber(vo, u"used_mb"_s, d.usedMb);
                        if (vo.contains(u"reserved_mb"_s))
                            d.reservedMb = jsonNumber(vo, u"reserved_mb"_s, 0.0);
                        if (vo.contains(u"free_mb"_s) && !vo.value(u"free_mb"_s).isNull())
                            d.freeMb = jsonNumber(vo, u"free_mb"_s, 0.0);
                        else
                            d.freeMb = std::max(0.0, d.totalMb - d.usedMb);
                    }
                }
            }
        }

        // hold_renewed: no feed row, no step change, no state mutation
        if (ev.state == u"hold_renewed"_s)
            return st;

        // Ensure job exists
        if (!ev.jobId.isEmpty() && !st.jobs.contains(ev.jobId)) {
            JobInfo synth;
            synth.id = ev.jobId;
            synth.kind = u"image"_s;
            synth.status = u"queued"_s;
            synth.createdAt = ev.ts;
            synth.updatedAt = ev.ts;
            synth.device = ev.detail.value(u"device"_s).toString();
            ensureSteps(synth);
            st.jobs.insert(ev.jobId, synth);
        }

        if (ev.jobId.isEmpty() || !st.jobs.contains(ev.jobId))
            return st;

        JobInfo &job = st.jobs[ev.jobId];
        ensureSteps(job);
        if (ev.id > 0 && job.seenEventIds.contains(ev.id))
            return st;
        if (ev.id > 0)
            job.seenEventIds.insert(ev.id);
        job.events.append(ev);
        if (ev.ts > 0.0)
            job.updatedAt = ev.ts;

        const QString detailDev = ev.detail.value(u"device"_s).toString();
        if (job.device.isEmpty() && !detailDev.isEmpty())
            job.device = detailDev;

        int devIdx = findDeviceIndex(st, job.device);
        if (devIdx < 0 && !detailDev.isEmpty())
            devIdx = findDeviceIndex(st, detailDev);
        const QString cardName = (devIdx >= 0) ? shortCardName(st.devices[devIdx]) : QString{};
        const QString feedId = u"%1_%2"_s.arg(ev.id).arg(ev.state);

        if (ev.state == u"queued"_s) {
            job.status = u"queued"_s;
            if (auto *w = findStepMut(job, u"wait"_s)) {
                w->state = u"active"_s;
                if (w->startedAt <= 0.0)
                    w->startedAt = ev.ts;
            }
            const QString who = (job.mine && job.requesterKind == u"person"_s)
                                    ? u"You"_s
                                    : (!job.requesterName.isEmpty() ? job.requesterName
                                                                    : (job.mine ? u"You"_s : QString{}));
            if (!who.isEmpty())
                pushFeed(st, feedId, ev.ts, u"%1 asked for an image"_s.arg(who), cardName);
        } else if (ev.state == u"blocked"_s) {
            const bool fatal = ev.detail.value(u"fatal"_s).toBool(false);
            const QString reason = ev.detail.value(u"reason"_s).toString();
            job.blockedReason = reason;
            job.blockedFatal = fatal;
            if (fatal) {
                job.status = u"failed"_s;
                job.error = reason;
                job.finishedAt = ev.ts;
                if (auto *w = findStepMut(job, u"wait"_s)) {
                    w->state = u"failed"_s;
                    w->note = plainFailure(reason).sentence;
                }
                pushFeed(st, feedId, ev.ts, plainFailure(reason).sentence, cardName, u"danger"_s);
            } else {
                job.status = u"blocked"_s;
                if (auto *w = findStepMut(job, u"wait"_s)) {
                    w->state = u"active"_s;
                    w->note = u"Waiting for %1. Another task is using it."_s.arg(
                        cardName.isEmpty() ? u"a graphics card"_s : cardName);
                }
            }
        } else if (ev.state == u"unloading"_s) {
            const QString eng = ev.detail.value(u"engine"_s).toString();
            QString label = ev.detail.value(u"label"_s).toString();
            if (label.isEmpty() && devIdx >= 0 && !st.devices[devIdx].residents.isEmpty()) {
                for (const auto &r : st.devices[devIdx].residents) {
                    if (eng.isEmpty() || r.engine.compare(eng, Qt::CaseInsensitive) == 0) {
                        label = r.label;
                        break;
                    }
                }
            }
            if (label.isEmpty())
                label = titleCaseWord(eng);
            job.swappedEngine = eng;
            ensureSwapSteps(job, label);
            finishStep(st, job, u"wait"_s, ev.ts);
            startStep(job, u"unload"_s, ev.ts);
            job.status = u"starting"_s;
            if (job.startedAt <= 0.0)
                job.startedAt = ev.ts;

            if (devIdx >= 0) {
                DeviceInfo &dev = st.devices[devIdx];
                dev.holderJobId = job.id;
                const double resMb = jsonNumber(ev.detail, u"reserved_mb"_s, -1.0);
                if (resMb >= 0.0)
                    dev.reservedMb = resMb;
                const int eta = jsonInt(ev.detail, u"eta_s"_s, qRound(st.lastReloadS));
                const int waitingChats = jsonInt(ev.detail, u"waiting"_s, -1);
                for (auto &r : dev.residents) {
                    if (eng.isEmpty() || r.engine.compare(eng, Qt::CaseInsensitive) == 0) {
                        r.state = u"held"_s;
                        r.heldBy = job.id;
                        r.etaS = eta;
                        if (waitingChats >= 0)
                            r.waiting = waitingChats;
                    }
                }
            }
        } else if (ev.state == u"vram_free"_s) {
            finishStep(st, job, u"wait"_s, ev.ts);
            double unloadDur = -1.0;
            if (auto *u = findStepMut(job, u"unload"_s)) {
                finishStep(st, job, u"unload"_s, ev.ts);
                unloadDur = u->durationS;
            }
            startStep(job, u"start"_s, ev.ts);
            job.status = u"starting"_s;
            if (job.startedAt <= 0.0)
                job.startedAt = ev.ts;
            if (devIdx >= 0) {
                DeviceInfo &dev = st.devices[devIdx];
                dev.holderJobId = job.id;
                for (auto &r : dev.residents) {
                    if (r.heldBy == job.id || r.state == u"unloading"_s || r.state == u"held"_s) {
                        r.state = u"held"_s;
                        r.vramMb = 0.0;
                    }
                }
            }
            if (unloadDur >= 0.0) {
                const QString engLabel = job.swappedEngineLabel.isEmpty() ? u"Model"_s : job.swappedEngineLabel;
                pushFeed(st, feedId, ev.ts,
                         u"%1 went to sleep in %2"_s.arg(engLabel, formatDuration(unloadDur)),
                         cardName);
            }
        } else if (ev.state == u"comfy_starting"_s || ev.state == u"engine_starting"_s) {
            finishStep(st, job, u"wait"_s, ev.ts);
            finishStep(st, job, u"unload"_s, ev.ts);
            const QString engLabel = ev.detail.value(u"label"_s).toString();
            if (!engLabel.isEmpty()) {
                if (auto *stStep = findStepMut(job, u"start"_s)) {
                    stStep->label = u"Starting %1"_s.arg(engLabel);
                    stStep->activeSentence = u"Starting %1"_s.arg(engLabel);
                    stStep->doneLabel = u"%1 started"_s.arg(engLabel);
                }
            }
            startStep(job, u"start"_s, ev.ts);
            job.status = u"starting"_s;
            if (job.startedAt <= 0.0)
                job.startedAt = ev.ts;
            if (devIdx >= 0) {
                st.devices[devIdx].holderJobId = job.id;
                const double resMb = jsonNumber(ev.detail, u"reserved_mb"_s, -1.0);
                if (resMb >= 0.0)
                    st.devices[devIdx].reservedMb = resMb;
            }
        } else if (ev.state == u"comfy_ready"_s || ev.state == u"engine_ready"_s) {
            finishStep(st, job, u"start"_s, ev.ts);
            if (devIdx >= 0)
                st.devices[devIdx].reservedMb = 0.0;
            const QString engLabel = ev.detail.value(u"label"_s).toString();
            if (const auto *s = findStepConst(job, u"start"_s)) {
                pushFeed(st, feedId, ev.ts,
                         u"%1 ready in %2"_s.arg(engLabel.isEmpty() ? u"Engine"_s : engLabel,
                                                 formatDuration(s->durationS)),
                         cardName);
            }
        } else if (ev.state == u"running"_s) {
            finishStep(st, job, u"wait"_s, ev.ts);
            finishStep(st, job, u"unload"_s, ev.ts);
            finishStep(st, job, u"start"_s, ev.ts);
            startStep(job, u"run"_s, ev.ts);
            job.status = u"running"_s;
            if (job.startedAt <= 0.0)
                job.startedAt = ev.ts;
            if (devIdx >= 0) {
                st.devices[devIdx].holderJobId = job.id;
                st.devices[devIdx].reservedMb = 0.0;
            }
        } else if (ev.state == u"freeing"_s || ev.state == u"comfy_stopping"_s || ev.state == u"engine_stopping"_s) {
            const bool runWasActive = findStepConst(job, u"run"_s)
                                      && findStepConst(job, u"run"_s)->state == u"active"_s;
            finishStep(st, job, u"run"_s, ev.ts);
            if (runWasActive) {
                if (const auto *r = findStepConst(job, u"run"_s)) {
                    pushFeed(st, feedId, ev.ts,
                             u"Image made in %1"_s.arg(formatDuration(r->durationS)),
                             cardName, u"success"_s);
                }
            }
            startStep(job, u"cleanup"_s, ev.ts);
        } else if (ev.state == u"comfy_stopped"_s || ev.state == u"engine_stopped"_s) {
            // Cleanup continues until vram_returned
        } else if (ev.state == u"vram_returned"_s) {
            finishStep(st, job, u"cleanup"_s, ev.ts);
            if (devIdx >= 0)
                st.devices[devIdx].reservedMb = 0.0;
            if (!job.hadSwap && findStepMut(job, u"post"_s))
                startStep(job, u"post"_s, ev.ts);
        } else if (ev.state == u"comfy_stop_failed"_s || ev.state == u"engine_stop_failed"_s) {
            const QString engLabel = ev.detail.value(u"label"_s).toString();
            const QString msg = engLabel.isEmpty()
                                    ? u"The engine did not close properly. taOS carried on."_s
                                    : u"%1 did not close properly. taOS carried on."_s.arg(engLabel);
            if (auto *c = findStepMut(job, u"cleanup"_s)) {
                c->state = u"problem"_s;
                c->note = msg;
            }
            pushFeed(st, feedId, ev.ts, msg, cardName, u"warning"_s);
        } else if (ev.state == u"vram_not_returned"_s) {
            if (auto *c = findStepMut(job, u"cleanup"_s)) {
                c->state = u"problem"_s;
                c->note = u"The card kept some memory after the task. taOS carried on."_s;
            }
            pushFeed(st, feedId, ev.ts,
                     u"The card kept some memory after the task. taOS carried on."_s,
                     cardName, u"warning"_s);
        } else if (ev.state == u"reloading"_s) {
            finishStep(st, job, u"cleanup"_s, ev.ts);
            const QString eng = ev.detail.value(u"engine"_s).toString(job.swappedEngine);
            const QString label = ev.detail.value(u"label"_s).toString(
                job.swappedEngineLabel.isEmpty() ? titleCaseWord(eng) : job.swappedEngineLabel);
            ensureSwapSteps(job, label);
            startStep(job, u"reload"_s, ev.ts);
            if (devIdx >= 0) {
                const int eta = jsonInt(ev.detail, u"eta_s"_s, qRound(st.lastReloadS));
                for (auto &r : st.devices[devIdx].residents) {
                    if (eng.isEmpty() || r.engine.compare(eng, Qt::CaseInsensitive) == 0) {
                        r.state = u"loading"_s;
                        r.etaS = eta;
                    }
                }
            }
        } else if (ev.state == u"reloaded"_s) {
            finishStep(st, job, u"reload"_s, ev.ts);
            const QString eng = ev.detail.value(u"engine"_s).toString(job.swappedEngine);
            const QString label = job.swappedEngineLabel.isEmpty() ? titleCaseWord(eng) : job.swappedEngineLabel;
            if (const auto *rel = findStepConst(job, u"reload"_s)) {
                pushFeed(st, feedId, ev.ts,
                         u"%1 is back after %2"_s.arg(label, formatDuration(rel->durationS)),
                         cardName, u"success"_s);
            }
            if (devIdx >= 0) {
                DeviceInfo &dev = st.devices[devIdx];
                for (auto &r : dev.residents) {
                    if (eng.isEmpty() || r.engine.compare(eng, Qt::CaseInsensitive) == 0) {
                        r.state = u"ready"_s;
                        r.heldBy.clear();
                        r.etaS = -1;
                        r.waiting = -1;
                        if (dev.memoryKnown && dev.usedMb > 0.0)
                            r.vramMb = dev.usedMb;
                    }
                }
            }
            if (findStepMut(job, u"post"_s))
                startStep(job, u"post"_s, ev.ts);
        } else if (ev.state == u"reload_failed"_s) {
            const QString label = job.swappedEngineLabel.isEmpty() ? u"Model"_s : job.swappedEngineLabel;
            const QString msg = u"%1 did not come back. Open %1 to start it again."_s.arg(label);
            if (auto *rel = findStepMut(job, u"reload"_s)) {
                rel->state = u"failed"_s;
                rel->note = msg;
            }
            if (devIdx >= 0) {
                for (auto &r : st.devices[devIdx].residents) {
                    if (job.swappedEngine.isEmpty()
                        || r.engine.compare(job.swappedEngine, Qt::CaseInsensitive) == 0) {
                        r.state = u"failed"_s;
                    }
                }
            }
            pushFeed(st, feedId, ev.ts, msg, cardName, u"danger"_s);
        } else if (ev.state == u"posted"_s) {
            finishStep(st, job, u"post"_s, ev.ts);
            pushFeed(st, feedId, ev.ts, u"Image sent to the chat"_s, cardName, u"success"_s);
        } else if (ev.state == u"post_failed"_s) {
            const QString msg = u"The image was made but could not be sent to the chat. Find it in Tasks."_s;
            if (auto *p = findStepMut(job, u"post"_s)) {
                p->state = u"problem"_s;
                p->note = msg;
            }
            pushFeed(st, feedId, ev.ts, msg, cardName, u"warning"_s);
        } else if (ev.state == u"done"_s) {
            finishStep(st, job, u"cleanup"_s, ev.ts);
            if (findStepConst(job, u"reload"_s) && findStepConst(job, u"reload"_s)->state == u"active"_s)
                finishStep(st, job, u"reload"_s, ev.ts);
            if (findStepConst(job, u"post"_s) && findStepConst(job, u"post"_s)->state == u"active"_s)
                finishStep(st, job, u"post"_s, ev.ts);
            job.status = u"done"_s;
            job.finishedAt = ev.ts;
            const double totalS = (job.startedAt > 0.0 && ev.ts >= job.startedAt)
                                      ? (ev.ts - job.startedAt)
                                      : ((job.createdAt > 0.0 && ev.ts >= job.createdAt) ? (ev.ts - job.createdAt) : 0.0);
            if (auto *d = findStepMut(job, u"done"_s)) {
                d->state = u"done"_s;
                d->finishedAt = ev.ts;
                d->durationS = totalS;
                d->doneLabel = u"Done in %1"_s.arg(formatDuration(totalS));
            }
            if (devIdx >= 0 && st.devices[devIdx].holderJobId == job.id)
                st.devices[devIdx].holderJobId.clear();
        } else if (ev.state == u"failed"_s) {
            const QString err = ev.detail.value(u"error"_s).toString(
                ev.detail.value(u"reason"_s).toString(job.error));
            job.status = u"failed"_s;
            job.error = err;
            job.finishedAt = ev.ts;
            const PlainFailure pf = plainFailure(err);
            bool marked = false;
            for (auto &s : job.steps) {
                if (s.state == u"active"_s) {
                    s.state = u"failed"_s;
                    s.finishedAt = ev.ts;
                    s.note = pf.sentence;
                    marked = true;
                    break;
                }
            }
            if (!marked) {
                // If already failed at wait (e.g. fatal blocked -> failed), preserve failed step
                bool alreadyFailed = false;
                for (const auto &s : job.steps) {
                    if (s.state == u"failed"_s) {
                        alreadyFailed = true;
                        break;
                    }
                }
                if (!alreadyFailed && !job.steps.isEmpty()) {
                    job.steps.first().state = u"failed"_s;
                    job.steps.first().note = pf.sentence;
                }
            }
            if (devIdx >= 0 && st.devices[devIdx].holderJobId == job.id)
                st.devices[devIdx].holderJobId.clear();
            pushFeed(st, feedId, ev.ts, u"Stopped: %1"_s.arg(pf.sentence), cardName, u"danger"_s);
        } else if (ev.state == u"cancelled"_s) {
            job.status = u"cancelled"_s;
            job.finishedAt = ev.ts;
            if (devIdx >= 0 && st.devices[devIdx].holderJobId == job.id)
                st.devices[devIdx].holderJobId.clear();
            pushFeed(st, feedId, ev.ts, u"Task cancelled"_s, cardName, u"neutral"_s);
        }
        // free_skipped, vram_baseline_unknown, hold_renew_failed, unknown:
        // kept in job.events for Technical details only (Section 5.2).

        return st;
    }

    return st;
}

QList<JobInfo> TaskLogic::orderedWaiting(const State &state, const QString &deviceUuid)
{
    QList<JobInfo> out;
    int targetIndex = -1;
    if (!deviceUuid.isEmpty()) {
        for (const auto &d : state.devices) {
            if (d.uuid == deviceUuid || QString::number(d.index) == deviceUuid) {
                targetIndex = d.index;
                break;
            }
        }
    }

    for (auto it = state.jobs.constBegin(); it != state.jobs.constEnd(); ++it) {
        const JobInfo &j = it.value();
        if (j.status != u"queued"_s && j.status != u"blocked"_s)
            continue;
        if (!deviceUuid.isEmpty()) {
            const bool match = (j.device == deviceUuid)
                               || (targetIndex >= 0 && j.device == QString::number(targetIndex));
            if (!match)
                continue;
        }
        out.append(j);
    }

    const bool allHavePos = !out.isEmpty() && std::all_of(out.cbegin(), out.cend(), [](const JobInfo &j) {
        return j.position >= 0;
    });
    const bool anyBand = hasBandMetadata(out);

    std::sort(out.begin(), out.end(), [allHavePos, anyBand](const JobInfo &a, const JobInfo &b) {
        if (allHavePos) {
            if (a.position != b.position)
                return a.position < b.position;
        } else if (a.position >= 0 && b.position >= 0 && a.position != b.position) {
            return a.position < b.position;
        }
        if (anyBand) {
            const int ba = a.hasBand ? a.band : 99;
            const int bb = b.hasBand ? b.band : 99;
            if (ba != bb)
                return ba < bb;
            if (a.priority != b.priority)
                return a.priority < b.priority;
        }
        if (a.createdAt != b.createdAt)
            return a.createdAt < b.createdAt;
        return a.id < b.id;
    });
    return out;
}

QList<JobInfo> TaskLogic::waitingWithoutDevice(const State &state)
{
    QList<JobInfo> out;
    for (auto it = state.jobs.constBegin(); it != state.jobs.constEnd(); ++it) {
        const JobInfo &j = it.value();
        if ((j.status == u"queued"_s || j.status == u"blocked"_s) && j.device.isEmpty())
            out.append(j);
    }
    const bool anyBand = hasBandMetadata(out);
    std::sort(out.begin(), out.end(), [anyBand](const JobInfo &a, const JobInfo &b) {
        if (a.position >= 0 && b.position >= 0 && a.position != b.position)
            return a.position < b.position;
        if (anyBand) {
            const int ba = a.hasBand ? a.band : 99;
            const int bb = b.hasBand ? b.band : 99;
            if (ba != bb)
                return ba < bb;
            if (a.priority != b.priority)
                return a.priority < b.priority;
        }
        if (a.createdAt != b.createdAt)
            return a.createdAt < b.createdAt;
        return a.id < b.id;
    });
    return out;
}

bool TaskLogic::hasBandMetadata(const QList<JobInfo> &jobs)
{
    for (const auto &j : jobs) {
        if (j.hasBand)
            return true;
    }
    return false;
}

QString TaskLogic::shortCardName(const DeviceInfo &dev)
{
    QString s = dev.name.trimmed();
    static const QStringList prefixes = {
        u"NVIDIA GeForce "_s, u"NVIDIA "_s, u"AMD Radeon "_s, u"Intel Arc "_s, u"Intel "_s
    };
    for (const QString &p : prefixes) {
        if (s.startsWith(p, Qt::CaseInsensitive)) {
            s = s.mid(p.size()).trimmed();
            break;
        }
    }
    if (s.isEmpty())
        return u"Graphics card %1"_s.arg(dev.index + 1);
    return s;
}

QString TaskLogic::formatMemoryLine(const DeviceInfo &dev)
{
    if (!dev.memoryKnown)
        return u"Memory use unknown"_s;
    const double usedGb = dev.usedMb / 1024.0;
    const int totalGb = qMax(1, qRound(dev.totalMb / 1024.0));
    return u"%1 of %2 GB in use"_s.arg(QString::number(usedGb, 'f', 1)).arg(totalGb);
}

QString TaskLogic::formatDuration(double seconds)
{
    if (seconds < 0.0)
        return {};
    const int total = qRound(seconds);
    if (total < 60)
        return u"%1 s"_s.arg(total);
    const int mins = total / 60;
    const int rem = total % 60;
    if (rem == 0)
        return u"%1 min"_s.arg(mins);
    return u"%1 min %2 s"_s.arg(mins).arg(rem);
}

QString TaskLogic::formatWaitTime(double seconds)
{
    const int total = qMax(0, qRound(seconds));
    if (total < 3600) {
        const int m = total / 60;
        const int s = total % 60;
        return u"%1:%2"_s.arg(m).arg(s, 2, 10, QChar(u'0'));
    }
    const int h = total / 3600;
    const int m = (total % 3600) / 60;
    return u"%1 h %2 min"_s.arg(h).arg(m);
}

QString TaskLogic::bandLabel(int band)
{
    switch (band) {
    case 0: return u"Live"_s;
    case 1: return u"Interactive"_s;
    case 2: return u"App"_s;
    case 3: return u"Agent"_s;
    case 4: return u"Batch"_s;
    default: return u"Waiting"_s;
    }
}

QString TaskLogic::bandGlyph(int band)
{
    switch (band) {
    case 0: return u"bolt"_s;
    case 1: return u"message"_s;
    case 2: return u"grid"_s;
    case 3: return u"sparkle"_s;
    case 4: return u"clock"_s;
    default: return u"rows"_s;
    }
}

QString TaskLogic::bandSubtitle(int band)
{
    switch (band) {
    case 0: return u"Goes first. Voice and live sessions."_s;
    case 1: return u"Things you asked for right now."_s;
    case 2: return u"Work started by apps on this machine."_s;
    case 3: return u"Background work requested by agents."_s;
    case 4: return u"Runs last when nothing urgent is waiting."_s;
    default: return {};
    }
}

QString TaskLogic::displayJobTitle(const JobInfo &job)
{
    if (!job.mine && job.title.isEmpty())
        return u"Another person's task"_s;
    if (!job.title.isEmpty())
        return job.title;
    if (!job.prompt.isEmpty())
        return job.prompt;
    return job.kind == u"image"_s ? u"Image task"_s : u"Graphics task"_s;
}

QString TaskLogic::displayRequester(const JobInfo &job)
{
    if (!job.mine && job.title.isEmpty() && job.requesterName.isEmpty())
        return u"Another person's task"_s;
    if (job.mine && job.requesterKind == u"person"_s)
        return u"asked by you"_s;
    if (!job.requesterName.isEmpty())
        return u"asked by %1"_s.arg(job.requesterName);
    if (job.mine)
        return u"asked by you"_s;
    return u"Another person's task"_s;
}

bool TaskLogic::canActOnJob(const JobInfo &job, bool viewerIsAdmin)
{
    return job.mine || viewerIsAdmin;
}

PlainFailure TaskLogic::plainFailure(const QString &rawError)
{
    const QString lower = rawError.toLower();
    if (lower.contains(u"is limited to"_s)
        || lower.contains(u"runs on"_s)
        || lower.contains(u"not present"_s)) {
        return {u"This task could not run because of where things are allowed to run: %1."_s.arg(
                    rawError.endsWith(u'.') ? rawError.chopped(1) : rawError),
                u"placement"_s};
    }
    if (lower.contains(u"needs"_s) && lower.contains(u"mib"_s)
        && (lower.contains(u"can hold"_s) || lower.contains(u"limited to"_s))) {
        return {u"This needs more memory than the allowed card has."_s, u"placement"_s};
    }
    if (lower.contains(u"did not free"_s)) {
        return {u"The card was too full and did not clear in time."_s, u"retry"_s};
    }
    if (lower.contains(u"no image model installed"_s)) {
        return {u"No image model is installed yet. Add one from the Store."_s, u"store"_s};
    }
    if (lower.contains(u"not ready"_s) || lower.contains(u"load failed"_s)) {
        return {u"The image engine did not start in time."_s, u"retry"_s};
    }
    if (lower.contains(u"did not return an image"_s)) {
        return {u"The image engine finished without a picture."_s, u"retry"_s};
    }
    return {u"Something went wrong while running this task."_s, u"retry"_s};
}

QString TaskLogic::laneSentence(const DeviceInfo &dev, const JobInfo *active, double nowSec)
{
    if (!dev.connected)
        return u"Not connected"_s;
    if (active) {
        for (const auto &s : active->steps) {
            if (s.state == u"failed"_s)
                return u"Needs a look: %1"_s.arg(s.label);
        }
        for (const auto &s : active->steps) {
            if (s.state == u"active"_s) {
                const double elapsed = (s.startedAt > 0.0 && nowSec >= s.startedAt)
                                           ? (nowSec - s.startedAt)
                                           : 0.0;
                return u"%1 \u00b7 %2"_s.arg(s.activeSentence, formatDuration(elapsed));
            }
        }
    }
    for (const auto &r : dev.residents) {
        if (r.state == u"held"_s)
            return u"%1 is resting"_s.arg(r.label.isEmpty() ? titleCaseWord(r.engine) : r.label);
    }
    for (const auto &r : dev.residents) {
        if (r.state == u"ready"_s) {
            const QString who = !r.model.isEmpty() ? r.model
                                                   : (r.label.isEmpty() ? titleCaseWord(r.engine) : r.label);
            return u"%1 is ready"_s.arg(who);
        }
    }
    if (!dev.memoryKnown)
        return u"Working, memory reading unavailable"_s;
    return u"Free and ready for work"_s;
}

QString TaskLogic::placementEffectSentence(const QString &subjectName, bool anyCard,
                                           const QStringList &selectedIds,
                                           const QList<DeviceInfo> &devices,
                                           const QString &recentConflict)
{
    if (!recentConflict.isEmpty())
        return recentConflict;
    const QString name = subjectName.isEmpty() ? u"This"_s : subjectName;
    if (anyCard || selectedIds.isEmpty())
        return u"%1 can use any graphics card. taOS picks one with room."_s.arg(name);

    QStringList names;
    QStringList disconnected;
    for (const QString &id : selectedIds) {
        bool found = false;
        for (const auto &d : devices) {
            if (d.uuid == id || QString::number(d.index) == id) {
                found = true;
                const QString n = shortCardName(d);
                names.append(n);
                if (!d.connected)
                    disconnected.append(n);
                break;
            }
        }
        if (!found)
            disconnected.append(id);
    }

    if (!disconnected.isEmpty() && disconnected.size() == selectedIds.size()) {
        return u"%1 is set to a card that is not connected. Tasks for it will not run until you change this."_s
            .arg(name);
    }
    if (names.size() == 1) {
        return u"%1 will only run on %2. If that card is busy, its tasks wait."_s.arg(name, names.first());
    }
    const QString joined = names.join(u" or "_s);
    return u"%1 can use %2, whichever has room first."_s.arg(name, joined);
}

QString TaskLogic::placementShortSubtitle(bool anyCard, const QStringList &selectedIds,
                                          const QList<DeviceInfo> &devices)
{
    if (anyCard || selectedIds.isEmpty())
        return u"Any card"_s;
    QStringList names;
    for (const QString &id : selectedIds) {
        for (const auto &d : devices) {
            if (d.uuid == id || QString::number(d.index) == id) {
                names.append(shortCardName(d));
                break;
            }
        }
    }
    if (names.isEmpty())
        return u"Card not connected"_s;
    return names.join(u", "_s);
}

QJsonObject TaskLogic::bumpToFrontPayload(const JobInfo &job, const QList<JobInfo> &bandJobs)
{
    int minPrio = job.priority;
    for (const auto &j : bandJobs) {
        if (!job.hasBand || !j.hasBand || j.band == job.band)
            minPrio = std::min(minPrio, j.priority);
    }
    return QJsonObject{{u"priority"_s, minPrio - 1}};
}

QJsonObject TaskLogic::changeBandPayload(int band)
{
    return QJsonObject{{u"band"_s, band}};
}

QString TaskLogic::cancelPath(const JobInfo &job)
{
    if (job.kind == u"image"_s)
        return u"/api/images/jobs/%1"_s.arg(job.id);
    return u"/api/gpu/jobs/%1"_s.arg(job.id);
}

QJsonObject TaskLogic::placementPayload(bool anyCard, const QStringList &gpus, int ramLimitMib)
{
    QJsonObject body;
    if (anyCard || gpus.isEmpty()) {
        body.insert(u"gpus"_s, u"any"_s);
    } else {
        QJsonArray arr;
        for (const QString &g : gpus)
            arr.append(g);
        body.insert(u"gpus"_s, arr);
    }
    if (ramLimitMib > 0)
        body.insert(u"ram_limit_mib"_s, ramLimitMib);
    else
        body.insert(u"ram_limit_mib"_s, QJsonValue::Null);
    return body;
}

QJsonObject TaskLogic::retryImagePayload(const JobInfo &job)
{
    QJsonObject body;
    if (!job.prompt.isEmpty())
        body.insert(u"prompt"_s, job.prompt);
    else if (!job.title.isEmpty())
        body.insert(u"prompt"_s, job.title);
    if (!job.size.isEmpty())
        body.insert(u"size"_s, job.size);
    if (!job.model.isEmpty())
        body.insert(u"model"_s, job.model);
    if (!job.device.isEmpty())
        body.insert(u"device"_s, job.device);
    return body;
}

} // namespace Taos::TaskApp
