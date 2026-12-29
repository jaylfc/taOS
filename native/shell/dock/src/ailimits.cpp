// SPDX-License-Identifier: AGPL-3.0-or-later
#include "ailimits.h"

#include <QCoreApplication>
#include <QDateTime>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <algorithm>
#include <cmath>

using namespace Qt::StringLiterals;

namespace AiLimits {
namespace {
constexpr int kMaxPlans = 16;          // the controller takes no more than this from one machine
constexpr int kMaxName = 40;
constexpr qint64 kOldAfterS = 30 * 60;

QString tr(const char *s) { return QCoreApplication::translate("AiLimits", s); }

bool readPercent(const QJsonValue &v, int *out) {
    if (!v.isDouble()) return false;   // a missing number is not 0 percent
    *out = int(std::floor(qBound(0.0, v.toDouble(), 100.0)));
    return true;
}

QString ago(qint64 seconds) {
    if (seconds < 3600) return tr("seen %1 minutes ago").arg(seconds / 60);
    if (seconds < 86400) return seconds < 7200 ? tr("seen 1 hour ago") : tr("seen %1 hours ago").arg(seconds / 3600);
    return seconds < 2 * 86400 ? tr("seen 1 day ago") : tr("seen %1 days ago").arg(seconds / 86400);
}

// The day and the time, in the person's own words and time zone; today, the time alone.
QString when(qint64 at, qint64 now, const QLocale &locale) {
    const QDateTime t = QDateTime::fromSecsSinceEpoch(at);
    const QString time = locale.toString(t.time(), QLocale::ShortFormat);
    if (t.date() == QDateTime::fromSecsSinceEpoch(now).date()) return time;
    return tr("%1 %2").arg(locale.dayName(t.date().dayOfWeek(), QLocale::ShortFormat), time);
}

QString line(const Plan &p, const QList<Window> &valid, qint64 now, const QLocale &locale) {
    QStringList parts;
    for (const Window &w : valid) {
        QString part = (w.week ? tr("week %1 % left") : tr("5 hours %1 % left")).arg(w.left);
        parts << tr("%1, resets %2").arg(part, when(w.resetsAt, now, locale));
    }
    QString out = p.name + u": "_s + parts.join(u"; "_s);
    if (p.seenAt > 0 && now - p.seenAt > kOldAfterS) out += u", "_s + ago(now - p.seenAt);
    return out;
}
}  // namespace

QList<Plan> parse(const QByteArray &body) {
    QList<Plan> out;
    const QJsonArray plans = QJsonDocument::fromJson(body).object().value(u"plans"_s).toArray();
    for (const QJsonValue &v : plans) {
        const QJsonObject o = v.toObject();
        Plan p;
        // it goes into one line of a tooltip: no line breaks, no essays
        p.name = o.value(u"name"_s).toString().simplified().left(kMaxName);
        p.seenAt = qint64(o.value(u"seen_at"_s).toDouble());
        const QJsonArray windows = o.value(u"windows"_s).toArray();
        for (const QJsonValue &wv : windows) {
            const QJsonObject w = wv.toObject();
            const QString kind = w.value(u"kind"_s).toString();
            const QJsonValue resets = w.value(u"resets_at"_s);
            Window win;
            if ((kind != u"week"_s && kind != u"5h"_s) || !resets.isDouble() || !readPercent(w.value(u"left_percent"_s), &win.left))
                continue;
            win.week = kind == u"week"_s;
            win.resetsAt = qint64(resets.toDouble());
            if (win.week) p.windows.prepend(win);   // the week is said first
            else p.windows.append(win);
        }
        if (p.name.isEmpty() || p.windows.isEmpty() || !readPercent(o.value(u"left_percent"_s), &p.left)) continue;
        out << p;
        if (out.size() == kMaxPlans) break;
    }
    return out;
}

View view(const QList<Plan> &plans, qint64 now, const QLocale &locale) {
    View out;
    QList<int> left;
    for (const Plan &p : plans) {
        QList<Window> valid;
        bool weekPassed = false;
        for (const Window &w : p.windows) {
            if (w.resetsAt > now) valid << w;
            else if (w.week) weekPassed = true;
        }
        // A passed week takes the whole plan: its next answer brings the new week.
        if (weekPassed || valid.isEmpty()) continue;
        int percent = p.left;
        if (valid.size() != p.windows.size())   // the number belonged to all windows: take it from what is left
            percent = std::min_element(valid.cbegin(), valid.cend(), [](const Window &a, const Window &b) { return a.left < b.left; })->left;
        for (const Window &w : valid)
            if (out.nextReset == 0 || w.resetsAt < out.nextReset) out.nextReset = w.resetsAt;
        left << percent;
        out.lines << line(p, valid, now, locale);
    }
    if (left.size() <= 2) {
        out.rings = left;
        return out;
    }
    // More than two: the two with the least left, still in the answer's order.
    QList<int> order(left.size());
    for (int i = 0; i < order.size(); ++i) order[i] = i;
    std::stable_sort(order.begin(), order.end(), [&left](int a, int b) { return left[a] < left[b]; });
    out.rings = {left[std::min(order[0], order[1])], left[std::max(order[0], order[1])]};
    return out;
}

}  // namespace AiLimits
