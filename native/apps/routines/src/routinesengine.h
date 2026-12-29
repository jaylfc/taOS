// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// The engine of the native Routines app: the list, what each row and page says,
// and every change. The window only shows these and calls them, so an agent has
// the same operations as a person (see ../PARITY-routines.md).
#include <QJsonArray>
#include <QJsonObject>
#include <QPointer>
#include <QVariantList>
#include <QVariantMap>
#include <functional>

#include "taosqt/client.h"
#include "taosqt/session.h"

namespace Taos::Apps {

class RoutinesEngine : public QObject
{
    Q_OBJECT
    Q_PROPERTY(Taos::Session *session READ session WRITE setSession NOTIFY sessionChanged)
    Q_PROPERTY(bool running READ running WRITE setRunning NOTIFY runningChanged)
    Q_PROPERTY(bool windowActive READ windowActive WRITE setWindowActive NOTIFY windowActiveChanged)
    /// A list has been read; it stays on the screen while the next one is asked for.
    Q_PROPERTY(bool loaded READ loaded NOTIFY changed)
    Q_PROPERTY(bool loading READ loading NOTIFY changed)
    Q_PROPERTY(QString errorText READ errorText NOTIFY changed)
    /// The controller refused the list: this person is not an administrator.
    Q_PROPERTY(bool forbidden READ forbidden NOTIFY changed)
    Q_PROPERTY(int count READ count NOTIFY changed)
    /// [{title, rows}]: Next (soonest first), then Switched off.
    Q_PROPERTY(QVariantList groups READ groups NOTIFY changed)
    Q_PROPERTY(QString query READ query WRITE setQuery NOTIFY changed)
    Q_PROPERTY(int selected READ selected NOTIFY changed)
    /// The open routine (the keys of row()), empty when none is.
    Q_PROPERTY(QVariantMap current READ current NOTIFY changed)
    /// What is being done now: "", "create", "update", "switch", "remove", "preset".
    Q_PROPERTY(QString busy READ busy NOTIFY changed)
    /// Why the last change did not happen, in our own words. Never the server's.
    Q_PROPERTY(QString actionError READ actionError NOTIFY changed)
    Q_PROPERTY(QString notice READ notice NOTIFY changed)
    /// [{id, name, description, tasks: [{name, command, words, schedule}], exists}]
    Q_PROPERTY(QVariantList presets READ presets NOTIFY changed)
    Q_PROPERTY(bool presetsLoaded READ presetsLoaded NOTIFY changed)
    Q_PROPERTY(QString presetsError READ presetsError NOTIFY changed)
    /// [{name, title}]
    Q_PROPERTY(QVariantList agents READ agents NOTIFY changed)
    Q_PROPERTY(bool agentsFailed READ agentsFailed NOTIFY changed)
    /// Minutes this computer's clock is ahead of UTC, which the controller's schedules use.
    Q_PROPERTY(int utcOffset READ utcOffset WRITE setUtcOffset NOTIFY changed)

public:
    explicit RoutinesEngine(QObject *parent = nullptr);

    Taos::Session *session() const { return m_session; }
    void setSession(Taos::Session *s);
    bool running() const { return m_running; }
    void setRunning(bool on);
    bool windowActive() const { return m_windowActive; }
    void setWindowActive(bool on);
    bool loaded() const { return m_loaded; }
    bool loading() const { return m_loading; }
    QString errorText() const { return m_errorText; }
    bool forbidden() const { return m_forbidden; }
    int count() const { return m_rows.size(); }
    QVariantList groups() const;
    QString query() const { return m_query; }
    void setQuery(const QString &q);
    int selected() const { return m_selected; }
    QVariantMap current() const { return row(m_selected); }
    QString busy() const { return m_busy; }
    QString actionError() const { return m_actionError; }
    QString notice() const { return m_notice; }
    QVariantList presets() const;
    bool presetsLoaded() const { return m_presetsLoaded; }
    QString presetsError() const { return m_presetsError; }
    QVariantList agents() const;
    bool agentsFailed() const { return m_agentsFailed; }
    int utcOffset() const { return m_offset; }
    void setUtcOffset(int minutes);
    /// The clock the next and last times are worded against (Unix seconds); 0 is the computer's.
    void setNow(qint64 now) { m_now = now; }

    /// One routine as the window shows it; empty for an unknown id.
    Q_INVOKABLE QVariantMap row(int id) const;
    Q_INVOKABLE void select(int id);
    Q_INVOKABLE void refresh();
    Q_INVOKABLE void loadPresets();
    Q_INVOKABLE void clearMessages();

    // The schedule picker.
    /// {every: "minutes"|"hour"|"day"|"weekdays"|"week"|"month"|"custom", step, hour, minute, weekday, day}
    Q_INVOKABLE QVariantMap choiceOf(const QString &cron) const;
    /// Cron text (UTC) for a choice in this computer's time; "" when it cannot be written.
    Q_INVOKABLE QString cronFor(const QVariantMap &choice) const;
    /// {ok, words, next, problem} for cron text as it is typed.
    Q_INVOKABLE QVariantMap describe(const QString &cron) const;

    // Changes. Each one is one client operation.
    /// `fields`: {name, schedule, command, agent, description}.
    Q_INVOKABLE void create(const QVariantMap &fields);
    /// `fields`: {name, schedule, command, description}. The agent cannot be changed.
    Q_INVOKABLE void update(int id, const QVariantMap &fields);
    Q_INVOKABLE void setEnabled(int id, bool on);
    Q_INVOKABLE void remove(int id);
    Q_INVOKABLE void applyPreset(int id, const QString &agent);

Q_SIGNALS:
    void sessionChanged();
    void runningChanged();
    void windowActiveChanged();
    void changed();
    /// A change ended: `ok` closes the sheet that asked for it.
    void done(const QString &op, bool ok);

private:
    using Then = std::function<void(const Taos::Result &)>;

    Taos::Client *client() const;
    qint64 now() const;
    void forget();
    void loadAgents();
    void on(Taos::Reply *reply, Then then);
    bool begin(const QString &op);
    void finish(const Taos::Result &r, const QString &notice);
    QJsonObject routine(int id) const;
    QString agentTitle(const QString &name) const;
    /// "" when the fields can be sent.
    QString problem(const QVariantMap &fields) const;
    QString when(qint64 t) const;

    QPointer<Taos::Session> m_session;
    bool m_running = false, m_windowActive = false;
    bool m_loaded = false, m_loading = false, m_again = false, m_forbidden = false;
    bool m_presetsLoaded = false, m_agentsFailed = false;
    QString m_errorText, m_query, m_busy, m_actionError, m_notice, m_presetsError;
    QJsonArray m_rows, m_presets, m_agents;
    int m_selected = 0, m_offset = 0, m_gen = 0, m_created = 0;
    qint64 m_now = 0, m_listedAt = 0;
};

} // namespace Taos::Apps
