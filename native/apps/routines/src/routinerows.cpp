// SPDX-License-Identifier: AGPL-3.0-or-later
// What the window says about a routine, a preset and a schedule.
#include "routinesengine.h"

#include <QDateTime>
#include <QLocale>
#include <QTimeZone>
#include <algorithm>

#include "cron.h"

using namespace Qt::StringLiterals;

namespace Taos::Apps {

namespace {

const QStringList EVERY = {u"minutes"_s, u"hour"_s, u"day"_s, u"weekdays"_s, u"week"_s, u"month"_s, u"custom"_s};

QString scheduleWords(const QString &schedule, int offset)
{
    const QString words = Cron::words(schedule, offset);
    return words.isEmpty() ? RoutinesEngine::tr("A schedule this app cannot read") : words;
}

} // namespace

qint64 RoutinesEngine::now() const { return m_now ? m_now : QDateTime::currentSecsSinceEpoch(); }

QString RoutinesEngine::when(qint64 t) const
{
    const auto local = [this](qint64 s) { return QDateTime::fromSecsSinceEpoch(s + m_offset * 60, QTimeZone::UTC); };
    const QDateTime at = local(t);
    const qint64 days = local(now()).date().daysTo(at.date());
    const QString clock = at.time().toString(u"HH:mm"_s);
    if (days == 0)
        return tr("Today at %1").arg(clock);
    if (days == 1)
        return tr("Tomorrow at %1").arg(clock);
    if (days == -1)
        return tr("Yesterday at %1").arg(clock);
    const QString pattern = at.date().year() == local(now()).date().year() ? u"ddd d MMM"_s : u"d MMM yyyy"_s;
    return tr("%1 at %2").arg(QLocale::c().toString(at.date(), pattern), clock);
}

QString RoutinesEngine::agentTitle(const QString &name) const
{
    for (const QJsonValue &v : m_agents) {
        const QJsonObject a = v.toObject();
        if (a.value(u"name"_s).toString() == name) {
            const QString shown = a.value(u"display_name"_s).toString();
            return shown.isEmpty() ? name : shown;
        }
    }
    return name;
}

QVariantMap RoutinesEngine::row(int id) const
{
    const QJsonObject r = routine(id);
    if (r.isEmpty())
        return {};
    const QString schedule = r.value(u"schedule"_s).toString();
    const QString agentName = r.value(u"agent_name"_s).toString();
    const QString agent = agentName.isEmpty() ? QString() : agentTitle(agentName);
    const QString words = scheduleWords(schedule, m_offset);
    const bool enabled = r.value(u"enabled"_s).toBool();
    const auto parsed = Cron::parse(schedule);
    const qint64 nextAt = enabled && parsed ? Cron::next(*parsed, now()) : 0;
    const qint64 last = r.value(u"last_run"_s).toInteger();
    const QString nextText = !enabled ? tr("Switched off") : !parsed ? tr("Not known")
                             : !nextAt ? tr("Never") : when(nextAt);
    return {{u"id"_s, id},
            {u"name"_s, r.value(u"name"_s).toString()},
            {u"agentName"_s, agentName},
            {u"agent"_s, agent},
            {u"schedule"_s, schedule},
            {u"command"_s, r.value(u"command"_s).toString()},
            {u"description"_s, r.value(u"description"_s).toString()},
            {u"enabled"_s, enabled},
            {u"words"_s, words},
            {u"readable"_s, parsed.has_value()},
            {u"nextAt"_s, nextAt},
            {u"nextText"_s, nextText},
            {u"lastText"_s, last ? when(last) : tr("Never")},
            {u"line"_s, agent.isEmpty() ? words : agent + u" · "_s + words}};
}

QVariantList RoutinesEngine::groups() const
{
    QList<QVariantMap> on, off;
    const QString q = m_query.trimmed();
    for (const QJsonValue &v : m_rows) {
        const QVariantMap r = row(v.toObject().value(u"id"_s).toInt());
        if (r.isEmpty())
            continue;
        if (!q.isEmpty()) {
            const QStringList in = {u"name"_s, u"agent"_s, u"words"_s, u"command"_s, u"description"_s};
            if (std::none_of(in.begin(), in.end(),
                             [&](const QString &k) { return r.value(k).toString().contains(q, Qt::CaseInsensitive); }))
                continue;
        }
        (r.value(u"enabled"_s).toBool() ? on : off) << r;
    }
    const auto byName = [](const QVariantMap &a, const QVariantMap &b) {
        return a.value(u"name"_s).toString().localeAwareCompare(b.value(u"name"_s).toString()) < 0;
    };
    std::stable_sort(on.begin(), on.end(), byName);
    std::stable_sort(off.begin(), off.end(), byName);
    std::stable_sort(on.begin(), on.end(), [](const QVariantMap &a, const QVariantMap &b) {
        const qint64 x = a.value(u"nextAt"_s).toLongLong(), y = b.value(u"nextAt"_s).toLongLong();
        return x && y ? x < y : x > y; // one with no next time goes last
    });
    QVariantList out;
    const auto group = [&out](const QString &title, const QList<QVariantMap> &rows) {
        if (rows.isEmpty())
            return;
        QVariantList list;
        for (const QVariantMap &r : rows)
            list << r;
        out << QVariantMap{{u"title"_s, title}, {u"rows"_s, list}};
    };
    group(tr("Next"), on);
    group(tr("Switched off"), off);
    return out;
}

QVariantList RoutinesEngine::agents() const
{
    QVariantList out;
    for (const QJsonValue &v : m_agents) {
        const QString name = v.toObject().value(u"name"_s).toString();
        if (!name.isEmpty())
            out << QVariantMap{{u"name"_s, name}, {u"title"_s, agentTitle(name)}};
    }
    return out;
}

QVariantList RoutinesEngine::presets() const
{
    QStringList taken;
    for (const QJsonValue &v : m_rows)
        taken << v.toObject().value(u"name"_s).toString();
    QVariantList out;
    for (const QJsonValue &v : m_presets) {
        const QJsonObject p = v.toObject();
        QVariantList tasks;
        int exists = 0;
        for (const QJsonValue &t : p.value(u"tasks"_s).toArray()) {
            const QJsonObject o = t.toObject();
            const QString name = o.value(u"name"_s).toString(), schedule = o.value(u"schedule"_s).toString();
            exists += taken.contains(name) ? 1 : 0;
            tasks << QVariantMap{{u"name"_s, name},
                                 {u"schedule"_s, schedule},
                                 {u"command"_s, o.value(u"command"_s).toString()},
                                 {u"description"_s, o.value(u"description"_s).toString()},
                                 {u"words"_s, scheduleWords(schedule, m_offset)}};
        }
        out << QVariantMap{{u"id"_s, p.value(u"id"_s).toInt()},
                           {u"name"_s, p.value(u"name"_s).toString()},
                           {u"description"_s, p.value(u"description"_s).toString()},
                           {u"tasks"_s, tasks},
                           {u"exists"_s, exists}};
    }
    return out;
}

QVariantMap RoutinesEngine::choiceOf(const QString &cron) const
{
    const Cron::Choice c = Cron::choiceOf(cron, m_offset);
    return {{u"every"_s, EVERY.at(int(c.every))}, {u"step"_s, c.step},       {u"hour"_s, c.hour},
            {u"minute"_s, c.minute},              {u"weekday"_s, c.weekday}, {u"day"_s, c.day}};
}

QString RoutinesEngine::cronFor(const QVariantMap &choice) const
{
    Cron::Choice c;
    const int every = EVERY.indexOf(choice.value(u"every"_s).toString());
    if (every < 0)
        return {};
    c.every = Cron::Every(every);
    c.step = choice.value(u"step"_s, c.step).toInt();
    c.hour = choice.value(u"hour"_s, c.hour).toInt();
    c.minute = choice.value(u"minute"_s, c.minute).toInt();
    c.weekday = choice.value(u"weekday"_s, c.weekday).toInt();
    c.day = choice.value(u"day"_s, c.day).toInt();
    return Cron::build(c, m_offset);
}

QVariantMap RoutinesEngine::describe(const QString &cron) const
{
    const auto parsed = Cron::parse(cron);
    const qint64 next = parsed ? Cron::next(*parsed, now()) : 0;
    const QString problem = !parsed ? tr("Write five fields: minute, hour, day, month, weekday. "
                                         "For example 0 9 * * 1-5.")
                            : !next ? tr("That day never comes.") : QString();
    return {{u"ok"_s, problem.isEmpty()},
            {u"problem"_s, problem},
            {u"words"_s, parsed ? Cron::words(cron, m_offset) : QString()},
            {u"next"_s, next ? when(next) : QString()}};
}

} // namespace Taos::Apps
