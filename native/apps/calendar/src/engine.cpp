// SPDX-License-Identifier: AGPL-3.0-or-later
#include "engine.h"
#include "fmt.h"

#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QDateTime>
#include <QDebug>

using namespace Qt::StringLiterals;
using namespace Taos;
using namespace Taos::Calendar;

namespace {

constexpr int kDefaultPollMs = 30000; // 30 seconds
constexpr int kStreamBackoffBaseMs = 500;

QDateTime parseIso(const QString &s) {
    QDateTime dt = QDateTime::fromString(s, Qt::ISODate);
    if (!dt.isValid()) {
        // Try with Z suffix
        QString t = s;
        if (t.endsWith('Z')) {
            t.chop(1);
            t += QStringLiteral("+00:00");
            dt = QDateTime::fromString(t, Qt::ISODate);
        }
    }
    return dt;
}

QVariantMap eventFromJson(const QJsonObject &o) {
    Event e = Event::fromJson(o);
    return eventToMap(e);
}

QVariantMap calendarFromJson(const QJsonObject &o) {
    Calendar c = Calendar::fromJson(o);
    return calendarToMap(c);
}

} // namespace

CalendarEngine::CalendarEngine(QObject *parent)
    : QObject(parent)
{
    m_poll.setInterval(kDefaultPollMs);
    m_poll.setSingleShot(false);
    connect(&m_poll, &QTimer::timeout, this, [this] {
        if (m_active) {
            fetchCalendars();
            fetchEvents();
        }
    });

    m_streamRetry.setSingleShot(true);
    connect(&m_streamRetry, &QTimer::timeout, this, [this] {
        if (m_active && m_client) {
            // Reconnect stream
            QJsonObject query;
            m_sseStream = m_client->openStream(QStringLiteral("/api/calendar/events/stream"), query, this);
            connect(m_sseStream, &EventStream::message, this, [this](const QJsonObject &msg) {
                applySseEvent(msg);
            });
            connect(m_sseStream, &EventStream::error, this, [this](const Taos::Error &err) {
                if (m_active) {
                    m_streamRetry.start(err.isNetworkError() ? kStreamBackoffBaseMs : 5000);
                }
            });
            m_sseStream->start();
        }
    });
}

CalendarEngine::~CalendarEngine() {
    if (m_sseStream) {
        m_sseStream->deleteLater();
    }
}

Client *CalendarEngine::client() const {
    return m_client;
}

void CalendarEngine::setClient(Client *c) {
    if (m_client == c) return;
    m_client = c;
    Q_EMIT clientChanged();
    if (m_active) {
        refresh();
    }
}

void CalendarEngine::setActive(bool on) {
    if (m_active == on) return;
    m_active = on;
    Q_EMIT activeChanged();

    if (on) {
        if (m_client) {
            refresh();
            // Start SSE stream
            QJsonObject query;
            m_sseStream = m_client->openStream(QStringLiteral("/api/calendar/events/stream"), query, this);
            connect(m_sseStream, &EventStream::message, this, [this](const QJsonObject &msg) {
                applySseEvent(msg);
            });
            connect(m_sseStream, &EventStream::error, this, [this](const Taos::Error &err) {
                if (m_active) {
                    m_streamRetry.start(err.isNetworkError() ? kStreamBackoffBaseMs : 5000);
                }
            });
            m_sseStream->start();
        }
        m_poll.start();
    } else {
        m_poll.stop();
        if (m_sseStream) {
            m_sseStream->deleteLater();
            m_sseStream = nullptr;
        }
        m_streamRetry.stop();
    }
}

void CalendarEngine::setPhase(Phase p) {
    if (m_phase == p) return;
    m_phase = p;
    Q_EMIT phaseChanged();
}

void CalendarEngine::setError(const QString &e) {
    if (m_error == e) return;
    m_error = e;
    Q_EMIT errorChanged();
}

void CalendarEngine::setViewRangeInternal(const QDateTime &start, const QDateTime &end) {
    if (m_viewStart == start && m_viewEnd == end) return;
    m_viewStart = start;
    m_viewEnd = end;
    Q_EMIT viewChanged();
    if (m_active) {
        fetchEvents();
    }
}

void CalendarEngine::refreshViewRange() {
    setViewRangeInternal(m_viewStart, m_viewEnd);
}

void CalendarEngine::setViewMode(int mode) {
    if (m_viewMode == mode) return;
    m_viewMode = mode;
    Q_EMIT viewModeChanged();
    refreshViewRange();
}

void CalendarEngine::refresh() {
    if (!m_client || !m_active) return;
    fetchCalendars();
    fetchEvents();
}

void CalendarEngine::fetchCalendars() {
    if (!m_client) return;
    m_inFlight++;
    Q_EMIT refreshingChanged();
    setError({});

    auto *reply = m_client->call(QStringLiteral("calendar.list_calendars"));
    connect(reply, &Reply::finished, this, [this](const Taos::Result &r) {
        m_inFlight--;
        Q_EMIT refreshingChanged();
        if (!r.ok()) {
            setError(r.error.userMessage());
            if (m_phase == Loading) setPhase(Unavailable);
            return;
        }
        const QJsonArray arr = r.value.toArray();
        m_calendars.clear();
        for (const auto &v : arr) {
            m_calendars << calendarFromJson(v.toObject());
        }
        if (m_phase == Loading) setPhase(Ready);
        Q_EMIT dataChanged();
    });
}

void CalendarEngine::fetchEvents() {
    if (!m_client || !m_viewStart.isValid() || !m_viewEnd.isValid()) return;
    m_inFlight++;
    Q_EMIT refreshingChanged();
    setError({});

    QJsonObject args;
    args[QStringLiteral("start")] = m_viewStart.toString(Qt::ISODate);
    args[QStringLiteral("end")] = m_viewEnd.toString(Qt::ISODate);

    auto *reply = m_client->call(QStringLiteral("calendar.list_events"), args);
    connect(reply, &Reply::finished, this, [this](const Taos::Result &r) {
        m_inFlight--;
        Q_EMIT refreshingChanged();
        if (!r.ok()) {
            setError(r.error.userMessage());
            if (m_phase == Loading) setPhase(Unavailable);
            return;
        }
        const QJsonArray arr = r.value.toArray();
        m_events.clear();
        for (const auto &v : arr) {
            m_events << eventFromJson(v.toObject());
        }
        if (m_phase == Loading) setPhase(Ready);
        Q_EMIT dataChanged();
    });
}

void CalendarEngine::applySseEvent(const QJsonObject &msg) {
    const QString type = msg.value(QStringLiteral("type")).toString();
    const QJsonObject payload = msg.value(QStringLiteral("payload")).toObject();

    if (type == QStringLiteral("event_created")) {
        const QVariantMap ev = eventFromJson(payload.value(QStringLiteral("event")).toObject());
        // Add to list if in current view range
        const QDateTime start = parseIso(ev.value(QStringLiteral("start")).toString());
        const QDateTime end = parseIso(ev.value(QStringLiteral("end")).toString());
        if (start < m_viewEnd && end > m_viewStart) {
            m_events << ev;
            Q_EMIT dataChanged();
        }
        Q_EMIT eventCreated(ev);
    } else if (type == QStringLiteral("event_updated")) {
        const QVariantMap ev = eventFromJson(payload.value(QStringLiteral("event")).toObject());
        const QString id = ev.value(QStringLiteral("id")).toString();
        for (int i = 0; i < m_events.size(); ++i) {
            if (m_events[i].toMap().value(QStringLiteral("id")) == id) {
                m_events[i] = ev;
                Q_EMIT dataChanged();
                break;
            }
        }
        Q_EMIT eventUpdated(ev);
    } else if (type == QStringLiteral("event_deleted")) {
        const QString id = payload.value(QStringLiteral("event_id")).toString();
        for (int i = 0; i < m_events.size(); ++i) {
            if (m_events[i].toMap().value(QStringLiteral("id")) == id) {
                m_events.removeAt(i);
                Q_EMIT dataChanged();
                break;
            }
        }
        Q_EMIT eventDeleted(id);
    } else if (type == QStringLiteral("event_moved")) {
        const QVariantMap ev = eventFromJson(payload.value(QStringLiteral("event")).toObject());
        const QString id = ev.value(QStringLiteral("id")).toString();
        for (int i = 0; i < m_events.size(); ++i) {
            if (m_events[i].toMap().value(QStringLiteral("id")) == id) {
                m_events[i] = ev;
                Q_EMIT dataChanged();
                break;
            }
        }
        Q_EMIT eventMoved(ev);
    } else if (type == QStringLiteral("calendar_created")) {
        const QVariantMap cal = calendarFromJson(payload.value(QStringLiteral("calendar")).toObject());
        m_calendars << cal;
        Q_EMIT dataChanged();
        Q_EMIT calendarCreated(cal);
    } else if (type == QStringLiteral("calendar_updated")) {
        const QVariantMap cal = calendarFromJson(payload.value(QStringLiteral("calendar")).toObject());
        const QString id = cal.value(QStringLiteral("id")).toString();
        for (int i = 0; i < m_calendars.size(); ++i) {
            if (m_calendars[i].toMap().value(QStringLiteral("id")) == id) {
                m_calendars[i] = cal;
                Q_EMIT dataChanged();
                break;
            }
        }
        Q_EMIT calendarUpdated(cal);
    } else if (type == QStringLiteral("calendar_deleted")) {
        const QString id = payload.value(QStringLiteral("calendar_id")).toString();
        for (int i = 0; i < m_calendars.size(); ++i) {
            if (m_calendars[i].toMap().value(QStringLiteral("id")) == id) {
                m_calendars.removeAt(i);
                Q_EMIT dataChanged();
                break;
            }
        }
        Q_EMIT calendarDeleted(id);
    }
}

// ---- Actions ----

void CalendarEngine::goToday() {
    const QDateTime now = QDateTime::currentDateTime();
    QDateTime start, end;
    switch (m_viewMode) {
    case 0: // Day
        start = Fmt::startOfDay(now);
        end = Fmt::endOfDay(now);
        break;
    case 1: // Week
        start = Fmt::startOfWeek(now);
        end = Fmt::endOfWeek(now);
        break;
    case 2: // Month
        start = QDateTime(QDate(now.date().year(), now.date().month(), 1), QTime(0,0), now.timeZone());
        end = start.addMonths(1).addSecs(-1);
        break;
    }
    setViewRangeInternal(start, end);
}

void CalendarEngine::goPrev() {
    QDateTime start = m_viewStart;
    QDateTime end = m_viewEnd;
    switch (m_viewMode) {
    case 0: start = start.addDays(-1); end = end.addDays(-1); break;
    case 1: start = start.addDays(-7); end = end.addDays(-7); break;
    case 2: start = start.addMonths(-1); end = end.addMonths(-1); break;
    }
    setViewRangeInternal(start, end);
}

void CalendarEngine::goNext() {
    QDateTime start = m_viewStart;
    QDateTime end = m_viewEnd;
    switch (m_viewMode) {
    case 0: start = start.addDays(1); end = end.addDays(1); break;
    case 1: start = start.addDays(7); end = end.addDays(7); break;
    case 2: start = start.addMonths(1); end = end.addMonths(1); break;
    }
    setViewRangeInternal(start, end);
}

void CalendarEngine::setViewRange(const QDateTime &start, const QDateTime &end) {
    setViewRangeInternal(start, end);
}

void CalendarEngine::createEvent(const QVariantMap &data) {
    if (!m_client) return;
    QJsonObject args;
    args[QStringLiteral("calendar_id")] = data.value(QStringLiteral("calendarId")).toString();
    args[QStringLiteral("title")] = data.value(QStringLiteral("title")).toString();
    args[QStringLiteral("start")] = data.value(QStringLiteral("start")).toString();
    args[QStringLiteral("end")] = data.value(QStringLiteral("end")).toString();
    args[QStringLiteral("all_day")] = data.value(QStringLiteral("allDay")).toBool();
    args[QStringLiteral("description")] = data.value(QStringLiteral("description")).toString();
    args[QStringLiteral("location")] = data.value(QStringLiteral("location")).toString();
    QJsonArray att;
    for (const auto &a : data.value(QStringLiteral("attendees")).toStringList()) {
        att << a;
    }
    args[QStringLiteral("attendees")] = att;

    auto *reply = m_client->call(QStringLiteral("calendar.create_event"), args);
    connect(reply, &Reply::finished, this, [this](const Taos::Result &r) {
        if (!r.ok()) {
            setError(r.error.userMessage());
            return;
        }
        const QVariantMap ev = eventFromJson(r.value.toObject());
        Q_EMIT eventCreated(ev);
    });
}

void CalendarEngine::updateEvent(const QString &eventId, const QVariantMap &patch) {
    if (!m_client) return;
    QJsonObject args;
    if (patch.contains(QStringLiteral("calendarId")))
        args[QStringLiteral("calendar_id")] = patch.value(QStringLiteral("calendarId")).toString();
    if (patch.contains(QStringLiteral("title")))
        args[QStringLiteral("title")] = patch.value(QStringLiteral("title")).toString();
    if (patch.contains(QStringLiteral("start")))
        args[QStringLiteral("start")] = patch.value(QStringLiteral("start")).toString();
    if (patch.contains(QStringLiteral("end")))
        args[QStringLiteral("end")] = patch.value(QStringLiteral("end")).toString();
    if (patch.contains(QStringLiteral("allDay")))
        args[QStringLiteral("all_day")] = patch.value(QStringLiteral("allDay")).toBool();
    if (patch.contains(QStringLiteral("description")))
        args[QStringLiteral("description")] = patch.value(QStringLiteral("description")).toString();
    if (patch.contains(QStringLiteral("location")))
        args[QStringLiteral("location")] = patch.value(QStringLiteral("location")).toString();
    if (patch.contains(QStringLiteral("attendees"))) {
        QJsonArray att;
        for (const auto &a : patch.value(QStringLiteral("attendees")).toStringList()) {
            att << a;
        }
        args[QStringLiteral("attendees")] = att;
    }

    auto *reply = m_client->call(QStringLiteral("calendar.update_event"), args);
    connect(reply, &Reply::finished, this, [this](const Taos::Result &r) {
        if (!r.ok()) {
            setError(r.error.userMessage());
            return;
        }
        const QVariantMap ev = eventFromJson(r.value.toObject());
        Q_EMIT eventUpdated(ev);
    });
}

void CalendarEngine::deleteEvent(const QString &eventId) {
    if (!m_client) return;
    auto *reply = m_client->call(QStringLiteral("calendar.delete_event"), {{QStringLiteral("id"), eventId}});
    connect(reply, &Reply::finished, this, [this, eventId](const Taos::Result &r) {
        if (!r.ok()) {
            setError(r.error.userMessage());
            return;
        }
        Q_EMIT eventDeleted(eventId);
    });
}

void CalendarEngine::moveEvent(const QString &eventId, const QDateTime &newStart, const QDateTime &newEnd) {
    if (!m_client) return;
    QJsonObject args;
    args[QStringLiteral("new_start")] = newStart.toString(Qt::ISODate);
    args[QStringLiteral("new_end")] = newEnd.toString(Qt::ISODate);

    auto *reply = m_client->call(QStringLiteral("calendar.move_event"), args);
    connect(reply, &Reply::finished, this, [this](const Taos::Result &r) {
        if (!r.ok()) {
            setError(r.error.userMessage());
            return;
        }
        const QVariantMap ev = eventFromJson(r.value.toObject());
        Q_EMIT eventMoved(ev);
    });
}

void CalendarEngine::moveEventNextWeek(const QString &eventId) {
    // Find the event and compute new start/end +7 days
    for (const auto &v : m_events) {
        const QVariantMap ev = v.toMap();
        if (ev.value(QStringLiteral("id")) == eventId) {
            QDateTime start = parseIso(ev.value(QStringLiteral("start")).toString());
            QDateTime end = parseIso(ev.value(QStringLiteral("end")).toString());
            moveEvent(eventId, start.addDays(7), end.addDays(7));
            return;
        }
    }
}

void CalendarEngine::createCalendar(const QString &name, const QString &color, const QString &description) {
    if (!m_client) return;
    QJsonObject args;
    args[QStringLiteral("name")] = name;
    args[QStringLiteral("color")] = color;
    args[QStringLiteral("description")] = description;

    auto *reply = m_client->call(QStringLiteral("calendar.create_calendar"), args);
    connect(reply, &Reply::finished, this, [this](const Taos::Result &r) {
        if (!r.ok()) {
            setError(r.error.userMessage());
            return;
        }
        const QVariantMap cal = calendarFromJson(r.value.toObject());
        Q_EMIT calendarCreated(cal);
    });
}

void CalendarEngine::updateCalendar(const QString &calId, const QVariantMap &patch) {
    if (!m_client) return;
    QJsonObject args;
    if (patch.contains(QStringLiteral("name")))
        args[QStringLiteral("name")] = patch.value(QStringLiteral("name")).toString();
    if (patch.contains(QStringLiteral("color")))
        args[QStringLiteral("color")] = patch.value(QStringLiteral("color")).toString();
    if (patch.contains(QStringLiteral("description")))
        args[QStringLiteral("description")] = patch.value(QStringLiteral("description")).toString();

    auto *reply = m_client->call(QStringLiteral("calendar.update_calendar"), args);
    connect(reply, &Reply::finished, this, [this](const Taos::Result &r) {
        if (!r.ok()) {
            setError(r.error.userMessage());
            return;
        }
        const QVariantMap cal = calendarFromJson(r.value.toObject());
        Q_EMIT calendarUpdated(cal);
    });
}

void CalendarEngine::deleteCalendar(const QString &calId) {
    if (!m_client) return;
    auto *reply = m_client->call(QStringLiteral("calendar.delete_calendar"), {{QStringLiteral("id"), calId}});
    connect(reply, &Reply::finished, this, [this, calId](const Taos::Result &r) {
        if (!r.ok()) {
            setError(r.error.userMessage());
            return;
        }
        Q_EMIT calendarDeleted(calId);
    });
}
