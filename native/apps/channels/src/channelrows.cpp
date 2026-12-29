// SPDX-License-Identifier: AGPL-3.0-or-later
// What the window reads: rows, groups, the open channel and the form of a kind.
// One rule for all of it: a value leaves the engine only if it cannot be a
// secret (shown()).
#include "channelsengine.h"

#include <QRegularExpression>

using namespace Qt::StringLiterals;

namespace Taos::Apps {

namespace {
bool soundsSecret(const QString &name)
{
    static const QRegularExpression secretName(u"token|secret|password|passwd|key|auth"_s,
                                               QRegularExpression::CaseInsensitiveOption);
    return secretName.match(name).hasMatch();
}

/// Plain text and numbers under a name that does not sound like a secret. An
/// address (`url`) can carry a key, and anything the kind does not list (the
/// web form's old keys) is of unknown content: both stay hidden.
bool shown(const QString &name, const QString &type)
{
    return (type == u"text"_s || type == u"number"_s) && !soundsSecret(name);
}

/// Drawn as dots while it is typed. A webhook's address often has its key in it; the address of a server a
/// person signs in to does not, and has to be read to be typed right.
bool typedHidden(const QString &name, const QString &type)
{
    return !shown(name, type) && (type != u"url"_s || name == u"url"_s || soundsSecret(name));
}

QString text(const QJsonValue &v)
{
    return v.isDouble() ? QString::number(v.toInteger()) : v.toString();
}
} // namespace

QJsonObject ChannelsEngine::kindOf(const QString &id) const
{
    for (const QJsonValue &v : m_kinds)
        if (v.toObject().value(u"id"_s).toString() == id)
            return v.toObject();
    return {};
}

QString ChannelsEngine::kindName(const QString &id) const
{
    const QString name = kindOf(id).value(u"name"_s).toString();
    return name.isEmpty() ? id : name;
}

QString ChannelsEngine::agentTitle(const QString &name) const
{
    for (const QJsonValue &v : m_agents) {
        const QJsonObject a = v.toObject();
        if (a.value(u"name"_s).toString() == name) {
            const QString title = a.value(u"display_name"_s).toString();
            return title.isEmpty() ? name : title;
        }
    }
    return name;
}

// The controller lists the connectors it runs. It never says whether messages get through, so nothing here
// says that a channel works.
QVariantMap ChannelsEngine::stateOf(const QJsonObject &c) const
{
    const auto is = [](const QString &key, const QString &word, const QString &detail) {
        return QVariantMap{{u"stateKey"_s, key}, {u"state"_s, word}, {u"stateDetail"_s, detail}};
    };
    const QString type = c.value(u"type"_s).toString();
    const QString platform = QString(type).remove(u'-'); // web-chat runs as webchat
    bool runs = false;
    for (const QJsonValue &v : m_live) {
        const QJsonObject l = v.toObject();
        runs = runs || (l.value(u"platform"_s).toString() == platform && l.value(u"agent"_s) == c.value(u"agent_name"_s));
    }
    if (!c.value(u"enabled"_s).toBool())
        return runs ? is(u"attention"_s, tr("Needs attention: still running"),
                         tr("It is switched off, but the controller still runs it."))
                    : is(u"off"_s, tr("Off"), tr("Kept, but not to be used."));
    if (runs)
        return is(u"on"_s, tr("On"), tr("The controller runs it. It does not say whether messages get through."));
    if (!m_liveKnown)
        return is(u"unknown"_s, tr("Not known"), tr("The controller has not said whether it runs."));
    if (type == u"web-chat"_s || type == u"webhook"_s) // the controller makes these with the first message
        return is(u"unknown"_s, tr("Not known"),
                  tr("It starts with the first message. Until then the controller says nothing about it."));
    return is(u"attention"_s, tr("Needs attention: not running"),
              tr("It is switched on, but the controller is not running it."));
}

QVariantMap ChannelsEngine::row(int id) const
{
    const QJsonObject c = channel(id);
    if (c.isEmpty())
        return {};
    const QString type = c.value(u"type"_s).toString();
    const QString agent = c.value(u"agent_name"_s).toString();
    QVariantMap out = stateOf(c);
    out.insert({{u"id"_s, id},
            {u"type"_s, type},
            {u"kind"_s, kindName(type)},
            {u"agentName"_s, agent},
            {u"agent"_s, agentTitle(agent)},
            {u"enabled"_s, c.value(u"enabled"_s).toBool()}});
    return out;
}

QVariantMap ChannelsEngine::current() const
{
    QVariantMap out = row(m_selected);
    if (out.isEmpty())
        return out;
    const QString type = out.value(u"type"_s).toString();
    const QJsonObject config = channel(m_selected).value(u"config"_s).toObject();
    QVariantList fields;
    QStringList listed;
    const QVariantList asked = form(type, m_selected);
    for (const QVariant &v : asked) {
        const QVariantMap f = v.toMap();
        const QString name = f.value(u"name"_s).toString();
        listed << name;
        if (!config.contains(name))
            continue;
        QString says = f.value(u"value"_s).toString();
        if (!f.value(u"savedName"_s).toString().isEmpty())
            says = tr("Saved secret %1").arg(f.value(u"savedName"_s).toString());
        else if (says.isEmpty() && f.value(u"saved"_s).toBool())
            says = tr("Set, not shown");
        fields << QVariantMap{{u"label"_s, f.value(u"label"_s)}, {u"text"_s, says}};
    }
    for (const QString &key : config.keys())
        if (!listed.contains(key))
            fields << QVariantMap{{u"label"_s, key}, {u"text"_s, tr("Set, not shown")}};
    out.insert(u"fields"_s, fields);
    return out;
}

QVariantList ChannelsEngine::form(const QString &kind, int id) const
{
    const QJsonObject c = channel(id);
    const QJsonObject config = c.value(u"type"_s).toString() == kind ? c.value(u"config"_s).toObject() : QJsonObject();
    QVariantList out;
    const QJsonArray fields = kindOf(kind).value(u"config_fields"_s).toArray();
    for (const QJsonValue &v : fields) {
        const QJsonObject f = v.toObject();
        const QString name = f.value(u"name"_s).toString();
        QString type = f.value(u"type"_s).toString();
        if (type == u"secret-select"_s)
            type = u"secret"_s;
        const QString held = text(config.value(name));
        const bool may = shown(name, type);
        QString value = may ? held : QString();
        if (value.isEmpty() && held.isEmpty() && c.isEmpty() && may)
            value = text(f.value(u"default"_s));
        out << QVariantMap{
            {u"name"_s, name},
            {u"label"_s, f.value(u"label"_s).toString().remove(u" (from Secrets)"_s)},
            {u"type"_s, type},
            {u"required"_s, f.value(u"required"_s).toBool()},
            {u"value"_s, value},
            {u"hidden"_s, typedHidden(name, type)},
            {u"saved"_s, !held.isEmpty()},
            // only a name the secret store knows: a token typed into this box is not one
            {u"savedName"_s, type == u"secret"_s && m_secrets.contains(held) ? held : QString()}};
    }
    return out;
}

int ChannelsEngine::existing(const QString &agent, const QString &kind) const
{
    for (const QJsonValue &v : m_rows) {
        const QJsonObject c = v.toObject();
        if (c.value(u"agent_name"_s).toString() == agent && c.value(u"type"_s).toString() == kind)
            return c.value(u"id"_s).toInt();
    }
    return 0;
}

QVariantList ChannelsEngine::groups() const
{
    QMap<QString, QVariantList> byAgent; // title -> rows
    for (const QJsonValue &v : m_rows) {
        const QVariantMap r = row(v.toObject().value(u"id"_s).toInt());
        const QString in = r.value(u"agent"_s).toString() + u' ' + r.value(u"kind"_s).toString();
        if (m_query.trimmed().isEmpty() || in.contains(m_query.trimmed(), Qt::CaseInsensitive))
            byAgent[r.value(u"agent"_s).toString()] << r;
    }
    QVariantList out;
    for (auto it = byAgent.cbegin(); it != byAgent.cend(); ++it)
        out << QVariantMap{{u"title"_s, it.key()}, {u"rows"_s, it.value()}};
    return out;
}

QVariantList ChannelsEngine::kinds() const
{
    QVariantList easy, advanced;
    for (const QJsonValue &v : m_kinds) {
        const QJsonObject k = v.toObject();
        const bool hard = k.value(u"difficulty"_s).toString() == u"advanced"_s;
        (hard ? advanced : easy) << QVariantMap{{u"id"_s, k.value(u"id"_s).toString()},
                                                {u"name"_s, k.value(u"name"_s).toString()},
                                                {u"description"_s, k.value(u"description"_s).toString()},
                                                {u"advanced"_s, hard}};
    }
    return easy + advanced;
}

QVariantList ChannelsEngine::agents() const
{
    QVariantList out;
    for (const QJsonValue &v : m_agents) {
        const QString name = v.toObject().value(u"name"_s).toString();
        if (!name.isEmpty())
            out << QVariantMap{{u"name"_s, name}, {u"title"_s, agentTitle(name)}};
    }
    return out;
}

} // namespace Taos::Apps
