// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// The engine of the native Memory app: what each page says and every change. The
// window only shows these and calls them, so an agent has the same operations as
// a person (see native/apps/PARITY-memory.md). No call here deletes a record.
#include <QHash>
#include <QJsonObject>
#include <QJsonValue>
#include <QPointer>
#include <QVariantList>
#include <QVariantMap>
#include <functional>

#include "taosqt/client.h"
#include "taosqt/session.h"

namespace Taos::Apps {

/// One thing asked of the controller. The last real answer stays when a later one fails.
struct Read {
    QJsonValue value;
    bool loaded = false, loading = false;
    QString error;
    int seq = 0;
    QJsonObject object() const { return value.toObject(); }
};

class MemoryEngine : public QObject
{
    Q_OBJECT
    Q_PROPERTY(Taos::Session *session READ session WRITE setSession NOTIFY sessionChanged)
    Q_PROPERTY(bool running READ running WRITE setRunning NOTIFY runningChanged)
    Q_PROPERTY(bool windowActive READ windowActive WRITE setWindowActive NOTIFY windowActiveChanged)
    /// A request of the overview is in flight.
    Q_PROPERTY(bool loading READ loading NOTIFY changed)
    /// Changes are offered: signed in as an administrator, and none was refused.
    Q_PROPERTY(bool admin READ admin NOTIFY changed)
    /// "overview", "sessions", "how", "agents" or "settings".
    Q_PROPERTY(QString page READ page WRITE setPage NOTIFY changed)
    /// [{id, title, glyph, color, line}] of the pages the service supports.
    Q_PROPERTY(QVariantList pages READ pages NOTIFY changed)
    /// {verdict: loading|ok|attention|unknown|limited, headline, line, attention: [{id, title, detail, tone,
    /// page}], figures: [{id, label, value, note, glyph}], agents: [{name, title, color}], agentsError}
    Q_PROPERTY(QVariantMap overview READ overview NOTIFY changed)
    /// {date, today, heading, query, loading, loaded, error, rows: [{id, title, detail, category, when}], note}
    Q_PROPERTY(QVariantMap sessionsView READ sessionsView NOTIFY changed)
    /// {open, id, loading, error, title, meta, description, category, events: [{who, time, text}], note}
    Q_PROPERTY(QVariantMap reader READ reader NOTIFY changed)
    /// {busy, label, yesterday, today, runs: [{title, state: running|done|failed|unsure, detail, at}]}
    Q_PROPERTY(QVariantMap sorting READ sorting NOTIFY changed)
    /// {loaded, loading, error, rows: [{name, title, color, line}]}
    Q_PROPERTY(QVariantMap agents READ agents NOTIFY changed)
    /// The chosen agent: {name, title, color, loaded, loading, error, strategy, choices: [{id, title}],
    /// layers: [{id, title, detail, on}], layersSet, memory}
    Q_PROPERTY(QVariantMap agent READ agent NOTIFY changed)
    /// {known, loading, error, where, local, reachable, tier, backend}
    Q_PROPERTY(QVariantMap service READ service NOTIFY changed)
    /// {known, loading, error, supported, name, builtIn, choices: [id], choicesError, choicesLoading}
    Q_PROPERTY(QVariantMap modelView READ modelView NOTIFY changed)
    /// {loaded, loading, error, fields: [{key, title, help, kind: bool|choice|number|text, value, choices,
    /// secret, hint, problem}], dirty, canSave}
    Q_PROPERTY(QVariantMap form READ form NOTIFY changed)
    /// The change being made: "", "agent", "model", "service", "settings". Sorting has its own (sorting.busy).
    Q_PROPERTY(QString busy READ busy NOTIFY changed)
    /// Why the last change did not happen, in our own words. Never the server's.
    Q_PROPERTY(QString actionError READ actionError NOTIFY changed)
    Q_PROPERTY(QString notice READ notice NOTIFY changed)

public:
    explicit MemoryEngine(QObject *parent = nullptr);

    Taos::Session *session() const { return m_session; }
    void setSession(Taos::Session *s);
    bool running() const { return m_running; }
    void setRunning(bool on);
    bool windowActive() const { return m_windowActive; }
    void setWindowActive(bool on);
    bool loading() const;
    bool admin() const;
    QString page() const { return m_page; }
    void setPage(const QString &page);
    QVariantList pages() const;
    QVariantMap overview() const;
    QVariantMap sessionsView() const;
    QVariantMap reader() const;
    QVariantMap sorting() const;
    QVariantMap agents() const;
    QVariantMap agent() const;
    QVariantMap service() const;
    QVariantMap modelView() const;
    QVariantMap form() const;
    QString busy() const { return m_busy; }
    QString actionError() const { return m_actionError; }
    QString notice() const { return m_notice; }

    Q_INVOKABLE void refresh();
    Q_INVOKABLE void clearMessages();
    Q_INVOKABLE void showDay(const QString &date);
    Q_INVOKABLE void search(const QString &text);
    Q_INVOKABLE void clearSearch();
    Q_INVOKABLE void openSession(int id);
    Q_INVOKABLE void closeSession();
    Q_INVOKABLE void chooseAgent(const QString &name);

    // Changes. Members get none of them.
    Q_INVOKABLE void sortYesterday();
    Q_INVOKABLE void sortDay(const QString &date);
    /// An empty `to` is today.
    Q_INVOKABLE void sortRange(const QString &from, const QString &to);
    /// Sort every kept day again. The window asks first.
    Q_INVOKABLE void rebuild();
    Q_INVOKABLE void setStrategy(const QString &agent, const QString &strategy);
    Q_INVOKABLE void setLayer(const QString &agent, const QString &layer, bool on);
    Q_INVOKABLE void loadModelChoices();
    Q_INVOKABLE void setModel(const QString &model);
    Q_INVOKABLE void useBuiltInModel();
    Q_INVOKABLE void connectService(const QString &url);
    Q_INVOKABLE void useLocalService();
    Q_INVOKABLE void edit(const QString &key, const QVariant &value);
    Q_INVOKABLE void discardEdits();
    Q_INVOKABLE void saveSettings();

Q_SIGNALS:
    void sessionChanged();
    void runningChanged();
    void windowActiveChanged();
    void changed();
    /// A change ended: `ok` closes the sheet that asked for it. `op` is busy's value, or "sort" / "rebuild".
    void done(const QString &op, bool ok);

private:
    using Then = std::function<void(const Taos::Result &)>;
    using After = std::function<QString(const QJsonValue &)>;

    Taos::Client *client() const;
    void forget();
    /// Run `then` with the answer, unless the person changed meanwhile.
    void on(Taos::Reply *reply, Then then);
    /// Ask for `read`; only the newest answer of it is taken.
    void load(Read &read, const QString &op, const QJsonObject &args = {});
    bool has(const QString &capability) const;
    void readConfig(const QString &name);
    bool begin(const QString &op);
    void succeed(const QString &notice = {});
    void fail(const QString &why);
    bool refused(const Taos::Error &e);
    /// Send a change; `after` takes the answer into the reads and gives the notice.
    void change(const QString &op, Taos::Reply *reply, const After &after);
    void sort(const QString &op, const QString &title, const QJsonObject &args);
    QVariantMap agentRow(const QJsonObject &a) const;
    QJsonObject agentObject(const QString &name) const;
    QString problemWith(const QString &key, const QVariant &value) const;
    QVariantList fields() const;
    void saveAgent(const QString &name, const QString &key, const QJsonValue &value);

    QPointer<Taos::Session> m_session;
    bool m_running = false, m_windowActive = false, m_forbidden = false;
    QString m_page = QStringLiteral("overview"), m_busy, m_actionError, m_notice;
    Read m_caps, m_stats, m_catalog, m_agentList, m_endpoint, m_memoryModel, m_settings, m_schema;
    Read m_day, m_found, m_lines, m_choices;
    QHash<QString, Read> m_configs;
    QString m_date, m_query, m_agentName, m_sorting;
    int m_open = 0;
    QVariantMap m_edits;
    QVariantList m_runs;
    qint64 m_readAt = 0;
    int m_gen = 0;
};

} // namespace Taos::Apps
