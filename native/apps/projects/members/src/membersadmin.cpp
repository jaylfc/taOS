// SPDX-License-Identifier: AGPL-3.0-or-later
#include "membersadmin.h"

#include <QCoreApplication>
#include <QDateTime>
#include <QHash>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QJsonValue>
#include <QUrl>
#include <QtQml/qqml.h>
#include <functional>
#include <memory>

using namespace Qt::StringLiterals;

namespace Taos::ProjectsApp {

namespace {

QString enc(const QString &s) { return QString::fromLatin1(QUrl::toPercentEncoding(s)); }

QString errorWords(const Taos::Error &e)
{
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

} // namespace

MembersAdmin::MembersAdmin(QObject *parent) : QObject(parent) {}

void MembersAdmin::registerTypes() { qmlRegisterType<MembersAdmin>("Taos.Projects", 1, 0, "MembersAdmin"); }

Taos::Client *MembersAdmin::client() const
{
    return m_projectId.isEmpty() ? nullptr : Taos::defaultClient();
}

QString MembersAdmin::projectId() const { return m_projectId; }

void MembersAdmin::setProjectId(const QString &id)
{
    if (id == m_projectId)
        return;
    m_projectId = id;
    ++m_gen;   // a reply for the old project answers into nothing
    m_members.clear();
    m_byMember.clear();
    m_registry.clear();
    m_canManage = false;
    m_selectedId.clear();
    setError(QString());
    Q_EMIT projectIdChanged();
    Q_EMIT membersChanged();
    Q_EMIT selectedIdChanged();
    if (m_active)
        load(m_gen);
}

void MembersAdmin::setActive(bool active)
{
    if (active == m_active)
        return;
    m_active = active;
    Q_EMIT activeChanged();
    if (m_projectId.isEmpty())
        return;
    if (active)
        load(m_gen);
    else
        m_state = u"idle"_s;
}

void MembersAdmin::refresh() { if (m_active && !m_projectId.isEmpty()) load(m_gen); }
void MembersAdmin::retry() { setError(QString()); if (m_active && !m_projectId.isEmpty()) load(m_gen); }

void MembersAdmin::setError(const QString &e)
{
    if (e == m_error)
        return;
    m_error = e;
    Q_EMIT errorTextChanged();
}

void MembersAdmin::clearError() { setError(QString()); }

void MembersAdmin::load(int gen)
{
    if (m_projectId.isEmpty() || !client())
        return;
    m_state = u"loading"_s;
    Q_EMIT stateChanged();
    ++m_gen;
    const int g = m_gen;

    // Who is asking and who owns the project decide what the page offers (the routes' own gate). Both
    // answers are needed before anything else is asked.
    struct Who { QJsonObject me, project; Taos::Error err; int left = 2; };
    auto who = std::make_shared<Who>();
    std::function<void()> done;
    done = [this, g, who, &done] {
        if (--who->left > 0 || g != m_gen)
            return;
        if (who->err.isError()) {
            m_canManage = false;
            const bool blocked = who->err.kind() == Taos::Error::Forbidden || who->err.kind() == Taos::Error::NotFound;
            m_state = blocked ? u"notowner"_s : u"error"_s;
            m_error = blocked ? QString() : errorWords(who->err);
            Q_EMIT stateChanged();
            Q_EMIT errorTextChanged();
            Q_EMIT membersChanged();
            return;
        }
        const QString me = who->me.value(u"id"_s).toString();
        m_canManage = who->me.value(u"is_admin"_s).toBool()
                      || (!me.isEmpty() && who->project.value(u"user_id"_s).toString() == me);
        if (!m_canManage) {
            m_members.clear();
            m_byMember.clear();
            m_state = u"notowner"_s;
            Q_EMIT membersChanged();
            Q_EMIT stateChanged();
            return;
        }
        // The members and the registry; "ready" once both are in, so nothing moves under the pointer.
        auto left = std::make_shared<int>(2);
        auto landed = [this, g, left] {
            if (--*left == 0 && g == m_gen && m_state == u"loading"_s)
                m_state = u"ready"_s;
            Q_EMIT stateChanged();
        };
        client()->http(u"GET"_s, u"/api/projects/%1/members"_s.arg(enc(m_projectId)))
            ->then(this, [this, g, landed](const Taos::Result &r) {
                if (g != m_gen)
                    return;
                if (!r.ok()) {
                    if (r.error.kind() == Taos::Error::Forbidden || r.error.kind() == Taos::Error::NotFound) {
                        m_canManage = false;
                        m_state = u"notowner"_s;
                    } else {
                        m_state = u"error"_s;
                        m_error = errorWords(r.error);
                    }
                    Q_EMIT stateChanged();
                    Q_EMIT errorTextChanged();
                    Q_EMIT membersChanged();
                    return;
                }
                client()->http(u"GET"_s, u"/api/agents/registry"_s)
                    ->then(this, [this, g, rows = r.value.toObject().value(u"items"_s).toArray(), landed](const Taos::Result &reg) {
                        if (g != m_gen)
                            return;
                        applyMembers(rows, reg.ok() ? reg.value.toArray() : QJsonArray());
                        landed();
                    });
            });
        client()->http(u"GET"_s, u"/api/projects/%1"_s.arg(enc(m_projectId)))
            ->then(this, [who, done](const Taos::Result &r) {
                if (r.ok())
                    who->project = r.value.toObject();
                else if (!who->err.isError())
                    who->err = r.error;
                done();
            });
        client()->call(u"auth.me"_s)->then(this, [who, done](const Taos::Result &r) {
            if (r.ok()) {
                const QJsonObject o = r.value.toObject();
                who->me = o.contains(u"user"_s) ? o.value(u"user"_s).toObject() : o;
            } else {
                who->err = r.error;
            }
            done();
        });
    };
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
        const QString name = isHuman ? (m.value(u"display_name"_s).toString().isEmpty() ? u"Member"_s
                                        : m.value(u"display_name"_s).toString())
                                   : (!display.isEmpty() ? display : (!handle.isEmpty() ? QStringLiteral("@%1").arg(handle) : id));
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
        m_byMember.insert(id, row);
        // Also insert by registry keys so lookups by handle/canonical_id work
        if (!canonical.isEmpty())
            m_byMember.insert(canonical, row);
        if (!handle.isEmpty() && !m_byMember.contains(handle))
            m_byMember.insert(handle, row);
        out << row;
    }
    m_members = out;
    m_registry.clear();
    for (const QJsonValue &v : registry) {
        const QJsonObject o = v.toObject();
        const QString cid = o.value(u"canonical_id"_s).toString();
        const QString handle = o.value(u"handle"_s).toString();
        if (!cid.isEmpty())
            m_registry.insert(cid, o);
        if (!handle.isEmpty())
            m_registry.insert(handle, o);
    }
    Q_EMIT membersChanged();
}

QVariantMap MembersAdmin::member(const QString &id) const
{
    return m_byMember.value(id);
}

QString MembersAdmin::memberName(const QString &memberId) const
{
    const QVariantMap m = m_byMember.value(memberId);
    if (m.isEmpty())
        return QString();
    if (m.value(u"kind"_s).toString() == u"person"_s)
        return m.value(u"name"_s).toString();
    const QString display = m.value(u"displayName"_s).toString();
    if (!display.isEmpty())
        return display;
    return m.value(u"name"_s).toString();
}

bool MembersAdmin::isPerson(const QString &memberId) const
{
    return m_byMember.value(memberId).value(u"kind"_s).toString() == u"person"_s;
}

bool MembersAdmin::canRename(const QString &memberId) const
{
    const QVariantMap m = m_byMember.value(memberId);
    if (m.isEmpty())
        return false;
    return m.value(u"kind"_s).toString() != u"person"_s && !m.value(u"canonicalId"_s).toString().isEmpty();
}

bool MembersAdmin::agentCanReadCanvas(const QString &memberId) const
{
    return m_byMember.value(memberId).value(u"canReadCanvas"_s).toBool();
}

bool MembersAdmin::agentCanEditCanvas(const QString &memberId) const
{
    return m_byMember.value(memberId).value(u"canEditCanvas"_s).toBool();
}

QString MembersAdmin::agentDisplayName(const QString &canonicalId) const
{
    const QJsonObject o = m_registry.value(canonicalId);
    return o.isEmpty() ? QString() : o.value(u"display_name"_s).toString();
}

QStringList MembersAdmin::frameworkOptions() const
{
    QStringList out;
    for (const QJsonValue &v : m_registry.values()) {
        const QString fw = v.toObject().value(u"framework"_s).toString();
        if (!fw.isEmpty() && !out.contains(fw))
            out << fw;
    }
    return out;
}

QString MembersAdmin::frameworkLabel(const QString &framework) const
{
    return frameworkLabelStatic(framework);
}

QString MembersAdmin::frameworkLabelStatic(const QString &framework)
{
    return frameworkWord(framework);
}

void MembersAdmin::setSelectedId(const QString &id)
{
    if (id == m_selectedId)
        return;
    m_selectedId = id;
    Q_EMIT selectedIdChanged();
}

void MembersAdmin::setLead(const QString &memberId)
{
    if (m_projectId.isEmpty() || !client() || !m_canManage)
        return;
    const int g = ++m_gen;
    const QJsonValue member = memberId.isEmpty() ? QJsonValue(QJsonValue::Null) : QJsonValue(memberId);
    client()->http(u"PATCH"_s, u"/api/projects/%1/lead"_s.arg(enc(m_projectId)), {},
                   QJsonObject{{u"member_id"_s, member}})
        ->then(this, [this, g, memberId](const Taos::Result &r) {
            if (g != m_gen)
                return;
            if (!r.ok()) {
                setError(errorWords(r.error));
                // Re-read so the page shows the lead the controller still holds, not the click.
                load(m_gen);
                Q_EMIT stateChanged();
                return;
            }
            setError(QString());
            Q_EMIT actionErrorChanged();
            load(m_gen);
        });
}

void MembersAdmin::setActionError(const QString &e)
{
    if (e == m_actionError)
        return;
    m_actionError = e;
    Q_EMIT actionErrorChanged();
}

void MembersAdmin::clearLead() { setLead(QString()); }

void MembersAdmin::renameAgent(const QString &canonicalId, const QString &displayName)
{
    if (m_projectId.isEmpty() || !client() || !m_canManage)
        return;
    const QString name = displayName.trimmed();
    if (name.isEmpty())
        return;
    const int g = ++m_gen;
    client()->http(u"PATCH"_s, u"/api/agents/registry/%1"_s.arg(enc(canonicalId)), {},
                   QJsonObject{{u"display_name"_s, name}})
        ->then(this, [this, g, canonicalId, name](const Taos::Result &r) {
            if (g != m_gen)
                return;
            if (!r.ok()) {
                setError(u"Rename failed: "_s + errorWords(r.error));
                Q_EMIT actionErrorChanged();
                return;
            }
            setError(QString());
            Q_EMIT actionErrorChanged();
            load(m_gen);   // the new name is in the registry and shows everywhere
        });
}

void MembersAdmin::setCanvasPermissions(const QString &memberId, bool canRead, bool canEdit)
{
    if (m_projectId.isEmpty() || !client() || !m_canManage)
        return;
    // Edit without seeing is not offered: the route would refuse it and the page would look broken.
    if (canEdit && !canRead)
        return;
    const int g = ++m_gen;
    QJsonObject body;
    if (canRead)
        body.insert(u"read"_s, true);
    if (canEdit)
        body.insert(u"edit"_s, true);
    client()->http(u"PATCH"_s, u"/api/projects/%1/canvas/permissions/%2"_s.arg(enc(m_projectId), enc(memberId)), {}, body)
        ->then(this, [this, g, memberId](const Taos::Result &r) {
            if (g != m_gen)
                return;
            if (!r.ok()) {
                // Refused: put the page back to what the controller holds, then say so.
                setError(u"Canvas permission was not changed: "_s + errorWords(r.error));
                Q_EMIT actionErrorChanged();
                load(m_gen);
                Q_EMIT stateChanged();
                return;
            }
            setError(QString());
            Q_EMIT actionErrorChanged();
            load(m_gen);
        });
}

} // namespace Taos::ProjectsApp

namespace {
void registerMembersAdminTypes() { Taos::ProjectsApp::MembersAdmin::registerTypes(); }
Q_COREAPP_STARTUP_FUNCTION(registerMembersAdminTypes)
}