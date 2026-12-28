// SPDX-License-Identifier: AGPL-3.0-or-later
// The one live line of each section (side column and phone rows), from what the engine holds. A line is "" until
// the data behind it has arrived: unknown is never written as zero.
#include "engine.h"

#include <QSet>

using namespace Qt::StringLiterals;

namespace Taos::Activity {

QVariantMap ActivityEngine::lines() const
{
    QVariantMap out;
    for (const QString &k : {u"models"_s, u"jobs"_s, u"devices"_s, u"programs"_s})
        out[k] = out[k + u"Short"_s] = QString();

    if (m_loadedKnown) {
        const int n = m_loaded.size();
        const QString text = n == 0 ? tr("Nothing in memory") : tr("%1 in memory").arg(n);
        out[u"models"_s] = out[u"modelsShort"_s] = text;
    }
    if (m_hasScheduler && m_scheduler.contains(u"active"_s)) {
        const int active = m_scheduler.value(u"active"_s).toInt();
        const QString text = active == 0 ? tr("Nothing running") : tr("%1 running").arg(active);
        out[u"jobs"_s] = out[u"jobsShort"_s] = text;
    }
    if (m_workersKnown) {
        int online = 0, away = 0, unknown = 0;
        for (const QVariant &v : m_workersView) {
            const int state = v.toMap().value(u"state"_s).toInt();
            if (state == 0) ++online;
            else if (state == 3) ++unknown;
            else ++away;
        }
        QStringList parts{tr("%1 online").arg(online)};
        if (away > 0) parts << tr("%1 away").arg(away);
        if (unknown > 0) parts << tr("%1 unknown").arg(unknown);
        out[u"devices"_s] = m_workersView.isEmpty() ? tr("No devices yet") : parts.join(u", "_s);
        out[u"devicesShort"_s] = m_workersView.isEmpty() ? tr("None") : tr("%1 online").arg(online);
    }
    // /api/activity lists the ten programs holding the most memory: name the first.
    QString top;
    double most = -1;
    for (const QVariant &v : m_activity.value(u"processes"_s).toList()) {
        const QVariantMap p = v.toMap();
        const double rss = p.value(u"rss_mb"_s).toDouble();
        if (rss > most) {
            most = rss;
            top = p.value(u"name"_s).toString();
        }
    }
    if (!top.isEmpty()) {
        out[u"programs"_s] = tr("%1 uses the most memory").arg(top);
        out[u"programsShort"_s] = top;
    }
    return out;
}

} // namespace Taos::Activity
