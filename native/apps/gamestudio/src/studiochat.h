// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// The agent conversation of a project. It rides on the Messages engine (the same REST calls and the same
// /ws/chat socket as the Messages app): one channel per project. A message that carries a proposal reference is
// shown as a card drawn from the engine's proposal store; Accept and Reject are engine operations.
#include <QAbstractListModel>
#include <QPointer>
#include <QVariantMap>

#include "chatengine.h"
#include "proposals.h"

namespace Taos::Game {

class ChatRows : public QAbstractListModel
{
    Q_OBJECT
public:
    enum Role { KindRole = Qt::UserRole + 1, OwnRole, AuthorRole, TextRole, TimeRole, StateRole, ErrorRole, LocalIdRole,
                ProposalRole, GroupStartRole };
    struct Row
    {
        QString key;          // message id or local id
        QString kind;         // message | proposal | missing
        bool own = false;
        QString author;
        QString text;
        QString time;
        QString state;        // complete, sending, failed, streaming
        QString error;
        QString localId;
        QVariantMap proposal;
        bool groupStart = true;
        bool operator==(const Row &o) const
        {
            return key == o.key && kind == o.kind && own == o.own && author == o.author && text == o.text && time == o.time
                && state == o.state && error == o.error && proposal == o.proposal && groupStart == o.groupStart;
        }
    };
    explicit ChatRows(QObject *parent = nullptr) : QAbstractListModel(parent) {}
    int rowCount(const QModelIndex &p = {}) const override { return p.isValid() ? 0 : int(m_rows.size()); }
    QVariant data(const QModelIndex &i, int role) const override;
    QHash<int, QByteArray> roleNames() const override;
    void setRows(const QList<Row> &rows);
    const QList<Row> &rows() const { return m_rows; }

private:
    QList<Row> m_rows;
};

class StudioChat : public QObject
{
    Q_OBJECT
    Q_PROPERTY(bool signedIn READ signedIn WRITE setSignedIn NOTIFY stateChanged)
    /// signed-out | no-project | connecting | no-agent | ready | error
    Q_PROPERTY(QString state READ state NOTIFY stateChanged)
    Q_PROPERTY(QString errorText READ errorText NOTIFY stateChanged)
    Q_PROPERTY(QObject *rows READ rowsObject CONSTANT)
    Q_PROPERTY(int count READ count NOTIFY rowsChanged)
    Q_PROPERTY(QString agent READ agent NOTIFY stateChanged)
    Q_PROPERTY(QString agentName READ agentName NOTIFY stateChanged)
    Q_PROPERTY(QString projectTitle READ projectTitle NOTIFY stateChanged)
    /// What the agent is doing right now ("Alpha is reading main.tscn"), or empty.
    Q_PROPERTY(QString statusText READ statusText NOTIFY statusChanged)
    Q_PROPERTY(bool live READ live NOTIFY statusChanged)
    Q_PROPERTY(QString sendError READ sendError NOTIFY statusChanged)
    Q_PROPERTY(int openProposals READ openProposals NOTIFY rowsChanged)
public:
    StudioChat(const ProjectStore *projects, const ProposalStore *proposals, QObject *parent = nullptr);

    /// For tests: the client the Messages engine and this object use.
    void setClient(Taos::Client *c);
    Taos::Messages::ChatEngine *engine() { return m_engine; }

    bool signedIn() const { return m_signedIn; }
    void setSignedIn(bool on);
    QString state() const { return m_state; }
    QString errorText() const { return m_error; }
    QObject *rowsObject() { return &m_rows; }
    ChatRows *rows() { return &m_rows; }
    int count() const { return m_rows.rowCount(); }
    QString agent() const { return m_agent; }
    QString agentName() const { return m_agentName.isEmpty() ? m_agent : m_agentName; }
    QString projectTitle() const { return m_title; }
    QString statusText() const;
    bool live() const;
    QString sendError() const;
    int openProposals() const;

    /// The conversation of this project ("" for none). Finds the project's channel or makes it.
    Q_INVOKABLE void setProject(const QString &projectId);
    Q_INVOKABLE void send(const QString &text);
    Q_INVOKABLE void retry(const QString &localId);
    Q_INVOKABLE void discard(const QString &localId);
    Q_INVOKABLE void reconnect();
    /// Accept or reject through the engine, then tell the conversation. Returns the error, or "" when done.
    Q_INVOKABLE QString accept(const QString &projectId, const QString &proposalId);
    Q_INVOKABLE QString reject(const QString &projectId, const QString &proposalId);
    /// The proposal as the card shows it (pictures, file summary, checks), or {missing: true}.
    Q_INVOKABLE QVariantMap proposalCard(const QString &projectId, const QString &proposalId) const;
    /// Redraws the cards (a proposal was decided somewhere else, for example on the command line).
    Q_INVOKABLE void refreshRows() { rebuild(); }
    void setWho(const QString &who) { m_who = who; }

Q_SIGNALS:
    void stateChanged();
    void rowsChanged();
    void statusChanged();
    /// A proposal was accepted or rejected here (the app reloads what it shows).
    void decided(const QString &projectId, const QString &proposalId, bool accepted);
    void messageArrived();

private:
    Taos::Client *client() const;
    void setState(const QString &s, const QString &error = QString());
    void connectProject();
    void pickAgentThenChannel();
    void findOrMakeChannel();
    void rebuild();
    QString decide(const QString &projectId, const QString &proposalId, bool accept);

    const ProjectStore *m_projects;
    const ProposalStore *m_proposals;
    Taos::Messages::ChatEngine *m_engine;
    QPointer<Taos::Client> m_client;
    ChatRows m_rows;
    bool m_signedIn = false;
    QString m_state = QStringLiteral("signed-out");
    QString m_error;
    QString m_project;
    QString m_title;
    QString m_agent;
    QString m_agentName;
    QString m_who = QStringLiteral("you");
    int m_seq = 0;
    bool m_makingChannel = false;
};

} // namespace Taos::Game
