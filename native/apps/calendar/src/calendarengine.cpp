// SPDX-License-Identifier: AGPL-3.0-or-later
// Session, loading and live updates.
#include "calendarengine.h"

#include <QCoreApplication>
#include <QSettings>
#include <QtQml/qqml.h>

#include "caltime.h"

using namespace Qt::StringLiterals;

namespace Taos::Apps {

namespace {
const QString kSettingsHidden = QStringLiteral("hiddenCalendars");
QSettings settings() { return QSettings(u"taos"_s, u"calendar"_s); }
}

CalendarEngine::CalendarEngine(QObject *parent) : QObject(parent)
{
    const auto model = [this](const QString &key, const QStringList &roles) {
        return new Taos::JsonListModel(roles, key, this);
    };
    const QStringList event{u"key"_s,  u"title"_s, u"time"_s,  u"person"_s, u"hue"_s,
                            u"name"_s, u"repeats"_s};
    m_days = model(u"slot"_s, {u"slot"_s, u"date"_s, u"weekday"_s, u"number"_s, u"today"_s, u"selected"_s, u"name"_s, u"missing"_s});
    m_blocks = model(u"seg"_s, event + QStringList{u"seg"_s, u"column"_s, u"top"_s, u"length"_s, u"lane"_s, u"lanes"_s,
                                                   u"before"_s, u"after"_s, u"place"_s});
    m_bars = model(u"key"_s, event + QStringList{u"column"_s, u"span"_s, u"lane"_s});
    m_month = model(u"slot"_s, {u"slot"_s, u"date"_s, u"number"_s, u"inMonth"_s, u"today"_s, u"selected"_s, u"name"_s, u"events"_s});
    m_mini = model(u"slot"_s, {u"slot"_s, u"date"_s, u"number"_s, u"inMonth"_s, u"today"_s, u"selected"_s, u"name"_s});
    m_agenda = model(u"key"_s, event + QStringList{u"email"_s, u"place"_s});
    m_calendarsModel = model(u"id"_s, {u"id"_s, u"name"_s, u"hue"_s, u"shown"_s});

    m_fixedNow = cal::parseIso(qEnvironmentVariable("TAOS_CALENDAR_NOW"));
    m_anchor = m_selected = m_lastToday = todayDate();
    const QStringList hidden = settings().value(kSettingsHidden).toStringList();
    m_hidden = QSet<QString>(hidden.begin(), hidden.end());

    m_clock.setInterval(20000);
    connect(&m_clock, &QTimer::timeout, this, &CalendarEngine::tick);
    m_retry.setInterval(qEnvironmentVariableIntValue("TAOS_CALENDAR_RETRY_MS") > 0
                            ? qEnvironmentVariableIntValue("TAOS_CALENDAR_RETRY_MS") : 5000);
    connect(&m_retry, &QTimer::timeout, this, &CalendarEngine::refresh);
    m_noticeTimer.setSingleShot(true);
    m_noticeTimer.setInterval(12000);
    connect(&m_noticeTimer, &QTimer::timeout, this, &CalendarEngine::dismissNotice);
    rebuild();
}

CalendarEngine::~CalendarEngine() { listen(false); }

qint64 CalendarEngine::nowMs() const { return m_fixedNow ? m_fixedNow : QDateTime::currentMSecsSinceEpoch(); }
QDate CalendarEngine::todayDate() const { return QDateTime::fromMSecsSinceEpoch(nowMs(), m_zone).date(); }

void CalendarEngine::setSession(Taos::Session *s)
{
    if (m_session == s)
        return;
    listen(false);
    if (m_session)
        disconnect(m_session, nullptr, this, nullptr);
    m_session = s;
    m_client = s ? s->client() : nullptr;
    if (s) {
        connect(s, &Taos::Session::userChanged, this, [this] {
            forget();
            refresh();
        });
        connect(s, &Taos::Session::stateChanged, this, [this] { refresh(); });
    }
    Q_EMIT sessionChanged();
    listen(m_running);
    refresh();
}

void CalendarEngine::setRunning(bool on)
{
    if (m_running == on)
        return;
    m_running = on;
    Q_EMIT runningChanged();
    listen(on);
    if (on) {
        m_clock.start();
        refresh();
    } else {
        m_clock.stop();
        m_retry.stop();
    }
}

void CalendarEngine::listen(bool on)
{
    if (on == m_listening || !m_client)
        return;
    m_listening = on;
    if (!on) {
        if (m_stream)
            disconnect(m_stream, nullptr, this, nullptr);
        m_stream = nullptr;
        m_client->releaseOsEvents();
        return;
    }
    m_stream = m_client->sharedOsEvents();
    connect(m_stream, &Taos::EventStream::connected, this, &CalendarEngine::refresh);
    connect(m_stream, &Taos::EventStream::eventReceived, this,
            [this](const QString &, const QString &, const QJsonValue &data) {
                const QString kind = data.toObject().value("kind"_L1).toString();
                if (kind.startsWith("calendar."_L1) || kind == "events.lagged"_L1)
                    refresh();
            });
    m_client->retainOsEvents();
}

void CalendarEngine::forget()
{
    ++m_gen;
    m_loaded = m_loading = m_again = m_away = m_refused = false;
    m_saving = false;
    m_problem.clear();
    m_events = {};
    m_extra = {};
    m_calendars = {};
    m_undo.clear();
    m_openKey.clear();
    m_question.clear();
    m_notice.clear();
    m_retry.stop();
    rebuild();
    updateDetail();
    Q_EMIT statusChanged();
    Q_EMIT questionChanged();
    Q_EMIT noticeChanged();
    Q_EMIT savingChanged();
}

void CalendarEngine::on(Taos::Reply *reply, std::function<void(const Taos::Result &)> then)
{
    const int gen = m_gen;
    reply->then(this, [this, gen, then = std::move(then)](const Taos::Result &r) {
        if (gen == m_gen)
            then(r);
    });
}

void CalendarEngine::rangeFor(QDate *first, QDate *after) const
{
    const int start = m_locale.firstDayOfWeek();
    const auto weekOf = [start](const QDate &d) { return d.addDays(-((d.dayOfWeek() - start + 7) % 7)); };
    if (m_view == "day"_L1) {
        *first = m_anchor;
        *after = m_anchor.addDays(1);
    } else if (m_view == "month"_L1) {
        *first = weekOf(QDate(m_anchor.year(), m_anchor.month(), 1));
        *after = first->addDays(42);
    } else {
        *first = weekOf(m_anchor);
        *after = first->addDays(7);
    }
}

void CalendarEngine::failed(const Taos::Error &e)
{
    m_refused = e.kind() == Taos::Error::Forbidden;
    m_away = !m_refused && e.kind() != Taos::Error::Unauthenticated;
    m_problem = m_refused ? tr("This account may not see the calendar.") : e.userMessage();
    if (m_refused) {
        m_events = {};
        m_extra = {};
        m_calendars = {};
        rebuild();
    }
    if (m_away && m_running)
        m_retry.start();
}

void CalendarEngine::refresh()
{
    if (!m_running || !m_client || !m_session || m_session->state() != Taos::Session::SignedIn)
        return;
    if (m_loading) {
        m_again = true;
        return;
    }
    m_loading = true;
    m_again = false;

    QDate first, after;
    rangeFor(&first, &after);
    // the agenda's day (tomorrow, or the chosen one) may lie outside the shown range
    const QDate agenda = agendaDay();
    const bool extra = agenda < first || agenda >= after;
    const auto iso = [this](const QDate &d) { return cal::isoLocal(cal::dayStart(d, m_zone), m_zone); };

    struct Got {
        QJsonArray calendars, events, extra;
        Taos::Error error;
    };
    auto got = std::make_shared<Got>();
    auto left = std::make_shared<int>(extra ? 3 : 2);
    const auto done = [this, got, left, first, after] {
        if (--*left > 0)
            return;
        m_loading = false;
        if (got->error.isError()) {
            failed(got->error);
        } else {
            m_calendars = got->calendars;
            m_events = got->events;
            m_extra = got->extra;
            m_loadedFirst = first;
            m_loadedAfter = after;
            m_loaded = true;
            m_away = m_refused = false;
            m_problem.clear();
            m_retry.stop();
            rebuild();
            updateDetail();
        }
        Q_EMIT statusChanged();
        if (m_again)
            refresh();
    };
    const auto take = [got, done](QJsonArray Got::*into) {
        return [got, done, into](const Taos::Result &r) {
            if (r.ok() && r.value.isArray())
                (*got).*into = r.value.toArray();
            else if (!got->error.isError())
                got->error = r.ok() ? Taos::Error(Taos::Error::Decode, u"not a list"_s) : r.error;
            done();
        };
    };
    Taos::Calendar api(m_client);
    on(api.calendars(), take(&Got::calendars));
    on(api.events(iso(first), iso(after)), take(&Got::events));
    if (extra)
        on(api.events(iso(agenda), iso(agenda.addDays(1))), take(&Got::extra));
}

void CalendarEngine::tick()
{
    const QDate today = todayDate();
    if (today != m_lastToday) {
        if (m_anchor == m_lastToday)
            m_anchor = today;
        if (m_selected == m_lastToday)
            m_selected = today;
        m_lastToday = today;
        rebuild();
        refresh();
    }
    Q_EMIT nowChanged();
}

void CalendarEngine::setView(const QString &v)
{
    if (v == m_view || (v != "day"_L1 && v != "week"_L1 && v != "month"_L1))
        return;
    // the day view opens on the day that was picked
    if (v == "day"_L1) {
        QDate first, after;
        rangeFor(&first, &after);
        if (m_selected >= first && m_selected < after)
            m_anchor = m_selected;
    }
    m_view = v;
    rebuild();
    Q_EMIT viewChanged();
    refresh();
}

QDate CalendarEngine::agendaDay() const
{
    const QDate today = todayDate();
    return !m_compact && m_selected == today ? today.addDays(1) : m_selected;
}

void CalendarEngine::setCompact(bool on)
{
    if (on == m_compact)
        return;
    m_compact = on;
    if (on)
        m_view = u"week"_s; // the phone has the week strip and a day list
    rebuild();
    Q_EMIT viewChanged();
    refresh();
}

void CalendarEngine::setAnchor(const QString &d)
{
    const QDate date = QDate::fromString(d, Qt::ISODate);
    if (!date.isValid() || date == m_anchor)
        return;
    m_anchor = date;
    rebuild();
    Q_EMIT viewChanged();
    refresh();
}

void CalendarEngine::select(const QString &d)
{
    const QDate date = QDate::fromString(d, Qt::ISODate);
    if (!date.isValid())
        return;
    m_selected = date;
    QDate first, after;
    rangeFor(&first, &after);
    if (date < first || date >= after || m_view == "day"_L1)
        m_anchor = date;
    rebuild();
    Q_EMIT viewChanged();
    refresh();
}

void CalendarEngine::step(int direction)
{
    if (m_view == "month"_L1)
        m_anchor = m_anchor.addMonths(direction);
    else
        m_anchor = m_anchor.addDays(direction * (m_view == "day"_L1 ? 1 : 7));
    m_selected = m_view == "day"_L1 ? m_anchor : m_selected.addDays(m_view == "week"_L1 ? direction * 7 : 0);
    if (m_view == "month"_L1)
        m_selected = m_anchor;
    rebuild();
    Q_EMIT viewChanged();
    refresh();
}

void CalendarEngine::goToday()
{
    m_anchor = m_selected = todayDate();
    rebuild();
    Q_EMIT viewChanged();
    refresh();
}

void CalendarEngine::setCalendarShown(const QString &id, bool shown)
{
    if (shown)
        m_hidden.remove(id);
    else
        m_hidden.insert(id);
    settings().setValue(kSettingsHidden, QStringList(m_hidden.begin(), m_hidden.end()));
    rebuild();
    updateDetail();
}

void CalendarEngine::note(const QString &text, const QString &tone, bool undo)
{
    m_notice = {{u"text"_s, text}, {u"tone"_s, tone}, {u"undo"_s, undo}};
    m_noticeTimer.start();
    Q_EMIT noticeChanged();
}

void CalendarEngine::dismissNotice()
{
    if (m_notice.isEmpty())
        return;
    m_notice.clear();
    Q_EMIT noticeChanged();
}

static void registerCalendarQmlTypes()
{
    qmlRegisterType<CalendarEngine>("Taos.Data", 1, 0, "CalendarEngine");
}
Q_COREAPP_STARTUP_FUNCTION(registerCalendarQmlTypes)

} // namespace Taos::Apps
