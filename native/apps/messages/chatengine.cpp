// SPDX-License-Identifier: AGPL-3.0-or-later
#include "chatengine.h"

#include <QClipboard>
#include <QCryptographicHash>
#include <QDateTime>
#include <QDesktopServices>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QGuiApplication>
#include <QJsonDocument>
#include <QMimeDatabase>
#include <QSettings>
#include <QStandardPaths>
#include <QUrl>
#include <QtQml/qqml.h>
#include <algorithm>

using namespace Qt::StringLiterals;

namespace Taos::Messages {

namespace {
qint64 nowMs() { return QDateTime::currentMSecsSinceEpoch(); }
QString phaseText(const QString &phase, const QString &detail)
{
    QString t = u"thinking"_s;
    if (phase == u"tool"_s) t = u"using a tool"_s;
    else if (phase == u"reading"_s) t = u"reading"_s;
    else if (phase == u"writing"_s) t = u"writing"_s;
    else if (phase == u"searching"_s) t = u"searching"_s;
    else if (phase == u"planning"_s) t = u"planning"_s;
    if (!detail.isEmpty())
        t += u": "_s + detail;
    return t;
}
} // namespace

ChatEngine::ChatEngine(QObject *parent) : QObject(parent)
{
    m_clock.setInterval(1000);
    connect(&m_clock, &QTimer::timeout, this, &ChatEngine::tickTimers);
    m_poll.setInterval(20000);
    connect(&m_poll, &QTimer::timeout, this, [this] {
        if (m_running) {
            fetchUnread();
            fetchChannels();
            fetchArchivedChannels();
        }
    });
    m_highlightTimer.setSingleShot(true);
    m_highlightTimer.setInterval(3500);
    connect(&m_highlightTimer, &QTimer::timeout, this, &ChatEngine::clearHighlight);
    m_jumpNoticeTimer.setSingleShot(true);
    m_jumpNoticeTimer.setInterval(5000);
    connect(&m_jumpNoticeTimer, &QTimer::timeout, this, [this] {
        if (!m_pendingJumpId.isEmpty() || m_jumpNotice.isEmpty())
            return;
        m_jumpNotice.clear();
        Q_EMIT highlightedMessageChanged();
    });
    connect(this, &ChatEngine::selectedChanged, this, &ChatEngine::selectedInfoChanged);
}

ChatEngine::~ChatEngine() = default;

void ChatEngine::registerTypes()
{
    qmlRegisterType<ChatEngine>("Taos.Messages", 1, 0, "ChatEngine");
    qmlRegisterUncreatableType<ChannelModel>("Taos.Messages", 1, 0, "ChannelModel", u"owned by ChatEngine"_s);
    qmlRegisterUncreatableType<MessageModel>("Taos.Messages", 1, 0, "MessageModel", u"owned by ChatEngine"_s);
}

Taos::Client *ChatEngine::client() const
{
    return m_client ? m_client.data() : Taos::defaultClient();
}

void ChatEngine::setRunning(bool on)
{
    if (on == m_running)
        return;
    m_running = on;
    Q_EMIT runningChanged();
    on ? start() : stop();
}

void ChatEngine::setWindowActive(bool on)
{
    if (on == m_active)
        return;
    m_active = on;
    Q_EMIT windowActiveChanged();
    if (on && m_running) {
        fetchUnread();
        markRead();
        markLatestIncomingSeen();
    }
}

void ChatEngine::start()
{
    m_clock.start();
    m_poll.start();
    fetchUser();
    fetchChannels();
    fetchArchivedChannels();
    fetchUnread();
    fetchAgents();
    openStream();
}

void ChatEngine::stop()
{
    m_clock.stop();
    m_poll.stop();
    delete m_stream.data();
    m_stream.clear();
    if (!m_typing.isEmpty()) {
        m_typing.clear();
        updateTyping();
    }
    if (!m_working.isEmpty()) {
        m_working.clear();
        rebuildChannels();
    }
    if (m_live) {
        m_live = false;
        Q_EMIT liveChanged();
    }
}

void ChatEngine::fetchUser()
{
    client()->call(u"auth.me"_s)->then(this, [this](const Taos::Result &r) {
        if (!r.ok())
            return;
        const QString id = r.value.toObject().value(u"id"_s).toString();
        const bool admin = r.value.toObject().value(u"is_admin"_s).toBool();
        if (id != m_userId || admin != m_isAdmin) {
            m_userId = id;
            m_isAdmin = admin;
            m_messageModel.setCurrentUser(m_userId);
            Q_EMIT userChanged();
            // lastLine shows "You: " once the person's own id is known
            rebuildChannels();
        }
    });
}

void ChatEngine::fetchChannels()
{
    if (!m_channelsLoaded) {
        m_channelsLoading = true;
        Q_EMIT channelsChanged();
    }
    client()->call(u"chat.channels"_s)->then(this, [this, seq = m_listSeq](const Taos::Result &r) {
        m_channelsLoading = false;
        if (seq != m_listSeq)
            return; // read before the newest conversation was made: another request is on its way
        if (!r.ok()) {
            m_channelsError = r.error.userMessage();
            Q_EMIT channelsChanged();
            return;
        }
        m_channelsError.clear();
        m_channels = r.value.toArray();
        m_channelsLoaded = true;
        rebuildChannels();
        applyPendingOpen();
    });
}

void ChatEngine::fetchUnread()
{
    // the whole answer: chat.unread keeps only the counts, and the person's muted chats are in here too
    client()->http(u"GET"_s, u"/api/chat/unread"_s)->then(this, [this](const Taos::Result &r) {
        if (!r.ok()) {
            if (m_awaitUnread) {
                m_awaitUnread = false;
                fetchMessages();
            }
            return;
        }
        QHash<QString, int> u;
        const QJsonObject o = r.value.toObject().value(u"unread"_s).toObject();
        for (auto it = o.begin(); it != o.end(); ++it)
            if (it.value().toInt() > 0)
                u.insert(it.key(), it.value().toInt());
        const QHash<QString, QString> prevLevels = m_levels;
        m_levels.clear();
        const QJsonObject levels = r.value.toObject().value(u"notification_levels"_s).toObject();
        for (auto it = levels.begin(); it != levels.end(); ++it)
            m_levels.insert(it.key(), it.value().toString());
        if (m_levels != prevLevels)
            Q_EMIT notificationLevelChanged();
        m_unreadLoaded = true;
        // a conversation opened before the counts were known: they place its "New" divider
        if (m_awaitUnread) {
            m_awaitUnread = false;
            m_unreadAtOpen = std::max(m_unreadAtOpen, u.value(m_selected));
            fetchMessages();
        }
        // the open conversation is being read: it stays at zero
        if (!m_selected.isEmpty() && m_active)
            u.remove(m_selected);
        m_unread = u;
        rebuildChannels();
    });
}

void ChatEngine::fetchAgents()
{
    m_agentsFailed = false;
    client()->call(u"chat.agents"_s, {{u"include_guests"_s, true}})->then(this, [this](const Taos::Result &r) {
        if (!r.ok()) {
            m_agentsFailed = true;
            // an agent someone asked to write to is looked up in this list
            if (!m_agentsLoaded && !m_pendingAgent.isEmpty() && m_channelsLoaded)
                openFailed(tr("The agents could not be read. %1").arg(r.error.userMessage()));
            return;
        }
        m_agents.clear();
        for (const QJsonValue &v : r.value.toArray()) {
            const QJsonObject o = v.toObject();
            const QString name = o.value(u"name"_s).toString();
            m_agents.append({name, o.value(u"display_name"_s).toString(),
                             o.value(u"status"_s).toString(), o.value(u"emoji"_s).toString(),
                             o.value(u"framework"_s).toString(), o.value(u"model"_s).toString(),
                             m_agentMachines.value(name)});
        }
        m_agentsLoaded = true;
        Q_EMIT selectedInfoChanged();
        QHash<QString, QString> names;
        for (const AgentInfo &a : std::as_const(m_agents))
            names.insert(a.name, a.displayName.isEmpty() ? a.name : a.displayName);
        m_messageModel.setDisplayNames(names);
        rebuildChannels();
        if (m_channelsLoaded)
            applyPendingOpen();
    });
    fetchAgentDirectory();
    client()->call(u"chat.archived_agents"_s)->then(this, [this](const Taos::Result &r) {
        if (!r.ok())
            return;
        m_archivedKeys.clear();
        for (const QJsonValue &v : r.value.toArray()) {
            const QJsonObject o = v.toObject();
            m_archivedKeys.insert(o.value(u"archived_slug"_s).toString());
            const QJsonObject orig = o.value(u"original"_s).toObject();
            m_archivedKeys.insert(orig.value(u"name"_s).toString());
            m_archivedKeys.insert(orig.value(u"display_name"_s).toString());
        }
        m_archivedKeys.remove(QString());
        m_archivedLoaded = true;
        rebuildChannels();
    });
}

void ChatEngine::openStream()
{
    if (m_stream || !client())
        return;
    m_stream = client()->openStream(u"/ws/chat"_s, {}, this);
    connect(m_stream, &Taos::EventStream::eventReceived, this,
            [this](const QString &event, const QString &, const QJsonValue &data) {
                if (event == u"chat"_s && data.isObject())
                    onFrame(data.toObject());
            });
    connect(m_stream, &Taos::EventStream::connected, this, [this] {
        // Frames sent while the socket was down are gone: ask again.
        joinSelected();
        fetchChannels();
        fetchUnread();
        resync();
    });
    connect(m_stream, &Taos::EventStream::stateChanged, this, [this] {
        const bool live = m_stream && m_stream->state() == Taos::EventStream::Live;
        if (live != m_live) {
            m_live = live;
            if (!live) {
                markGap();
                if (!m_typing.isEmpty()) {
                    m_typing.clear();
                    updateTyping();
                }
                if (!m_working.isEmpty()) {
                    m_working.clear();
                    rebuildChannels();
                }
            }
            Q_EMIT liveChanged();
        }
    });
    m_stream->start();
}

void ChatEngine::joinSelected()
{
    QJsonArray ids;
    if (!m_selected.isEmpty())
        ids.append(m_selected);
    client()->call(u"chat.join"_s, {{u"channel_ids"_s, ids}});
}

QJsonObject ChatEngine::channelJson(const QString &id) const
{
    for (const QJsonArray &list : {m_archivedChannels, m_channels}) // the order of rebuildChannels
        for (const QJsonValue &v : list)
            if (v.toObject().value(u"id"_s).toString() == id)
                return v.toObject();
    return {};
}

QString ChatEngine::agentDisplayName(const QString &slug) const
{
    for (const AgentInfo &a : m_agents)
        if (a.name == slug)
            return a.displayName.isEmpty() ? a.name : a.displayName;
    return slug;
}

QString ChatEngine::selectedName() const
{
    const QJsonObject c = channelJson(m_selected);
    if (c.isEmpty())
        return QString();
    const QString n = c.value(u"name"_s).toString();
    return c.value(u"type"_s).toString() == u"dm"_s ? agentDisplayName(n) : n;
}
bool ChatEngine::selectedIsAgent() const
{
    return std::any_of(m_channelRows.cbegin(), m_channelRows.cend(),
                       [this](const ChannelRow &r) { return r.id == m_selected && !r.agent.isEmpty(); });
}
QString ChatEngine::selectedAgent() const
{
    for (const ChannelRow &r : m_channelRows)
        if (r.id == m_selected)
            return r.agent;
    return QString();
}
QString ChatEngine::selectedType() const { return channelJson(m_selected).value(u"type"_s).toString(); }
QString ChatEngine::selectedTopic() const
{
    const QJsonObject c = channelJson(m_selected);
    const QString t = c.value(u"topic"_s).toString();
    return t.isEmpty() ? c.value(u"description"_s).toString() : t;
}
QStringList ChatEngine::selectedMembers() const
{
    QStringList out;
    for (const QJsonValue &v : channelJson(m_selected).value(u"members"_s).toArray())
        out << v.toString();
    return out;
}

int ChatEngine::totalUnread() const
{
    int n = 0;
    for (auto it = m_unread.begin(); it != m_unread.end(); ++it)
        n += it.value();
    return n;
}

void ChatEngine::rebuildChannels()
{
    struct Row { ChannelRow r; };
    QList<ChannelRow> chans;
    const bool listsLoaded = !m_agents.isEmpty() || !m_archivedKeys.isEmpty();
    const auto addRow = [&](const QJsonObject &c, bool archived) {
        const QJsonObject settings = c.value(u"settings"_s).toObject();
        if (settings.value(u"archived"_s).toBool() != archived)
            return;
        QStringList members;
        for (const QJsonValue &m : c.value(u"members"_s).toArray())
            members << m.toString();
        ChannelRow r;
        r.id = c.value(u"id"_s).toString();
        // the two lists are asked for one after the other: a chat that moved in between is in both for a moment
        if (std::any_of(chans.cbegin(), chans.cend(), [&](const ChannelRow &other) { return other.id == r.id; }))
            return;
        r.type = c.value(u"type"_s).toString();
        const QString name = c.value(u"name"_s).toString();
        const Bucket b = bucketFor(name, members, settings.value(u"kind"_s).toString(), m_agents, m_archivedKeys,
                                   listsLoaded);
        r.section = archived ? u"Archived"_s : sectionFor(r.type, b);
        r.name = r.type == u"dm"_s && b != Bucket::NonAgent ? agentDisplayName(name) : name;
        if (r.type == u"dm"_s && b != Bucket::NonAgent)
            r.agent = name;
        // the administrator's to delete, as in the web app: not another person's, a project's or the agents' own
        r.canDelete = m_isAdmin && r.type != u"dm-remote"_s && settings.value(u"kind"_s).toString() != u"a2a"_s
                      && c.value(u"project_id"_s).toString().isEmpty();
        r.withAgent = archived && !settings.value(u"archived_agent_id"_s).toString().isEmpty();
        // presence of agent DMs and of channels bound to an agent
        const QString bound = settings.value(u"taostalk_agent"_s).toString();
        QString agent = bound;
        if (agent.isEmpty() && r.type == u"dm"_s)
            for (const QString &m : members)
                if (m != u"user"_s) { agent = m; break; }
        if (b == Bucket::Live || b == Bucket::Suspended || b == Bucket::Archived)
            r.presence = presenceFor(b == Bucket::Live ? u"running"_s : QString(),
                                     !agent.isEmpty() && m_working.contains(agent));
        else if (!bound.isEmpty() && m_working.contains(bound))
            r.presence = u"working"_s;
        for (const AgentInfo &a : m_agents)
            if (a.name == agent && !a.emoji.isEmpty()) r.emoji = a.emoji;
        r.preview = c.value(u"last_preview"_s).toString().simplified().left(120);
        r.previewAuthor = c.value(u"last_preview_author"_s).toString();
        // lastLine: "You: " for one's own previews, "Name: " in topics and groups,
        // the plain preview otherwise, empty when there is no preview.
        if (r.preview.isEmpty())
            r.lastLine = QString();
        else if (r.previewAuthor == u"user"_s || r.previewAuthor == m_userId)
            r.lastLine = u"You: "_s + r.preview;
        else if (!r.previewAuthor.isEmpty() && (r.type == u"topic"_s || r.type == u"group"_s))
            r.lastLine = agentDisplayName(r.previewAuthor) + u": "_s + r.preview;
        else
            r.lastLine = r.preview;
        r.lastAt = c.value(u"last_message_at"_s).toDouble();
        if (r.lastAt <= 0)
            r.lastAt = c.value(u"created_at"_s).toDouble();
        r.unread = r.id == m_selected && m_active ? 0 : m_unread.value(r.id);
        r.muted = m_levels.value(r.id) == u"muted"_s;
        chans.append(r);
    };
    for (const QJsonValue &v : std::as_const(m_archivedChannels))
        addRow(v.toObject(), true);
    for (const QJsonValue &v : std::as_const(m_channels))
        addRow(v.toObject(), false);
    std::stable_sort(chans.begin(), chans.end(), [](const ChannelRow &a, const ChannelRow &b) {
        const int sa = sectionOrder(a.section), sb = sectionOrder(b.section);
        if (sa != sb)
            return sa < sb;
        if (a.lastAt != b.lastAt)
            return a.lastAt > b.lastAt;
        return a.name.localeAwareCompare(b.name) < 0;
    });
    m_channelRows = chans;
    m_sectionById.clear();
    for (const ChannelRow &c : std::as_const(chans))
        m_sectionById.insert(c.id, c.section);
    QList<ChannelRow> rows;
    QString cur;
    if (m_filter.isEmpty()) {
        int headerAt = -1;
        for (const ChannelRow &c : std::as_const(chans)) {
            if (c.section != cur) {
                cur = c.section;
                ChannelRow h;
                h.header = true;
                h.section = h.name = cur;
                h.collapsed = m_collapsed.contains(cur);
                rows.append(h);
                headerAt = int(rows.size()) - 1;
            }
            rows[headerAt].count++;
            rows[headerAt].unread += c.unread;
            // collapsed: only unread or the open channel stay (index.tsx:1734)
            if (m_collapsed.contains(cur) && c.unread == 0 && c.id != m_selected)
                continue;
            rows.append(c);
        }
    } else {
        // a filter lists only matching channels: no section heads, closed sections included (a deleted chat is not
        // listed: without its head it would look like any other)
        const QString q = m_filter.toLower();
        for (const ChannelRow &c : std::as_const(chans))
            if (c.section != u"Archived"_s && c.name.toLower().contains(q))
                rows.append(c);
    }
    if (!cur.isEmpty() || m_channels.isEmpty()) {
        // "Channels" is always listed in the web app, even when empty (index.tsx:2265)
    }
    m_channelModel.setRows(rows);
    Q_EMIT channelsChanged();
    const QStringList info = QStringList{selectedName(), selectedSection(), selectedType(), selectedTopic(),
                                         selectedIsAgent() ? u"agent"_s : QString()} + selectedMembers();
    if (info != m_selectedInfo) {
        m_selectedInfo = info;
        Q_EMIT selectedInfoChanged();
    }
}

void ChatEngine::toggleSection(const QString &section)
{
    if (!m_collapsed.remove(section))
        m_collapsed.insert(section);
    rebuildChannels();
    writeState();
}

void ChatEngine::applyPendingOpen()
{
    if (!m_pendingChannel.isEmpty()) {
        const QString id = m_pendingChannel;
        m_pendingChannel.clear();
        openChannel(id); // not in the list: the controller decides what it answers
    }
    if (!m_pendingAgent.isEmpty()) {
        const QString a = m_pendingAgent;
        m_pendingAgent.clear();
        openAgent(a);
    }
    if (!m_pendingDm.isEmpty()) {
        const QString a = m_pendingDm;
        m_pendingDm.clear();
        startDm(a);
    }
}

// The agent's conversation; a first one is started when there is none yet.
void ChatEngine::openAgent(const QString &name)
{
    m_pendingAgent.clear(); // the newest wish counts
    if (!m_channelsLoaded) {
        m_pendingAgent = name;
        return;
    }
    if (const QString id = agentDm(name); !id.isEmpty()) {
        openChannel(id);
        return;
    }
    const auto known = [this, &name] {
        return std::any_of(m_agents.cbegin(), m_agents.cend(), [&](const AgentInfo &a) { return a.name == name; });
    };
    if (known()) {
        startDm(name);
        return;
    }
    if (!m_agentsLoaded) {
        m_pendingAgent = name; // fetchAgents() goes on with it
        if (m_agentsFailed)
            fetchAgents();
        return;
    }
    openFailed(tr("%1 cannot chat in taOS yet.").arg(name));
}

// Said in the list when no conversation is open, in the conversation otherwise.
void ChatEngine::openFailed(const QString &why)
{
    m_pendingAgent.clear();
    m_messagesError = why;
    Q_EMIT messagesStateChanged();
}

void ChatEngine::applyArguments(const QStringList &args)
{
    QString targetMsg;
    QString targetChannel;
    QString targetAgent;
    for (int i = 0; i < args.size(); ++i) {
        const QString &a = args[i];
        auto val = [&](const QString &flag) -> QString {
            if (a == flag && i + 1 < args.size())
                return args[i + 1];
            if (a.startsWith(flag + u"="_s))
                return a.mid(flag.size() + 1);
            return QString();
        };
        if (const QString c = val(u"--channel"_s); !c.isEmpty())
            targetChannel = c;
        else if (const QString n = val(u"--agent"_s); !n.isEmpty())
            targetAgent = n;
        else if (const QString m = val(u"--message"_s); !m.isEmpty())
            targetMsg = m;
    }
    if (!targetMsg.isEmpty()) {
        m_pendingJumpId = targetMsg;
        m_pendingJumpChannel = targetChannel; // empty for --agent or current channel, bound on open
        m_jumpNotice.clear();
        Q_EMIT highlightedMessageChanged();
    }
    if (!targetChannel.isEmpty()) {
        if (m_channelsLoaded)
            openChannel(targetChannel);
        else
            m_pendingChannel = targetChannel;
    } else if (!targetAgent.isEmpty()) {
        openAgent(targetAgent);
    } else if (!targetMsg.isEmpty() && m_pageShown) {
        m_pendingJumpChannel = m_selected;
        resolvePendingJump();
    }
}

void ChatEngine::openChannel(const QString &id)
{
    if (id.isEmpty())
        return;
    if (id == m_selected && m_messageModel.count() > 0) {
        Q_EMIT selectedBumped();
        if (!m_pendingJumpId.isEmpty() && (m_pendingJumpChannel.isEmpty() || m_pendingJumpChannel == id))
            resolvePendingJump();
        return;
    }
    if (!m_selected.isEmpty())
        m_drafts.insert(m_selected, m_drafts.value(m_selected)); // kept as set by the composer
    m_selected = id;
    ++m_openSeq;
    m_unreadAtOpen = m_unread.value(id);
    m_pageShown = false;
    clearPendingAttachments();
    setAttachmentNotice(QString());
    cancelReply();
    cancelEdit();
    setMessageActionError(QString());
    const bool keepJump = !m_pendingJumpId.isEmpty()
                          && (m_pendingJumpChannel.isEmpty() || m_pendingJumpChannel == id);
    resetSearchState(keepJump);
    if (keepJump)
        m_pendingJumpChannel = id;
    m_messageModel.clear();
    m_typing.clear();
    m_hasOlder = false;
    m_loadingOlder = false; // the reply for the conversation left behind is dropped
    m_messagesError.clear();
    m_watchAgent.clear();
    updateTyping();
    updateStall();
    setSendError(QString());
    Q_EMIT selectedChanged();
    joinSelected();
    m_awaitUnread = !m_unreadLoaded;
    m_messagesLoading = true;
    if (m_awaitUnread)
        fetchUnread();
    else
        fetchMessages();
    fetchPins(id);
    m_channelPins.clear();
    m_pinsLoading = false;
    m_pinsError.clear();
    Q_EMIT channelPinsChanged();
    Q_EMIT notificationLevelChanged();
    rebuildChannels();
}

void ChatEngine::refresh()
{
    fetchChannels();
    fetchArchivedChannels();
    fetchUnread();
    fetchAgents();
    if (!m_selected.isEmpty())
        reloadMessages();
}

void ChatEngine::markRead()
{
    if (m_selected.isEmpty() || !m_active)
        return;
    const bool had = m_unread.remove(m_selected) > 0;
    client()->call(u"chat.mark_read"_s, {{u"channel_id"_s, m_selected}});
    if (had)
        rebuildChannels();
}

void ChatEngine::setDraft(const QString &channelId, const QString &text)
{
    if (channelId.isEmpty())
        return;
    if (text.isEmpty())
        m_drafts.remove(channelId);
    else
        m_drafts.insert(channelId, text);
}

void ChatEngine::noteTyping()
{
    const qint64 t = nowMs();
    if (m_selected.isEmpty() || t - m_lastTypingSent < 3000)
        return;
    m_lastTypingSent = t;
    client()->call(u"chat.typing"_s, {{u"channel_id"_s, m_selected}, {u"author_id"_s, u"user"_s}});
}

void ChatEngine::setSendError(const QString &e)
{
    if (e == m_sendError)
        return;
    m_sendError = e;
    Q_EMIT sendErrorChanged();
}
void ChatEngine::clearSendError() { setSendError(QString()); }

bool ChatEngine::uploading() const
{
    for (const QVariant &v : m_pendingAttachments)
        if (v.toMap().value(u"uploading"_s).toBool())
            return true;
    return false;
}

bool ChatEngine::hasReadyAttachments() const
{
    for (const QVariant &v : m_pendingAttachments) {
        const QVariantMap m = v.toMap();
        if (!m.value(u"uploading"_s).toBool() && m.value(u"error"_s).toString().isEmpty()
            && !m.value(u"url"_s).toString().isEmpty())
            return true;
    }
    return false;
}

bool ChatEngine::hasFailedAttachments() const
{
    for (const QVariant &v : m_pendingAttachments)
        if (!v.toMap().value(u"error"_s).toString().isEmpty())
            return true;
    return false;
}

bool ChatEngine::isSafeAttachmentUrl(const QString &apiUrl)
{
    static constexpr QLatin1StringView kPrefix("/api/chat/files/");
    if (!apiUrl.startsWith(kPrefix))
        return false;
    const QString name = apiUrl.mid(kPrefix.size());
    if (name.isEmpty() || name == u"."_s || name == u".."_s || name.contains(u".."_s))
        return false;
    for (const QChar ch : name) {
        if (ch == u'/' || ch == u'\\' || ch == u'?' || ch == u'#' || ch == u'%' || ch.unicode() < 0x20)
            return false;
    }
    return true;
}

bool ChatEngine::isSafeDirectOpen(const QString &localFilePath, const QString &filename)
{
    const QFileInfo fi(localFilePath);
    if (!fi.exists() || !fi.isFile())
        return false;
    auto groupFor = [](const QString &ext) -> QString {
        static const QSet<QString> kImgExt{u"png"_s, u"jpg"_s, u"jpeg"_s, u"gif"_s, u"webp"_s};
        static const QSet<QString> kTxtExt{u"txt"_s, u"log"_s, u"md"_s, u"csv"_s, u"json"_s};
        static const QSet<QString> kAudExt{u"mp3"_s, u"wav"_s, u"ogg"_s, u"opus"_s, u"m4a"_s, u"flac"_s};
        static const QSet<QString> kVidExt{u"mp4"_s, u"webm"_s, u"mkv"_s};
        if (kImgExt.contains(ext)) return u"image"_s;
        if (ext == u"pdf"_s) return u"pdf"_s;
        if (kTxtExt.contains(ext)) return u"text"_s;
        if (kAudExt.contains(ext)) return u"audio"_s;
        if (kVidExt.contains(ext)) return u"video"_s;
        return {};
    };
    const QString claimGroup = groupFor(QFileInfo(filename).suffix().toLower());
    const QString realGroup = groupFor(fi.suffix().toLower());
    if (claimGroup.isEmpty() || claimGroup != realGroup)
        return false;

    static const QMimeDatabase mimeDb;
    const QString mime = mimeDb.mimeTypeForFile(localFilePath, QMimeDatabase::MatchContent).name().toLower();
    static const QSet<QString> kUnsafeTxtMime{
        u"text/html"_s, u"text/x-shellscript"_s, u"text/x-python"_s, u"application/x-shellscript"_s,
        u"application/x-desktop"_s, u"application/x-executable"_s, u"application/x-sharedlib"_s,
    };

    if (realGroup == u"image"_s)
        return mime.startsWith(u"image/"_s) && mime != u"image/svg+xml"_s;
    if (realGroup == u"pdf"_s)
        return mime == u"application/pdf"_s;
    if (realGroup == u"text"_s)
        return !kUnsafeTxtMime.contains(mime) && (mime.startsWith(u"text/"_s) || mime == u"application/json"_s);
    if (realGroup == u"audio"_s)
        return mime.startsWith(u"audio/"_s);
    if (realGroup == u"video"_s)
        return mime.startsWith(u"video/"_s);
    return false;
}

void ChatEngine::setAttachmentNotice(const QString &msg)
{
    if (m_attachmentNotice == msg)
        return;
    m_attachmentNotice = msg;
    Q_EMIT attachmentNoticeChanged();
}

void ChatEngine::startPendingUpload(const QString &pendingId, const QString &absPath, const QString &channel, int seq)
{
    client()->call(u"chat.upload"_s, {{u"path"_s, absPath}, {u"channel_id"_s, channel}})
        ->then(this, [this, seq, pendingId, absPath](const Taos::Result &r) {
            if (seq != m_openSeq)
                return;
            int idx = -1;
            for (int i = 0; i < m_pendingAttachments.size(); ++i) {
                if (m_pendingAttachments[i].toMap().value(u"pendingId"_s).toString() == pendingId) {
                    idx = i;
                    break;
                }
            }
            if (idx < 0)
                return;
            QVariantMap m = m_pendingAttachments[idx].toMap();
            m.insert(u"uploading"_s, false);
            if (!r.ok()) {
                const QString err = r.error.userMessage();
                m.insert(u"error"_s, err);
                m_pendingAttachments[idx] = m;
                setSendError(err);
                Q_EMIT pendingAttachmentsChanged();
                return;
            }
            const QJsonObject o = r.value.toObject();
            const QString url = o.value(u"url"_s).toString();
            const QString ct = o.value(u"content_type"_s).toString(o.value(u"mime_type"_s).toString());
            const QString fn = o.value(u"filename"_s).toString(m.value(u"filename"_s).toString());
            m.insert(u"id"_s, o.value(u"id"_s).toString());
            m.insert(u"filename"_s, fn);
            m.insert(u"contentType"_s, ct);
            m.insert(u"size"_s, o.value(u"size"_s).toInteger(m.value(u"size"_s).toLongLong()));
            m.insert(u"url"_s, url);
            m.insert(u"isImage"_s, ct.startsWith(u"image/"_s) || m.value(u"isImage"_s).toBool());
            m.insert(u"error"_s, QString());
            m_pendingAttachments[idx] = m;
            if (isSafeAttachmentUrl(url)) {
                m_attachmentCache.insert(url, absPath);
                ++m_attachmentCacheVersion;
                Q_EMIT attachmentCacheChanged();
            }
            Q_EMIT pendingAttachmentsChanged();
        });
}

void ChatEngine::attachFiles(const QVariantList &urlsOrPaths)
{
    if (m_selected.isEmpty() || !client())
        return;
    const int seq = m_openSeq;
    const QString channel = m_selected;
    for (const QVariant &item : urlsOrPaths) {
        QString localPath;
        if (item.metaType().id() == QMetaType::QUrl) {
            const QUrl u = item.toUrl();
            localPath = u.isLocalFile() ? u.toLocalFile() : u.toString();
        } else {
            const QString s = item.toString().trimmed();
            if (s.startsWith(u"file://"_s))
                localPath = QUrl(s).toLocalFile();
            else
                localPath = s;
        }
        if (localPath.isEmpty())
            continue;
        if (m_pendingAttachments.size() >= 10) {
            setSendError(tr("At most 10 attachments per message."));
            break;
        }
        const QFileInfo fi(localPath);
        if (!fi.exists() || !fi.isFile()) {
            setSendError(tr("File not found: %1").arg(fi.fileName().isEmpty() ? localPath : fi.fileName()));
            continue;
        }
        constexpr qint64 kMaxAttachmentBytes = 100LL * 1024 * 1024;
        if (fi.size() > kMaxAttachmentBytes) {
            setSendError(tr("%1 is larger than the 100 MB limit.").arg(fi.fileName()));
            continue;
        }
        const QString pendingId = u"att-%1"_s.arg(++m_attachSeq);
        const QString lower = fi.fileName().toLower();
        const bool isImg = lower.endsWith(u".png"_s) || lower.endsWith(u".jpg"_s) || lower.endsWith(u".jpeg"_s)
            || lower.endsWith(u".gif"_s) || lower.endsWith(u".webp"_s);
        QVariantMap entry{
            {u"pendingId"_s, pendingId},
            {u"id"_s, QString()},
            {u"filename"_s, fi.fileName()},
            {u"contentType"_s, QString()},
            {u"size"_s, fi.size()},
            {u"url"_s, QString()},
            {u"isImage"_s, isImg},
            {u"localPath"_s, fi.absoluteFilePath()},
            {u"uploading"_s, true},
            {u"error"_s, QString()},
        };
        m_pendingAttachments.append(entry);
        Q_EMIT pendingAttachmentsChanged();
        startPendingUpload(pendingId, fi.absoluteFilePath(), channel, seq);
    }
}

void ChatEngine::retryPendingAttachment(int index)
{
    if (index < 0 || index >= m_pendingAttachments.size() || m_selected.isEmpty() || !client())
        return;
    QVariantMap m = m_pendingAttachments[index].toMap();
    const QString absPath = m.value(u"localPath"_s).toString();
    const QString pendingId = m.value(u"pendingId"_s).toString();
    if (absPath.isEmpty() || pendingId.isEmpty())
        return;
    m.insert(u"uploading"_s, true);
    m.insert(u"error"_s, QString());
    m_pendingAttachments[index] = m;
    setSendError(QString());
    Q_EMIT pendingAttachmentsChanged();
    startPendingUpload(pendingId, absPath, m_selected, m_openSeq);
}

void ChatEngine::removePendingAttachment(int index)
{
    if (index < 0 || index >= m_pendingAttachments.size())
        return;
    m_pendingAttachments.removeAt(index);
    Q_EMIT pendingAttachmentsChanged();
}

void ChatEngine::clearPendingAttachments()
{
    if (m_pendingAttachments.isEmpty())
        return;
    m_pendingAttachments.clear();
    Q_EMIT pendingAttachmentsChanged();
}

void ChatEngine::openOrSaveDownloaded(const QString &localPath, const QString &filename)
{
    if (isSafeDirectOpen(localPath, filename)) {
        QDesktopServices::openUrl(QUrl::fromLocalFile(localPath));
        return;
    }
    const QString baseDir = !m_downloadsDirOverride.isEmpty()
        ? m_downloadsDirOverride
        : QStandardPaths::writableLocation(QStandardPaths::DownloadLocation);
    if (baseDir.isEmpty()) {
        setSendError(tr("This file cannot be opened."));
        return;
    }
    QDir dir(baseDir);
    if (!dir.exists() && !dir.mkpath(u"."_s)) {
        setSendError(tr("This file cannot be opened."));
        return;
    }
    QString leaf = QFileInfo(filename).fileName();
    leaf.replace(u'/', u'_');
    leaf.replace(u'\\', u'_');
    if (leaf.isEmpty() || leaf == u"."_s || leaf == u".."_s)
        leaf = u"attachment"_s;
    QString dest = dir.filePath(leaf);
    if (QFileInfo::exists(dest)) {
        const QString stem = QFileInfo(leaf).completeBaseName();
        const QString suf = QFileInfo(leaf).suffix();
        QString found;
        for (int n = 1; n < 1000; ++n) {
            const QString cand = suf.isEmpty()
                ? dir.filePath(u"%1-%2"_s.arg(stem).arg(n))
                : dir.filePath(u"%1-%2.%3"_s.arg(stem).arg(n).arg(suf));
            if (!QFileInfo::exists(cand)) {
                found = cand;
                break;
            }
        }
        if (found.isEmpty()) {
            setSendError(tr("Could not save %1 to Downloads.").arg(leaf));
            return;
        }
        dest = found;
    }
    if (!QFile::copy(localPath, dest)) {
        setSendError(tr("Could not save %1 to Downloads.").arg(leaf));
        return;
    }
    QFile::setPermissions(dest, QFileDevice::ReadOwner | QFileDevice::WriteOwner
        | QFileDevice::ReadGroup | QFileDevice::ReadOther);
    setAttachmentNotice(tr("Saved %1 to Downloads.").arg(QFileInfo(dest).fileName()));
}

QString ChatEngine::attachmentFileUrl(const QString &apiUrl)
{
    if (!isSafeAttachmentUrl(apiUrl))
        return {};
    const auto it = m_attachmentCache.constFind(apiUrl);
    if (it != m_attachmentCache.constEnd() && QFileInfo::exists(it.value()))
        return QUrl::fromLocalFile(it.value()).toString();
    if (!m_attachmentInFlight.contains(apiUrl) && client() && m_attachmentCacheDir.isValid()) {
        m_attachmentInFlight.insert(apiUrl);
        const QString hash = QString::fromLatin1(
            QCryptographicHash::hash(apiUrl.toUtf8(), QCryptographicHash::Sha256).toHex().left(16));
        const QString leaf = QFileInfo(QUrl(apiUrl).path()).fileName();
        const QString safeLeaf = leaf.isEmpty() ? u"file"_s : leaf;
        const QString dest = m_attachmentCacheDir.filePath(hash + u"_"_s + safeLeaf);
        client()->call(u"http.download"_s, {{u"path"_s, apiUrl}, {u"dest"_s, dest}, {u"overwrite"_s, true}})
            ->then(this, [this, apiUrl, dest](const Taos::Result &r) {
                m_attachmentInFlight.remove(apiUrl);
                if (!r.ok()) {
                    m_openOnReady.remove(apiUrl);
                    return;
                }
                m_attachmentCache.insert(apiUrl, dest);
                ++m_attachmentCacheVersion;
                Q_EMIT attachmentCacheChanged();
                if (m_openOnReady.contains(apiUrl)) {
                    const QString fn = m_openOnReady.take(apiUrl);
                    openOrSaveDownloaded(dest, fn);
                }
            });
    }
    return {};
}

void ChatEngine::openAttachment(const QString &apiUrl, const QString &filename)
{
    if (!isSafeAttachmentUrl(apiUrl)) {
        setSendError(tr("This file cannot be opened."));
        return;
    }
    const auto it = m_attachmentCache.constFind(apiUrl);
    if (it != m_attachmentCache.constEnd() && QFileInfo::exists(it.value())) {
        openOrSaveDownloaded(it.value(), filename);
        return;
    }
    m_openOnReady.insert(apiUrl, filename);
    attachmentFileUrl(apiUrl);
}

void ChatEngine::requestLightbox(const QString &apiUrl, const QString &filename, const QString &localPath)
{
    if (localPath.isEmpty() && !isSafeAttachmentUrl(apiUrl)) {
        setSendError(tr("This file cannot be opened."));
        return;
    }
    Q_EMIT lightboxRequested(apiUrl, filename, localPath);
}

void ChatEngine::send(const QString &text)
{
    const QString t = text.trimmed();
    if (m_selected.isEmpty() || uploading() || hasFailedAttachments())
        return;
    QJsonArray wireAtts;
    QJsonArray localAtts;
    for (const QVariant &v : std::as_const(m_pendingAttachments)) {
        const QVariantMap m = v.toMap();
        if (m.value(u"uploading"_s).toBool() || !m.value(u"error"_s).toString().isEmpty()
            || m.value(u"url"_s).toString().isEmpty())
            continue;
        QJsonObject wire{
            {u"id"_s, m.value(u"id"_s).toString()},
            {u"filename"_s, m.value(u"filename"_s).toString()},
            {u"content_type"_s, m.value(u"contentType"_s).toString()},
            {u"size"_s, m.value(u"size"_s).toLongLong()},
            {u"url"_s, m.value(u"url"_s).toString()},
        };
        wireAtts.append(wire);
        QJsonObject loc = wire;
        loc.insert(u"local_path"_s, m.value(u"localPath"_s).toString());
        localAtts.append(loc);
    }
    if (t.isEmpty() && wireAtts.isEmpty())
        return;
    const QString replyThread = m_replyToId;
    cancelReply();
    clearPendingAttachments();
    setAttachmentNotice(QString());
    const QString local = u"local-%1"_s.arg(++m_localSeq);
    Msg m;
    m.localId = local;
    m.channelId = m_selected;
    m.authorId = m_userId.isEmpty() ? u"user"_s : m_userId;
    m.authorType = u"user"_s;
    m.content = t;
    m.state = u"sending"_s;
    m.createdAt = double(nowMs()) / 1000.0;
    m.own = true;
    m.threadId = replyThread;
    m.attachments = localAtts.isEmpty() ? QJsonValue() : QJsonValue(localAtts);
    m.parts = MessageModel::partsFor(t, {}, m.attachments, true);
    m.isLong = isLongText(t);
    m_messageModel.add(m);
    setSendError(QString());
    // Arm the stall watch: an agent DM, or an @mentioned agent (index.tsx:1794).
    QStringList names;
    for (const AgentInfo &a : std::as_const(m_agents))
        names << a.name;
    const QString agent = pickWatchAgent(selectedType(), selectedMembers(), t, names);
    if (!agent.isEmpty()) {
        m_watchAgent = agent;
        m_watchChannel = m_selected;
        m_watchStream.clear();
        m_watchActivity = nowMs();
    }
    Q_EMIT messageAppended(true);
    sendLocal(local, t, wireAtts, replyThread);
}

void ChatEngine::sendLocal(const QString &localId, const QString &text, const QJsonArray &attachments, const QString &threadId)
{
    const int seq = m_openSeq;
    const QString channel = m_selected;
    QJsonObject args{{u"channel_id"_s, channel}, {u"content"_s, text}};
    if (!attachments.isEmpty())
        args.insert(u"attachments"_s, attachments);
    if (!threadId.isEmpty())
        args.insert(u"thread_id"_s, threadId);
    client()->call(u"chat.send"_s, args)
        ->then(this, [this, seq, localId](const Taos::Result &r) {
            if (seq != m_openSeq)
                return;
            if (!r.ok()) {
                m_messageModel.setFailed(localId, r.error.userMessage());
                setSendError(r.error.userMessage());
                return;
            }
            const QJsonObject o = r.value.toObject();
            if (o.contains(u"handled"_s)) { // /help: the server broadcasts its own message
                const int row = m_messageModel.indexOfLocal(localId);
                m_messageModel.removeAt(row);
                const QJsonObject sys = o.value(u"system_message"_s).toObject();
                if (!sys.isEmpty())
                    m_messageModel.add(MessageModel::fromJson(sys, m_userId));
                noteArrival(sys.value(u"id"_s).toString());
                return;
            }
            Msg stored = MessageModel::fromJson(o.value(u"message"_s).toObject(), m_userId);
            stored.receipt = u"sent"_s;
            m_messageModel.replaceLocal(localId, stored);
            m_messageModel.setReceipt(stored.id, u"sent"_s);
            noteArrival(stored.id);
            // the conversation list's preview
            fetchChannels();
        });
}

void ChatEngine::retry(const QString &localId)
{
    const int row = m_messageModel.indexOfLocal(localId);
    if (row < 0)
        return;
    const QString text = m_messageModel.msgs()[row].content;
    const QString threadId = m_messageModel.msgs()[row].threadId;
    QJsonArray wireAtts;
    const QJsonValue av = m_messageModel.msgs()[row].attachments;
    if (av.isArray()) {
        for (const QJsonValue &v : av.toArray()) {
            QJsonObject o = v.toObject();
            o.remove(u"local_path"_s);
            wireAtts.append(o);
        }
    }
    m_messageModel.setSending(localId);
    setSendError(QString());
    sendLocal(localId, text, wireAtts, threadId);
}

void ChatEngine::discard(const QString &localId)
{
    m_messageModel.removeAt(m_messageModel.indexOfLocal(localId));
    setSendError(QString());
}

void ChatEngine::onFrame(const QJsonObject &f)
{
    const QString type = f.value(u"type"_s).toString();
    noteChange(f);
    if (type == u"message"_s) {
        const QString ch = f.value(u"channel_id"_s).toString();
        Msg m = MessageModel::fromJson(f, m_userId);
        if (ch != m_selected && !m.own)
            m_unread[ch] += 1;
        // the list's preview line and place, also for the open conversation
        for (int i = 0; i < m_channels.size(); ++i) {
            QJsonObject c = m_channels[i].toObject();
            if (c.value(u"id"_s).toString() == ch) {
                c.insert(u"last_preview"_s, m.content);
                c.insert(u"last_preview_author"_s, m.authorId);
                c.insert(u"last_message_at"_s, m.createdAt);
                m_channels[i] = c;
            }
        }
        rebuildChannels();
        if (ch != m_selected)
            return;
        // our own optimistic row for the same text: the POST result will merge it, drop duplicates by id
        const int row = m_messageModel.add(m);
        noteArrival(m.id);
        if (row >= 0) {
            if (m.own && !m.id.isEmpty())
                m_messageModel.setReceipt(m.id, u"sent"_s);
            Q_EMIT messageAppended(m.own);
            if (!m.own) {
                Q_EMIT incomingMessage(agentDisplayName(m.authorId), m.content.left(300));
                if (m_pageShown) { // else the page marks it, and a re-asked count still includes it
                    markRead();
                    markLatestIncomingSeen();
                }
                if (m.authorType == u"agent"_s) {
                    if (m_typing.remove(u"a:"_s + m.authorId) > 0)
                        updateTyping();
                    if (m_working.remove(m.authorId))
                        rebuildChannels();
                }
            }
        }
        // the waited-on agent's reply is activity (index.tsx:1257)
        if (!m_watchAgent.isEmpty() && ch == m_watchChannel && m.authorId == m_watchAgent) {
            m_watchActivity = nowMs();
            m_watchStream = m.id;
            updateStall();
        }
        return;
    }
    if (type == u"message_delta"_s) {
        const QString id = f.value(u"message_id"_s).toString();
        m_messageModel.appendDelta(id, f.value(u"delta"_s).toString());
        if (!m_watchStream.isEmpty() && id == m_watchStream) {
            m_watchActivity = nowMs();
            updateStall();
        }
        return;
    }
    if (type == u"message_state"_s) {
        const QString id = f.value(u"message_id"_s).toString();
        const QString st = f.value(u"state"_s).toString();
        m_messageModel.setState(id, st);
        if ((st == u"complete"_s || st == u"error"_s) && (m_watchStream.isEmpty() || id == m_watchStream)) {
            m_watchAgent.clear();
            updateStall();
        }
        return;
    }
    if (type == u"typing"_s) {
        const qint64 now = nowMs();
        if (f.value(u"kind"_s).toString() == u"human"_s) {
            const QString slug = f.value(u"slug"_s).toString();
            if (!slug.isEmpty() && slug != m_userId && slug != u"user"_s)
                m_typing.insert(u"h:"_s + slug, {QString(), QString(), now, now + 3500, false});
        } else if (f.value(u"user_type"_s).toString() == u"agent"_s) {
            const QString slug = f.value(u"user_id"_s).toString();
            const qint64 started = m_typing.contains(u"a:"_s + slug) ? m_typing.value(u"a:"_s + slug).startedMs : now;
            m_typing.insert(u"a:"_s + slug, {QString(), QString(), started, now + 5000, true});
        }
        updateTyping();
        return;
    }
    if (type == u"thinking"_s) {
        const QString slug = f.value(u"slug"_s).toString();
        const qint64 now = nowMs();
        if (slug == m_watchAgent) {
            m_watchActivity = now;
            updateStall();
        }
        if (f.value(u"state"_s).toString() == u"start"_s) {
            const QString phase = f.value(u"phase"_s).toString();
            const QString key = u"a:"_s + slug;
            const qint64 started = m_typing.contains(key) && m_typing.value(key).startedMs > 0
                ? m_typing.value(key).startedMs : now;
            m_typing.insert(key, {phase, f.value(u"detail"_s).toString(), started, 0, true});
            if (!m_working.contains(slug)) {
                m_working.insert(slug);
                rebuildChannels();
            }
        } else {
            m_typing.remove(u"a:"_s + slug);
            if (m_working.remove(slug))
                rebuildChannels();
        }
        updateTyping();
        return;
    }
    if (type == u"receipt"_s) {
        handleReceiptFrame(f);
        return;
    }
    if (type == u"reaction_update"_s) {
        m_messageModel.setReactions(f.value(u"message_id"_s).toString(), f.value(u"reactions"_s));
    } else if (type == u"reaction_added"_s) {
        m_messageModel.applyReactionDelta(
            f.value(u"message_id"_s).toString(),
            f.value(u"emoji"_s).toString(),
            f.value(u"author_id"_s).toString(),
            true);
    } else if (type == u"reaction_removed"_s) {
        m_messageModel.applyReactionDelta(
            f.value(u"message_id"_s).toString(),
            f.value(u"emoji"_s).toString(),
            f.value(u"author_id"_s).toString(),
            false);
    } else if (type == u"pin"_s) {
        if (f.value(u"channel_id"_s).toString() == m_selected)
            m_messageModel.setPinned(f.value(u"message_id"_s).toString(), true);
    } else if (type == u"unpin"_s) {
        if (f.value(u"channel_id"_s).toString() == m_selected)
            m_messageModel.setPinned(f.value(u"message_id"_s).toString(), false);
    } else if (type == u"message_edit"_s) {
        m_messageModel.applyEdit(f.value(u"message_id"_s).toString(), f);
    } else if (type == u"message_delete"_s) {
        m_messageModel.markDeleted(f.value(u"message_id"_s).toString(), f.value(u"deleted_at"_s).toDouble());
    } else if (type == u"error"_s) {
        if (f.value(u"channel_id"_s).toString() == m_selected)
            setSendError(f.value(u"error"_s).toString());
    }
}

void ChatEngine::tickTimers()
{
    const qint64 t = nowMs();
    bool changed = false;
    for (auto it = m_typing.begin(); it != m_typing.end();) {
        if (it->until > 0 && it->until < t) {
            it = m_typing.erase(it);
            changed = true;
        } else {
            ++it;
        }
    }
    if (changed)
        updateTyping();
    if (!m_watchAgent.isEmpty())
        updateStall();
}

void ChatEngine::updateTyping()
{
    QStringList humans, agents;
    QVariantList workingList;
    for (auto it = m_typing.begin(); it != m_typing.end(); ++it) {
        const QString slug = it.key().mid(2);
        if (it->agent) {
            const QString display = agentDisplayName(slug);
            const QString phase = it->phase.isEmpty() && it->detail.isEmpty() ? u"typing"_s : phaseText(it->phase, it->detail);
            agents << u"%1 is %2\u2026"_s.arg(display, phase);
            const QString wPhase = (it->phase.isEmpty() && it->detail.isEmpty())
                ? u"typing"_s
                : (it->phase.isEmpty() ? u"thinking"_s : it->phase);
            workingList << QVariantMap{
                {u"slug"_s, slug},
                {u"name"_s, display},
                {u"phase"_s, wPhase},
                {u"detail"_s, it->detail},
                {u"startedMs"_s, it->startedMs > 0 ? it->startedMs : nowMs()},
            };
        } else {
            humans << slug;
        }
    }
    humans.sort();
    agents.sort();
    std::sort(workingList.begin(), workingList.end(), [](const QVariant &a, const QVariant &b) {
        return a.toMap().value(u"name"_s).toString() < b.toMap().value(u"name"_s).toString();
    });
    QString people;
    if (humans.size() == 1) people = humans[0] + u" is typing\u2026"_s;
    else if (humans.size() == 2) people = humans[0] + u" and "_s + humans[1] + u" are typing\u2026"_s;
    else if (humans.size() > 2) people = u"%1 and %2 others are typing\u2026"_s.arg(humans[0]).arg(humans.size() - 1);
    QString text = people;
    for (const QString &a : std::as_const(agents))
        text += (text.isEmpty() ? QString() : u"\n"_s) + a;
    if (text != m_typingText || people != m_peopleTypingText || workingList != m_workingAgents) {
        m_typingText = text;
        m_peopleTypingText = people;
        m_workingAgents = workingList;
        Q_EMIT typingChanged();
    }
}

void ChatEngine::updateStall()
{
    QString text;
    bool stalled = false;
    if (!m_watchAgent.isEmpty() && m_watchChannel == m_selected) {
        const qint64 el = nowMs() - m_watchActivity;
        if (el >= kStallHintMs) {
            stalled = el >= kStallWarnMs;
            text = stalled ? u"@%1 may be stalled (%2 s without a sign of life). Try again or check the agent."_s
                                 .arg(m_watchAgent).arg(el / 1000)
                           : u"@%1 is taking longer than usual (%2 s)."_s.arg(m_watchAgent).arg(el / 1000);
        }
    }
    if (text != m_stallText || stalled != m_stalled) {
        m_stallText = text;
        m_stalled = stalled;
        Q_EMIT stallChanged();
    }
}

QStringList ChatEngine::mentionCandidates(const QString &text, int cursor) const
{
    const MentionAt m = mentionAt(text, cursor);
    if (m.atIndex < 0)
        return {};
    return Taos::Messages::mentionCandidates(selectedMembers(), m.partial);
}

int ChatEngine::mentionAtIndex(const QString &text, int cursor) const
{
    return mentionAt(text, cursor).atIndex;
}

QString ChatEngine::insertMention(const QString &text, int cursor, const QString &slug) const
{
    const MentionAt m = mentionAt(text, cursor);
    if (m.atIndex < 0)
        return text;
    return text.left(m.atIndex) + u"@"_s + slug + u" "_s + text.mid(cursor);
}

QVariantList ChatEngine::searchChannels(const QString &query) const
{
    const QString q = query.trimmed().toLower();
    QVariantList out;
    for (const ChannelRow &r : m_channelRows) {
        if (r.section == u"Archived"_s)
            continue;
        bool ok = q.isEmpty();
        if (!ok) { // a subsequence match, as a quick switcher does
            int qi = 0;
            const QString n = r.name.toLower();
            for (int i = 0; i < n.size() && qi < q.size(); ++i)
                if (n[i] == q[qi]) ++qi;
            ok = qi == q.size();
        }
        if (ok)
            out << QVariantMap{{u"channelId"_s, r.id}, {u"name"_s, r.name}, {u"section"_s, r.section},
                               {u"unread"_s, r.unread}, {u"agent"_s, u""_s}};
    }
    return out;
}

void ChatEngine::copyText(const QString &text) const
{
    if (auto *cb = QGuiApplication::clipboard())
        cb->setText(text);
}

void ChatEngine::openLink(const QString &url) const
{
    const QUrl u(url);
    const QString s = u.scheme().toLower();
    if (u.isValid() && (s == u"http"_s || s == u"https"_s || s == u"mailto"_s))
        QDesktopServices::openUrl(u);
}

} // namespace Taos::Messages

namespace {
void registerMessagesTypes() { Taos::Messages::ChatEngine::registerTypes(); }
}
Q_COREAPP_STARTUP_FUNCTION(registerMessagesTypes)
