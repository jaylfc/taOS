// SPDX-License-Identifier: AGPL-3.0-or-later
#include "updateplan.h"

using namespace Qt::StringLiterals;

namespace TaosSettings {

namespace {
const QString kPath = u"/api/updates/plan"_s;

bool isGoing(const QJsonObject &plan)
{
    const QString s = plan.value("status"_L1).toString();
    return s == "running"_L1 || s == "paused"_L1 || s == "waiting"_L1;
}
} // namespace

UpdatePlan::UpdatePlan(QObject *parent) : QObject(parent)
{
    m_poll.setSingleShot(true);
    connect(&m_poll, &QTimer::timeout, this, &UpdatePlan::load);
}

void UpdatePlan::setActive(bool on)
{
    if (on == m_active)
        return;
    m_active = on;
    emit activeChanged();
    if (on)
        load();
    else
        m_poll.stop();
}

void UpdatePlan::check()
{
    if (m_busy)
        return;
    m_awaySince.invalidate();
    m_error.clear();
    m_checking = true;
    m_loading = false;   // a look that is still out may hang on a controller that has gone
    load();
}

void UpdatePlan::load()
{
    if (m_busy || m_loading)
        return;
    Taos::Client *c = m_client ? m_client.data() : Taos::defaultClient();
    if (!c) {
        m_checking = false;
        m_phase = u"unavailable"_s;
        settle();
        return;
    }
    m_loading = true;
    const quint64 look = ++m_look;
    emit changed();
    c->http(u"GET"_s, kPath)->then(this, [this, look](const Taos::Result &r) {
        if (look == m_look)
            loaded(r);
    });
}

void UpdatePlan::loaded(const Taos::Result &r)
{
    m_loading = m_checking = false;
    if (r.ok()) {
        const QJsonObject body = r.value.toObject();
        m_plan = body.value("plan"_L1).toObject();
        m_preview = body.value("preview"_L1).toObject();
        m_going = isGoing(m_plan);
        m_awaySince.invalidate();
        m_phase = u"ready"_s;
    } else if (r.error.httpStatus() == 404) {
        m_phase = u"unavailable"_s;   // an older controller: it knows no such update
    } else if (!known()) {
        m_phase = u"loading"_s;   // nothing to show yet: look again
    } else {
        away();
    }
    settle();
}

void UpdatePlan::away()
{
    if (!m_awaySince.isValid())
        m_awaySince.start();
    m_phase = m_awaySince.hasExpired(m_lostAfterMs) ? u"lost"_s : u"restarting"_s;
}

void UpdatePlan::settle()
{
    m_poll.stop();
    if (m_active && !m_busy && m_phase != "unavailable"_L1) {
        if (m_phase == "restarting"_L1)
            m_poll.start(m_awayMs);
        else if (m_going || !known())
            m_poll.start(m_goingMs);
    }
    emit changed();
}

void UpdatePlan::act(const QString &path, const QJsonObject &body)
{
    if (m_busy)
        return;
    Taos::Client *c = m_client ? m_client.data() : Taos::defaultClient();
    if (!c)
        return;
    ++m_look;   // what a look finds now is older than what this press changes
    m_loading = m_checking = false;
    m_busy = true;
    m_error.clear();
    m_poll.stop();
    emit changed();
    c->http(u"POST"_s, path, {}, body)->then(this, [this](const Taos::Result &r) { acted(r); });
}

void UpdatePlan::acted(const Taos::Result &r)
{
    m_busy = false;
    if (r.ok()) {
        const QJsonObject plan = r.value.toObject().value("plan"_L1).toObject();
        if (!plan.isEmpty()) {
            m_plan = plan;
            m_going = isGoing(plan);
            m_phase = u"ready"_s;
            m_awaySince.invalidate();
        }
        settle();
        if (!m_going)
            load();   // the preview is another one now
        return;
    }
    const QJsonObject said = r.error.fields().toObject();
    const QString words = said.value("error"_L1).toString();
    if (said.value("code"_L1).toString() == "old_workers_not_served"_L1) {
        m_oldMessage = words;
        m_confirmOld = true;
    } else if (r.error.httpStatus() == 403) {
        m_error = tr("Only an administrator can do this.");
    } else if (r.error.httpStatus() <= 0 && m_going) {
        away();
    } else {
        m_error = !words.isEmpty() ? words : r.error.userMessage();
    }
    settle();
}

void UpdatePlan::askStart() { act(kPath, {{u"accept_old_workers_not_served"_s, false}}); }

void UpdatePlan::confirmStart()
{
    cancelStart();
    act(kPath, {{u"accept_old_workers_not_served"_s, true}});
}

void UpdatePlan::cancelStart()
{
    m_confirmOld = false;
    emit changed();
}

void UpdatePlan::retry(const QString &device) { act(kPath + "/retry"_L1, {{u"device"_s, device}}); }
void UpdatePlan::leaveOut(const QString &device) { act(kPath + "/leave-out"_L1, {{u"device"_s, device}}); }
void UpdatePlan::stop() { act(kPath + "/stop"_L1, {}); }

} // namespace TaosSettings
