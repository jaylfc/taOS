// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// The Timeline tab's engine: everything it shows and does, with no UI in it. It asks the controller for
// the cards of one range, page by page, and turns the rows into bars: a bar from claimed to closed, open
// work running to now, and a created mark for a card that was never claimed (no invented start).
// Times are shown in the person's own (local) time zone; the range moves in time with the arrow keys
// instead of switching between week, month and quarter.
#include <QJsonArray>
#include <QObject>
#include <QPointer>
#include <QVariantList>
#include <QVariantMap>
#include <QString>
#include <QDateTime>

#include "taosqt/client.h"

namespace Taos::ProjectsApp {

using namespace Qt::StringLiterals;

class TimelineEngine : public QObject
{
    Q_OBJECT
    Q_PROPERTY(QString projectId READ projectId WRITE setProjectId NOTIFY projectIdChanged)
    /// false while another tab shows: the engine does no work then
    Q_PROPERTY(bool active READ active WRITE setActive NOTIFY activeChanged)
    /// loading | ready | error | refused (the controller said no)
    Q_PROPERTY(QString state READ state NOTIFY stateChanged)
    Q_PROPERTY(QString errorText READ errorText NOTIFY stateChanged)
    /// week | month | quarter | today
    Q_PROPERTY(QString range READ range WRITE setRange NOTIFY rangeChanged)
    Q_PROPERTY(QVariantList ranges READ ranges CONSTANT)
    /// the rows shown, grouped by person (Nobody last), newest activity first: title, who, startText,
    /// endText, isOpen, hasBar, createdMark, claimMark, closeMark, start, end
    Q_PROPERTY(QVariantList rows READ rows NOTIFY rowsChanged)
    Q_PROPERTY(int pages READ pages NOTIFY rowsChanged)          // cards read for the range shown, counted in hundreds
    Q_PROPERTY(bool capped READ capped NOTIFY rowsChanged)        // the cap was reached and more cards may exist
    Q_PROPERTY(bool hasMore READ hasMore NOTIFY rowsChanged)      // another page back is available
    Q_PROPERTY(QString cappedText READ cappedText NOTIFY rowsChanged)
    Q_PROPERTY(bool narrow READ narrow WRITE setNarrow NOTIFY narrowChanged)
    Q_PROPERTY(QString selectedId READ selectedId NOTIFY selectedChanged)
    Q_PROPERTY(QVariantMap selected READ selected NOTIFY selectedChanged)
    Q_PROPERTY(bool loading READ loading NOTIFY stateChanged)
    /// a refresh failed: the rows shown are the ones loaded before it
    Q_PROPERTY(bool refreshFailed READ refreshFailed NOTIFY stateChanged)
    /// the start of the shown time window, seconds since the epoch
    Q_PROPERTY(qint64 rangeStart READ rangeStart NOTIFY rangeStartChanged)
    /// the end of the shown time window, seconds since the epoch
    Q_PROPERTY(qint64 rangeEnd READ rangeEnd NOTIFY rangeEndChanged)
    /// a human line naming the shown range, e.g. "14 to 20 December"
    Q_PROPERTY(QString rangeTitle READ rangeTitle NOTIFY rangeTitleChanged)
    /// now, seconds since the epoch (open bars run to this, and the now line sits here)
    Q_PROPERTY(qint64 now READ now NOTIFY nowChanged)
public:
    explicit TimelineEngine(QObject *parent = nullptr);
    static void registerTypes();
    /// For tests: use this client instead of the default one.
    void setClient(Taos::Client *c) { m_client = c; }

    QString projectId() const { return m_projectId; }
    void setProjectId(const QString &id);
    bool active() const { return m_active; }
    void setActive(bool on);
    QString state() const { return m_state; }
    QString errorText() const { return m_error; }
    QString range() const { return m_range; }
    void setRange(const QString &r);
    QVariantList ranges() const;
    QVariantList rows() const { return m_rows; }
    int pages() const { return m_pages; }
    bool capped() const { return m_capped; }
    bool hasMore() const { return m_hasMore; }
    QString cappedText() const;
    bool narrow() const { return m_narrow; }
    void setNarrow(bool on);
    QString selectedId() const { return m_selectedId; }
    QVariantMap selected() const;
    bool loading() const { return m_state == QStringLiteral("loading"); }
    bool refreshFailed() const { return m_refreshFailed; }
    qint64 rangeStart() const { return m_windowStart; }
    qint64 rangeEnd() const { return m_windowEnd; }
    QString rangeTitle() const { return m_rangeTitle; }
    qint64 now() const { return m_now; }

    Q_INVOKABLE void refresh();
    Q_INVOKABLE void nextPage();
    Q_INVOKABLE void select(const QString &id);
    Q_INVOKABLE void clearSelection();
    Q_INVOKABLE void moveRange(int steps);   // -1/1: the range before/after in time; the page reloads
    /// The window a range covers, in seconds since the epoch, as {start, end}. Pure, so the tests pin it.
    static QVariantMap windowFor(const QString &range, qint64 now);
    /// The bars for one page of rows, with the window and now. Pure: the tests pin every rule.
    static QVariantList bars(const QJsonArray &tasks, const QVariantMap &window, qint64 now);

Q_SIGNALS:
    void projectIdChanged();
    void activeChanged();
    void stateChanged();
    void rangeChanged();
    void rangeStartChanged();
    void rangeEndChanged();
    void rangeTitleChanged();
    void nowChanged();
    void rowsChanged();
    void narrowChanged();
    void selectedChanged();

private:
    Taos::Client *client() const;
    void setState(const QString &s, const QString &err = {});
    void load(const QString &after, int pages);
    void applyRows(const QJsonArray &tasks, const QVariantMap &window, bool first);
    void fetchPeople();
    void showPeriod(const QDateTime &start);

    QPointer<Taos::Client> m_client;
    QString m_projectId;
    bool m_active = false;          // false: stop, no fetching
    QString m_state = QStringLiteral("loading");
    QString m_error;
    QString m_range = QStringLiteral("week");
    QVariantList m_ranges = {QStringLiteral("week"), QStringLiteral("month"), QStringLiteral("quarter"), QStringLiteral("today")};
    QVariantList m_rows;
    QString m_before;               // the before-cursor: the oldest updated_at fetched so far
    int m_pages = 0;
    bool m_capped = false;
    bool m_hasMore = false;
    bool m_narrow = false;
    QString m_selectedId;
    QVariantList m_people;
    int m_gen = 0;                  // bumped on every load: an older answer is dropped
    int m_peopleGen = 0;
    qint64 m_windowStart = 0;       // start of the shown time window
    qint64 m_windowEnd = 0;         // end of the shown time window
    QString m_rangeTitle;
    qint64 m_now = 0;
    bool m_refreshFailed = false;
};

} // namespace Taos::ProjectsApp
