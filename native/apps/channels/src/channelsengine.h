// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// The engine of the native Channels app: the list, what each row and page says,
// and every change. The window only shows these and calls them, so an agent has
// the same operations as a person (see ../PARITY-channels.md).
//
// A token goes in through add() or save(), is stored as a secret and is never
// handed back: no property, row, form or message holds a secret value.
#include <QJsonArray>
#include <QJsonObject>
#include <QPointer>
#include <QVariantList>
#include <QVariantMap>
#include <functional>
#include <memory>

#include "taosqt/client.h"
#include "taosqt/session.h"

namespace Taos::Apps {

class ChannelsEngine : public QObject
{
    Q_OBJECT
    Q_PROPERTY(Taos::Session *session READ session WRITE setSession NOTIFY sessionChanged)
    Q_PROPERTY(bool running READ running WRITE setRunning NOTIFY runningChanged)
    Q_PROPERTY(bool windowActive READ windowActive WRITE setWindowActive NOTIFY windowActiveChanged)
    /// A list has been read; it stays on the screen while the next one is asked for.
    Q_PROPERTY(bool loaded READ loaded NOTIFY changed)
    Q_PROPERTY(bool loading READ loading NOTIFY changed)
    Q_PROPERTY(QString errorText READ errorText NOTIFY changed)
    Q_PROPERTY(int count READ count NOTIFY changed)
    /// [{title, rows}], one group for each agent.
    Q_PROPERTY(QVariantList groups READ groups NOTIFY changed)
    Q_PROPERTY(QString query READ query WRITE setQuery NOTIFY changed)
    Q_PROPERTY(int selected READ selected NOTIFY changed)
    /// The open channel (the keys of row(), and `fields`), empty when none is.
    Q_PROPERTY(QVariantMap current READ current NOTIFY changed)
    /// What is being done now: "", "add", "save", "switch", "remove".
    Q_PROPERTY(QString busy READ busy NOTIFY changed)
    /// Why the last change did not happen, in our own words. Never the server's.
    Q_PROPERTY(QString actionError READ actionError NOTIFY changed)
    Q_PROPERTY(QString notice READ notice NOTIFY changed)
    /// [{id, name, description, advanced}]
    Q_PROPERTY(QVariantList kinds READ kinds NOTIFY changed)
    /// Kinds and saved secret names have been read.
    Q_PROPERTY(bool formReady READ formReady NOTIFY changed)
    Q_PROPERTY(QString formError READ formError NOTIFY changed)
    /// False for a member: they name a secret an administrator saved.
    Q_PROPERTY(bool canSaveTokens READ canSaveTokens NOTIFY changed)
    Q_PROPERTY(QStringList secretNames READ secretNames NOTIFY changed)
    /// [{name, title}]
    Q_PROPERTY(QVariantList agents READ agents NOTIFY changed)
    Q_PROPERTY(bool agentsFailed READ agentsFailed NOTIFY changed)

public:
    explicit ChannelsEngine(QObject *parent = nullptr);

    Taos::Session *session() const { return m_session; }
    void setSession(Taos::Session *s);
    bool running() const { return m_running; }
    void setRunning(bool on);
    bool windowActive() const { return m_windowActive; }
    void setWindowActive(bool on);
    bool loaded() const { return m_loaded; }
    bool loading() const { return m_loading; }
    QString errorText() const { return m_errorText; }
    int count() const { return m_rows.size(); }
    QVariantList groups() const;
    QString query() const { return m_query; }
    void setQuery(const QString &q);
    int selected() const { return m_selected; }
    QVariantMap current() const;
    QString busy() const { return m_busy; }
    QString actionError() const { return m_actionError; }
    QString notice() const { return m_notice; }
    QVariantList kinds() const;
    bool formReady() const { return m_kindsRead && m_secretsRead; }
    QString formError() const { return m_formError; }
    bool canSaveTokens() const { return m_canSave; }
    QStringList secretNames() const { return m_secrets; }
    QVariantList agents() const;
    bool agentsFailed() const { return m_agentsFailed; }

    /// One channel as the list shows it; empty for an unknown id. `stateKey` is on, off, attention or
    /// unknown, `state` its word and `stateDetail` the sentence for the page.
    Q_INVOKABLE QVariantMap row(int id) const;
    Q_INVOKABLE void select(int id);
    Q_INVOKABLE void refresh();
    Q_INVOKABLE void loadForm();
    Q_INVOKABLE void clearMessages();
    /// What a kind asks for: [{name, label, type, required, value, saved, savedName, hidden}];
    /// `hidden`: it is or can hold a secret, so it is not to be read while it is typed.
    /// With the id of a channel, what it holds now; a hidden value only says `saved`.
    Q_INVOKABLE QVariantList form(const QString &kind, int id) const;
    /// The id of the channel this agent already has of this kind, or 0.
    Q_INVOKABLE int existing(const QString &agent, const QString &kind) const;

    // Changes. `values` maps a field to its text, or for a secret field to the
    // NAME of a saved secret; `tokens` maps a secret field to a new token.
    Q_INVOKABLE void add(const QString &agent, const QString &kind, const QVariantMap &values, const QVariantMap &tokens);
    /// A value or token left out or empty keeps what is saved.
    Q_INVOKABLE void save(int id, const QVariantMap &values, const QVariantMap &tokens);
    Q_INVOKABLE void setEnabled(int id, bool on);
    Q_INVOKABLE void remove(int id);

Q_SIGNALS:
    void sessionChanged();
    void runningChanged();
    void windowActiveChanged();
    void changed();
    /// A change ended: `ok` closes the sheet that asked for it.
    void done(const QString &op, bool ok);

private:
    using Then = std::function<void(const Taos::Result &)>;
    struct Change; // one add or save on its way, tokens included

    Taos::Client *client() const;
    void forget();
    void loadAgents();
    void on(Taos::Reply *reply, Then then);
    bool begin(const QString &op);
    void fail(const QString &why);
    void finish(const Taos::Result &r, const QString &notice);
    void write(const QString &op, const QString &agent, const QString &kind, int id, const QVariantMap &values,
               const QVariantMap &tokens);
    void saveTokens(const std::shared_ptr<Change> &change, int attempt);
    void putChannel(const std::shared_ptr<Change> &change);
    void takeBack(const std::shared_ptr<Change> &change);
    QJsonObject channel(int id) const;
    QJsonObject kindOf(const QString &id) const;
    QString kindName(const QString &id) const;
    QString agentTitle(const QString &name) const;
    /// {stateKey, state, stateDetail} of a channel.
    QVariantMap stateOf(const QJsonObject &channel) const;

    QPointer<Taos::Session> m_session;
    bool m_running = false, m_windowActive = false;
    bool m_loaded = false, m_loading = false, m_again = false, m_agentsFailed = false;
    bool m_kindsRead = false, m_secretsRead = false, m_liveKnown = false, m_canSave = false;
    QString m_errorText, m_query, m_busy, m_actionError, m_notice, m_formError;
    QJsonArray m_rows, m_kinds, m_agents, m_live;
    QStringList m_secrets;
    int m_selected = 0, m_gen = 0, m_created = 0;
    qint64 m_listedAt = 0;
};

} // namespace Taos::Apps
