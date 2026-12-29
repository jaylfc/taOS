// SPDX-License-Identifier: AGPL-3.0-or-later
// Sending a change: the repeat question, the request, what comes back, and undo.
#include "calendarengine.h"

#include <QtMath>

#include "caltime.h"

using namespace Qt::StringLiterals;

namespace Taos::Apps {

namespace {
bool repeating(const QJsonObject &e)
{
    return !e.value("rrule"_L1).toString().isEmpty() || !e.value("parent_id"_L1).toString().isEmpty();
}
}

void CalendarEngine::submit(const Change &c)
{
    if (m_saving)
        return;
    if (repeating(c.event)) {
        m_pending = c;
        // one occurrence has no repeat rule or calendar of its own
        const bool onlyAll = c.fields.contains("rrule"_L1) || c.fields.contains("calendar_id"_L1);
        m_question = {{u"kind"_s, c.kind}, {u"title"_s, c.event.value("title"_L1).toString()},
                      {u"onlyAll"_s, onlyAll}};
        Q_EMIT questionChanged();
        return;
    }
    run(c, u"one"_s);
}

void CalendarEngine::cancelQuestion()
{
    if (m_question.isEmpty())
        return;
    m_question.clear();
    Q_EMIT questionChanged();
    Q_EMIT cancelled();
}

void CalendarEngine::answer(const QString &scope)
{
    if (m_question.isEmpty() || (scope != "one"_L1 && scope != "all"_L1))
        return;
    m_question.clear();
    Q_EMIT questionChanged();
    run(m_pending, scope);
}

void CalendarEngine::run(Change c, const QString &scope)
{
    if (!m_client)
        return;
    setSaving(true);
    const QJsonObject &e = c.event;
    const QString id = e.value("id"_L1).toString();
    const QString series = e.value("parent_id"_L1).toString();
    if (!repeating(e)) {
        send(c, id, {}, c.version, e);
    } else if (scope == "one"_L1) {
        // a changed occurrence is a row of its own; an unchanged one is named on its series
        send(c, id, series.isEmpty() ? e.value("recurrence_id"_L1).toString() : QString(), c.version, e);
    } else {
        const QString target = series.isEmpty() ? id : series;
        on(Taos::Calendar(m_client).event(target), [this, c, target, series](const Taos::Result &r) {
            if (!r.ok()) {
                wrote(c, r, {});
                return;
            }
            const QJsonObject record = r.value.toObject();
            send(c, target, {}, series.isEmpty() ? c.version : record.value("version"_L1).toInt(), record);
        });
    }
}

/// `base` is the record being written: the occurrence itself, or the whole series.
void CalendarEngine::send(const Change &c, const QString &id, const QString &occurrence, int version,
                          const QJsonObject &base)
{
    Taos::Calendar api(m_client);
    const QString title = base.value("title"_L1).toString();
    const bool wasAllDay = base.value("all_day"_L1).toBool();
    Undo undo{u"time"_s, id, {}, {}, title, version};
    if (c.kind == "delete"_L1) {
        undo.what = u"restore"_s;
        undo.occurrence = occurrence;
        on(api.deleteEvent(id, occurrence, version), [this, c, undo](const Taos::Result &r) { wrote(c, r, undo); });
        return;
    }
    QJsonObject body{{u"version"_s, version}};
    if (!occurrence.isEmpty())
        body.insert(u"occurrence"_s, occurrence);
    undo.body = {{u"start"_s, base.value("start"_L1)}, {u"end"_s, base.value("end"_L1)}};

    // new times for the record; for a whole series they move by as much as the occurrence did
    QJsonObject when;
    const bool retime = c.start != 0 || !c.startDate.isEmpty();
    if (retime) {
        const bool series = base.value("id"_L1) != c.event.value("id"_L1)
                         || (!base.value("rrule"_L1).toString().isEmpty()
                             && base.value("start"_L1) != c.event.value("start"_L1));
        if (!c.startDate.isEmpty()) {
            QDate a = QDate::fromString(c.startDate, Qt::ISODate), b = QDate::fromString(c.endDate, Qt::ISODate);
            if (series && wasAllDay) {
                const QDate from = firstDayOf(base).addDays(firstDayOf(c.event).daysTo(a));
                b = from.addDays(a.daysTo(b));
                a = from;
            }
            when = {{u"start"_s, a.toString(Qt::ISODate)}, {u"end"_s, b.toString(Qt::ISODate)}};
        } else {
            qint64 start = c.start, end = c.end;
            if (series && !wasAllDay) {
                const QByteArray own = base.value("tzid"_L1).toString().toLatin1();
                const QTimeZone z = QTimeZone::isTimeZoneIdAvailable(own) ? QTimeZone(own) : m_zone;
                start = cal::addWall(startOf(base), cal::wallDelta(startOf(c.event), c.start, z), z);
                end = start + (c.end - c.start);
            }
            when = {{u"start"_s, cal::isoLocal(start, m_zone)}, {u"end"_s, cal::isoLocal(end, m_zone)}};
        }
    }

    if (c.kind == "next"_L1) {
        body.insert(u"shift_days"_s, 7);
        on(api.moveEvent(id, body), [this, c, undo](const Taos::Result &r) { wrote(c, r, undo); });
        return;
    }
    if (c.kind == "move"_L1 && wasAllDay == !c.startDate.isEmpty()) {
        for (auto it = when.begin(); it != when.end(); ++it)
            body.insert(it.key(), it.value());
        on(api.moveEvent(id, body), [this, c, undo](const Taos::Result &r) { wrote(c, r, undo); });
        return;
    }
    // an edit: only what the person changed
    Undo back = undo;
    back.what = u"patch"_s;
    back.body = {};
    for (auto it = c.fields.begin(); it != c.fields.end(); ++it) {
        body.insert(it.key(), it.value());
        back.body.insert(it.key(), base.value(it.key()));
    }
    if (retime) {
        const bool allDay = !c.startDate.isEmpty();
        for (auto it = when.begin(); it != when.end(); ++it) {
            body.insert(it.key(), it.value());
            back.body.insert(it.key(), base.value(it.key()));
        }
        body.insert(u"all_day"_s, allDay);
        back.body.insert(u"all_day"_s, wasAllDay);
        if (wasAllDay && !allDay)
            body.insert(u"tzid"_s, QString::fromLatin1(m_zone.id()));
        if (allDay && !wasAllDay)
            back.body.insert(u"tzid"_s, base.value("tzid"_L1));
    }
    on(api.updateEvent(id, body), [this, c, back](const Taos::Result &r) { wrote(c, r, back); });
}

void CalendarEngine::wrote(const Change &c, const Taos::Result &r, Undo undo)
{
    setSaving(false);
    const QString title = c.event.value("title"_L1).toString();
    if (!r.ok()) {
        const bool conflict = r.error.kind() == Taos::Error::Conflict;
        const bool gone = r.error.kind() == Taos::Error::NotFound;
        const QString text = conflict ? tr("Someone else changed \"%1\" first. This is how it is now.").arg(title)
                           : gone ? tr("\"%1\" is no longer there.").arg(title)
                           : tr("Not saved: %1").arg(r.error.userMessage());
        if (c.fromForm) {
            if (conflict) {
                // show the stored state in the open editor; what was typed stays
                on(Taos::Calendar(m_client).event(c.event.value("id"_L1).toString()),
                   [this, c, text](const Taos::Result &now) {
                       QJsonObject record = now.value.toObject();
                       if (!now.ok())
                           return Q_EMIT saveFailed(text);
                       if (!record.value("rrule"_L1).toString().isEmpty()) {
                           // the series: keep this occurrence's own times, with the new version and words
                           for (const auto name : {"start"_L1, "end"_L1, "recurrence_id"_L1})
                               record.insert(name, c.event.value(name));
                       }
                       Q_EMIT saveConflict(formFor(record));
                       Q_EMIT saveFailed(text);
                   });
            } else {
                Q_EMIT saveFailed(text);
            }
        } else {
            note(text, u"warning"_s);
        }
        refresh();
        return;
    }
    const QJsonObject answer = r.value.toObject();
    if (undo.what != "restore"_L1) {
        undo.id = answer.value("id"_L1).toString(undo.id);
        undo.body.insert(u"version"_s, answer.value("version"_L1));
    }
    m_undo.append(undo);
    while (m_undo.size() > 20)
        m_undo.removeFirst();
    note(c.kind == "delete"_L1 ? tr("Deleted \"%1\".").arg(title)
         : c.kind == "patch"_L1 ? tr("Saved \"%1\".").arg(title)
                                : tr("Moved \"%1\".").arg(title), u"neutral"_s, true);
    // the open card follows a changed occurrence to its own row
    if (m_openKey == c.key)
        m_openKey = c.kind == "delete"_L1 ? QString() : keyOf(answer);
    if (c.fromForm)
        Q_EMIT saved(keyOf(answer));
    refresh();
}

void CalendarEngine::undo()
{
    if (m_saving) {
        m_undoWanted = true;
        return;
    }
    if (m_undo.isEmpty() || !m_client)
        return;
    const Undo u = m_undo.takeLast();
    setSaving(true);
    const auto done = [this, u](const Taos::Result &r) {
        if (r.ok()) {
            // our own undo moved the version on: the change before it now expects this one
            const QJsonObject answer = r.value.toObject();
            const QJsonValue now = answer.contains("event"_L1) ? answer.value("event"_L1).toObject().value("version"_L1)
                                                              : answer.value("version"_L1);
            for (Undo &older : m_undo)
                if (older.id == u.id && u.base > 0 && older.body.value("version"_L1).toInt() == u.base)
                    older.body.insert(u"version"_s, now);
        }
        setSaving(false);
        if (r.ok())
            note(tr("Undone: \"%1\".").arg(u.title), u"neutral"_s);
        else
            note(r.error.kind() == Taos::Error::Conflict || r.error.kind() == Taos::Error::NotFound
                     ? tr("\"%1\" has changed since then, so it was not undone.").arg(u.title)
                     : tr("Not undone: %1").arg(r.error.userMessage()), u"warning"_s);
        refresh();
    };
    Taos::Calendar api(m_client);
    if (u.what == "restore"_L1)
        on(api.restoreEvent(u.id, u.occurrence), done);
    else if (u.what == "delete"_L1)
        on(api.deleteEvent(u.id, {}, u.body.value("version"_L1).toInt()), done);
    else if (u.what == "time"_L1)
        on(api.moveEvent(u.id, u.body), done);
    else
        on(api.updateEvent(u.id, u.body), done);
}

} // namespace Taos::Apps
