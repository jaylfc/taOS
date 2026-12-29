// SPDX-License-Identifier: AGPL-3.0-or-later
// The AI limits island's part of DockMetrics: GET /api/ai-limits beside the agents poll, why there are no numbers when
// there are none, and the rings the numbers give.
#include "dockmetrics.h"

#include <QDateTime>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QNetworkRequest>

#include "ailimits_pace.h"
#include "controllerrequest.h"

using namespace Qt::StringLiterals;

namespace {
// Why an answer has no numbers: the HTTP status; 0 is no answer at all.
QString failureState(int status) {
    if (status == 0) return u"unreachable"_s;
    if (status == 401) return u"signedout"_s;
    if (status == 403) return u"forbidden"_s;
    if (status == 404) return u"missing"_s;
    return u"error"_s;
}

// What a 200 says: plans, switched off, or nothing that can be read.
QString answerState(const QByteArray &body) {
    const QJsonObject o = QJsonDocument::fromJson(body).object();
    if (o.value(u"on"_s).isBool() && !o.value(u"on"_s).toBool()) return u"off"_s;
    return o.value(u"plans"_s).isArray() ? u"ready"_s : u"error"_s;
}
}  // namespace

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
        if (r->error() == QNetworkReply::NoError && status == 200) applyLimitsAnswer(r->readAll());
        else takeLimits(failureState(status), {});
    });
}

void DockMetrics::applyLimitsAnswer(const QByteArray &body) { takeLimits(answerState(body), body); }

void DockMetrics::takeLimits(const QString &state, const QByteArray &body) {
    m_limitsState = state;
    m_limitPlans = state == u"ready"_s ? AiLimits::parse(body) : QList<AiLimits::Plan>();
    refreshLimits();
    emit limitsRead();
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
    takeLimits(u"signedout"_s, {});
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

    if (available == m_limitsAvailable && primary == m_limitsPrimary && secondary == m_limitsSecondary && text == m_limitsText
        && v.levels == m_limitsLevels && v.names == m_limitsNames)
        return;
    m_limitsAvailable = available;
    m_limitsPrimary = primary;
    m_limitsSecondary = secondary;
    m_limitsText = text;
    m_limitsLevels = v.levels;
    m_limitsNames = v.names;
    emit changed();
    checkLayoutChange();
    // the island in numbers or names is as wide as its words
    const QString words = limitsLabels(true).join(u'\n');
    if (words == m_limitsWords) return;
    m_limitsWords = words;
    emit availabilityChanged();
}

QStringList DockMetrics::limitsLabels(bool names) const {
    QStringList out;
    for (int i = 0; m_limitsAvailable && i < (m_limitsSecondary >= 0 ? 2 : 1); ++i) {
        const QString percent = QString::number(i ? m_limitsSecondary : m_limitsPrimary) + u" %"_s;
        QString name = m_limitsNames.value(i);
        if (name.size() > 12) name = name.left(11) + u'\u2026';
        out << (names && !name.isEmpty() ? name + u' ' + percent : percent);
    }
    return out;
}

void DockMetrics::setTestLimits(bool available, int primaryPercent, int secondaryPercent) {
    m_limitsAvailable = available;
    m_limitsPrimary = primaryPercent;
    m_limitsSecondary = secondaryPercent;
    m_limitsLevels = {AiLimits::level(primaryPercent, false)};
    if (secondaryPercent >= 0) m_limitsLevels << AiLimits::level(secondaryPercent, false);
    emit changed();
    checkLayoutChange();
}
