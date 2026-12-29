// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// The Calendar app's engine: loads calendars and events, keeps them live, lays them out for the views and
// makes every change (with its undo). The QML only draws these models and calls these verbs.
// calendarengine.cpp: session, loading, live updates. calendarviews.cpp: the models.
// calendarforms.cpp: details and editor forms. calendarwrites.cpp: changes, repeats, conflicts, undo.
#include <QDate>
#include <QHash>
#include <QJsonArray>
#include <QJsonObject>
#include <QLocale>
#include <QObject>
#include <QPointer>
#include <QSet>
#include <QTimeZone>
#include <QTimer>
#include <QVariantMap>
#include <functional>

#include "taosqt/api.h"
#include "taosqt/client.h"
#include "taosqt/eventstream.h"
#include "taosqt/jsonmodel.h"
#include "taosqt/session.h"

namespace Taos::Apps {

class CalendarEngine : public QObject
{
    Q_OBJECT
    Q_PROPERTY(Taos::Session *session READ session WRITE setSession NOTIFY sessionChanged)
    Q_PROPERTY(bool running READ running WRITE setRunning NOTIFY runningChanged)
    Q_PROPERTY(QString view READ view WRITE setView NOTIFY viewChanged)       // day | week | month
    Q_PROPERTY(QString anchor READ anchor WRITE setAnchor NOTIFY viewChanged) // yyyy-MM-dd shown
    Q_PROPERTY(QString selected READ selected WRITE select NOTIFY viewChanged)
    Q_PROPERTY(QString today READ today NOTIFY changed)
    Q_PROPERTY(bool compact READ compact WRITE setCompact NOTIFY viewChanged) // the phone face
    Q_PROPERTY(bool loaded READ loaded NOTIFY statusChanged)
    Q_PROPERTY(bool away READ away NOTIFY statusChanged)       // the controller cannot be reached
    Q_PROPERTY(bool refused READ refused NOTIFY statusChanged) // 403
    Q_PROPERTY(QString problem READ problem NOTIFY statusChanged)
    Q_PROPERTY(QString title READ title NOTIFY changed)
    Q_PROPERTY(QString miniTitle READ miniTitle NOTIFY changed)
    Q_PROPERTY(QStringList weekdays READ weekdays NOTIFY changed)
    Q_PROPERTY(QStringList hourLabels READ hourLabels NOTIFY changed)
    Q_PROPERTY(int firstRow READ firstRow NOTIFY changed)      // where a fresh grid scrolls to
    Q_PROPERTY(int nowColumn READ nowColumn NOTIFY nowChanged)
    Q_PROPERTY(double nowRow READ nowRow NOTIFY nowChanged)
    Q_PROPERTY(int allDayLanes READ allDayLanes NOTIFY changed)
    Q_PROPERTY(int eventCount READ eventCount NOTIFY changed)  // in the shown range
    Q_PROPERTY(QString agendaTitle READ agendaTitle NOTIFY changed)
    Q_PROPERTY(Taos::JsonListModel *days READ days CONSTANT)
    Q_PROPERTY(Taos::JsonListModel *blocks READ blocks CONSTANT)
    Q_PROPERTY(Taos::JsonListModel *bars READ bars CONSTANT)
    Q_PROPERTY(Taos::JsonListModel *month READ month CONSTANT)
    Q_PROPERTY(Taos::JsonListModel *mini READ mini CONSTANT)
    Q_PROPERTY(Taos::JsonListModel *agenda READ agenda CONSTANT)
    Q_PROPERTY(Taos::JsonListModel *calendars READ calendars CONSTANT)
    Q_PROPERTY(QVariantMap detail READ detail NOTIFY detailChanged)
    Q_PROPERTY(QVariantMap question READ question NOTIFY questionChanged) // a repeating event: which ones?
    Q_PROPERTY(QVariantMap notice READ notice NOTIFY noticeChanged)       // {text, tone, undo}
    Q_PROPERTY(bool canUndo READ canUndo NOTIFY noticeChanged)
    Q_PROPERTY(bool saving READ saving NOTIFY savingChanged)

public:
    explicit CalendarEngine(QObject *parent = nullptr);
    ~CalendarEngine() override;

    Taos::Session *session() const { return m_session; }
    void setSession(Taos::Session *s);
    bool running() const { return m_running; }
    void setRunning(bool on);
    QString view() const { return m_view; }
    void setView(const QString &v);
    QString anchor() const { return m_anchor.toString(Qt::ISODate); }
    void setAnchor(const QString &d);
    QString selected() const { return m_selected.toString(Qt::ISODate); }
    void select(const QString &d);
    QString today() const { return todayDate().toString(Qt::ISODate); }
    bool compact() const { return m_compact; }
    void setCompact(bool on);
    bool loaded() const { return m_loaded; }
    bool away() const { return m_away; }
    bool refused() const { return m_refused; }
    QString problem() const { return m_problem; }
    QString title() const;
    QString miniTitle() const;
    QStringList weekdays() const;
    QStringList hourLabels() const { return m_hourLabels; }
    int firstRow() const { return m_firstRow; }
    int nowColumn() const;
    double nowRow() const;
    int allDayLanes() const { return m_allDayLanes; }
    int eventCount() const { return m_eventCount; }
    QString agendaTitle() const;
    Taos::JsonListModel *days() const { return m_days; }
    Taos::JsonListModel *blocks() const { return m_blocks; }
    Taos::JsonListModel *bars() const { return m_bars; }
    Taos::JsonListModel *month() const { return m_month; }
    Taos::JsonListModel *mini() const { return m_mini; }
    Taos::JsonListModel *agenda() const { return m_agenda; }
    Taos::JsonListModel *calendars() const { return m_calendarsModel; }
    QVariantMap detail() const { return m_detail; }
    QVariantMap question() const { return m_question; }
    QVariantMap notice() const { return m_notice; }
    bool canUndo() const { return !m_undo.isEmpty(); }
    bool saving() const { return m_saving; }

    Q_INVOKABLE void refresh();
    Q_INVOKABLE void step(int direction); // previous or next day, week or month
    Q_INVOKABLE void goToday();
    Q_INVOKABLE void setCalendarShown(const QString &id, bool shown);
    Q_INVOKABLE void open(const QString &key);
    Q_INVOKABLE void close() { open(QString()); }

    // forms (calendarforms.cpp)
    Q_INVOKABLE QVariantMap blank(const QString &date = QString(), double row = -1) const;
    Q_INVOKABLE QVariantMap form(const QString &key) const;
    Q_INVOKABLE QString dateText(const QString &iso) const; // "Fri 18 Dec 2026"
    Q_INVOKABLE QString parseDate(const QString &text) const; // iso, or "" when it is not a date
    Q_INVOKABLE QString parseTime(const QString &text) const; // "HH:mm", or ""
    Q_INVOKABLE QString showTime(const QString &hhmm) const;  // as the person's clock writes it
    Q_INVOKABLE QVariantList monthDays(const QString &iso) const; // 42 days for a date picker

    // changes (calendarwrites.cpp). `rows` are hour rows of the grid, `days` whole days.
    Q_INVOKABLE void moveBy(const QString &key, int days, double rows);
    Q_INVOKABLE void resizeBy(const QString &key, double rows);
    Q_INVOKABLE void nextWeek(const QString &key);
    /// New date and time from the details card. Returns a problem in words, or "".
    Q_INVOKABLE QString reschedule(const QString &key, const QVariantMap &when);
    /// Create (no key) or change. Only what differs from `original` is sent. Returns a problem, or "".
    Q_INVOKABLE QString save(const QVariantMap &form, const QVariantMap &original);
    Q_INVOKABLE void remove(const QString &key);
    Q_INVOKABLE void undo();
    Q_INVOKABLE void answer(const QString &scope); // "one" | "all"
    Q_INVOKABLE void cancelQuestion();
    Q_INVOKABLE void dismissNotice();

Q_SIGNALS:
    void sessionChanged();
    void runningChanged();
    void viewChanged();
    void changed();
    void nowChanged();
    void statusChanged();
    void detailChanged();
    void questionChanged();
    void noticeChanged();
    void savingChanged();
    void saved(const QString &key);
    void saveFailed(const QString &message);
    /// Someone else changed it first: `current` is the form of what is stored now.
    void saveConflict(const QVariantMap &current);
    /// The question was closed without an answer: nothing was sent.
    void cancelled();

private:
    struct Change {
        QString kind;        // move | next | patch | delete
        QJsonObject event;   // the row the person acted on
        QJsonObject fields;  // title, notes... for patch
        qint64 start = 0, end = 0; // new instants (timed)
        QString startDate, endDate; // new dates (all-day; end exclusive)
        int version = 0;     // the version the person saw
        QString key;
        bool fromForm = false;
    };
    struct Undo {
        QString what;        // restore | delete | time | patch
        QString id, occurrence;
        QJsonObject body;
        QString title;
        int base = 0;        // the version the undone change was made from
    };
    struct Item;             // a loaded event with its times worked out

    // calendarengine.cpp
    void forget();
    void tick();
    void listen(bool on);
    void rangeFor(QDate *first, QDate *after) const;
    void failed(const Taos::Error &e);
    void note(const QString &text, const QString &tone, bool undo = false);
    QDate todayDate() const;
    QDate agendaDay() const;
    qint64 nowMs() const;
    QTimeZone zone() const { return m_zone; }

    // calendarviews.cpp
    void rebuild();
    QList<QJsonObject> shownEvents() const;
    static QString keyOf(const QJsonObject &e);
    QJsonObject eventFor(const QString &key) const;
    QString timeText(qint64 ms) const;
    QString rangeText(const QJsonObject &e) const;
    QString hueOf(const QString &calendarId) const;
    QString person(const QJsonObject &e) const;
    QJsonObject calendarRow(const QString &id) const;
    qint64 startOf(const QJsonObject &e) const;
    qint64 endOf(const QJsonObject &e) const;
    QDate firstDayOf(const QJsonObject &e) const;
    QDate afterDayOf(const QJsonObject &e) const;

    // calendarforms.cpp
    void updateDetail();
    QVariantMap formFor(const QJsonObject &e) const;

    // calendarwrites.cpp
    QString times(const QVariantMap &f, Change *c) const;
    void submit(const Change &c);
    void run(Change c, const QString &scope);
    void send(const Change &c, const QString &id, const QString &occurrence, int version, const QJsonObject &base);
    void wrote(const Change &c, const Taos::Result &r, Undo undo);
    void create(const QVariantMap &form, const QJsonObject &body);
    void setSaving(bool on);
    void on(Taos::Reply *reply, std::function<void(const Taos::Result &)> then);

    QPointer<Taos::Session> m_session;
    QPointer<Taos::Client> m_client;
    QPointer<Taos::EventStream> m_stream;
    bool m_running = false, m_listening = false, m_compact = false;
    bool m_loaded = false, m_loading = false, m_again = false, m_away = false, m_refused = false, m_saving = false;
    int m_gen = 0, m_waiting = 0;
    QString m_problem;
    QString m_view = QStringLiteral("week");
    QDate m_anchor, m_selected, m_lastToday;
    QTimeZone m_zone = QTimeZone::systemTimeZone();
    QLocale m_locale;
    qint64 m_fixedNow = 0; // tests and pictures: TAOS_CALENDAR_NOW
    QTimer m_clock, m_retry, m_noticeTimer;
    QJsonArray m_events, m_extra, m_calendars;
    QDate m_loadedFirst, m_loadedAfter;
    QSet<QString> m_hidden;
    QStringList m_hourLabels;
    int m_firstRow = 8, m_allDayLanes = 0, m_eventCount = 0;
    Taos::JsonListModel *m_days, *m_blocks, *m_bars, *m_month, *m_mini, *m_agenda, *m_calendarsModel;
    QString m_openKey;
    QVariantMap m_detail, m_question, m_notice;
    Change m_pending;
    QList<Undo> m_undo;
    bool m_undoWanted = false; // Ctrl+Z pressed while the last write was still out
};

} // namespace Taos::Apps
