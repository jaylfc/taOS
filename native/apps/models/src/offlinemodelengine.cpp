// SPDX-License-Identifier: AGPL-3.0-or-later
#include "offlinemodelengine.h"

#include <QCoreApplication>
#include <QtQml/qqml.h>

using namespace Qt::StringLiterals;

namespace Taos::Apps {

namespace {
const QString kPlainError =
    QStringLiteral("taOS could not finish setting up the model. Try again, or open Settings > Updates to repair.");
}

OfflineModelEngine::OfflineModelEngine(QObject *parent) : QObject(parent)
{
    m_pollTimer.setInterval(1500);
    connect(&m_pollTimer, &QTimer::timeout, this, &OfflineModelEngine::refresh);
}

Taos::Client *OfflineModelEngine::client() const { return m_session ? m_session->client() : nullptr; }

void OfflineModelEngine::on(Taos::Reply *reply, Then then)
{
    const int gen = m_gen;
    reply->then(this, [this, gen, then = std::move(then)](const Taos::Result &r) {
        if (gen == m_gen)
            then(r);
    });
}

void OfflineModelEngine::setSession(Taos::Session *s)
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

void OfflineModelEngine::setRunning(bool on)
{
    if (m_running == on)
        return;
    m_running = on;
    Q_EMIT runningChanged();
    syncPoll();
    refresh();
}

void OfflineModelEngine::forget()
{
    ++m_gen;
    m_loaded = m_loading = m_busy = m_forbidden = false;
    m_data = {};
    m_errorMessage.clear();
    m_errorDetails.clear();
    m_pollTimer.stop();
    Q_EMIT changed();
}

bool OfflineModelEngine::admin() const
{
    return !m_forbidden && m_session && m_session->user().value(u"is_admin"_s).toBool();
}

QString OfflineModelEngine::controllerName() const
{
    if (m_machines)
        return m_machines->label(m_machines->controller());
    return tr("Controller");
}

int OfflineModelEngine::progress() const
{
    const QJsonValue v = m_data.value("progress"_L1);
    return v.isDouble() ? qBound(0, qRound(v.toDouble()), 100) : -1;
}

QString OfflineModelEngine::sizeLabel() const
{
    const double bytes = m_data.value("size_bytes"_L1).toDouble();
    if (bytes <= 0)
        return {};
    const double gb = bytes / 1e9;
    if (gb >= 1.0)
        return QStringLiteral("%1 GB").arg(gb, 0, 'f', 1);
    return QStringLiteral("%1 MB").arg(qRound(bytes / 1e6));
}

void OfflineModelEngine::syncPoll()
{
    const QString st = state();
    if (m_running && (st == u"starting"_s || st == u"downloading"_s))
        m_pollTimer.start();
    else
        m_pollTimer.stop();
}

void OfflineModelEngine::refresh()
{
    auto *c = client();
    if (!m_running || !c || m_session->state() != Taos::Session::SignedIn)
        return;
    if (!m_machines || m_machines->parent() != c) {
        m_machines = Taos::Machines::of(c);
        connect(m_machines, &Taos::Machines::changed, this, &OfflineModelEngine::changed);
    }
    m_machines->refresh();
    m_loading = true;
    Q_EMIT changed();
    on(c->http(u"GET"_s, u"/api/system/offline-model"_s), [this](const Taos::Result &r) {
        m_loading = false;
        if (!r.ok() || !r.value.isObject()) {
            m_errorMessage = tr("Could not load offline model status.");
            m_errorDetails = r.ok() ? QString() : r.error.userMessage();
            syncPoll();
            Q_EMIT changed();
            return;
        }
        const QJsonObject body = r.value.toObject();
        if (!body.value("available"_L1).isBool() || !body.value("enabled"_L1).isBool()) {
            m_errorMessage = tr("Could not load offline model status.");
            m_errorDetails.clear();
            syncPoll();
            Q_EMIT changed();
            return;
        }
        m_data = body;
        m_loaded = true;
        if (state() == u"failed"_s && body.value("start_error"_L1).isObject()) {
            m_errorMessage = kPlainError;
            m_errorDetails = body.value("start_error"_L1).toObject().value("details"_L1).toString();
        } else {
            m_errorMessage.clear();
            m_errorDetails.clear();
        }
        syncPoll();
        Q_EMIT changed();
    });
}

void OfflineModelEngine::acceptLicence()
{
    if (!admin() || m_busy || !client())
        return;
    m_busy = true;
    m_errorMessage.clear();
    m_errorDetails.clear();
    Q_EMIT changed();
    QJsonObject body;
    if (m_data.contains("model_id"_L1))
        body.insert("model_id"_L1, m_data.value("model_id"_L1));
    if (m_data.contains("sha256"_L1))
        body.insert("sha256"_L1, m_data.value("sha256"_L1));
    on(client()->http(u"POST"_s, u"/api/system/offline-model/accept-licence"_s, {}, body), [this](const Taos::Result &r) {
        m_busy = false;
        const QJsonValue accepted = r.value.toObject().value("accepted"_L1);
        if (!r.ok() || (accepted.isBool() && !accepted.toBool())) {
            if (r.error.httpStatus() == 403)
                m_forbidden = true;
            m_errorMessage = kPlainError;
            m_errorDetails = r.ok() ? QString() : r.error.userMessage();
            Q_EMIT changed();
            return;
        }
        if (accepted.toBool())
            m_data.insert("licence_accepted"_L1, true);
        Q_EMIT changed();
        if (!accepted.toBool())
            refresh(); // it did not say: the status does
    });
}

void OfflineModelEngine::setEnabled(bool onOff)
{
    if (!admin() || m_busy || !client() || (onOff && needsLicence()))
        return;
    m_busy = true;
    m_errorMessage.clear();
    m_errorDetails.clear();
    Q_EMIT changed();
    const QJsonObject body{{u"enabled"_s, onOff}};
    on(client()->http(u"PUT"_s, u"/api/system/offline-model"_s, {}, body), [this, onOff](const Taos::Result &r) {
        m_busy = false;
        if (!r.ok()) {
            if (r.error.httpStatus() == 403)
                m_forbidden = true;
            m_errorMessage = kPlainError;
            m_errorDetails = r.error.userMessage();
            Q_EMIT changed();
            return;
        }
        const QJsonObject resp = r.value.toObject();
        if (resp.value("status"_L1).toString() == u"starting"_s) {
            m_data.insert("state"_L1, u"starting"_s);
            syncPoll();
            Q_EMIT changed();
            return;
        }
        m_data.insert("enabled"_L1, resp.value("enabled"_L1).toBool(onOff));
        if (!onOff)
            m_data.insert("running"_L1, false);
        syncPoll();
        Q_EMIT changed();
        if (onOff)
            refresh();
    });
}

static void registerOfflineModelQmlTypes()
{
    qmlRegisterType<OfflineModelEngine>("Taos.Data", 1, 0, "OfflineModelEngine");
}
Q_COREAPP_STARTUP_FUNCTION(registerOfflineModelQmlTypes)

} // namespace Taos::Apps
