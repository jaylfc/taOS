// SPDX-License-Identifier: AGPL-3.0-or-later
#include "decisionsengine.h"

#include <QCoreApplication>
#include <QJsonArray>
#include <QProcess>
#include <QStandardPaths>
#include <QtQml/qqml.h>
#include <algorithm>

using namespace Qt::StringLiterals;

namespace Taos::ProjectsApp {

namespace {
const QStringList kRoles = {u"id"_s, u"fromAgent"_s, u"agentHandle"_s, u"question"_s, u"status"_s,
                            u"answerText"_s, u"notes"_s, u"createdAt"_s, u"stamp"_s, u"hasAnswer"_s,
                            u"withdrawReason"_s, u"withdrawnBy"_s};
const QStringList kDecisionKinds = {u"decision.answered"_s, u"decision.note"_s, u"decision.withdrawn"_s,
                                    u"notification.added"_s};

} // namespace

DecisionsEngine::DecisionsEngine(QObject *parent)
    : QObject(parent), m_model(new Taos::JsonListModel(kRoles, u"id"_s, this))
{
}

void DecisionsEngine::registerTypes()
{
    qmlRegisterType<DecisionsEngine>("Taos.Projects", 1, 0, "DecisionsEngine");
}

Taos::Client *DecisionsEngine::client() const
{
    return m_client ? m_client.data() : Taos::defaultClient();
}

void DecisionsEngine::setClient(Taos::Client *c)
{
    if (m_client == c)
        return;
    const bool was = m_active;
    detachStream();
    m_client = c;
    Q_EMIT clientChanged();
    if (was)
        attachStream();
}

void DecisionsEngine::setProjectId(const QString &id)
{
    if (id == m_projectId)
        return;
    m_projectId = id;
    ++m_gen;
    m_model->setRows({});
    ++m_revision;
    Q_EMIT revisionChanged();
    m_limitReached = false;
    Q_EMIT limitReachedChanged();
    setActionError({});
    setState(m_projectId.isEmpty() ? u"none"_s : u"loading"_s);
    Q_EMIT projectIdChanged();
    if (m_active)
        refresh();
}

void DecisionsEngine::setActive(bool on)
{
    if (m_active == on)
        return;
    m_active = on;
    Q_EMIT activeChanged();
    if (on) {
        attachStream();
        refresh();
    } else {
        detachStream();
    }
}

void DecisionsEngine::setLoading(bool on)
{
    if (m_loading == on)
        return;
    m_loading = on;
    Q_EMIT loadingChanged();
}

void DecisionsEngine::setState(const QString &s, const QString &err)
{
    const bool changed = (s != m_state || err != m_error);
    m_state = s;
    m_error = err;
    if (changed)
        Q_EMIT stateChanged();
}

void DecisionsEngine::setActionError(const QString &e)
{
    if (m_actionError == e)
        return;
    m_actionError = e;
    Q_EMIT actionErrorChanged();
}

QString DecisionsEngine::displayHandle(const QString &fromAgent)
{
    if (fromAgent.isEmpty())
        return {};
    return fromAgent.startsWith(u'@') ? fromAgent : u"@"_s + fromAgent;
}

int DecisionsEngine::statusRank(const QString &status)
{
    if (status == u"pending"_s) return 0;
    if (status == u"answered"_s) return 1;
    if (status == u"expired"_s) return 2;
    if (status == u"superseded"_s) return 3;
    if (status == u"withdrawn"_s) return 4;
    return 9;
}

double DecisionsEngine::stampOf(const QJsonObject &d)
{
    const QJsonObject answer = d.value(u"answer"_s).toObject();
    double ts = answer.value(u"answered_at"_s).toDouble();
    if (ts <= 0)
        ts = d.value(u"answered_at"_s).toDouble();
    if (ts <= 0)
        ts = d.value(u"withdrawn_at"_s).toDouble();
    if (ts <= 0)
        ts = d.value(u"created_at"_s).toDouble();
    return ts;
}

QString DecisionsEngine::answerText(const QJsonObject &d)
{
    const QJsonObject answer = d.value(u"answer"_s).toObject();
    if (answer.isEmpty())
        return {};
    const QJsonValue value = answer.value(u"value"_s);
    if (value.isNull() || value.isUndefined())
        return {};
    QStringList values;
    if (value.isArray()) {
        const QJsonArray a = value.toArray();
        for (const QJsonValue &v : a)
            values << v.toString();
    } else {
        values << value.toString();
    }
    const QJsonArray opts = d.value(u"options"_s).toArray();
    QHash<QString, QString> labels;
    for (const QJsonValue &ov : opts) {
        const QJsonObject o = ov.toObject();
        labels.insert(o.value(u"value"_s).toString(), o.value(u"label"_s).toString());
    }
    QStringList out;
    for (const QString &v : values) {
        const QString label = labels.value(v);
        out << (label.isEmpty() ? v : label);
    }
    const QString other = answer.value(u"other_value"_s).toString();
    if (!other.isEmpty())
        out << other;
    // notes may also be present; the note on the answer is shown as (note) in web label but the
    // card shows notes separately. Keep answer text to the answer value itself.
    QString text = out.join(u", "_s);
    return text;
}

void DecisionsEngine::refresh()
{
    Taos::Client *c = client();
    if (!c || !m_active || m_projectId.isEmpty())
        return;
    const int gen = ++m_gen;
    if (m_model->rowCount() == 0)
        setState(u"loading"_s);
    setLoading(true);
    QJsonObject query{{u"project_id"_s, m_projectId}, {u"limit"_s, 200}};
    c->http(u"GET"_s, u"/api/decisions"_s, query)->then(this, [this, gen](const Taos::Result &r) {
        if (gen != m_gen)
            return;
        setLoading(false);
        if (!r.ok()) {
            if (r.error.kind() == Taos::Error::Forbidden)
                setState(u"refused"_s, tr("You do not have access to this project's decisions."));
            else
                setState(u"error"_s, r.error.userMessage());
            return;
        }
        QJsonArray rows;
        if (r.value.isArray())
            rows = r.value.toArray();
        else
            rows = r.value.toObject().value(u"items"_s).toArray();
        applyRows(rows);
    });
}

void DecisionsEngine::applyRows(const QJsonArray &rows)
{
    struct Item { QJsonObject obj; int rank; double stamp; };
    QList<Item> items;
    items.reserve(rows.size());
    for (const QJsonValue &v : rows) {
        const QJsonObject d = v.toObject();
        const QString status = d.value(u"status"_s).toString();
        Item it;
        it.rank = statusRank(status);
        it.stamp = stampOf(d);
        QJsonObject o;
        o.insert(u"id"_s, d.value(u"id"_s).toString());
        const QString from = d.value(u"from_agent"_s).toString();
        o.insert(u"fromAgent"_s, from);
        o.insert(u"agentHandle"_s, displayHandle(from));
        o.insert(u"question"_s, d.value(u"question"_s).toString());
        o.insert(u"status"_s, status);
        o.insert(u"answerText"_s, answerText(d));
        o.insert(u"notes"_s, d.value(u"notes"_s).toArray());
        o.insert(u"createdAt"_s, d.value(u"created_at"_s).toDouble());
        o.insert(u"stamp"_s, stampOf(d));
        o.insert(u"hasAnswer"_s, !d.value(u"answer"_s).toObject().isEmpty());
        o.insert(u"withdrawReason"_s, d.value(u"withdraw_reason"_s).toString());
        o.insert(u"withdrawnBy"_s, d.value(u"withdrawn_by"_s).toString());
        it.obj = o;
        items << it;
    }
    std::sort(items.begin(), items.end(), [](const Item &a, const Item &b) {
        if (a.rank != b.rank) return a.rank < b.rank;
        // newest first within a status group (more recent decisions on top)
        if (a.stamp != b.stamp) return a.stamp > b.stamp;
        return a.obj.value(u"id"_s).toString() < b.obj.value(u"id"_s).toString();
    });
    QJsonArray out;
    for (const Item &it : items)
        out.append(it.obj);
    m_model->setRows(out);
    ++m_revision;
    Q_EMIT revisionChanged();

    const bool limited = rows.size() >= 200;
    if (limited != m_limitReached) {
        m_limitReached = limited;
        Q_EMIT limitReachedChanged();
    }
    setState(out.isEmpty() ? u"empty"_s : u"ready"_s);
}

void DecisionsEngine::attachStream()
{
    Taos::Client *c = client();
    if (!c || !m_active)
        return;
    if (m_stream)
        return;
    m_attachedClient = c;
    m_stream = c->sharedOsEvents();
    connect(m_stream, &Taos::EventStream::eventReceived, this, [this](const QString &, const QString &, const QJsonValue &d) {
        if (!m_active || m_projectId.isEmpty())
            return;
        const QString kind = d.toObject().value(u"kind"_s).toString();
        if (kDecisionKinds.contains(kind) || kind == u"events.lagged"_s)
            refresh();
    });
    connect(m_stream, &Taos::EventStream::connected, this, [this] {
        if (m_active && !m_projectId.isEmpty())
            refresh();
    });
    connect(c, &Taos::Client::credentialsChanged, this, [this] {
        if (m_active && !m_projectId.isEmpty())
            refresh();
    });
    c->retainOsEvents();
}

void DecisionsEngine::detachStream()
{
    if (!m_stream)
        return;
    disconnect(m_stream, nullptr, this, nullptr);
    if (m_attachedClient)
        disconnect(m_attachedClient, &Taos::Client::credentialsChanged, this, nullptr);
    if (m_attachedClient)
        m_attachedClient->releaseOsEvents();
    m_stream.clear();
}

bool DecisionsEngine::openInDecisions()
{
    QString err;
    auto launch = m_launcher;
    if (!launch) {
        launch = [](const QString &program, const QStringList &args, QString *error) -> bool {
            QString exe = QStandardPaths::findExecutable(program, {QCoreApplication::applicationDirPath()});
            if (exe.isEmpty())
                exe = QStandardPaths::findExecutable(program);
            if (exe.isEmpty()) {
                if (error)
                    *error = QCoreApplication::translate("Taos::ProjectsApp::DecisionsEngine",
                                                         "The Decisions app is not installed on this device.");
                qWarning() << QCoreApplication::translate("Taos::ProjectsApp::DecisionsEngine",
                                                         "The Decisions app is not installed on this device.");
                return false;
            }
            if (!QProcess::startDetached(exe, args)) {
                if (error)
                    *error = QCoreApplication::translate("Taos::ProjectsApp::DecisionsEngine",
                                                         "Could not start the Decisions app.");
                qWarning() << QCoreApplication::translate("Taos::ProjectsApp::DecisionsEngine",
                                                         "Could not start the Decisions app.");
                return false;
            }
            if (error)
                error->clear();
            return true;
        };
    }
    const bool ok = launch(u"taos-decisions"_s, {u"--tab=pending"_s}, &err);
    if (!ok) {
        if (!err.isEmpty()) {
            setActionError(err);
        } else {
            setActionError(tr("Could not open the Decisions app."));
        }
        qWarning() << QCoreApplication::translate("Taos::ProjectsApp::DecisionsEngine",
                                                  err.isEmpty() ? "Could not open the Decisions app." : err);
        return false;
    }
    setActionError({});
    return true;
}

DecisionsEngine::~DecisionsEngine()
{
    detachStream();
}

} // namespace Taos::ProjectsApp

namespace {
void registerProjectsDecisionsTypes() { Taos::ProjectsApp::DecisionsEngine::registerTypes(); }
}
Q_COREAPP_STARTUP_FUNCTION(registerProjectsDecisionsTypes)
