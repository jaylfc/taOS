// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// The Messages engine: everything the UI shows and does, with no UI in it. It holds
// no state the controller would not also hold, apart from drafts and the optimistic
// rows of messages in flight.
#include <QHash>
#include <QJsonArray>
#include <QJsonObject>
#include <QPointer>
#include <QSet>
#include <QTemporaryDir>
#include <QTimer>

#include "chatlogic.h"
#include "chatmodels.h"
#include "taosqt/client.h"
#include "taosqt/eventstream.h"

namespace Taos::Messages {

class ChatEngine : public QObject
{
    Q_OBJECT
    Q_PROPERTY(bool running READ running WRITE setRunning NOTIFY runningChanged)
    Q_PROPERTY(bool windowActive READ windowActive WRITE setWindowActive NOTIFY windowActiveChanged)
    Q_PROPERTY(QObject *channels READ channelsObject CONSTANT)
    Q_PROPERTY(QObject *messages READ messagesObject CONSTANT)
    Q_PROPERTY(QString selectedId READ selectedId NOTIFY selectedChanged)
    Q_PROPERTY(QString selectedName READ selectedName NOTIFY selectedInfoChanged)
    Q_PROPERTY(QString selectedSection READ selectedSection NOTIFY selectedInfoChanged)
    Q_PROPERTY(QString selectedType READ selectedType NOTIFY selectedInfoChanged)
    Q_PROPERTY(QString selectedTopic READ selectedTopic NOTIFY selectedInfoChanged)
    Q_PROPERTY(QString selectedSubtitle READ selectedSubtitle NOTIFY selectedInfoChanged)
    Q_PROPERTY(QString selectedNotificationLevel READ selectedNotificationLevel NOTIFY notificationLevelChanged)
    Q_PROPERTY(QVariantList workingAgents READ workingAgents NOTIFY typingChanged)
    Q_PROPERTY(QString peopleTypingText READ peopleTypingText NOTIFY typingChanged)
    Q_PROPERTY(QVariantList channelPins READ channelPins NOTIFY channelPinsChanged)
    Q_PROPERTY(bool pinsLoading READ pinsLoading NOTIFY channelPinsChanged)
    Q_PROPERTY(QString pinsError READ pinsError NOTIFY channelPinsChanged)
    Q_PROPERTY(QStringList selectedMembers READ selectedMembers NOTIFY selectedInfoChanged)
    Q_PROPERTY(bool channelsLoaded READ channelsLoaded NOTIFY channelsChanged)
    Q_PROPERTY(bool channelsLoading READ channelsLoading NOTIFY channelsChanged)
    Q_PROPERTY(QString channelsError READ channelsError NOTIFY channelsChanged)
    Q_PROPERTY(QString filter READ filter WRITE setFilter NOTIFY filterChanged)
    Q_PROPERTY(QString stateFile READ stateFile WRITE setStateFile NOTIFY stateFileChanged)
    Q_PROPERTY(bool messagesLoading READ messagesLoading NOTIFY messagesStateChanged)
    Q_PROPERTY(QString messagesError READ messagesError NOTIFY messagesStateChanged)
    Q_PROPERTY(bool hasOlder READ hasOlder NOTIFY messagesStateChanged)
    Q_PROPERTY(bool loadingOlder READ loadingOlder NOTIFY messagesStateChanged)
    Q_PROPERTY(bool live READ live NOTIFY liveChanged)
    Q_PROPERTY(QString typingText READ typingText NOTIFY typingChanged)
    Q_PROPERTY(QString sendError READ sendError NOTIFY sendErrorChanged)
    Q_PROPERTY(int totalUnread READ totalUnread NOTIFY channelsChanged)
    Q_PROPERTY(QString currentUserId READ currentUserId NOTIFY userChanged)
    Q_PROPERTY(bool isAdmin READ isAdmin NOTIFY userChanged)
    Q_PROPERTY(bool selectedArchived READ selectedArchived NOTIFY selectedInfoChanged)
    Q_PROPERTY(bool selectedIsAgent READ selectedIsAgent NOTIFY selectedInfoChanged)
    Q_PROPERTY(QString selectedAgent READ selectedAgent NOTIFY selectedInfoChanged)
    Q_PROPERTY(QString stallText READ stallText NOTIFY stallChanged)
    Q_PROPERTY(bool stalled READ stalled NOTIFY stallChanged)
    Q_PROPERTY(QVariantList pendingAttachments READ pendingAttachments NOTIFY pendingAttachmentsChanged)
    Q_PROPERTY(bool uploading READ uploading NOTIFY pendingAttachmentsChanged)
    Q_PROPERTY(bool hasReadyAttachments READ hasReadyAttachments NOTIFY pendingAttachmentsChanged)
    Q_PROPERTY(bool hasFailedAttachments READ hasFailedAttachments NOTIFY pendingAttachmentsChanged)
    Q_PROPERTY(int attachmentCacheVersion READ attachmentCacheVersion NOTIFY attachmentCacheChanged)
    Q_PROPERTY(QString attachmentNotice READ attachmentNotice NOTIFY attachmentNoticeChanged)
    Q_PROPERTY(QString replyToId READ replyToId NOTIFY replyChanged)
    Q_PROPERTY(QString replyToAuthor READ replyToAuthor NOTIFY replyChanged)
    Q_PROPERTY(QString replyToPreview READ replyToPreview NOTIFY replyChanged)
    Q_PROPERTY(QString editingId READ editingId NOTIFY editingChanged)
    Q_PROPERTY(QString editingOriginal READ editingOriginal NOTIFY editingChanged)
    Q_PROPERTY(QString messageActionError READ messageActionError NOTIFY messageActionErrorChanged)
    Q_PROPERTY(bool searchOpen READ searchOpen WRITE setSearchOpen NOTIFY searchChanged)
    Q_PROPERTY(QString searchQuery READ searchQuery WRITE setSearchQuery NOTIFY searchChanged)
    Q_PROPERTY(bool searchLoading READ searchLoading NOTIFY searchChanged)
    Q_PROPERTY(QString searchError READ searchError NOTIFY searchChanged)
    Q_PROPERTY(QVariantList searchResults READ searchResults NOTIFY searchChanged)
    Q_PROPERTY(QString highlightedMessageId READ highlightedMessageId NOTIFY highlightedMessageChanged)
    Q_PROPERTY(bool hasPendingJump READ hasPendingJump NOTIFY highlightedMessageChanged)
    Q_PROPERTY(QString jumpNotice READ jumpNotice NOTIFY highlightedMessageChanged)
public:
    explicit ChatEngine(QObject *parent = nullptr);
    ~ChatEngine() override;
    /// Registers the QML types (`Taos.Messages 1.0`).
    static void registerTypes();

    /// For tests: use this client instead of the default one.
    void setClient(Taos::Client *c) { m_client = c; }

    bool running() const { return m_running; }
    void setRunning(bool on);
    bool windowActive() const { return m_active; }
    void setWindowActive(bool on);
    QObject *channelsObject() { return &m_channelModel; }
    QObject *messagesObject() { return &m_messageModel; }
    ChannelModel *channelModel() { return &m_channelModel; }
    MessageModel *messageModel() { return &m_messageModel; }
    QString selectedId() const { return m_selected; }
    QString selectedName() const;
    QString selectedSection() const;
    QString selectedType() const;
    QString selectedTopic() const;
    QString selectedSubtitle() const;
    QString selectedNotificationLevel() const;
    QVariantList workingAgents() const { return m_workingAgents; }
    QString peopleTypingText() const { return m_peopleTypingText; }
    QVariantList channelPins() const { return m_channelPins; }
    bool pinsLoading() const { return m_pinsLoading; }
    QString pinsError() const { return m_pinsError; }
    QStringList selectedMembers() const;
    QString filter() const { return m_filter; }
    void setFilter(const QString &);
    QString stateFile() const;
    void setStateFile(const QString &);
    Q_INVOKABLE QString defaultStateFile() const;
    bool channelsLoaded() const { return m_channelsLoaded; }
    bool channelsLoading() const { return m_channelsLoading; }
    QString channelsError() const { return m_channelsError; }
    bool messagesLoading() const { return m_messagesLoading; }
    QString messagesError() const { return m_messagesError; }
    bool hasOlder() const { return m_hasOlder; }
    bool loadingOlder() const { return m_loadingOlder; }
    bool live() const { return m_live; }
    QString typingText() const { return m_typingText; }
    QString sendError() const { return m_sendError; }
    int totalUnread() const;
    QString currentUserId() const { return m_userId; }
    bool isAdmin() const { return m_isAdmin; }
    bool selectedArchived() const { return selectedSection() == u"Archived"; }
    bool selectedIsAgent() const; // also when the chat is in Archived
    QString selectedAgent() const;
    QString stallText() const { return m_stallText; }
    bool stalled() const { return m_stalled; }
    QVariantList pendingAttachments() const { return m_pendingAttachments; }
    bool uploading() const;
    bool hasReadyAttachments() const;
    bool hasFailedAttachments() const;
    int attachmentCacheVersion() const { return m_attachmentCacheVersion; }
    QString attachmentNotice() const { return m_attachmentNotice; }
    QString replyToId() const { return m_replyToId; }
    QString replyToAuthor() const { return m_replyToAuthor; }
    QString replyToPreview() const { return m_replyToPreview; }
    QString editingId() const { return m_editingId; }
    QString editingOriginal() const { return m_editingOriginal; }
    QString messageActionError() const { return m_messageActionError; }
    bool searchOpen() const { return m_searchOpen; }
    void setSearchOpen(bool open);
    QString searchQuery() const { return m_searchQuery; }
    void setSearchQuery(const QString &query);
    bool searchLoading() const { return m_searchLoading; }
    QString searchError() const { return m_searchError; }
    QVariantList searchResults() const { return m_searchResults; }
    QString highlightedMessageId() const { return m_highlightedMessageId; }
    bool hasPendingJump() const { return !m_pendingJumpId.isEmpty(); }
    QString jumpNotice() const { return m_jumpNotice; }
    static bool isSafeAttachmentUrl(const QString &apiUrl);
    static bool isSafeDirectOpen(const QString &localFilePath, const QString &filename);
    void setDownloadsDirForTest(const QString &dir) { m_downloadsDirOverride = dir; }

    Q_INVOKABLE void openChannel(const QString &id);
    Q_INVOKABLE void openAgent(const QString &name);
    /// The menu of a row (chatactions.cpp). Each ends in rowActionFinished.
    /// "Delete chat": it moves to Archived with its messages and can be restored.
    Q_INVOKABLE void archiveChannel(const QString &id);
    /// Back from Archived. A chat that was archived with its agent comes back with the agent.
    Q_INVOKABLE void restoreChannel(const QString &id);
    /// Erases an archived chat for ever.
    Q_INVOKABLE void deleteArchivedChannel(const QString &id);
    /// The person's own notifications of a chat ("all" or "muted"), never the agent.
    Q_INVOKABLE void setNotificationLevel(const QString &id, const QString &level);
    /// The Agents app on this agent.
    Q_INVOKABLE void openAgentSettings(const QString &name);
    /// {name, handle, state, framework, model} of an agent; what is not known is empty.
    Q_INVOKABLE QVariantMap agentInfo(const QString &name) const;
    /// Command line of the app: `--channel <id>`, `--channel=<id>`, `--agent <name>`.
    Q_INVOKABLE void applyArguments(const QStringList &args);
    Q_INVOKABLE void send(const QString &text);
    Q_INVOKABLE void retry(const QString &localId);
    Q_INVOKABLE void discard(const QString &localId);
    Q_INVOKABLE void loadOlder();
    Q_INVOKABLE void reloadMessages();
    Q_INVOKABLE void refresh();
    Q_INVOKABLE void markRead();
    Q_INVOKABLE void noteTyping();
    Q_INVOKABLE void toggleSection(const QString &section);
    void readState();
    void writeState();
    Q_INVOKABLE QStringList mentionCandidates(const QString &text, int cursor) const;
    Q_INVOKABLE int mentionAtIndex(const QString &text, int cursor) const;
    Q_INVOKABLE QString insertMention(const QString &text, int cursor, const QString &slug) const;
    Q_INVOKABLE QVariantList searchChannels(const QString &query) const;
    Q_INVOKABLE QVariantList searchPeople(const QString &query) const;
    Q_INVOKABLE void startDm(const QString &agent);
    Q_INVOKABLE QString draft(const QString &channelId) const { return m_drafts.value(channelId); }
    Q_INVOKABLE void setDraft(const QString &channelId, const QString &text);
    Q_INVOKABLE void copyText(const QString &text) const;
    Q_INVOKABLE void openLink(const QString &url) const;
    Q_INVOKABLE void clearSendError();
    Q_INVOKABLE void attachFiles(const QVariantList &urlsOrPaths);
    Q_INVOKABLE void retryPendingAttachment(int index);
    Q_INVOKABLE void removePendingAttachment(int index);
    Q_INVOKABLE void clearPendingAttachments();
    Q_INVOKABLE bool isSafeUrl(const QString &apiUrl) const { return isSafeAttachmentUrl(apiUrl); }
    Q_INVOKABLE QString attachmentFileUrl(const QString &apiUrl);
    Q_INVOKABLE void openAttachment(const QString &apiUrl, const QString &filename);
    Q_INVOKABLE void requestLightbox(const QString &apiUrl, const QString &filename, const QString &localPath = {});
    /// Message actions (messageactions.cpp): reactions, reply, edit, delete, pin, mark unread.
    Q_INVOKABLE void startReply(const QString &messageId);
    Q_INVOKABLE void cancelReply();
    Q_INVOKABLE void startEdit(const QString &messageId);
    Q_INVOKABLE void cancelEdit();
    Q_INVOKABLE void submitEdit(const QString &newContent);
    Q_INVOKABLE void deleteMessage(const QString &messageId);
    Q_INVOKABLE void toggleReaction(const QString &messageId, const QString &emoji);
    Q_INVOKABLE void togglePin(const QString &messageId);
    Q_INVOKABLE void loadChannelPins(const QString &channelId);
    Q_INVOKABLE void unpinById(const QString &channelId, const QString &messageId);
    Q_INVOKABLE void fetchReceipts(const QString &channelId);
    Q_INVOKABLE void markLatestIncomingSeen();
    Q_INVOKABLE void markUnreadFrom(const QString &messageId);
    Q_INVOKABLE void clearMessageActionError();
    /// In-conversation search and jump-to-message (messagesearch.cpp).
    Q_INVOKABLE void openSearch();
    Q_INVOKABLE void closeSearch();
    Q_INVOKABLE void runSearch(const QString &query);
    Q_INVOKABLE void jumpToMessage(const QString &messageId);
    Q_INVOKABLE void clearHighlight();

Q_SIGNALS:
    void runningChanged();
    void windowActiveChanged();
    void selectedChanged();
    void selectedBumped();
    void selectedInfoChanged(); // name, section, type, topic or members of the open one: also when the lists arrive later
    void channelsChanged();
    void messagesStateChanged();
    void liveChanged();
    void typingChanged();
    void sendErrorChanged();
    void filterChanged();
    void stateFileChanged();
    void userChanged();
    /// What a row's menu asked for is done (`ok`) or was refused; `words` is what to tell the person, if anything.
    void rowActionFinished(const QString &id, bool ok, const QString &words);
    void stallChanged();
    void notificationLevelChanged();
    void workChanged();
    void channelPinsChanged();
    /// The open conversation got a message at the end (`own`: it is the person's). The view scrolls or counts it.
    void messageAppended(bool own);
    /// Someone else's message arrived in the open conversation (for the live region).
    void incomingMessage(const QString &author, const QString &text);
    /// The open conversation was (re)loaded: scroll to the end.
    void conversationLoaded();
    /// Older messages were put in front (keep the reading position).
    void olderLoaded(int count);
    void pendingAttachmentsChanged();
    void attachmentCacheChanged();
    void attachmentNoticeChanged();
    void lightboxRequested(const QString &apiUrl, const QString &filename, const QString &localPath);
    void replyChanged();
    void editingChanged();
    void messageActionErrorChanged();
    void messageActionFinished(const QString &id, bool ok, const QString &words);
    void searchChanged();
    void highlightedMessageChanged();
    void jumpRequested(int row);

private:
    Taos::Client *client() const;
    void start();
    void stop();
    void fetchUser();
    void fetchChannels();
    void fetchUnread();
    void fetchArchivedChannels();
    void closeConversation();
    void fetchAgents();
    void fetchAgentDirectory();
    void fetchMessages();
    void openStream();
    void onFrame(const QJsonObject &f);
    void rebuildChannels();
    int unreadOf(const QString &id) const { return m_unread.value(id); }
    QJsonObject channelJson(const QString &id) const;
    void setSendError(const QString &e);
    void updateTyping();
    void updateStall();
    void joinSelected();
    void startPendingUpload(const QString &pendingId, const QString &absPath, const QString &channel, int seq);
    void openOrSaveDownloaded(const QString &localPath, const QString &filename);
    void setAttachmentNotice(const QString &msg);
    void setMessageActionError(const QString &msg);
    void fetchPins(const QString &channelId);
    void handleReceiptFrame(const QJsonObject &f);
    void resetSearchState(bool keepPendingJump = false);
    void resolvePendingJump(bool loadOk = true);
    void sendLocal(const QString &localId, const QString &text, const QJsonArray &attachments = {}, const QString &threadId = {});
    void markGap(); // the socket dropped: what arrives from now on may have a hole before it
    void resync();  // the socket is up (again): ask for what it did not deliver
    // What reaches the open conversation while its newest page is on its way is newer than the page.
    void noteChange(const QJsonObject &frame);
    void noteArrival(const QString &id);
    void applyChange(const QJsonObject &frame);
    void keepNewer(QList<Msg> &page) const; // text a stored page does not hold yet
    QString agentDisplayName(const QString &slug) const;
    void applyPendingOpen();
    void openFailed(const QString &why);
    void startFailed(const QString &why);
    QString agentDm(const QString &agent) const; // the id of the conversation with this agent, or empty
    void tickTimers();

    struct Typing { QString phase; QString detail; qint64 startedMs = 0; qint64 until = 0; bool agent = false; };

    QPointer<Taos::Client> m_client;
    bool m_running = false;
    bool m_active = true;
    ChannelModel m_channelModel;
    MessageModel m_messageModel;
    QJsonArray m_channels;
    QJsonArray m_archivedChannels;
    QHash<QString, int> m_unread;
    QHash<QString, QString> m_levels;  // the person's notification level of a chat, where it is not "all"
    QList<AgentInfo> m_agents;
    QSet<QString> m_archivedKeys;
    bool m_agentsLoaded = false;
    bool m_agentsFailed = false;
    bool m_archivedLoaded = false;
    QSet<QString> m_collapsed{QStringLiteral("Archived")};
    QSet<QString> m_working;
    QHash<QString, QString> m_sectionById;
    QStringList m_selectedInfo;
    QList<ChannelRow> m_channelRows;
    QString m_filter;
    QString m_stateFile;
    QString m_pendingDm;
    bool m_dmBusy = false;
    int m_listSeq = 0;  // goes up with a conversation made here: lists asked for before it are dropped
    QHash<QString, Typing> m_typing;
    QString m_selected;
    QString m_pendingChannel;
    QString m_pendingAgent;
    QString m_userId;
    bool m_isAdmin = false;
    bool m_channelsLoaded = false;
    bool m_channelsLoading = false;
    QString m_channelsError;
    bool m_messagesLoading = false;
    QString m_messagesError;
    bool m_hasOlder = false;
    bool m_loadingOlder = false;
    bool m_live = false;
    QString m_typingText;
    QString m_sendError;
    QHash<QString, QString> m_drafts;
    QPointer<Taos::EventStream> m_stream;
    // since the page on its way was asked for: rows that arrived, and frames that changed rows
    QList<QString> m_arrived;
    QList<QJsonObject> m_changes;
    bool m_pageShown = false; // a newest page of the open conversation has been applied
    int m_openSeq = 0;  // the conversation on screen: replies for another one are dropped
    int m_fetchSeq = 0; // the newest-page fetch: only the latest one is applied
    int m_localSeq = 0;
    double m_gapAt = 0; // newest message known to have nothing missing before it, 0 = no gap
    int m_gapOpen = 0;  // the conversation m_gapAt belongs to
    qint64 m_lastTypingSent = 0;
    QTimer m_clock;
    QTimer m_poll;
    // stall watch (MessagesApp.stallWatch.ts)
    QString m_watchAgent, m_watchChannel, m_watchStream;
    qint64 m_watchActivity = 0;
    QString m_stallText;
    bool m_stalled = false;
    QVariantList m_workingAgents;
    QString m_peopleTypingText;
    QVariantList m_channelPins;
    bool m_pinsLoading = false;
    QString m_pinsError;
    QHash<QString, QString> m_agentMachines;
    QSet<QString> m_receiptSeenSent;
    QSet<QString> m_receiptSeenInFlight;
    int m_unreadAtOpen = 0;
    bool m_unreadLoaded = false;
    bool m_awaitUnread = false;
    QVariantList m_pendingAttachments;
    int m_attachSeq = 0;
    QTemporaryDir m_attachmentCacheDir;
    QHash<QString, QString> m_attachmentCache;
    QSet<QString> m_attachmentInFlight;
    QHash<QString, QString> m_openOnReady;
    int m_attachmentCacheVersion = 0;
    QString m_attachmentNotice;
    QString m_downloadsDirOverride;
    QString m_replyToId;
    QString m_replyToAuthor;
    QString m_replyToPreview;
    QString m_editingId;
    QString m_editingOriginal;
    QString m_messageActionError;
    bool m_searchOpen = false;
    QString m_searchQuery;
    bool m_searchLoading = false;
    QString m_searchError;
    QVariantList m_searchResults;
    int m_searchSeq = 0;
    QString m_highlightedMessageId;
    QString m_pendingJumpId;
    QString m_pendingJumpChannel;
    QString m_jumpNotice;
    QTimer m_highlightTimer;
    QTimer m_jumpNoticeTimer;
    friend class TstMessages;
};

} // namespace Taos::Messages
