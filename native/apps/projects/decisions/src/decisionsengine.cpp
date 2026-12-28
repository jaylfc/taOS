// SPDX-License-Identifier: AGPL-3.0-or-later
#include "decisionsengine.h"

#include <QCoreApplication>
#include <QJsonArray>
#include <QProcess>
#include <QStandardPaths>
#include <QtQml/qqml.h>
#include <algorithm>
#include <QRegularExpression>
#include <cmath>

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
    m_rawRows = {};
    ++m_revision;
    Q_EMIT revisionChanged();
    m_limitReached = false;
    Q_EMIT limitReachedChanged();
    setActionError({});
    setRefreshError({});
    // a load still on its way is dropped by the new generation; when the tab is not active no new
    // load starts, so the loading flag must end here
    setLoading(false);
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

void DecisionsEngine::setRefreshError(const QString &e)
{
    if (m_refreshError == e)
        return;
    m_refreshError = e;
    Q_EMIT refreshErrorChanged();
}

// Plain sentences for a person; the controller's own text is never shown.
QString DecisionsEngine::plainError(const Taos::Error &e)
{
    switch (e.kind()) {
    case Taos::Error::Unauthenticated:
        return tr("Please sign in again.");
    case Taos::Error::Network:
        return tr("No answer from your home device. Check the connection and try again.");
    default:
        return tr("Could not load decisions. Try again in a moment.");
    }
}

void DecisionsEngine::setActionError(const QString &e)
{
    if (m_actionError == e)
        return;
    m_actionError = e;
    Q_EMIT actionErrorChanged();
}

QString DecisionsEngine::personName(const QString &who) const
{
    QString key = who.trimmed();
    if (key.startsWith(u'@'))
        key = key.mid(1);
    return m_names.value(key);
}

// The asking agent by name. A registry asker is stored as its canonical id
// (slug-YYYYMMDD-HHMMSS, or agent-<digest>), which nobody should read: use the
// registry's name when it is there, else "Unknown". A handle is shown as @handle.
QString DecisionsEngine::displayHandle(const QString &fromAgent) const
{
    const QString agent = fromAgent.trimmed();
    if (agent.isEmpty())
        return {};
    if (agent.startsWith(u'@'))
        return agent;
    const QString name = personName(agent);
    if (!name.isEmpty())
        return name.startsWith(u'@') || name.contains(u' ') ? name : u"@"_s + name;
    if (looksLikeId(agent))
        return tr("Unknown");
    return u"@"_s + agent;
}

bool DecisionsEngine::looksLikeId(const QString &who)
{
    QString key = who.trimmed();
    if (key.startsWith(u'@'))
        key = key.mid(1);
    static const QRegularExpression canonical(u"^.+-\\d{8}-\\d{6}(-[0-9a-f]{2,})?$"_s);
    static const QRegularExpression digest(u"^agent-[0-9a-f]{16}$"_s);
    return canonical.match(key).hasMatch() || digest.match(key).hasMatch();
}

// A note author or the one who withdrew, as stored. A name from the registry
// replaces it; an id the registry does not name becomes "Unknown".
QString DecisionsEngine::personWord(const QString &who) const
{
    const QString name = personName(who);
    if (!name.isEmpty())
        return name;
    if (looksLikeId(who))
        return tr("Unknown");
    return who;
}

void DecisionsEngine::fetchNames()
{
    Taos::Client *c = client();
    if (!c)
        return;
    const QString project = m_projectId;
    c->http(u"GET"_s, u"/api/agents/registry"_s)->then(this, [this, project](const Taos::Result &r) {
        if (project != m_projectId || !r.ok() || !r.value.isArray())
            return;
        QHash<QString, QString> names;
        for (const QJsonValue &v : r.value.toArray()) {
            const QJsonObject o = v.toObject();
            const QString id = o.value(u"canonical_id"_s).toString();
            const QString handle = o.value(u"handle"_s).toString();
            const QString display = o.value(u"display_name"_s).toString().trimmed();
            const QString name = !display.isEmpty() ? display : handle;
            if (name.isEmpty())
                continue;
            if (!id.isEmpty())
                names.insert(id, name);
            if (!handle.isEmpty())
                names.insert(handle, name);
        }
        if (names == m_names)
            return;
        m_names = names;
        if (!m_rawRows.isEmpty())
            applyRows(m_rawRows);
    });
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

namespace {
// An answer can be text, a number or true/false: show each as words.
QString valueWord(const QJsonValue &v)
{
    if (v.isBool())
        return v.toBool() ? QCoreApplication::translate("Taos::ProjectsApp::DecisionsEngine", "Yes")
                          : QCoreApplication::translate("Taos::ProjectsApp::DecisionsEngine", "No");
    if (v.isDouble()) {
        const double d = v.toDouble();
        if (std::isfinite(d) && d == std::floor(d) && std::fabs(d) < 9.0e15)
            return QString::number(static_cast<qint64>(d));
        return QString::number(d);
    }
    if (v.isNull() || v.isUndefined())
        return {};
    return v.toString();
}
} // namespace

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
            values << valueWord(v);
    } else {
        values << valueWord(value);
    }
    const QJsonArray opts = d.value(u"options"_s).toArray();
    QHash<QString, QString> labels;
    for (const QJsonValue &ov : opts) {
        const QJsonObject o = ov.toObject();
        labels.insert(valueWord(o.value(u"value"_s)), o.value(u"label"_s).toString());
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
    fetchNames();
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
            if (r.error.kind() == Taos::Error::Forbidden) {
                setRefreshError({});
                setState(u"refused"_s, tr("You do not have access to this project's decisions."));
            } else if (m_model->rowCount() > 0 && m_state == u"ready"_s) {
                // keep the rows and say in one line that they may be old
                setRefreshError(tr("Could not refresh. Showing the last list."));
            } else {
                setRefreshError({});
                setState(u"error"_s, plainError(r.error));
            }
            return;
        }
        setRefreshError({});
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
    m_rawRows = rows;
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
        QJsonArray notes;
        for (const QJsonValue &nv : d.value(u"notes"_s).toArray()) {
            QJsonObject n = nv.toObject();
            const QString author = n.value(u"author"_s).toString();
            if (!author.isEmpty())
                n.insert(u"author"_s, personWord(author));
            notes.append(n);
        }
        o.insert(u"notes"_s, notes);
        o.insert(u"createdAt"_s, d.value(u"created_at"_s).toDouble());
        o.insert(u"stamp"_s, stampOf(d));
        o.insert(u"hasAnswer"_s, !d.value(u"answer"_s).toObject().isEmpty());
        o.insert(u"withdrawReason"_s, d.value(u"withdraw_reason"_s).toString());
        const QString by = d.value(u"withdrawn_by"_s).toString();
        o.insert(u"withdrawnBy"_s, by.isEmpty() ? by : personWord(by));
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
        // one plain sentence that names the app; the launcher's own words go to the log only
        const QString notInstalled = tr("The Decisions app is not installed on this device.");
        setActionError(err == notInstalled ? notInstalled : tr("Could not open the Decisions app."));
        qWarning().noquote() << (err.isEmpty() ? u"Could not open the Decisions app."_s : err);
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
