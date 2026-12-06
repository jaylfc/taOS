// SPDX-License-Identifier: AGPL-3.0-or-later
#include "studiochat.h"

#include <QFileInfo>
#include <QJsonArray>
#include <QLocale>
#include <QTimer>
#include <QUrl>

using namespace Qt::StringLiterals;
using Taos::Messages::MessageModel;
using Taos::Messages::Msg;

namespace Taos::Game {

QVariant ChatRows::data(const QModelIndex &i, int role) const
{
    if (!i.isValid() || i.row() >= m_rows.size())
        return {};
    const Row &r = m_rows.at(i.row());
    switch (role) {
    case KindRole: return r.kind;
    case OwnRole: return r.own;
    case AuthorRole: return r.author;
    case TextRole: return r.text;
    case TimeRole: return r.time;
    case StateRole: return r.state;
    case ErrorRole: return r.error;
    case LocalIdRole: return r.localId;
    case ProposalRole: return r.proposal;
    case GroupStartRole: return r.groupStart;
    }
    return {};
}

QHash<int, QByteArray> ChatRows::roleNames() const
{
    return {{KindRole, "kind"}, {OwnRole, "own"}, {AuthorRole, "author"}, {TextRole, "body"}, {TimeRole, "timeText"},
            {StateRole, "sendState"}, {ErrorRole, "errorText"}, {LocalIdRole, "localId"}, {ProposalRole, "proposal"},
            {GroupStartRole, "groupStart"}};
}

void ChatRows::setRows(const QList<Row> &rows)
{
    // the usual change is a message added at the end or one row changing: keep the view where it is for those
    bool prefix = rows.size() >= m_rows.size();
    for (int i = 0; prefix && i < m_rows.size(); ++i)
        prefix = rows.at(i).key == m_rows.at(i).key      // or the same message, now stored: its sending row keeps its place
                 || (!m_rows.at(i).localId.isEmpty() && rows.at(i).own && rows.at(i).text == m_rows.at(i).text);
    if (!prefix) {
        beginResetModel();
        m_rows = rows;
        endResetModel();
        return;
    }
    for (int i = 0; i < m_rows.size(); ++i) {
        if (!(m_rows.at(i) == rows.at(i))) {
            m_rows[i] = rows.at(i);
            Q_EMIT dataChanged(index(i), index(i));
        }
    }
    if (rows.size() > m_rows.size()) {
        beginInsertRows({}, int(m_rows.size()), int(rows.size()) - 1);
        m_rows = rows;
        endInsertRows();
    }
}

StudioChat::StudioChat(const ProjectStore *projects, const ProposalStore *proposals, QObject *parent)
    : QObject(parent), m_projects(projects), m_proposals(proposals), m_engine(new Taos::Messages::ChatEngine(this))
{
    auto *model = m_engine->messageModel();
    auto *later = new QTimer(this);
    later->setSingleShot(true);
    later->setInterval(0);
    connect(later, &QTimer::timeout, this, &StudioChat::rebuild);
    auto kick = [later] { later->start(); };
    connect(model, &QAbstractItemModel::rowsInserted, this, kick);
    connect(model, &QAbstractItemModel::rowsRemoved, this, kick);
    connect(model, &QAbstractItemModel::dataChanged, this, kick);
    connect(model, &QAbstractItemModel::modelReset, this, kick);
    connect(model, &QAbstractItemModel::layoutChanged, this, kick);
    connect(m_engine, &Taos::Messages::ChatEngine::typingChanged, this, &StudioChat::statusChanged);
    connect(m_engine, &Taos::Messages::ChatEngine::stallChanged, this, &StudioChat::statusChanged);
    connect(m_engine, &Taos::Messages::ChatEngine::liveChanged, this, &StudioChat::statusChanged);
    connect(m_engine, &Taos::Messages::ChatEngine::sendErrorChanged, this, &StudioChat::statusChanged);
    connect(m_engine, &Taos::Messages::ChatEngine::messageAppended, this, [this](bool) { Q_EMIT messageArrived(); });
    connect(m_engine, &Taos::Messages::ChatEngine::messagesStateChanged, this, [this] {
        if (m_state == u"ready"_s && !m_engine->messagesError().isEmpty())
            setState(u"error"_s, m_engine->messagesError());
    });
}

void StudioChat::setClient(Taos::Client *c)
{
    m_client = c;
    m_engine->setClient(c);
}

Taos::Client *StudioChat::client() const
{
    return m_client ? m_client.data() : Taos::defaultClient();
}

void StudioChat::setState(const QString &s, const QString &error)
{
    if (s == m_state && error == m_error)
        return;
    m_state = s;
    m_error = error;
    Q_EMIT stateChanged();
    Q_EMIT statusChanged();   // the connection and status lines are only shown for a ready conversation
}

void StudioChat::setSignedIn(bool on)
{
    if (on == m_signedIn)
        return;
    m_signedIn = on;
    m_engine->setRunning(on);
    connectProject();
}

void StudioChat::setProject(const QString &projectId)
{
    if (projectId == m_project && (m_state == u"ready"_s || m_state == u"connecting"_s))
        return;
    m_project = projectId;
    m_title = projectId.isEmpty() ? QString() : m_projects->get(projectId).value.value(u"title"_s).toString();
    m_rows.setRows({});
    Q_EMIT rowsChanged();
    connectProject();
}

void StudioChat::reconnect() { connectProject(); }

void StudioChat::connectProject()
{
    ++m_seq;
    m_makingChannel = false;
    if (!m_signedIn)
        return setState(u"signed-out"_s);
    if (m_project.isEmpty())
        return setState(u"no-project"_s);
    setState(u"connecting"_s);
    pickAgentThenChannel();
}

void StudioChat::pickAgentThenChannel()
{
    const int seq = m_seq;
    client()->call(u"chat.agents"_s, {{u"include_guests"_s, true}})->then(this, [this, seq](const Taos::Result &r) {
        if (seq != m_seq)
            return;
        if (!r.ok())
            return setState(u"error"_s, r.error.userMessage());
        QJsonObject pick;
        for (const QJsonValue &v : r.value.toArray()) {
            const QJsonObject a = v.toObject();
            if (pick.isEmpty() || (pick.value(u"status"_s).toString() != u"running"_s && a.value(u"status"_s).toString() == u"running"_s))
                pick = a;
        }
        if (pick.isEmpty())
            return setState(u"no-agent"_s);
        m_agent = pick.value(u"name"_s).toString();
        m_agentName = pick.value(u"display_name"_s).toString();
        findOrMakeChannel();
    });
}

void StudioChat::findOrMakeChannel()
{
    const int seq = m_seq;
    const QString project = m_project;
    client()->call(u"chat.channels"_s)->then(this, [this, seq, project](const Taos::Result &r) {
        if (seq != m_seq)
            return;
        if (!r.ok())
            return setState(u"error"_s, r.error.userMessage());
        const QString recorded = m_projects->get(project).value.value(u"channel"_s).toString();
        const QString name = u"game-"_s + project;
        QString found;
        for (const QJsonValue &v : r.value.toArray()) {
            const QJsonObject c = v.toObject();
            const QString id = c.value(u"id"_s).toString();
            if ((!recorded.isEmpty() && id == recorded) || (found.isEmpty() && c.value(u"name"_s).toString() == name))
                found = id;
        }
        auto ready = [this, project](const QString &channel) {
            const Outcome saved = m_projects->setChannel(project, channel);
            if (!saved.ok)
                return setState(u"error"_s, saved.error);
            m_engine->refresh();
            m_engine->openChannel(channel);
            setState(u"ready"_s);
        };
        if (!found.isEmpty())
            return ready(found);
        if (m_makingChannel)
            return;
        m_makingChannel = true;
        const QJsonObject body{{u"name"_s, name}, {u"type"_s, u"group"_s}, {u"created_by"_s, u"user"_s},
                               {u"description"_s, u"Game Studio: %1"_s.arg(m_title)},
                               {u"members"_s, QJsonArray{u"user"_s, m_agent}}};
        client()->http(u"POST"_s, u"/api/chat/channels"_s, {}, body)->then(this, [this, seq, ready](const Taos::Result &made) {
            if (seq != m_seq)
                return;
            m_makingChannel = false;
            const QString id = made.value.toObject().value(u"id"_s).toString();
            if (!made.ok() || id.isEmpty())
                return setState(u"error"_s, made.ok() ? u"The conversation for this project could not be started."_s
                                                      : made.error.userMessage());
            ready(id);
        });
    });
}

QVariantMap StudioChat::proposalCard(const QString &projectId, const QString &proposalId) const
{
    const Outcome r = m_proposals->get(projectId, proposalId);
    if (!r.ok)
        return {{u"missing"_s, true}, {u"id"_s, proposalId}, {u"project"_s, projectId}, {u"error"_s, r.error}};
    QVariantMap p = r.value.toVariantMap();
    p.insert(u"missing"_s, false);
    int added = 0, removed = 0;
    const QJsonArray files = r.value.value(u"files"_s).toArray();
    for (const QJsonValue &f : files) {
        added += f.toObject().value(u"added"_s).toInt();
        removed += f.toObject().value(u"removed"_s).toInt();
    }
    p.insert(u"added"_s, added);
    p.insert(u"removed"_s, removed);
    p.insert(u"fileCount"_s, int(files.size()));
    if (r.value.value(u"kind"_s).toString() == u"level"_s) {
        const QString base = u"image://game/proposal/%1/%2/"_s.arg(projectId, proposalId);
        p.insert(u"beforeUrl"_s, base + u"before"_s);
        p.insert(u"afterUrl"_s, base + u"after"_s);
    } else {
        QVariantList shots;
        for (const QJsonValue &v : r.value.value(u"asset"_s).toObject().value(u"turntable"_s).toArray())
            if (QFileInfo(v.toString()).isFile())
                shots << QUrl::fromLocalFile(v.toString()).toString();
        p.insert(u"turntable"_s, shots);
    }
    return p;
}

void StudioChat::rebuild()
{
    QList<ChatRows::Row> rows;
    auto *model = m_engine->messageModel();
    const QList<Msg> &msgs = model->msgs();
    QString lastAuthor;
    for (int i = 0; i < msgs.size(); ++i) {
        const Msg &m = msgs.at(i);
        if (m.deleted)
            continue;
        const QModelIndex idx = model->index(i);
        ChatRows::Row row;
        row.key = m.localId.isEmpty() ? m.id : m.localId;
        row.localId = m.localId;
        row.own = m.own;
        row.author = model->data(idx, MessageModel::AuthorNameRole).toString();
        row.time = model->data(idx, MessageModel::TimeTextRole).toString();
        row.state = m.state;
        row.error = m.error;
        QString text = m.content;
        if (text.isEmpty()) {
            QStringList parts;
            for (const QJsonValue &b : m.blocks)
                if (b.toObject().value(u"kind"_s).toString() == u"text"_s)
                    parts << b.toObject().value(u"text"_s).toString();
            text = parts.join(u"\n\n"_s);
        }
        QString project, proposal;
        if (!m.own && ProposalStore::parseReference(text, &project, &proposal)) {
            text.remove(ProposalStore::reference(project, proposal));
            row.proposal = proposalCard(project, proposal);
            row.kind = row.proposal.value(u"missing"_s).toBool() ? u"missing"_s : u"proposal"_s;
        } else {
            row.kind = u"message"_s;
        }
        if (m.own && !m_agent.isEmpty() && text.startsWith(u'@' + m_agent + u' '))
            text = text.mid(m_agent.size() + 2);
        row.text = text.trimmed();
        row.groupStart = row.author != lastAuthor;
        lastAuthor = row.author;
        rows << row;
    }
    m_rows.setRows(rows);
    Q_EMIT rowsChanged();
}

QString StudioChat::statusText() const
{
    if (m_state != u"ready"_s)
        return {};
    if (m_engine->stalled())
        return m_engine->stallText();
    QString t = m_engine->typingText().section(u'\n', 0, 0);
    if (t.startsWith(u'@'))
        t = t.mid(1);
    if (!m_agent.isEmpty() && !m_agentName.isEmpty() && t.startsWith(m_agent + u' '))
        t = m_agentName + t.mid(m_agent.size());
    return t;
}

bool StudioChat::live() const { return m_state == u"ready"_s && m_engine->live(); }

QString StudioChat::sendError() const { return m_engine->sendError(); }

int StudioChat::openProposals() const
{
    int n = 0;
    for (const ChatRows::Row &r : m_rows.rows())
        if (r.kind == u"proposal"_s && r.proposal.value(u"state"_s).toString() == u"open"_s)
            ++n;
    return n;
}

void StudioChat::send(const QString &text)
{
    if (m_state != u"ready"_s || text.trimmed().isEmpty())
        return;
    // The project's thread is a group channel, where a message reaches an agent by naming it. The person is talking
    // to this project's agent, so the message is addressed to it; the address is not shown back in the thread.
    const QString address = u'@' + m_agent;
    m_engine->send(m_agent.isEmpty() || text.contains(address) ? text : address + u' ' + text);
}

void StudioChat::retry(const QString &localId) { m_engine->retry(localId); }
void StudioChat::discard(const QString &localId) { m_engine->discard(localId); }

QString StudioChat::accept(const QString &projectId, const QString &proposalId) { return decide(projectId, proposalId, true); }
QString StudioChat::reject(const QString &projectId, const QString &proposalId) { return decide(projectId, proposalId, false); }

QString StudioChat::decide(const QString &projectId, const QString &proposalId, bool accept)
{
    const Outcome r = accept ? m_proposals->accept(projectId, proposalId, m_who) : m_proposals->reject(projectId, proposalId, m_who);
    if (!r.ok)
        return r.error;
    rebuild();
    if (!r.value.value(u"already"_s).toBool()) {
        // the agent learns the outcome in the same conversation, in words (no reference: it is not a new proposal)
        send((accept ? u"Accepted: %1 (%2)"_s : u"Rejected: %1 (%2)"_s).arg(r.value.value(u"title"_s).toString(), proposalId));
        Q_EMIT decided(projectId, proposalId, accept);
    }
    return {};
}

} // namespace Taos::Game
