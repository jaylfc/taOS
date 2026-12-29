// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// The engine of the native Providers app: the list, what each row and page says,
// and every change. The window only shows these and calls them, so an agent has
// the same operations as a person (see providers/PARITY-providers.md).
//
// A key passes through: it is an argument of add() and replaceKey(), goes into
// one request, and is never a member, a property or part of any text.
#include <QJsonArray>
#include <QJsonObject>
#include <QPointer>
#include <QTimer>
#include <QVariantList>
#include <QVariantMap>
#include <functional>

#include "taosqt/client.h"
#include "taosqt/machines.h"
#include "taosqt/session.h"

namespace Taos::Apps {

class ProvidersEngine : public QObject
{
    Q_OBJECT
    Q_PROPERTY(Taos::Session *session READ session WRITE setSession NOTIFY sessionChanged)
    Q_PROPERTY(bool running READ running WRITE setRunning NOTIFY runningChanged)
    Q_PROPERTY(bool windowActive READ windowActive WRITE setWindowActive NOTIFY windowActiveChanged)
    /// A list has been read; it stays on the screen while the next one is asked for.
    Q_PROPERTY(bool loaded READ loaded NOTIFY changed)
    /// A list request is in flight. It can take over ten seconds.
    Q_PROPERTY(bool loading READ loading NOTIFY changed)
    Q_PROPERTY(QString errorText READ errorText NOTIFY changed)
    Q_PROPERTY(int count READ count NOTIFY changed)
    /// [{title, rows}] in the order Online services, On the controller, On other machines.
    Q_PROPERTY(QVariantList groups READ groups NOTIFY changed)
    Q_PROPERTY(QVariantList cloudGroups READ cloudGroups NOTIFY changed)
    Q_PROPERTY(QVariantList computerGroups READ computerGroups NOTIFY changed)
    Q_PROPERTY(QString query READ query WRITE setQuery NOTIFY changed)
    Q_PROPERTY(QString selected READ selected NOTIFY changed)
    /// The open provider (the keys of row()), empty when none is.
    Q_PROPERTY(QVariantMap current READ current NOTIFY changed)
    /// Changes are offered: signed in as an administrator, and none was refused.
    Q_PROPERTY(bool admin READ admin NOTIFY changed)
    /// What is being done now: "", "add", "key", "switch", "address", "check",
    /// "start", "stop", "manage", "remove". One change at a time.
    Q_PROPERTY(QString busy READ busy NOTIFY changed)
    /// The provider that change is about, empty while adding.
    Q_PROPERTY(QString busyName READ busyName NOTIFY changed)
    /// Why the last change did not happen, in our own words. Never the server's.
    /// Both this and `notice` are kept back while another provider is open.
    Q_PROPERTY(QString actionError READ actionError NOTIFY changed)
    /// Something worth saying after a change that did happen.
    Q_PROPERTY(QString notice READ notice NOTIFY changed)
    /// What can be added: {types: cloud rows for the cards, programs: local rows}.
    Q_PROPERTY(QVariantMap choices READ choices NOTIFY changed)

public:
    explicit ProvidersEngine(QObject *parent = nullptr);

    Taos::Session *session() const { return m_session; }
    void setSession(Taos::Session *s);
    bool running() const { return m_running; }
    void setRunning(bool on);
    bool windowActive() const { return m_windowActive; }
    void setWindowActive(bool on);
    bool loaded() const { return m_loaded; }
    bool loading() const { return m_loading; }
    QString errorText() const { return m_errorText; }
    int count() const { return m_providers.size(); }
    QVariantList groups() const;
    QVariantList cloudGroups() const;
    QVariantList computerGroups() const;
    QString query() const { return m_query; }
    void setQuery(const QString &q);
    QString selected() const { return m_selected; }
    QVariantMap current() const { return row(m_selected); }
    bool admin() const;
    QString busy() const { return m_busy; }
    QString busyName() const { return m_busyName; }
    QString actionError() const { return messageShows() ? m_actionError : QString(); }
    QString notice() const { return messageShows() ? m_notice : QString(); }
    QVariantMap choices() const;

    /// One provider as the window shows it; empty for an unknown name.
    Q_INVOKABLE QVariantMap row(const QString &name) const;
    Q_INVOKABLE void select(const QString &name);
    Q_INVOKABLE void refresh();
    Q_INVOKABLE void clearMessages();

    // Changes. Each one is one client operation or a short, ordered row of them.
    /// `fields`: {type, name, url}. An empty key adds a provider without one.
    Q_INVOKABLE void add(const QVariantMap &fields, const QString &key);
    /// A key that other providers use too is left as it is and `name` gets its own,
    /// unless `everyone` asks for the shared one to be written over.
    Q_INVOKABLE void replaceKey(const QString &name, const QString &key, bool everyone = false);
    Q_INVOKABLE void setEnabled(const QString &name, bool on);
    Q_INVOKABLE void setUrl(const QString &name, const QString &url);
    /// 1 to 999. Succeeds only when the controller then reports that number.
    Q_INVOKABLE void setPriority(const QString &name, int priority);
    Q_INVOKABLE void setAutoManage(const QString &name, bool on);
    Q_INVOKABLE void setKeepAlive(const QString &name, int minutes);
    Q_INVOKABLE void check(const QString &name);
    Q_INVOKABLE void start(const QString &name);
    Q_INVOKABLE void stop(const QString &name);
    /// `deleteKey` also deletes the saved key, unless another provider uses it.
    Q_INVOKABLE void remove(const QString &name, bool deleteKey);
    /// Ask whether a service answers at an address, before adding it.
    Q_INVOKABLE void probe(const QString &type, const QString &url);
    Q_INVOKABLE bool openClusterApp();

Q_SIGNALS:
    void sessionChanged();
    void runningChanged();
    void windowActiveChanged();
    void changed();
    /// A change ended: `ok` closes the sheet that asked for it.
    void done(const QString &op, bool ok);
    void added(const QString &name);
    void probed(const QString &url, bool reachable);

private:
    using Then = std::function<void(const Taos::Result &)>;

    Taos::Client *client() const;
    void forget();
    void loadAgents();
    /// Run `then` with the answer, unless the person changed meanwhile.
    void on(Taos::Reply *reply, Then then);
    bool begin(const QString &op, const QString &name = {});
    /// Show what the controller has just taken, ahead of the next list.
    void apply(const QString &name, const QJsonObject &fields);
    void drop(const QString &name);
    void succeed(const QString &notice = {});
    void fail(const QString &text);
    bool refused(const Taos::Error &e);
    void patch(const QString &op, const QString &name, const QJsonObject &body);
    QJsonObject provider(const QString &name) const;
    QStringList othersWithSecret(const QString &secret, const QString &name) const;
    QString usedByWords(const QJsonObject &p, QStringList *names) const;
    /// Save `key` under the first free name made from `name`.
    void saveNewKey(const QString &name, const QString &key, int attempt,
                    std::function<void(const QString &secret)> then, std::function<void(const Taos::Error &)> otherwise);
    void addProvider(const QJsonObject &fields, const QString &secret);
    void dropNewKey(const QString &secret, const QString &why);
    void pointAt(const QString &name, const QString &secret, bool newSecret);
    /// The second half of replaceKey(), once it is known whose key `secret` is.
    void storeKey(const QString &name, const QString &key, const QString &secret);
    bool messageShows() const { return m_messageFor.isEmpty() || m_selected.isEmpty() || m_messageFor == m_selected; }

    QPointer<Taos::Session> m_session;
    QPointer<Taos::Machines> m_machines;
    bool m_running = false, m_windowActive = false;
    bool m_loaded = false, m_loading = false, m_again = false, m_forbidden = false;
    bool m_agentsKnown = false, m_agentsFailed = false;
    QString m_errorText, m_query, m_selected, m_busy, m_actionError, m_notice;
    QString m_busyName, m_messageFor;
    QJsonArray m_providers, m_agents;
    QJsonObject m_types;
    /// name -> {reachable, response_ms, at} from "Check now", newer than the list.
    QHash<QString, QJsonObject> m_checked;
    qint64 m_listedAt = 0;
    QTimer m_refreshTimer;
    int m_gen = 0;
};

} // namespace Taos::Apps
