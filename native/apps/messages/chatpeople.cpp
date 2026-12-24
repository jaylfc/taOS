// SPDX-License-Identifier: AGPL-3.0-or-later
// ChatEngine: the channel list filter, persistent closed sections, the open
// section, and starting a conversation with an agent.
#include "chatengine.h"

#include <QJsonArray>
#include <QSettings>
#include <QStandardPaths>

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
        if (sectionOrder(name) < 3) // only sections sectionOrder knows
            m_collapsed.insert(name);
    rebuildChannels();
}

void ChatEngine::writeState()
{
    if (m_stateFile.isEmpty())
        return;
    QSettings settings(m_stateFile, QSettings::IniFormat);
    QStringList names(m_collapsed.begin(), m_collapsed.end());
    std::sort(names.begin(), names.end());
    settings.setValue(u"closedSections"_s, names);
}

QVariantList ChatEngine::searchPeople(const QString &query) const
{
    QVariantList out = searchChannels(query);
    const QString q = query.trimmed().toLower();
    for (const AgentInfo &a : std::as_const(m_agents)) {
        bool hasDm = false;
        for (const QJsonValue &v : std::as_const(m_channels)) {
            const QJsonObject c = v.toObject();
            if (c.value(u"type"_s).toString() != u"dm"_s)
                continue;
            QStringList members;
            for (const QJsonValue &m : c.value(u"members"_s).toArray())
                members << m.toString();
            if (members.size() == 2 && members.contains(u"user"_s) && members.contains(a.name)) {
                hasDm = true;
                break;
            }
        }
        if (hasDm)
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

void ChatEngine::startDm(const QString &agent)
{
    if (m_dmBusy)
        return;
    if (!m_channelsLoaded) {
        m_pendingDm = agent;
        return;
    }
    // open the existing DM whose members are exactly the person and the agent
    for (const QJsonValue &v : std::as_const(m_channels)) {
        const QJsonObject c = v.toObject();
        if (c.value(u"type"_s).toString() != u"dm"_s)
            continue;
        QStringList members;
        for (const QJsonValue &m : c.value(u"members"_s).toArray())
            members << m.toString();
        if (members.size() == 2 && members.contains(u"user"_s) && members.contains(agent)) {
            openChannel(c.value(u"id"_s).toString());
            return;
        }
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
            const QJsonObject row = r.value.toObject();
            const QString id = row.value(u"id"_s).toString();
            if (!r.ok()) {
                m_dmBusy = false;
                setSendError(r.error.userMessage());
                return;
            }
            if (id.isEmpty()) { // the controller refused: {"detail": ...} or {"error": ...}
                m_dmBusy = false;
                setSendError(row.value(u"detail"_s).toString().isEmpty() ? row.value(u"error"_s).toString()
                                                                          : row.value(u"detail"_s).toString());
                return;
            }
            m_pendingChannel = id;
            fetchChannels(); // applyPendingOpen opens it and clears m_dmBusy
        });
}

} // namespace Taos::Messages
