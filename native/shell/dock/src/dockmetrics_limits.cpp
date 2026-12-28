// SPDX-License-Identifier: AGPL-3.0-or-later
// The AI limits island's part of DockMetrics: GET /api/ai-limits beside the agents poll, and the rings it gives.
#include "dockmetrics.h"

#include <QDateTime>
#include <QNetworkRequest>

#include "controllerrequest.h"

using namespace Qt::StringLiterals;

qint64 DockMetrics::now() const { return m_clock ? m_clock() : QDateTime::currentSecsSinceEpoch(); }

void DockMetrics::fetchLimits(const QString &baseUrl, const QString &session, const QString &userAgent) {
    // Never stack requests while one is already in flight.
    if (!m_limitsReply.isNull()) return;
    QNetworkReply *r = m_net.get(controllerRequest(baseUrl, u"/api/ai-limits"_s, session, userAgent));
    m_limitsReply = r;
    connect(r, &QNetworkReply::finished, this, [this, r] {
        if (m_limitsReply == r) m_limitsReply.clear();
        r->deleteLater();
        const int status = r->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt();
        // Anything but a good answer empties the island: old numbers are not kept.
        applyLimitsAnswer(r->error() == QNetworkReply::NoError && status == 200 ? r->readAll() : QByteArray());
    });
}

void DockMetrics::applyLimitsAnswer(const QByteArray &body) {
    m_limitPlans = AiLimits::parse(body);
    refreshLimits();
}

void DockMetrics::dropReply(QPointer<QNetworkReply> &reply) {
    if (QNetworkReply *r = reply) {   // asked with a session that is gone: its answer is not wanted
        reply.clear();
        r->disconnect(this);
        r->abort();
        r->deleteLater();
    }
}

void DockMetrics::dropLimits() {
    dropReply(m_limitsReply);
    applyLimitsAnswer({});
}

void DockMetrics::refreshLimits() {
    const qint64 at = now();
    const AiLimits::View v = AiLimits::view(m_limitPlans, at, QLocale());
    const bool available = !v.rings.isEmpty();
    const int primary = v.rings.value(0, 0);
    const int secondary = v.rings.value(1, -1);
    const QString text = v.lines.join(u'\n');

    // A window can end between two polls: look again when the first one does.
    m_limitsTimer.stop();
    if (active() && v.nextReset > at)
        m_limitsTimer.start(int(qMin<qint64>(v.nextReset - at, 86400) * 1000));

    if (available == m_limitsAvailable && primary == m_limitsPrimary && secondary == m_limitsSecondary && text == m_limitsText) return;
    m_limitsAvailable = available;
    m_limitsPrimary = primary;
    m_limitsSecondary = secondary;
    m_limitsText = text;
    emit changed();
    checkLayoutChange();
}
