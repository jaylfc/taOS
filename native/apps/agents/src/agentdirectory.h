// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// The engine of the native Agents app: the agent list (a LiveQuery over
// `agents.list`), its filtered and grouped view, per-agent action state and the
// few things a window cannot do from QML (launch the Messages app, open the web
// wizard). A plain QObject with no UI; it holds no state the controller would
// not also hold, apart from the in-flight and last-failure state of an action.
#include <QJsonObject>
#include <QPointer>
#include <QSortFilterProxyModel>
#include <QTimer>
#include <QVariantList>
#include <QVariantMap>

#include "agentlistmodel.h"
#include "taosqt/client.h"
#include "taosqt/eventstream.h"
#include "taosqt/jsonmodel.h"
#include "taosqt/machines.h"
#include "taosqt/session.h"

namespace Taos::Apps {

/// The list the window shows: text search, state and device filters, optional
/// grouping by machine (this computer first, then the controller, then by name), then by name.
/// Adds the virtual roles `title`, `deviceName`, `deviceKind`, `deviceReach`,
/// `busy` (the action in flight, or ""), `actionError` and `ownerLabel`.
class AgentProxy : public QSortFilterProxyModel
{
    Q_OBJECT
public:
    explicit AgentProxy(QObject *parent = nullptr);
    void setSourceModelChecked(QAbstractItemModel *m);
    void setFilters(const QString &text, const QString &state, const QString &device, int labelId = 0);
    void setGroupByDevice(bool on);
    void setBusy(const QString &name, const QString &action);
    void setActionError(const QString &name, const QString &text);
    QVariant data(const QModelIndex &index, int role) const override;
    QHash<int, QByteArray> roleNames() const override;
    int roleOf(const char *name) const;
    Q_INVOKABLE int roleOfName(const QString &name) const { return roleOf(name.toUtf8().constData()); }
    /// The shared words for machines; the list follows when they change.
    void setMachines(Taos::Machines *m);
    QString deviceLabel(const QVariantMap &device) const;
    /// Sorts before by name: this computer 0, the controller 1, every other 2.
    int deviceRank(const QVariantMap &device) const;

protected:
    bool lessThan(const QModelIndex &l, const QModelIndex &r) const override;
    bool filterAcceptsRow(int row, const QModelIndex &parent) const override;

private:
    QVariant src(int sourceRow, const char *role) const;
    QPointer<Taos::Machines> m_machines;
    QString m_text, m_state, m_device;
    int m_labelId = 0;
    bool m_group = false;
    QHash<QString, QString> m_busy, m_errors;
    static constexpr int kVirtualBase = Qt::UserRole + 200;
};

class AgentDirectory : public QObject
{
    Q_OBJECT
    Q_PROPERTY(Taos::Session *session READ session WRITE setSession NOTIFY sessionChanged)
    Q_PROPERTY(bool running READ running WRITE setRunning NOTIFY runningChanged)
    Q_PROPERTY(QAbstractItemModel *model READ model CONSTANT)
    Q_PROPERTY(QAbstractItemModel *flatModel READ flatModel CONSTANT)
    Q_PROPERTY(bool loaded READ loaded NOTIFY stateChanged)
    Q_PROPERTY(bool loading READ loading NOTIFY stateChanged)
    Q_PROPERTY(bool live READ live NOTIFY stateChanged)
    Q_PROPERTY(QString errorText READ errorText NOTIFY stateChanged)
    /// "", "forbidden", "unauthenticated", "network" or "other".
    Q_PROPERTY(QString errorKind READ errorKind NOTIFY stateChanged)
    Q_PROPERTY(int totalCount READ totalCount NOTIFY stateChanged)
    Q_PROPERTY(int shownCount READ shownCount NOTIFY viewChanged)
    Q_PROPERTY(int hiddenCount READ hiddenCount NOTIFY stateChanged)
    Q_PROPERTY(QVariantList hiddenAgents READ hiddenAgents NOTIFY stateChanged)
    Q_PROPERTY(QVariantList allLabels READ allLabels NOTIFY labelsCatalogChanged)
    Q_PROPERTY(QVariantList groups READ groups NOTIFY stateChanged)
    Q_PROPERTY(bool groupWriteBusy READ isGroupWriteBusy NOTIFY stateChanged)
    Q_PROPERTY(bool incomplete READ isIncomplete NOTIFY stateChanged)
    Q_PROPERTY(bool dragging READ isDragging NOTIFY dragChanged)
    Q_PROPERTY(bool undoAvailable READ undoAvailable NOTIFY undoChanged)
    Q_PROPERTY(QString undoLabel READ undoLabel NOTIFY undoChanged)
    Q_PROPERTY(int viewRevision READ viewRevision NOTIFY stateChanged)
    Q_PROPERTY(int labelFilter READ labelFilter WRITE setLabelFilter NOTIFY viewChanged)
    Q_PROPERTY(QString viewActionError READ viewActionError NOTIFY viewActionErrorChanged)
    Q_PROPERTY(bool viewSupported READ viewSupported NOTIFY stateChanged)
    Q_PROPERTY(int otherOwnersCount READ otherOwnersCount NOTIFY stateChanged)
    Q_PROPERTY(bool isAdmin READ isAdmin NOTIFY stateChanged)
    Q_PROPERTY(QString filterText READ filterText WRITE setFilterText NOTIFY viewChanged)
    Q_PROPERTY(QString stateFilter READ stateFilter WRITE setStateFilter NOTIFY viewChanged)
    Q_PROPERTY(QString deviceFilter READ deviceFilter WRITE setDeviceFilter NOTIFY viewChanged)
    Q_PROPERTY(bool groupByDevice READ groupByDevice WRITE setGroupByDevice NOTIFY viewChanged)
    Q_PROPERTY(bool notGroupedCollapsed READ notGroupedCollapsed WRITE setNotGroupedCollapsed NOTIFY viewChanged)
    /// The machines present in the list ("@local" is the controller), for the filter.
    Q_PROPERTY(QVariantList devices READ devices NOTIFY stateChanged)
    Q_PROPERTY(QVariantMap stateCounts READ stateCounts NOTIFY stateChanged)
    /// Bumped whenever the rows change, so QML bindings that call agent() re-run.
    Q_PROPERTY(int revision READ revision NOTIFY stateChanged)
    Q_PROPERTY(QVariantMap taosAgent READ taosAgent NOTIFY taosAgentChanged)
    Q_PROPERTY(bool canMessage READ canMessage CONSTANT)
    /// What the controller itself is called, "this computer" beside it when sat at.
    Q_PROPERTY(QString controllerLabel READ controllerLabel NOTIFY stateChanged)
    Q_PROPERTY(QString controllerUrl READ controllerUrl CONSTANT)
    Q_PROPERTY(QVariantList activity READ activity NOTIFY activityChanged)
    Q_PROPERTY(QString activityState READ activityState NOTIFY activityChanged)
public:
    explicit AgentDirectory(QObject *parent = nullptr);
    void setClientForTest(Taos::Client *c) { m_client = c; }

    Taos::Session *session() const { return m_session; }
    void setSession(Taos::Session *s);
    bool running() const { return m_running; }
    void setRunning(bool on);
    QAbstractItemModel *model() const { return m_proxy; }
    QAbstractItemModel *flatModel() const { return m_flatModel; }
    bool loaded() const { return m_loaded; }
    bool loading() const { return m_loading; }
    bool live() const { return m_live; }
    QString errorText() const { return m_errorText; }
    QString errorKind() const { return m_errorKind; }
    int totalCount() const;
    int shownCount() const { return m_proxy->rowCount(); }
    int hiddenCount() const { return m_hiddenCount; }
    QVariantList hiddenAgents() const { return m_hiddenAgents; }
    QVariantList allLabels() const { return m_allLabels; }
    QVariantList groups() const { return m_groups; }
    bool isGroupWriteBusy() const;
    bool isIncomplete() const { return m_incomplete; }
    bool isDragging() const { return m_dragging; }
    bool undoAvailable() const { return m_undo.available; }
    QString undoLabel() const { return m_undo.label; }
    int viewRevision() const { return m_viewRevision; }
    int labelFilter() const { return m_labelFilter; }
    void setLabelFilter(int id);
    QString viewActionError() const { return m_viewActionError; }
    bool viewSupported() const { return !m_fallback; }
    int otherOwnersCount() const { return m_otherOwnersCount; }
    bool isAdmin() const;
    QString filterText() const { return m_text; }
    void setFilterText(const QString &t);
    QString stateFilter() const { return m_state; }
    void setStateFilter(const QString &s);
    QString deviceFilter() const { return m_device; }
    void setDeviceFilter(const QString &d);
    bool groupByDevice() const { return m_group; }
    void setGroupByDevice(bool on);
    bool notGroupedCollapsed() const { return m_notGroupedCollapsed; }
    void setNotGroupedCollapsed(bool on);
    QVariantList devices() const;
    QVariantMap stateCounts() const;
    int revision() const { return m_revision; }
    QVariantMap taosAgent() const { return m_taos; }
    bool canMessage() const;
    QString controllerUrl() const;
    QString controllerLabel() const;
    QVariantList activity() const { return m_activity; }
    QString activityState() const { return m_activityState; }

    /// The row of agent `name` (empty map when it is not in the list).
    Q_INVOKABLE QVariantMap agent(const QString &name) const;
    /// Run a lifecycle action. Ignored while one is in flight for the agent.
    Q_INVOKABLE void act(const QString &name, const QString &action);
    Q_INVOKABLE bool isBusy(const QString &name) const { return m_busy.contains(name); }
    Q_INVOKABLE QString busyAction(const QString &name) const { return m_busy.value(name); }
    Q_INVOKABLE QString actionError(const QString &name) const { return m_errors.value(name); }
    Q_INVOKABLE void clearActionError(const QString &name);
    Q_INVOKABLE void clearFilters();
    Q_INVOKABLE void renameAgent(const QString &agentId, const QString &shownName);
    Q_INVOKABLE void setAgentColour(const QString &agentId, const QString &colour);
    Q_INVOKABLE void setAgentHidden(const QString &agentId, bool hidden);
    Q_INVOKABLE void setAgentLabels(const QString &agentId, const QVariantList &labelIds);
    Q_INVOKABLE void createLabel(const QString &text, const QString &colour,
                                 const QString &attachAgentId = QString());
    Q_INVOKABLE void updateLabel(int labelId, const QString &text, const QString &colour);
    Q_INVOKABLE void deleteLabel(int labelId);
    Q_INVOKABLE void createGroup(const QString &name, const QString &colour,
                                 const QVariantList &agentIds = {});
    Q_INVOKABLE void renameGroup(int groupId, const QString &name);
    Q_INVOKABLE void setGroupColour(int groupId, const QString &colour);
    Q_INVOKABLE void setGroupCollapsed(int groupId, bool collapsed);
    Q_INVOKABLE void deleteGroup(int groupId);
    Q_INVOKABLE void addAgentToGroup(const QString &agentId, int groupId);
    Q_INVOKABLE void removeAgentFromGroup(const QString &agentId);
    Q_INVOKABLE void moveAgentUp(const QString &agentId);
    Q_INVOKABLE void moveAgentDown(const QString &agentId);
    Q_INVOKABLE void moveGroupUp(int groupId);
    Q_INVOKABLE void moveGroupDown(int groupId);
    Q_INVOKABLE void putLayout(int expectedRevision, const QVariantList &groups,
                               const QVariantList &ungrouped);
    Q_INVOKABLE QVariantMap dropTargetForFlatRow(int flatRow, bool lowerHalf, bool draggingGroup) const;
    Q_INVOKABLE QVariantMap flatRowInfo(int flatRow) const;
    Q_INVOKABLE bool flatModelContainsKey(const QString &rowKey) const;
    Q_INVOKABLE void beginDrag();
    Q_INVOKABLE void cancelDrag();
    Q_INVOKABLE void dropAgentAt(const QString &agentId, int targetGroupId, int targetIndexInGroup);
    Q_INVOKABLE void dropGroupAt(int groupId, int targetGroupIndex);
    Q_INVOKABLE void undoLastDrag();
    Q_INVOKABLE void dismissUndo();
    Q_INVOKABLE bool canMoveAgentUp(const QString &agentId) const;
    Q_INVOKABLE bool canMoveAgentDown(const QString &agentId) const;
    Q_INVOKABLE bool canMoveGroupUp(int groupId) const;
    Q_INVOKABLE bool canMoveGroupDown(int groupId) const;
    Q_INVOKABLE void clearViewActionError();
    Q_INVOKABLE QVariantList agentLabelIds(const QString &agentId) const;
    Q_INVOKABLE int labelUsageCount(int labelId) const;
    Q_INVOKABLE void refresh();
    /// Launch `taos-messages --agent <name>`; false when that binary is not installed.
    Q_INVOKABLE bool messageAgent(const QString &name);
    /// Open the web app (where the deploy wizard is) in the default browser.
    Q_INVOKABLE bool openWebWizard();
    /// Load the last few trace events of an agent into `activity`.
    Q_INVOKABLE void loadActivity(const QString &name);
    Q_INVOKABLE void clearActivity();
    /// A short label for a lifecycle action in progress, for example "Stopping".
    Q_INVOKABLE static QString progressLabel(const QString &action);

Q_SIGNALS:
    void sessionChanged();
    void runningChanged();
    void stateChanged();
    void labelsCatalogChanged();
    void viewChanged();
    void filterChanged();
    void agentHiddenSucceeded(const QString &agentId);
    void taosAgentChanged();
    void activityChanged();
    void viewActionErrorChanged();
    void dragChanged();
    void undoChanged();
    /// `ok` false: `text` is the sentence to show (also kept as actionError).
    void actionFinished(const QString &name, const QString &action, bool ok, const QString &text);
    void launchFailed(const QString &text);

private:
    Taos::Client *client() const;
    void ensureQuery();
    void fetchDirectory();
    void machinesChanged();
    void onFailed(const Taos::Error &e);
    void onLoaded(const QJsonObject &obj, int fetchSeq = 0);
    void loadTaosAgent();
    void setViewActionError(const QString &text);
    struct ViewWriteOp {
        QString method;
        QString path;
        QJsonObject body;
        bool isLayout = false;
        int expectedRevision = 0;
        bool recordUndo = false;
        bool isUndo = false;
        QString undoLabel;
        QList<QPair<int, QStringList>> undoGroups;
        QStringList undoUngrouped;
        bool isLabelPatch = false;
        bool isGroupStructural = false;
        QString labelAgentId;
        bool prepend = false;
        std::function<void(const Taos::Result &r)> onDone;
    };
    void clearUndo();
    void enqueueViewWrite(ViewWriteOp op);
    void drainViewWriteQueue();
    void applyViewSnapshot(const QJsonObject &snap);
    void rebuildFlatModel();
    void commitWantedLayout(const QList<QPair<int, QStringList>> &groups, const QStringList &ungrouped);
    void clearWantedLayout();
    void buildVisibleLayout(QList<QPair<int, QStringList>> &groupsOut, QStringList &ungroupedOut) const;
    void enqueueLayoutFromLists(int expectedRevision, const QList<QPair<int, QStringList>> &groups,
                                const QStringList &ungrouped,
                                bool recordUndo = false, bool isUndo = false,
                                const QString &undoLabel = QString(),
                                const QList<QPair<int, QStringList>> &undoGroups = {},
                                const QStringList &undoUngrouped = {});
    void patchGroup(int groupId, const QJsonObject &body);
    QString refusalText(const Taos::Error &e, const QString &action) const;

    QPointer<Taos::Client> m_client;
    QPointer<Taos::Session> m_session;
    QPointer<Taos::Machines> m_machines;
    QPointer<Taos::EventStream> m_stream;
    Taos::JsonListModel *m_model = nullptr;
    AgentProxy *m_proxy;
    AgentListModel *m_flatModel = nullptr;
    QTimer m_poll;
    bool m_running = false, m_loaded = false, m_hasCompleteList = false, m_loading = false, m_pending = false, m_live = false, m_group = false, m_notGroupedCollapsed = false, m_fallback = false, m_incomplete = false, m_viewWriteInFlight = false, m_inFlightGroupStructural = false;
    QString m_errorText, m_errorKind, m_text, m_state, m_device, m_viewActionError;
    QHash<QString, QString> m_busy, m_errors;
    QList<ViewWriteOp> m_viewWriteQueue;
    struct WantedLayout {
        bool active = false;
        QList<QPair<int, QStringList>> groups;
        QStringList ungrouped;
    } m_wantedLayout;
    bool m_dragging = false;
    int m_dragBaseRevision = 0;
    bool m_hasDeferredLoaded = false;
    QJsonObject m_deferredObj;
    int m_deferredFetchSeq = 0;
    struct UndoState {
        bool available = false;
        int expectedRevision = 0;
        QList<QPair<int, QStringList>> groups;
        QStringList ungrouped;
        QString label;
    } m_undo;
    int m_lastWriteFetchSeq = 0;
    QHash<QString, QVariantList> m_wantedLabels;
    QHash<QString, int> m_wantedLabelSeq;
    QHash<int, int> m_labelUsage;
    int m_fetchSeq = 0;
    QVariantMap m_taos;
    QVariantList m_activity, m_hiddenAgents, m_allLabels, m_groups;
    QString m_activityState, m_activityFor;
    int m_revision = 0, m_viewRevision = 0, m_hiddenCount = 0, m_otherOwnersCount = 0, m_labelFilter = 0;
};

void registerAgentsQmlTypes();

} // namespace Taos::Apps
