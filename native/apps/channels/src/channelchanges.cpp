// SPDX-License-Identifier: AGPL-3.0-or-later
// Every change. Rules that hold throughout:
//  - a token is sent once, to the secret store; the channel holds its name;
//  - a secret that exists is never overwritten, and one made for a channel that
//    was refused is deleted again;
//  - saving a channel that is switched off leaves it switched off (the
//    controller switches a saved channel on);
//  - the server's error text is never shown, and nothing is logged.
#include "channelsengine.h"

#include <QRegularExpression>

#include <utility>

#include "taosqt/api.h"
#include "taosqt/error.h"

using namespace Qt::StringLiterals;

namespace Taos::Apps {

struct ChannelsEngine::Change {
    QString op, agent, type;
    QJsonObject config;
    QList<std::pair<QString, QString>> tokens; // field, token: dropped as each is saved
    QStringList made;                          // secrets created for this change
    bool keepOff = false;
};

bool ChannelsEngine::begin(const QString &op)
{
    if (!client() || !m_loaded || !m_busy.isEmpty())
        return false;
    m_busy = op;
    m_actionError.clear();
    m_notice.clear();
    Q_EMIT changed();
    return true;
}

void ChannelsEngine::fail(const QString &why)
{
    m_actionError = why;
    Q_EMIT changed();
}

void ChannelsEngine::finish(const Taos::Result &r, const QString &notice)
{
    const QString op = std::exchange(m_busy, QString());
    bool again = true;
    if (r.ok()) {
        m_notice = notice;
    } else {
        switch (r.error.kind()) {
        case Taos::Error::Forbidden:
            m_actionError = tr("You may not do that for this agent.");
            break;
        case Taos::Error::NotFound:
            m_actionError = tr("That channel no longer exists.");
            break;
        case Taos::Error::Network:
        case Taos::Error::Server:
        case Taos::Error::Decode:
            m_actionError = tr("The controller did not answer properly. It may have been done, so check the list.");
            break;
        default:
            m_actionError = tr("The controller did not accept that.");
            again = false;
        }
    }
    if (again)
        refresh();
    Q_EMIT changed();
    Q_EMIT done(op, r.ok());
}

void ChannelsEngine::add(const QString &agent, const QString &kind, const QVariantMap &values,
                         const QVariantMap &tokens)
{
    write(u"add"_s, agent, kind, 0, values, tokens);
}

void ChannelsEngine::save(int id, const QVariantMap &values, const QVariantMap &tokens)
{
    const QJsonObject c = channel(id);
    if (c.isEmpty())
        return fail(tr("That channel no longer exists."));
    write(u"save"_s, c.value(u"agent_name"_s).toString(), c.value(u"type"_s).toString(), id, values, tokens);
}

void ChannelsEngine::write(const QString &op, const QString &agent, const QString &kind, int id,
                           const QVariantMap &values, const QVariantMap &tokens)
{
    if (!m_busy.isEmpty())
        return;
    if (agent.isEmpty())
        return fail(tr("Choose an agent."));
    if (kindOf(kind).isEmpty())
        return fail(tr("Choose a kind of channel."));
    auto change = std::make_shared<Change>();
    change->op = op;
    change->agent = agent;
    change->type = kind;
    const QJsonObject before = channel(id);
    change->config = before.value(u"config"_s).toObject();
    change->keepOff = !before.isEmpty() && !before.value(u"enabled"_s).toBool();
    const QVariantList asked = form(kind, id);
    for (const QVariant &v : asked) {
        const QVariantMap f = v.toMap();
        const QString name = f.value(u"name"_s).toString();
        const QString label = f.value(u"label"_s).toString();
        const QString type = f.value(u"type"_s).toString();
        const QString token = type == u"secret"_s ? tokens.value(name).toString().trimmed() : QString();
        const QString typed = values.value(name).toString().trimmed();
        // a member cannot read the secret names, so whatever they typed here
        // could be the token itself and would be stored in the channel
        if (type == u"secret"_s && !m_canSave && (!token.isEmpty() || !typed.isEmpty()))
            return fail(tr("Only an administrator can set %1.").arg(label));
        if (!token.isEmpty()) {
            change->tokens.append({name, token});
            continue;
        }
        if (typed.isEmpty()) {
            // blank keeps a hidden value; a visible one was emptied on purpose
            const bool hidden = f.value(u"saved"_s).toBool() && f.value(u"value"_s).toString().isEmpty();
            if (!hidden && values.contains(name))
                change->config.remove(name);
            if (!change->config.contains(name) && f.value(u"required"_s).toBool())
                return fail(tr("Fill in %1.").arg(label));
            continue;
        }
        if (type == u"number"_s) {
            bool whole = false;
            const int n = typed.toInt(&whole);
            if (!whole || n < 1 || n > 65535)
                return fail(tr("%1 must be a number from 1 to 65535.").arg(label));
            change->config.insert(name, n);
            continue;
        }
        if (type == u"secret"_s && !m_secrets.contains(typed))
            return fail(tr("There is no saved secret with that name."));
        change->config.insert(name, typed);
    }
    if (!begin(op))
        return;
    saveTokens(change, 1);
}

void ChannelsEngine::saveTokens(const std::shared_ptr<Change> &change, int attempt)
{
    if (change->tokens.isEmpty())
        return putChannel(change);
    const QString field = change->tokens.first().first;
    static const QRegularExpression other(u"[^a-z0-9]+"_s);
    QString name = u"channel-%1-%2-%3"_s.arg(change->type, change->agent, QString(field).remove(u"_secret"_s))
                       .toLower()
                       .replace(other, u"-"_s);
    if (attempt > 1)
        name += u'-' + QString::number(attempt);
    on(Taos::Channels(client()).createSecret(name, change->tokens.first().second),
       [this, change, attempt, name, field](const Taos::Result &r) {
           if (!r.ok() && r.error.kind() == Taos::Error::Conflict && attempt < 20)
               return saveTokens(change, attempt + 1);
           if (!r.ok()) {
               takeBack(change);
               change->tokens.clear();
               return finish(r, QString());
           }
           change->tokens.removeFirst();
           change->made << name;
           m_secrets << name;
           change->config.insert(field, name);
           saveTokens(change, 1);
       });
}

void ChannelsEngine::putChannel(const std::shared_ptr<Change> &change)
{
    on(Taos::Channels(client()).add(change->agent, change->type, change->config),
       [this, change](const Taos::Result &r) {
           const QString said = change->op == u"add"_s ? tr("Channel added") : tr("Channel saved");
           if (!r.ok()) {
               // no answer: it may have been saved, so its secrets stay
               const auto k = r.error.kind();
               if (k != Taos::Error::Network && k != Taos::Error::Server && k != Taos::Error::Decode)
                   takeBack(change);
               return finish(r, QString());
           }
           const int id = r.value.toObject().value(u"id"_s).toInt();
           m_selected = m_created = id;
           if (!change->keepOff)
               return finish(r, said);
           on(Taos::Channels(client()).setEnabled(id, false), [this, said](const Taos::Result &off) {
               if (off.ok())
                   return finish(off, said);
               // It is saved, token and all, so the form closes: a second press would save the token twice.
               const QString op = std::exchange(m_busy, QString());
               m_actionError = tr("Saved, but it may be switched on now. Check the switch.");
               refresh();
               Q_EMIT changed();
               Q_EMIT done(op, true);
           });
       });
}

void ChannelsEngine::takeBack(const std::shared_ptr<Change> &change)
{
    for (const QString &name : std::as_const(change->made)) {
        m_secrets.removeAll(name);
        Taos::Channels(client()).deleteSecret(name)->then(this, [](const Taos::Result &) {});
    }
    change->made.clear();
}

void ChannelsEngine::setEnabled(int id, bool on_)
{
    if (channel(id).isEmpty() || !begin(u"switch"_s))
        return;
    on(Taos::Channels(client()).setEnabled(id, on_), [this, on_](const Taos::Result &r) {
        finish(r, on_ ? tr("Switched on") : tr("Switched off"));
    });
}

void ChannelsEngine::remove(int id)
{
    const QJsonObject c = channel(id);
    if (c.isEmpty() || !begin(u"remove"_s))
        return;
    on(Taos::Channels(client()).remove(c.value(u"agent_name"_s).toString(), c.value(u"type"_s).toString()),
       [this](const Taos::Result &r) { finish(r, tr("Channel removed")); });
}

} // namespace Taos::Apps
