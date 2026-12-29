// SPDX-License-Identifier: AGPL-3.0-or-later
#include "membersadmin.h"

#include <QCoreApplication>
#include <QHash>
#include <QJsonValue>
#include <QUrl>
#include <QtQml/qqml.h>

using namespace Qt::StringLiterals;

namespace Taos::ProjectsApp {

namespace {

QString enc(const QString &s) { return QString::fromLatin1(QUrl::toPercentEncoding(s)); }

QString errorWords(const Taos::Error &e)
{
    // the controller answers a forbidden change with a bare "forbidden": say who may
    if (e.kind() == Taos::Error::Forbidden)
        return QCoreApplication::translate("MembersAdmin", "Only the project owner or an admin may do this.");
    const QString m = e.message().trimmed();
    if (m.isEmpty() || e.kind() == Taos::Error::Network || e.kind() == Taos::Error::Server)
        return e.userMessage();
    QString out = m;
    out[0] = out[0].toUpper();
    if (!out.endsWith(u'.'))
        out += u'.';
    return out;
}

QString statusText(const QString &s)
{
    if (s == u"active"_s) return u"Active"_s;
    if (s == u"suspended"_s) return u"Suspended"_s;
    if (s == u"revoked"_s) return u"Revoked"_s;
    if (s == u"pending"_s) return u"Waiting for approval"_s;
    if (s.isEmpty()) return u"Status unknown"_s;
    QString t = s;
    t[0] = t[0].toUpper();
    return t;
}

QString statusTone(const QString &s)
{
    if (s == u"active"_s || s == u"pending"_s) return u"success"_s;
    if (s == u"suspended"_s || s == u"revoked"_s) return u"warning"_s;
    return u"neutral"_s;
}

// The web's friendly label for the framework an agent connects with. The same map, in one place, so the
// chip and the details show the same word.
QString frameworkWord(const QString &fw)
{
    if (fw.isEmpty()) return QString();
    if (fw == u"claude-code"_s) return u"Claude Code"_s;
    if (fw == u"kilo"_s) return u"Kilo"_s;
    if (fw == u"opencode"_s) return u"opencode"_s;
    if (fw == u"hermes"_s) return u"Hermes"_s;
    if (fw == u"grok-build"_s || fw == u"grok"_s) return u"Grok"_s;
    QString t = fw;
    t[0] = t[0].toUpper();
    return t;
}

bool refused(const Taos::Error &e) { return e.kind() == Taos::Error::Forbidden || e.kind() == Taos::Error::NotFound; }

} // namespace

void MembersAdmin::registerTypes() { qmlRegisterType<MembersAdmin>("Taos.Projects", 1, 0, "MembersAdmin"); }

void MembersAdmin::setProjectId(const QString &id)
{
    if (id == m_projectId)
        return;
    m_projectId = id;
    ++m_gen;          // an answer for the old project answers into nothing
    ++m_projectGen;
    m_members.clear();
    setActionError({});
    setState(u"loading"_s);
    Q_EMIT projectIdChanged();
    Q_EMIT membersChanged();
    refresh();
}

void MembersAdmin::setActive(bool on)
{
    if (on == m_active)
        return;
    m_active = on;
    Q_EMIT activeChanged();
    refresh();
}

void MembersAdmin::setState(const QString &state, const QString &error)
{
    if (state == m_state && error == m_error)
        return;
    m_state = state;
    m_error = error;
    Q_EMIT stateChanged();
}

void MembersAdmin::setActionError(const QString &e)
{
    if (e == m_actionError)
        return;
    m_actionError = e;
    Q_EMIT actionErrorChanged();
}

void MembersAdmin::failLoad(const Taos::Error &error)
{
    if (refused(error))
        setState(u"notowner"_s);
    else
        setState(u"error"_s, errorWords(error));
}

// Who is asking and who owns the project first (the routes' own gate), then the members, then the registry for
// their names. A reload keeps the rows on screen until the new ones are in.
void MembersAdmin::refresh()
{
    if (!m_active || m_projectId.isEmpty() || !client())
        return;
    const int gen = ++m_gen;
    if (m_state != u"ready"_s)
        setState(u"loading"_s);
    client()->call(u"auth.me"_s)->then(this, [this, gen](const Taos::Result &r) {
        if (gen != m_gen)
            return;
        if (!r.ok()) {
            failLoad(r.error);
            return;
        }
        const QJsonObject o = r.value.toObject();
        const QJsonObject me = o.contains(u"user"_s) ? o.value(u"user"_s).toObject() : o;
        m_me = me.value(u"id"_s).toString();
        const bool admin = me.value(u"is_admin"_s).toBool();
        // the raw row: the typed projects.get drops user_id, the owner the gate is about
        client()->http(u"GET"_s, u"/api/projects/%1"_s.arg(enc(m_projectId)))->then(this, [this, gen, admin](const Taos::Result &p) {
            if (gen != m_gen)
                return;
            if (!p.ok())
                failLoad(p.error);
            else if (admin || (!m_me.isEmpty() && p.value.toObject().value(u"user_id"_s).toString() == m_me))
                loadMembers(gen);
            else
                setState(u"notowner"_s);
        });
    });
}

void MembersAdmin::loadMembers(int gen)
{
    client()->http(u"GET"_s, u"/api/projects/%1/members"_s.arg(enc(m_projectId)))->then(this, [this, gen](const Taos::Result &r) {
        if (gen != m_gen)
            return;
        if (!r.ok()) {
            failLoad(r.error);
            return;
        }
        const QJsonArray rows = r.value.toObject().value(u"items"_s).toArray();
        client()->http(u"GET"_s, u"/api/agents/registry"_s)->then(this, [this, gen, rows](const Taos::Result &reg) {
            if (gen != m_gen)
                return;
            // without the registry the members still show, under their ids, with their status unknown
            applyMembers(rows, reg.ok() ? reg.value.toArray() : QJsonArray());
            setState(u"ready"_s);
        });
    });
}

void MembersAdmin::applyMembers(const QJsonArray &rows, const QJsonArray &registry)
{
    QHash<QString, QJsonObject> byId;
    for (const QJsonValue &v : registry) {
        const QJsonObject o = v.toObject();
        const QString cid = o.value(u"canonical_id"_s).toString();
        const QString handle = o.value(u"handle"_s).toString();
        if (!cid.isEmpty())
            byId.insert(cid, o);
        if (!handle.isEmpty() && !byId.contains(handle))
            byId.insert(handle, o);
    }

    QVariantList out;
    for (const QJsonValue &v : rows) {
        const QJsonObject m = v.toObject();
        const QString id = m.value(u"member_id"_s).toString();
        const QString kind = m.value(u"member_kind"_s).toString();
        const bool isHuman = kind == u"human"_s;
        QJsonObject reg;
        if (!isHuman)
            reg = byId.value(id);
        const QString handle = reg.value(u"handle"_s).toString();
        const QString display = reg.value(u"display_name"_s).toString();
        const QString canonical = reg.value(u"canonical_id"_s).toString();
        const bool external = reg.value(u"origin"_s).toString().startsWith(u"external"_s);
        const QString kindText = isHuman ? u"Person"_s
                                        : external ? u"External agent"_s
                                                   : kind == u"clone"_s ? u"Agent copy"_s
                                                                       : u"Agent"_s;
        const QString name = isHuman ? (id == m_me ? tr("You") : tr("A project member"))
                                     : (!display.isEmpty() ? display : (!handle.isEmpty() ? u"@%1"_s.arg(handle) : id));
        QVariantMap row{
            {u"id"_s, id},
            {u"name"_s, name},
            {u"handle"_s, isHuman ? QString() : handle.isEmpty() ? QString() : QStringLiteral("@%1").arg(handle)},
            {u"kind"_s, isHuman ? u"person"_s : (external ? u"external"_s : kind == u"clone"_s ? u"clone"_s : u"agent"_s)},
            {u"kindText"_s, kindText},
            {u"glyph"_s, isHuman ? u"user"_s : u"bot"_s},
            {u"lead"_s, m.value(u"is_lead"_s).toInt() != 0 || m.value(u"is_lead"_s).toBool()},
            {u"canonicalId"_s, isHuman ? QString() : canonical},
            {u"framework"_s, isHuman ? QString() : reg.value(u"framework"_s).toString()},
            {u"canReadCanvas"_s, !isHuman && m.value(u"can_read_canvas"_s).toInt() != 0},
            {u"canEditCanvas"_s, !isHuman && m.value(u"can_edit_canvas"_s).toInt() != 0},
            {u"statusText"_s, isHuman ? QString() : statusText(reg.value(u"status"_s).toString())},
            {u"statusTone"_s, isHuman ? u"neutral"_s : statusTone(reg.value(u"status"_s).toString())},
            {u"displayName"_s, isHuman ? QString() : display},
        };
        out << row;
    }
    if (out != m_members) {
        m_members = out;
        Q_EMIT membersChanged();
    }
}

QVariantMap MembersAdmin::member(const QString &id) const
{
    for (const QVariant &v : m_members)
        if (v.toMap().value(u"id"_s).toString() == id)
            return v.toMap();
    QVariantMap none;
    for (const auto &key : {u"id"_s, u"name"_s, u"handle"_s, u"kind"_s, u"kindText"_s, u"glyph"_s, u"canonicalId"_s,
                            u"framework"_s, u"statusText"_s, u"statusTone"_s, u"displayName"_s})
        none.insert(key, QString());
    for (const auto &key : {u"lead"_s, u"canReadCanvas"_s, u"canEditCanvas"_s})
        none.insert(key, false);
    return none;
}

QString MembersAdmin::frameworkLabel(const QString &framework) const { return frameworkWord(framework); }

// One change: the members are read again whether it was taken or refused.
void MembersAdmin::patch(const QString &path, const QJsonObject &body, const QString &failed)
{
    setActionError({});
    client()->http(u"PATCH"_s, path, {}, body)->then(this, [this, failed, project = m_projectGen](const Taos::Result &r) {
        if (project != m_projectGen)
            return;
        if (!r.ok())
            setActionError(failed.arg(errorWords(r.error)));
        refresh();
    });
}

void MembersAdmin::setLead(const QString &memberId)
{
    if (!canChange())
        return;
    const QJsonValue member = memberId.isEmpty() ? QJsonValue(QJsonValue::Null) : QJsonValue(memberId);
    patch(u"/api/projects/%1/lead"_s.arg(enc(m_projectId)), {{u"member_id"_s, member}}, tr("The lead was not changed. %1"));
}

void MembersAdmin::renameAgent(const QString &canonicalId, const QString &displayName)
{
    const QString name = displayName.trimmed();
    if (!canChange() || canonicalId.isEmpty() || name.isEmpty())
        return;
    patch(u"/api/agents/registry/%1"_s.arg(enc(canonicalId)), {{u"display_name"_s, name}}, tr("The name was not changed. %1"));
}

void MembersAdmin::setCanvasPermissions(const QString &memberId, bool canRead, bool canEdit)
{
    if (!canChange() || (canEdit && !canRead))
        return;
    patch(u"/api/projects/%1/canvas/permissions/%2"_s.arg(enc(m_projectId), enc(memberId)),
          {{u"can_read_canvas"_s, canRead}, {u"can_edit_canvas"_s, canEdit}}, tr("The canvas permission was not changed. %1"));
}

} // namespace Taos::ProjectsApp

namespace {
void registerMembersAdminTypes() { Taos::ProjectsApp::MembersAdmin::registerTypes(); }
Q_COREAPP_STARTUP_FUNCTION(registerMembersAdminTypes)
}
