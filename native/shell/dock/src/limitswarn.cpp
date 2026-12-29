// SPDX-License-Identifier: AGPL-3.0-or-later
#include "limitswarn.h"

#include <QDBusMessage>
#include <QDBusPendingCall>
#include <QDBusPendingCallWatcher>
#include <QDBusPendingReply>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QSaveFile>
#include <QStandardPaths>
#include <algorithm>

#include "ailimits_pace.h"
#include "dockmetrics.h"

using namespace Qt::StringLiterals;

namespace {
QString resetsIn(qint64 seconds) {
    if (seconds < 3600) {
        const qint64 m = qMax<qint64>(1, seconds / 60);
        return m == 1 ? LimitsWarner::tr("resets in 1 minute") : LimitsWarner::tr("resets in %1 minutes").arg(m);
    }
    if (seconds < 86400) {
        const qint64 h = seconds / 3600;
        return h == 1 ? LimitsWarner::tr("resets in 1 hour") : LimitsWarner::tr("resets in %1 hours").arg(h);
    }
    const qint64 d = seconds / 86400;
    return d == 1 ? LimitsWarner::tr("resets in 1 day") : LimitsWarner::tr("resets in %1 days").arg(d);
}
}  // namespace

LimitsWarner::LimitsWarner(DockMetrics *metrics, const QDBusConnection &bus, const QString &path, QObject *parent)
    : QObject(parent), m_metrics(metrics), m_bus(bus), m_path(path) {
    load();
    connect(metrics, &DockMetrics::limitsRead, this, &LimitsWarner::check);
}

QString LimitsWarner::defaultPath() {
    return QStandardPaths::writableLocation(QStandardPaths::GenericStateLocation) + u"/taos/dock-limits.json"_s;
}

QString LimitsWarner::keyOf(const Warned &w) {
    return QStringList{w.tool, w.bucket, w.week ? u"week"_s : u"5h"_s, QString::number(w.resetsAt)}.join(u'/');
}

void LimitsWarner::check() {
    if (!m_metrics->active()) return;   // locked or not on screen: nothing is sent
    const QString state = m_metrics->limitsState();
    if (state == u"off"_s) {   // switched off: what was warned about is forgotten with the rest
        if (!m_warned.isEmpty()) { m_warned.clear(); save(); }
        return;
    }
    const qint64 now = m_metrics->clockNow();
    const QList<AiLimits::Live> plans = AiLimits::live(m_metrics->limitPlans(), now);
    const auto samePlan = [](const Warned &w, const AiLimits::Plan &p) { return w.tool == p.tool && w.bucket == p.bucket; };

    // Back: the reset the warning named has passed, or a fresh reading of that window has more left again.
    const QList<Warned> warned = m_warned;
    for (const Warned &w : warned) {
        const QString kind = w.week ? tr("week") : tr("5 hour");
        if (now >= w.resetsAt) {
            if (now - w.resetsAt > kLateS) {
                m_warned.removeIf([&w](const Warned &o) { return keyOf(o) == keyOf(w); });
                save();
            } else {
                send(w, tr("%1 is back").arg(w.name), tr("The %1 window has reset.").arg(kind), true);
            }
            continue;
        }
        for (const AiLimits::Live &l : plans) {
            if (!samePlan(w, l.plan) || AiLimits::old(l.plan, now)) continue;
            for (const AiLimits::Window &win : l.plan.windows) {
                if (win.week != w.week || qAbs(win.resetsAt - w.resetsAt) > kSameResetS || 100 - win.left > AiLimits::kBadUsed) continue;
                send(w, tr("%1 is back").arg(w.name),
                     (w.week ? tr("Week: %1 % left.") : tr("5 hours: %1 % left.")).arg(win.left), true);
            }
        }
    }

    // Nearly used up: only the window whose figure has a known, recent age.
    for (const AiLimits::Live &l : plans) {
        if (AiLimits::old(l.plan, now)) continue;
        for (const AiLimits::Window &win : l.plan.windows) {
            if (win.week != l.plan.tightIsWeek || 100 - win.left <= AiLimits::kBadUsed) continue;
            auto known = std::find_if(m_warned.begin(), m_warned.end(), [&](const Warned &w) {
                return samePlan(w, l.plan) && w.week == win.week && qAbs(w.resetsAt - win.resetsAt) <= kSameResetS;
            });
            if (known != m_warned.end()) {
                if (known->resetsAt != win.resetsAt) { known->resetsAt = win.resetsAt; save(); }
                continue;
            }
            const Warned w{l.plan.tool, l.plan.bucket, l.plan.name, win.week, win.resetsAt};
            send(w, tr("%1 is nearly used up").arg(w.name),
                 (w.week ? tr("Week: %1 % left, %2.") : tr("5 hours: %1 % left, %2.")).arg(win.left).arg(resetsIn(win.resetsAt - now)),
                 false);
        }
    }
}

// Remembered (or forgotten) only once the notification server has taken it.
void LimitsWarner::send(const Warned &w, const QString &summary, const QString &body, bool back) {
    const QString key = keyOf(w);
    if (m_sending.contains(key) || !m_bus.isConnected()) return;
    QDBusMessage m = QDBusMessage::createMethodCall(u"org.freedesktop.Notifications"_s, u"/org/freedesktop/Notifications"_s,
                                                    u"org.freedesktop.Notifications"_s, u"Notify"_s);
    m.setArguments({tr("AI limits"), quint32(0), u"my.taos.dashboard"_s, summary, body, QStringList(), QVariantMap(), -1});
    m_sending.insert(key);
    auto *watcher = new QDBusPendingCallWatcher(m_bus.asyncCall(m), this);
    connect(watcher, &QDBusPendingCallWatcher::finished, this, [this, w, key, back](QDBusPendingCallWatcher *call) {
        call->deleteLater();
        m_sending.remove(key);
        if (QDBusPendingReply<quint32>(*call).isError()) return;   // tried again with the next answer
        if (back) m_warned.removeIf([&key](const Warned &o) { return keyOf(o) == key; });
        else m_warned << w;
        save();
    });
}

void LimitsWarner::load() {
    QFile f(m_path);
    if (!f.open(QIODevice::ReadOnly)) return;
    const QJsonArray all = QJsonDocument::fromJson(f.read(65536)).object().value(u"warned"_s).toArray();
    for (const QJsonValue &v : all) {
        const QJsonObject o = v.toObject();
        const Warned w{o.value(u"tool"_s).toString(), o.value(u"bucket"_s).toString(), o.value(u"name"_s).toString(),
                       o.value(u"week"_s).toBool(), o.value(u"resets_at"_s).toInteger()};
        if (w.resetsAt > 0) m_warned << w;
    }
}

void LimitsWarner::save() const {
    QJsonArray all;
    for (const Warned &w : m_warned)
        all << QJsonObject{{u"tool"_s, w.tool}, {u"bucket"_s, w.bucket}, {u"name"_s, w.name},
                           {u"week"_s, w.week}, {u"resets_at"_s, w.resetsAt}};
    QDir().mkpath(QFileInfo(m_path).absolutePath());
    QSaveFile f(m_path);
    if (!f.open(QIODevice::WriteOnly)) {
        qWarning("taos-dock: cannot remember the AI limits warnings");
        return;
    }
    f.setPermissions(QFile::ReadOwner | QFile::WriteOwner);
    f.write(QJsonDocument(QJsonObject{{u"warned"_s, all}}).toJson(QJsonDocument::Compact));
    if (!f.commit()) qWarning("taos-dock: cannot remember the AI limits warnings");
}
