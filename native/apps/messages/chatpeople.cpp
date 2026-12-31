// SPDX-License-Identifier: AGPL-3.0-or-later
// ChatEngine: the channel list filter, persistent closed sections, the open
// section, and starting a conversation with an agent.
#include "chatengine.h"

#include <QJsonArray>
#include <QSettings>
#include <QStandardPaths>
#include <algorithm>

using namespace Qt::StringLiterals;

namespace Taos::Messages {

void ChatEngine::setFilter(const QString &f)
{
    if (f == m_filter)
        return;
    m_filter = f;
    rebuildChannels();
    Q_EMIT filterChanged();
}

QString ChatEngine::stateFile() const { return m_stateFile; }

void ChatEngine::setStateFile(const QString &file)
{
    if (file == m_stateFile)
        return;
    m_stateFile = file;
    readState(); // whatever was set first, the file or running
    Q_EMIT stateFileChanged();
}

QString ChatEngine::defaultStateFile() const
{
    return QStandardPaths::writableLocation(QStandardPaths::GenericConfigLocation) + u"/taos/messages.ini"_s;
}

QString ChatEngine::selectedSection() const
{
    if (m_selected.isEmpty())
        return QString();
    return m_sectionById.value(m_selected);
}

void ChatEngine::readState()
{
    if (m_stateFile.isEmpty())
        return;
    QSettings settings(m_stateFile, QSettings::IniFormat);
    const QStringList names = settings.value(u"closedSections"_s).toStringList();
    m_collapsed.clear();
    for (const QString &name : names)
        if (sectionOrder(name) < 3 || name == u"Remote"_s) // only sections the app has
            m_collapsed.insert(name);
    if (!settings.value(u"archivedOpen"_s, false).toBool())
        m_collapsed.insert(u"Archived"_s); // closed until the person opens it
    rebuildChannels();
}

void ChatEngine::writeState()
{
    if (m_stateFile.isEmpty())
        return;
    QSettings settings(m_stateFile, QSettings::IniFormat);
    QStringList names(m_collapsed.begin(), m_collapsed.end());
    settings.setValue(u"archivedOpen"_s, !names.removeAll(u"Archived"_s));
    std::sort(names.begin(), names.end());
    settings.setValue(u"closedSections"_s, names);
}

QVariantList ChatEngine::searchPeople(const QString &query) const
{
    QVariantList out = searchChannels(query);
    const QString q = query.trimmed().toLower();
    for (const AgentInfo &a : std::as_const(m_agents)) {
        if (!agentDm(a.name).isEmpty())
            continue;
        if (!q.isEmpty()) {
            int qi = 0;
            const QString n = a.displayName.isEmpty() ? a.name : a.displayName;
            for (int i = 0; i < n.toLower().size() && qi < q.size(); ++i)
                if (n.toLower()[i] == q[qi]) ++qi;
            if (qi != q.size())
                continue;
        }
        out << QVariantMap{{u"channelId"_s, u""_s}, {u"agent"_s, a.name},
                           {u"name"_s, a.displayName.isEmpty() ? a.name : a.displayName},
                           {u"section"_s, u"Agents-DMs"_s}, {u"unread"_s, 0}};
    }
    return out;
}

QString ChatEngine::agentDm(const QString &agent) const
{
    // findAgentDm of first-chat.tsx: a DM whose name or other member is the agent.
    for (const QJsonValue &v : m_channels) {
        const QJsonObject c = v.toObject();
        if (c.value(u"type"_s).toString() != u"dm"_s)
            continue;
        const QJsonObject settings = c.value(u"settings"_s).toObject();
        if (settings.value(u"kind"_s).toString() == u"a2a"_s)
            continue;
        if (settings.value(u"archived"_s).toBool())
            continue; // read only and not in the list: a new one is started
        QStringList members;
        for (const QJsonValue &m : c.value(u"members"_s).toArray())
            members << m.toString();
        if (c.value(u"name"_s).toString() == agent
            || (members.contains(agent) && members.contains(u"user"_s) && members.size() == 2))
            return c.value(u"id"_s).toString();
    }
    return QString();
}

void ChatEngine::startFailed(const QString &why)
{
    setSendError(why);
    if (m_selected.isEmpty()) // no conversation is open whose composer could say it
        openFailed(why);
}

void ChatEngine::startDm(const QString &agent)
{
    if (m_dmBusy)
        return;
    if (!m_channelsLoaded) {
        m_pendingDm = agent;
        return;
    }
    if (const QString id = agentDm(agent); !id.isEmpty()) {
        openChannel(id);
        return;
    }
    m_dmBusy = true;
    QJsonObject body;
    body.insert(u"name"_s, agent);
    body.insert(u"type"_s, u"dm"_s);
    body.insert(u"members"_s, QJsonArray{u"user"_s, agent});
    body.insert(u"description"_s, u""_s);
    body.insert(u"topic"_s, u""_s);
    client()->http(u"POST"_s, u"/api/chat/channels"_s, {}, body)
        ->then(this, [this](const Taos::Result &r) {
            m_dmBusy = false;
            if (!r.ok()) {
                startFailed(r.error.userMessage());
                return;
            }
            const QJsonObject row = r.value.toObject();
            const QString id = row.value(u"id"_s).toString();
            if (id.isEmpty()) {
                const QString why = row.value(u"detail"_s).toString(row.value(u"error"_s).toString());
                startFailed(why.isEmpty() ? u"The conversation could not be started."_s : why);
                return;
            }
            // The answer is the whole conversation: it counts from now on, also when the
            // list cannot be read again right away.
            ++m_listSeq;
            if (channelJson(id).isEmpty())
                m_channels.append(row);
            rebuildChannels();
            openChannel(id);
            fetchChannels();
        });
}

} // namespace Taos::Messages
