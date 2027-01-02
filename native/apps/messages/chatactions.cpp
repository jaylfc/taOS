// SPDX-License-Identifier: AGPL-3.0-or-later
// Messages: what the menu of a row does -- delete (archive), restore, erase, mute, the agent's own page.
#include "chatengine.h"

#include <QUrl>

#include "applaunch.h"

using namespace Qt::StringLiterals;

namespace Taos::Messages {

namespace {
QString channelPath(const QString &id) { return u"/api/chat/channels/"_s + QString::fromLatin1(QUrl::toPercentEncoding(id)); }

bool contains(const QJsonArray &list, const QString &id)
{
    for (const QJsonValue &v : list)
        if (v.toObject().value(u"id"_s).toString() == id)
            return true;
    return false;
}

QJsonArray without(const QJsonArray &list, const QString &id)
{
    QJsonArray out;
    for (const QJsonValue &v : list)
        if (v.toObject().value(u"id"_s).toString() != id)
            out.append(v);
    return out;
}
} // namespace

void ChatEngine::fetchArchivedChannels()
{
    client()->call(u"chat.channels"_s, {{u"archived"_s, true}})->then(this, [this, seq = m_listSeq](const Taos::Result &r) {
        if (!r.ok() || seq != m_listSeq)
            return;
        m_archivedChannels = r.value.toArray();
        rebuildChannels();
    });
}

void ChatEngine::closeConversation()
{
    m_selected.clear();
    m_messageModel.clear();
    m_typing.clear();
    m_messagesError.clear();
    m_messagesLoading = false;
    m_hasOlder = false;
    m_loadingOlder = false;
    m_watchAgent.clear();
    updateTyping();
    updateStall();
    setSendError(QString());
    Q_EMIT selectedChanged();
    Q_EMIT messagesStateChanged();
    joinSelected();
}

void ChatEngine::archiveChannel(const QString &id)
{
    client()->http(u"PATCH"_s, channelPath(id), {}, QJsonObject{{u"archived"_s, true}})->then(this, [this, id](const Taos::Result &r) {
        if (!r.ok()) {
            Q_EMIT rowActionFinished(id, false, r.error.userMessage());
            return;
        }
        // An older controller answers "ok" and does nothing: only its own list says whether the chat has moved.
        client()->call(u"chat.channels"_s, {{u"archived"_s, true}})->then(this, [this, id](const Taos::Result &list) {
            if (!list.ok()) {
                Q_EMIT rowActionFinished(id, false, list.error.userMessage());
                refresh();
                return;
            }
            if (!contains(list.value.toArray(), id)) {
                Q_EMIT rowActionFinished(id, false, tr("This controller cannot delete chats yet. Update it first."));
                return;
            }
            ++m_listSeq; // a list asked for before this still has the chat
            m_archivedChannels = list.value.toArray();
            m_channels = without(m_channels, id);
            if (m_selected == id)
                closeConversation();
            rebuildChannels();
            Q_EMIT rowActionFinished(id, true, QString());
        });
    });
}

void ChatEngine::restoreChannel(const QString &id)
{
    const QString agent = channelJson(id).value(u"settings"_s).toObject().value(u"archived_agent_id"_s).toString();
    const auto done = [this, id](const QString &words) {
        ++m_listSeq;
        m_archivedChannels = without(m_archivedChannels, id);
        rebuildChannels();
        fetchChannels();
        fetchArchivedChannels();
        Q_EMIT rowActionFinished(id, true, words);
    };
    if (!agent.isEmpty()) { // archived with its agent: the controller brings both back
        client()->http(u"POST"_s, u"/api/agents/archived/%1/restore"_s.arg(QString::fromLatin1(QUrl::toPercentEncoding(agent))))
            ->then(this, [this, id, done](const Taos::Result &r) {
                if (!r.ok()) {
                    Q_EMIT rowActionFinished(id, false, r.error.userMessage());
                    return;
                }
                fetchAgents();
                done(r.value.toObject().value(u"warning"_s).toString());
            });
        return;
    }
    client()->http(u"PATCH"_s, channelPath(id), {}, QJsonObject{{u"archived"_s, false}})->then(this, [this, id, done](const Taos::Result &r) {
        if (!r.ok()) {
            Q_EMIT rowActionFinished(id, false, r.error.userMessage());
            return;
        }
        client()->call(u"chat.channels"_s, {{u"archived"_s, true}})->then(this, [this, id, done](const Taos::Result &list) {
            if (list.ok() && contains(list.value.toArray(), id)) {
                Q_EMIT rowActionFinished(id, false, tr("This controller cannot restore chats yet. Update it first."));
                return;
            }
            // shown at once, the list read after it has the last word
            QJsonObject back = channelJson(id);
            QJsonObject settings = back.value(u"settings"_s).toObject();
            settings.insert(u"archived"_s, false);
            back.insert(u"settings"_s, settings);
            if (!contains(m_channels, id))
                m_channels.append(back);
            done(QString());
        });
    });
}

void ChatEngine::deleteArchivedChannel(const QString &id)
{
    client()->http(u"DELETE"_s, channelPath(id))->then(this, [this, id](const Taos::Result &r) {
        if (!r.ok()) {
            Q_EMIT rowActionFinished(id, false, r.error.userMessage());
            return;
        }
        ++m_listSeq;
        m_archivedChannels = without(m_archivedChannels, id);
        if (m_selected == id)
            closeConversation();
        rebuildChannels();
        Q_EMIT rowActionFinished(id, true, QString());
    });
}

void ChatEngine::setNotificationLevel(const QString &id, const QString &level)
{
    const QString before = m_levels.value(id);
    m_levels.insert(id, level);
    rebuildChannels();
    if (id == m_selected) Q_EMIT notificationLevelChanged();
    client()->http(u"PUT"_s, channelPath(id) + u"/notification-level"_s, {}, QJsonObject{{u"level"_s, level}})
        ->then(this, [this, id, before](const Taos::Result &r) {
            if (!r.ok()) {
                m_levels.insert(id, before);
                rebuildChannels();
                if (id == m_selected) Q_EMIT notificationLevelChanged();
            }
            Q_EMIT rowActionFinished(id, r.ok(), r.ok() ? QString() : r.error.userMessage());
        });
}

void ChatEngine::openAgentSettings(const QString &name)
{
    if (!taos::launchApp(u"taos-agents"_s, {u"--agent"_s, name}))
        Q_EMIT rowActionFinished(QString(), false, tr("Could not open the Agents app."));
}

QVariantMap ChatEngine::agentInfo(const QString &name) const
{
    AgentInfo a;
    for (const AgentInfo &known : m_agents)
        if (known.name == name)
            a = known;
    return {{u"name"_s, agentDisplayName(name)}, {u"handle"_s, name}, {u"state"_s, a.status},
            {u"framework"_s, a.framework}, {u"model"_s, a.model}};
}

} // namespace Taos::Messages
