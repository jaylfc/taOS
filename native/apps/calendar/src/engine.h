// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// CalendarEngine: the service behind the Calendar app. It polls the controller
// and SSE streams, keeps the last good answer of each call, derives the merged
// views the web app derives. The QML is a face over this object.

#include <QDateTime>
#include <QJsonObject>
#include <QObject>
#include <QPointer>
#include <QTimer>
#include <QVariantList>
#include <QVariantMap>

#include "taosqt/client.h"
#include "types.h"

namespace Taos::Calendar {

class CalendarEngine : public QObject
{
    Q_OBJECT
    Q_PROPERTY(Taos::Client *client READ client WRITE setClient NOTIFY clientChanged)
    /// True while the window is visible: polling runs only then.
    Q_PROPERTY(bool active READ active WRITE setActive NOTIFY activeChanged)
    Q_PROPERTY(int phase READ phase NOTIFY phaseChanged)           ///< Phase
    Q_PROPERTY(QString errorText READ errorText NOTIFY errorChanged)
    Q_PROPERTY(bool refreshing READ refreshing NOTIFY refreshingChanged)
    Q_PROPERTY(QVariantList calendars READ calendars NOTIFY dataChanged)
    Q_PROPERTY(QVariantList events READ events NOTIFY dataChanged)
    Q_PROPERTY(QDateTime viewStart READ viewStart NOTIFY viewChanged)
    Q_PROPERTY(QDateTime viewEnd READ viewEnd NOTIFY viewChanged)
    Q_PROPERTY(int viewMode READ viewMode WRITE setViewMode NOTIFY viewModeChanged) // 0=Day, 1=Week, 2=Month
    Q_PROPERTY(int pollIntervalMs READ pollIntervalMs WRITE setPollIntervalMs NOTIFY intervalsChanged)

public:
    enum Phase { Loading, Ready, Unavailable };
    Q_ENUM(Phase)

    explicit CalendarEngine(QObject *parent = nullptr);
    ~CalendarEngine() override;

    Client *client() const;
    void setClient(Client *c);
    bool active() const { return m_active; }
    void setActive(bool on);
    int phase() const { return m_phase; }
    QString errorText() const { return m_error; }
    bool refreshing() const { return m_inFlight > 0; }
    QVariantList calendars() const { return m_calendars; }
    QVariantList events() const { return m_events; }
    QDateTime viewStart() const { return m_viewStart; }
    QDateTime viewEnd() const { return m_viewEnd; }
    int viewMode() const { return m_viewMode; }
    void setViewMode(int mode);
    int pollIntervalMs() const { return m_poll.interval(); }
    void setPollIntervalMs(int ms) { m_poll.setInterval(ms); Q_EMIT intervalsChanged(); }

    // Actions
    Q_INVOKABLE void refresh();
    Q_INVOKABLE void setViewRange(const QDateTime &start, const QDateTime &end);
    Q_INVOKABLE void goToday();
    Q_INVOKABLE void goPrev();
    Q_INVOKABLE void goNext();
    Q_INVOKABLE void createEvent(const QVariantMap &data);
    Q_INVOKABLE void updateEvent(const QString &eventId, const QVariantMap &patch);
    Q_INVOKABLE void deleteEvent(const QString &eventId);
    Q_INVOKABLE void moveEvent(const QString &eventId, const QDateTime &newStart, const QDateTime &newEnd);
    Q_INVOKABLE void moveEventNextWeek(const QString &eventId);
    Q_INVOKABLE void createCalendar(const QString &name, const QString &color, const QString &description);
    Q_INVOKABLE void updateCalendar(const QString &calId, const QVariantMap &patch);
    Q_INVOKABLE void deleteCalendar(const QString &calId);

Q_SIGNALS:
    void clientChanged();
    void activeChanged();
    void phaseChanged();
    void errorChanged();
    void refreshingChanged();
    void dataChanged();
    void viewChanged();
    void viewModeChanged();
    void intervalsChanged();
    void eventCreated(const QVariantMap &event);
    void eventUpdated(const QVariantMap &event);
    void eventDeleted(const QString &eventId);
    void eventMoved(const QVariantMap &event);
    void calendarCreated(const QVariantMap &calendar);
    void calendarUpdated(const QVariantMap &calendar);
    void calendarDeleted(const QString &calId);

private:
    void fetchCalendars();
    void fetchEvents();
    void applySseEvent(const QJsonObject &data);
    void setPhase(Phase p);
    void setError(const QString &e);
    void setViewRangeInternal(const QDateTime &start, const QDateTime &end);
    void refreshViewRange();

    QPointer<Client> m_client;
    QTimer m_poll;
    QTimer m_streamRetry;
    bool m_active = false;
    Phase m_phase = Loading;
    QString m_error;
    int m_inFlight = 0;
    QVariantList m_calendars;
    QVariantList m_events;
    QDateTime m_viewStart;
    QDateTime m_viewEnd;
    int m_viewMode = 1; // Week by default
    QPointer<Taos::EventStream> m_sseStream;
};

} // namespace Taos::Calendar
