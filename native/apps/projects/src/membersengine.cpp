// SPDX-License-Identifier: AGPL-3.0-or-later
#include "membersengine.h"

#include <QCoreApplication>
#include <QDateTime>
#include <QHash>
#include <QJsonObject>
#include <QUrl>
#include <QtQml/qqml.h>
#include <algorithm>
#include <memory>


using namespace Qt::StringLiterals;

namespace Taos::ProjectsApp {

namespace {
QString enc(const QString &s) { return QString::fromLatin1(QUrl::toPercentEncoding(s)); }

QString errorWords(const Taos::Error &e)
{
    QString m = e.message().trimmed();
    if (m.isEmpty() || e.kind() == Taos::Error::Network || e.kind() == Taos::Error::Server)
        return e.userMessage();
    m[0] = m[0].toUpper();
    if (!m.endsWith(u'.'))
        m += u'.';
    return m;
}

QString expiresText(double expiresTs)
{
    const qint64 left = qint64(expiresTs) - QDateTime::currentSecsSinceEpoch();
    if (left <= 0)
        return u"Expired"_s;
    if (left < 120)
        return u"Expires in a minute"_s;
    if (left < 55 * 60)
        return u"Expires in %1 min"_s.arg(left / 60);
    const qint64 hours = (left + 1800) / 3600;
    return hours == 1 ? u"Expires in 1 hour"_s : u"Expires in %1 hours"_s.arg(hours);
}

QString kindText(const QString &kind) { return kind == u"cloud_agent"_s ? u"Cloud agent"_s : u"Agent"_s; }

// The registry's lifecycle words, and how strongly to show them.
QVariantMap statusOf(const QString &s)
{
    if (s == u"active"_s) return {{u"text"_s, u"Active"_s}, {u"tone"_s, u"success"_s}};
    if (s == u"suspended"_s) return {{u"text"_s, u"Suspended"_s}, {u"tone"_s, u"warning"_s}};
    if (s == u"revoked"_s) return {{u"text"_s, u"Revoked"_s}, {u"tone"_s, u"danger"_s}};
    if (s == u"pending"_s) return {{u"text"_s, u"Waiting for approval"_s}, {u"tone"_s, u"accent"_s}};
    if (s.isEmpty()) return {{u"text"_s, u"Status unknown"_s}, {u"tone"_s, u"neutral"_s}};
    QString t = s;
    t[0] = t[0].toUpper();
    return {{u"text"_s, t}, {u"tone"_s, u"neutral"_s}};
}
} // namespace

MembersEngine::MembersEngine(QObject *parent) : QObject(parent) {}

void MembersEngine::registerTypes() { qmlRegisterType<MembersEngine>("Taos.Projects", 1, 0, "MembersEngine"); }

Taos::Client *MembersEngine::client() const { return m_client ? m_client.data() : Taos::defaultClient(); }

QStringList MembersEngine::inviteScopes()
{
    return {u"project_tasks"_s, u"canvas_read"_s, u"canvas_write"_s, u"files_read"_s};
}

void MembersEngine::setProjectId(const QString &id)
{
    if (id == m_projectId)
        return;
    m_projectId = id;
    ++m_gen;
    m_members.clear();
    m_invites.clear();
    m_minted.clear();   // the PIN never follows the person to another project
    m_mintError.clear();
    m_minting = false;  // a mint still in flight for the old project answers into nothing
    ++m_mintGen;
    setActionError({});  // an error about the old project is not about this one
    Q_EMIT projectIdChanged();
    Q_EMIT membersChanged();
    Q_EMIT invitesChanged();
    Q_EMIT mintChanged();
    setState(u"loading"_s);
}

void MembersEngine::setState(const QString &s, const QString &err)
{
    m_state = s;
    m_error = err;
    Q_EMIT stateChanged();
}

void MembersEngine::refresh()
{
    if (m_projectId.isEmpty() || !client())
        return;
    const int gen = ++m_gen;
    if (m_members.isEmpty())
        setState(u"loading"_s);
    // Who is asking and who owns the project decide what the panel offers (the routes' own gate:
    // require_owner_or_admin). Both answers are needed before anything else is asked.
    struct Who { int left = 2; QJsonObject me, project; Taos::Error err; };
    auto who = std::make_shared<Who>();
    auto done = [this, gen, who] {
        if (--who->left > 0 || gen != m_gen)
            return;
        if (who->err.isError()) {
            m_canManage = false;
            if (who->err.kind() == Taos::Error::Forbidden || who->err.kind() == Taos::Error::NotFound)
                setState(u"notowner"_s);
            else
                setState(u"error"_s, who->err.userMessage());
            return;
        }
        const QString me = who->me.value(u"id"_s).toString();
        m_me = me;
        m_canManage = who->me.value(u"is_admin"_s).toBool() || (!me.isEmpty() && who->project.value(u"user_id"_s).toString() == me);
        if (!m_canManage) {
            m_members.clear();
            m_invites.clear();
            Q_EMIT membersChanged();
            Q_EMIT invitesChanged();
            setState(u"notowner"_s);
            return;
        }
        // "ready" once both lists are in, so the panel lays out once and nothing moves under the pointer
        auto left = std::make_shared<int>(2);
        auto landed = [this, gen, left] {
            if (--*left == 0 && gen == m_gen && m_state == u"loading"_s)
                setState(u"ready"_s);
        };
        fetchMembers(gen, landed);
        fetchInvites(gen, landed);
    };
    client()->call(u"auth.me"_s)->then(this, [who, done](const Taos::Result &r) {
        if (r.ok()) {
            const QJsonObject o = r.value.toObject();
            who->me = o.contains(u"user"_s) ? o.value(u"user"_s).toObject() : o;
        } else {
            who->err = r.error;
        }
        done();
    });
    // the raw row: the typed projects.get drops user_id, the owner the gate is about
    client()->http(u"GET"_s, u"/api/projects/%1"_s.arg(enc(m_projectId)))->then(this, [who, done](const Taos::Result &r) {
        if (r.ok())
            who->project = r.value.toObject();
        else if (!who->err.isError())
            who->err = r.error;
        done();
    });
}

void MembersEngine::fetchMembers(int gen, const std::function<void()> &landed)
{
    client()->http(u"GET"_s, u"/api/projects/%1/members"_s.arg(enc(m_projectId)))->then(this, [this, gen, landed](const Taos::Result &r) {
        if (gen != m_gen)
            return;
        if (!r.ok()) {
            if (r.error.kind() == Taos::Error::Forbidden || r.error.kind() == Taos::Error::NotFound) {
                m_canManage = false;
                setState(u"notowner"_s);
            } else {
                setState(u"error"_s, r.error.userMessage());
            }
            return;
        }
        const QJsonArray rows = r.value.toObject().value(u"items"_s).toArray();
        // Names and status come from the agent registry, as on the web; if it cannot be read the members
        // still show, with their status as unknown.
        client()->http(u"GET"_s, u"/api/agents/registry"_s)->then(this, [this, gen, rows, landed](const Taos::Result &reg) {
            if (gen != m_gen)
                return;
            applyMembers(rows, reg.ok() ? reg.value.toArray() : QJsonArray());
            if (landed)
                landed();
            else
                setState(u"ready"_s);
        });
    });
}

void MembersEngine::applyMembers(const QJsonArray &rows, const QJsonArray &registry)
{
    QHash<QString, QJsonObject> byId;
    for (const QJsonValue &v : registry) {
        const QJsonObject o = v.toObject();
        if (!o.value(u"canonical_id"_s).toString().isEmpty())
            byId.insert(o.value(u"canonical_id"_s).toString(), o);
        if (!o.value(u"handle"_s).toString().isEmpty() && !byId.contains(o.value(u"handle"_s).toString()))
            byId.insert(o.value(u"handle"_s).toString(), o);
    }
    QVariantList out;
    for (const QJsonValue &v : rows) {
        const QJsonObject m = v.toObject();
        const QString id = m.value(u"member_id"_s).toString();
        const QString kind = m.value(u"member_kind"_s).toString();
        QVariantMap row{{u"id"_s, id}, {u"lead"_s, m.value(u"is_lead"_s).toInt() != 0 || m.value(u"is_lead"_s).toBool()}};
        if (kind == u"human"_s) {
            // no route gives a person's name today, and an id is never shown
            row.insert({{u"name"_s, !m_me.isEmpty() && id == m_me ? tr("You") : tr("A project member")}, {u"handle"_s, QString()}, {u"kind"_s, u"person"_s}, {u"kindText"_s, u"Person"_s},
                        {u"glyph"_s, u"user"_s}, {u"statusText"_s, QString()}, {u"statusTone"_s, u"neutral"_s}});
        } else {
            const QJsonObject reg = byId.value(id);
            const QString handle = reg.value(u"handle"_s).toString();
            const QString display = reg.value(u"display_name"_s).toString();
            const bool external = reg.value(u"origin"_s).toString().startsWith(u"external"_s);
            const QVariantMap st = statusOf(reg.isEmpty() ? QString() : reg.value(u"status"_s).toString());
            row.insert({{u"name"_s, !display.isEmpty() ? display : !handle.isEmpty() ? handle : id},
                        {u"handle"_s, handle.isEmpty() ? QString() : u"@"_s + handle},
                        {u"kind"_s, external ? u"external"_s : kind == u"clone"_s ? u"clone"_s : u"agent"_s},
                        {u"kindText"_s, external ? u"External agent"_s : kind == u"clone"_s ? u"Agent copy"_s : u"Agent"_s},
                        {u"glyph"_s, u"bot"_s}, {u"statusText"_s, st.value(u"text"_s)}, {u"statusTone"_s, st.value(u"tone"_s)}});
        }
        out << row;
    }
    m_members = out;
    Q_EMIT membersChanged();
}

void MembersEngine::fetchInvites(int gen, const std::function<void()> &landed)
{
    client()->http(u"GET"_s, u"/api/projects/%1/invites"_s.arg(enc(m_projectId)))->then(this, [this, gen, landed](const Taos::Result &r) {
        if (gen != m_gen)
            return;
        if (!r.ok()) {
            // the members still show; the banner says the invites are what is missing
            setActionError(u"The open invites could not be read. "_s + r.error.userMessage());
            if (landed)
                landed();
            return;
        }
        QList<QJsonObject> open;
        for (const QJsonValue &v : r.value.toArray()) {
            const QJsonObject o = v.toObject();
            const QString st = o.value(u"status"_s).toString();
            if (st == u"pending"_s || st == u"claimed"_s)
                open << o;
        }
        std::sort(open.begin(), open.end(), [](const QJsonObject &a, const QJsonObject &b) {
            return a.value(u"expires_ts"_s).toDouble() > b.value(u"expires_ts"_s).toDouble();
        });
        QVariantList out;
        for (const QJsonObject &o : open) {
            const QString id = o.value(u"invite_id"_s).toString();
            const bool joining = o.value(u"status"_s).toString() == u"claimed"_s;
            out << QVariantMap{{u"id"_s, id}, {u"shortId"_s, id.left(10)}, {u"kind"_s, o.value(u"kind"_s).toString(u"agent"_s)},
                               {u"kindText"_s, kindText(o.value(u"kind"_s).toString())},
                               {u"expiresText"_s, joining ? u"Joining now"_s : expiresText(o.value(u"expires_ts"_s).toDouble())},
                               {u"joining"_s, joining}};
        }
        m_invites = out;
        Q_EMIT invitesChanged();
        if (landed)
            landed();
    });
}

QString MembersEngine::inviteLink(const QString &id) const
{
    QString base = client() ? client()->baseUrl() : QString();
    while (base.endsWith(u'/'))
        base.chop(1);
    return base + u"/i/"_s + id;
}

bool MembersEngine::linkIsLocal() const
{
    if (!client())
        return false;
    const QString host = QUrl(client()->baseUrl()).host();
    return host == u"localhost"_s || host == u"::1"_s || host.startsWith(u"127."_s);
}

void MembersEngine::mint(const QString &kind, int ttlSecs, const QString &approval, const QString &label)
{
    if (m_minting || m_projectId.isEmpty() || !m_canManage)
        return;
    m_minting = true;
    m_mintError.clear();
    m_minted.clear();
    Q_EMIT mintChanged();
    const QJsonObject body{{u"scopes"_s, QJsonArray::fromStringList(inviteScopes())},
                           {u"approval_mode"_s, approval == u"manual"_s ? u"manual"_s : u"auto"_s},
                           {u"kind"_s, kind}, {u"ttl_secs"_s, std::clamp(ttlSecs, 60, 86400)}};
    const int gen = m_mintGen;
    const QString cleanLabel = label.trimmed();
    client()->http(u"POST"_s, u"/api/projects/%1/invites"_s.arg(enc(m_projectId)), {}, body)
        ->then(this, [this, gen, kind, cleanLabel](const Taos::Result &r) {
            if (gen != m_mintGen)
                return;   // closed or switched since: dismissMinted already freed the button; the PIN goes nowhere
            m_minting = false;
            if (!r.ok()) {
                m_mintError = errorWords(r.error);
                Q_EMIT mintChanged();
                return;
            }
            const QJsonObject o = r.value.toObject();
            const QString id = o.value(u"invite_id"_s).toString();
            const QString link = inviteLink(id);
            const QString pin = o.value(u"pin"_s).toString();
            QString instruction = u"Open %1 and redeem it with the PIN %2"_s.arg(link, pin);
            if (!cleanLabel.isEmpty())
                instruction += u" and the label \"%1\""_s.arg(cleanLabel);
            instruction += u". Follow the JSON it returns to join the taOS project."_s;
            m_minted = {{u"inviteId"_s, id}, {u"link"_s, link}, {u"pin"_s, pin}, {u"instruction"_s, instruction},
                        {u"kind"_s, kind}, {u"kindText"_s, kindText(kind)},
                        {u"approval"_s, o.value(u"approval_mode"_s).toString()},
                        {u"expiresText"_s, expiresText(o.value(u"expires_ts"_s).toDouble())}};
            Q_EMIT mintChanged();
            fetchInvites(m_gen);
        });
}

void MembersEngine::dismissMinted()
{
    // also called when the panel closes: a mint still in flight must not land its PIN in a closed panel
    ++m_mintGen;
    m_minting = false;
    m_minted.clear();
    m_mintError.clear();
    Q_EMIT mintChanged();
}

void MembersEngine::revoke(const QString &inviteId)
{
    if (!m_canManage || inviteId.isEmpty())
        return;
    const int gen = m_gen;
    client()->http(u"DELETE"_s, u"/api/projects/%1/invites/%2"_s.arg(enc(m_projectId), enc(inviteId)))
        ->then(this, [this, gen, inviteId](const Taos::Result &r) {
            if (gen != m_gen)
                return;
            if (r.ok()) {
                for (int i = 0; i < m_invites.size(); ++i)
                    if (m_invites.at(i).toMap().value(u"id"_s).toString() == inviteId) {
                        m_invites.removeAt(i);
                        Q_EMIT invitesChanged();
                        break;
                    }
            } else {
                setActionError(errorWords(r.error));
            }
            fetchInvites(m_gen);
        });
}

void MembersEngine::removeMember(const QString &memberId)
{
    if (!m_canManage || memberId.isEmpty())
        return;
    const int gen = m_gen;
    client()->http(u"DELETE"_s, u"/api/projects/%1/members/%2"_s.arg(enc(m_projectId), enc(memberId)))
        ->then(this, [this, gen](const Taos::Result &r) {
            if (gen != m_gen)
                return;
            if (!r.ok())
                setActionError(errorWords(r.error));
            fetchMembers(m_gen);
        });
}

void MembersEngine::setActionError(const QString &e)
{
    if (e == m_actionError)
        return;
    m_actionError = e;
    Q_EMIT actionErrorChanged();
}

void MembersEngine::clearActionError() { setActionError({}); }

} // namespace Taos::ProjectsApp

namespace {
void registerMembersTypes() { Taos::ProjectsApp::MembersEngine::registerTypes(); }
}
Q_COREAPP_STARTUP_FUNCTION(registerMembersTypes)
