// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// The Projects engine: everything the board shows and does, with no UI in it. It holds no state the
// controller would not also hold, apart from the read cache, the optimistic cards of actions in flight
// and the person's filters.
#include <QHash>
#include <QJsonArray>
#include <QPointer>
#include <QSet>
#include <QTimer>
#include <QVariantList>
#include <QVariantMap>

#include "boardlogic.h"
#include "boardmodels.h"
#include "taosqt/client.h"
#include "taosqt/eventstream.h"

namespace Taos::ProjectsApp {

class BoardEngine : public QObject
{
    Q_OBJECT
    Q_PROPERTY(bool running READ running WRITE setRunning NOTIFY runningChanged)
    Q_PROPERTY(bool windowActive READ windowActive WRITE setWindowActive NOTIFY windowActiveChanged)
    Q_PROPERTY(QObject *projects READ projectsObject CONSTANT)
    Q_PROPERTY(QObject *readyModel READ readyObject CONSTANT)
    Q_PROPERTY(QObject *progressModel READ progressObject CONSTANT)
    Q_PROPERTY(QObject *doneModel READ doneObject CONSTANT)
    Q_PROPERTY(QObject *trayModel READ trayObject CONSTANT)
    Q_PROPERTY(QObject *lanes READ lanesObject CONSTANT)
    Q_PROPERTY(QString selectedProjectId READ selectedProjectId NOTIFY projectChanged)
    Q_PROPERTY(QString selectedProjectName READ selectedProjectName NOTIFY projectChanged)
    Q_PROPERTY(bool myWork READ myWork NOTIFY projectChanged)
    Q_PROPERTY(QString selectedCardId READ selectedCardId NOTIFY selectedChanged)
    Q_PROPERTY(QVariantMap selected READ selected NOTIFY selectedChanged)
    Q_PROPERTY(QString viewMode READ viewMode WRITE setViewMode NOTIFY viewChanged)
    Q_PROPERTY(QString groupBy READ groupBy WRITE setGroupBy NOTIFY viewChanged)
    Q_PROPERTY(QString state READ state NOTIFY stateChanged)
    Q_PROPERTY(bool loading READ loading NOTIFY stateChanged)
    Q_PROPERTY(bool live READ live NOTIFY liveChanged)
    Q_PROPERTY(bool reconnecting READ reconnecting NOTIFY liveChanged)
    Q_PROPERTY(bool stale READ stale NOTIFY stateChanged)
    Q_PROPERTY(QString staleSince READ staleSince NOTIFY stateChanged)
    Q_PROPERTY(QString errorText READ errorText NOTIFY stateChanged)
    Q_PROPERTY(bool actionsEnabled READ actionsEnabled NOTIFY stateChanged)
    Q_PROPERTY(int changedAway READ changedAway NOTIFY changedAwayChanged)
    Q_PROPERTY(int readyCount READ readyCount NOTIFY countsChanged)
    Q_PROPERTY(int progressCount READ progressCount NOTIFY countsChanged)
    Q_PROPERTY(int doneCount READ doneCount NOTIFY countsChanged)
    Q_PROPERTY(int doneShown READ doneShown NOTIFY countsChanged)
    Q_PROPERTY(int trayCount READ trayCount NOTIFY countsChanged)
    Q_PROPERTY(int quarantinedCount READ quarantinedCount NOTIFY countsChanged)
    Q_PROPERTY(int parkedCount READ parkedCount NOTIFY countsChanged)
    Q_PROPERTY(int totalCount READ totalCount NOTIFY countsChanged)
    Q_PROPERTY(QString filterSearch READ filterSearch NOTIFY filtersChanged)
    Q_PROPERTY(int activeFilterCount READ activeFilterCount NOTIFY filtersChanged)
    Q_PROPERTY(QStringList filterAssignees READ filterAssignees NOTIFY filtersChanged)
    Q_PROPERTY(QStringList filterLabels READ filterLabels NOTIFY filtersChanged)
    Q_PROPERTY(QVariantList filterPriorities READ filterPriorities NOTIFY filtersChanged)
    Q_PROPERTY(bool hideFinished READ hideFinished WRITE setHideFinished NOTIFY filtersChanged)
    Q_PROPERTY(QVariantList assigneeChoices READ assigneeChoices NOTIFY choicesChanged)
    Q_PROPERTY(QVariantList labelChoices READ labelChoices NOTIFY choicesChanged)
    Q_PROPERTY(QString currentUserId READ currentUserId NOTIFY userChanged)
    Q_PROPERTY(bool detailLoading READ detailLoading NOTIFY detailChanged)
    Q_PROPERTY(QVariantList comments READ comments NOTIFY detailChanged)
    Q_PROPERTY(QVariantList checklist READ checklist NOTIFY detailChanged)
    Q_PROPERTY(QVariantList activity READ activity NOTIFY detailChanged)
    Q_PROPERTY(QVariantList ancestry READ ancestry NOTIFY detailChanged)
    Q_PROPERTY(QVariantList children READ children NOTIFY detailChanged)
    Q_PROPERTY(QString actionError READ actionError NOTIFY actionErrorChanged)
    Q_PROPERTY(QString editingCardId READ editingCardId WRITE setEditingCardId NOTIFY editingChanged)
public:
    explicit BoardEngine(QObject *parent = nullptr);
    ~BoardEngine() override;
    static void registerTypes();

    /// For tests: use this client instead of the default one.
    void setClient(Taos::Client *c) { m_client = c; }

    bool running() const { return m_running; }
    void setRunning(bool on);
    bool windowActive() const { return m_active; }
    void setWindowActive(bool on);
    QObject *projectsObject() { return &m_projects; }
    QObject *readyObject() { return &m_ready; }
    QObject *progressObject() { return &m_progress; }
    QObject *doneObject() { return &m_done; }
    QObject *trayObject() { return &m_tray; }
    QObject *lanesObject() { return &m_lanes; }
    ProjectModel *projectModel() { return &m_projects; }
    CardModel *readyModelPtr() { return &m_ready; }
    CardModel *progressModelPtr() { return &m_progress; }
    CardModel *doneModelPtr() { return &m_done; }
    CardModel *trayModelPtr() { return &m_tray; }
    LaneModel *laneModel() { return &m_lanes; }
    QString selectedProjectId() const { return m_projectId; }
    QString selectedProjectName() const;
    bool myWork() const { return m_mine; }
    QString selectedCardId() const { return m_selected; }
    QVariantMap selected() const;
    QString viewMode() const { return m_viewMode; }
    void setViewMode(const QString &m);
    QString groupBy() const { return m_groupBy; }
    void setGroupBy(const QString &g);
    QString state() const { return m_state; }
    bool loading() const { return m_loading; }
    bool live() const { return m_live; }
    bool reconnecting() const { return m_reconnecting; }
    bool stale() const { return m_stale; }
    QString staleSince() const;
    QString errorText() const { return m_error; }
    bool actionsEnabled() const { return !m_stale && m_loaded && (m_state == QLatin1String("ready") || m_state == QLatin1String("empty")); }
    int changedAway() const { return m_changedAway; }
    int readyCount() const { return m_counts[0]; }
    int progressCount() const { return m_counts[1]; }
    int doneCount() const { return m_counts[2]; }
    int doneShown() const { return m_done.count(); }
    int trayCount() const { return m_counts[3]; }
    int quarantinedCount() const { return m_quarantined; }
    int parkedCount() const { return m_parked; }
    int totalCount() const { return m_cards.size(); }
    QString filterSearch() const { return m_filters.search; }
    int activeFilterCount() const { return m_filters.activeCount(); }
    QStringList filterAssignees() const { return m_filters.assignees; }
    QStringList filterLabels() const { return m_filters.labels; }
    QVariantList filterPriorities() const;
    bool hideFinished() const { return m_filters.hideFinished; }
    void setHideFinished(bool on);
    QVariantList assigneeChoices() const { return m_assigneeChoices; }
    QVariantList labelChoices() const { return m_labelChoices; }
    QString currentUserId() const { return m_userId; }
    bool detailLoading() const { return m_detailLoading > 0; }
    QVariantList comments() const { return m_comments; }
    QVariantList checklist() const { return m_checklist; }
    QVariantList activity() const { return m_activity; }
    QVariantList ancestry() const { return m_ancestry; }
    QVariantList children() const;
    QString actionError() const { return m_actionError; }
    QString editingCardId() const { return m_editing; }
    void setEditingCardId(const QString &id);

    Q_INVOKABLE void selectProject(const QString &id);   ///< a project id, "__mine__" for My work, "" to leave My work
    Q_INVOKABLE void selectCard(const QString &id);
    Q_INVOKABLE void clearSelection() { selectCard(QString()); }
    Q_INVOKABLE void refresh();
    /// A project this person has just made (the controller's row): into the list, and open (create/src).
    Q_INVOKABLE void adoptProject(const QVariantMap &project);
    /// A project that was archived or deleted: out of the list, and when it is the open one, on to the next project
    /// or to the empty screen (settings/src).
    Q_INVOKABLE void leaveProject(const QString &id);
    /// The list of projects changed (a new name, one brought back): read it again. The open project stays open.
    Q_INVOKABLE void reloadProjects();
    Q_INVOKABLE void loadMoreDone();
    Q_INVOKABLE QString neighbor(const QString &id, const QString &direction) const;
    Q_INVOKABLE QString firstCardId() const;
    Q_INVOKABLE QVariantList columnList() const;           ///< [{id, title, count}] of the three columns
    Q_INVOKABLE QObject *modelFor(const QString &columnId);
    Q_INVOKABLE int countFor(const QString &columnId) const;
    Q_INVOKABLE QVariantList moveOptionsFor(const QString &id) const;
    Q_INVOKABLE QVariantMap cardInfo(const QString &id) const;
    Q_INVOKABLE QVariantList jumpMatches(const QString &query) const;
    /// The markdown of a card body or a comment as the safe HTML subset (no images, only http, https and mailto links).
    Q_INVOKABLE QString markdownHtml(const QString &md) const;

    // actions (optimistic: the tile moves at once, a refusal puts it back)
    Q_INVOKABLE void claim(const QString &id) { moveCard(id, QStringLiteral("inprogress")); }
    Q_INVOKABLE void release(const QString &id) { moveCard(id, QStringLiteral("ready")); }
    Q_INVOKABLE void close(const QString &id) { moveCard(id, QStringLiteral("done")); }
    Q_INVOKABLE void reopen(const QString &id) { moveCard(id, QStringLiteral("ready")); }
    Q_INVOKABLE void moveCard(const QString &id, const QString &columnId);
    Q_INVOKABLE void createCard(const QString &title, const QString &body = QString(), const QStringList &labels = {}, int priority = 0);
    Q_INVOKABLE void updateCard(const QString &id, const QVariantMap &patch);
    Q_INVOKABLE void addComment(const QString &text);
    Q_INVOKABLE void addChecklistItem(const QString &text);
    Q_INVOKABLE void clearActionError();
    Q_INVOKABLE void dismissChangedAway();
    Q_INVOKABLE void clearCache();
    /// Command line of the app: `--project <id>`, `--card <id>`, `--view kanban|lanes`, `--group assignee|parent|label|priority`,
    /// `--search <text>`, `--label <l>`, `--priority <n>`; and the dialogs `--tray`, `--new`, `--menu <id>`, `--palette`, `--filters`.
    Q_INVOKABLE void applyArguments(const QStringList &args);
    /// The dialogs asked for on the command line, once (the layout opens them when the board is shown).
    Q_INVOKABLE QStringList takeStartupFlags();

    // filters
    Q_INVOKABLE void setSearch(const QString &text);
    Q_INVOKABLE void toggleAssignee(const QString &id);
    Q_INVOKABLE void toggleLabel(const QString &id);
    Q_INVOKABLE void togglePriority(int p);
    Q_INVOKABLE void toggleHideFinished();
    Q_INVOKABLE void clearFilters();
    /// The card the keyboard cursor stands on (desktop), so it can be moved off a card that becomes hidden.
    Q_INVOKABLE void setCursorCard(const QString &id);

Q_SIGNALS:
    void runningChanged();
    void windowActiveChanged();
    void projectChanged();
    void selectedChanged();
    void viewChanged();
    void stateChanged();
    void liveChanged();
    void changedAwayChanged();
    void countsChanged();
    void filtersChanged();
    void choicesChanged();
    void userChanged();
    void detailChanged();
    void actionErrorChanged();
    void editingChanged();
    /// A card was created by this person (select it, scroll to it).
    void cardCreated(const QString &id);
    /// An action was refused (the tile also shows it).
    void actionRefused(const QString &id, const QString &text);
    /// Someone else changed the card being edited: offer "Show theirs" and "Keep mine".
    void editedElsewhere(const QString &id, const QString &title, const QString &body);
    /// A move happened, for the screen reader ("Moved to In progress").
    void announce(const QString &text);
    /// The keyboard cursor was on the card "from", which is hidden now: it goes to "to" ("" when nothing is shown).
    void cursorMoved(const QString &from, const QString &to);

private:
    Taos::Client *client() const;
    void start();
    void stop();
    void onUnauthenticated();
    void loadProjectCache();
    void fetchUser();
    void fetchProjects();
    void fetchCounts();
    void fetchBoard(bool reconnect);
    void fetchMine();
    void fetchCard(const QString &id, int refusedStatus = -1, const QString &refusedMessage = {});
    void fetchDetail();
    void openStream();
    void closeStream();
    void onEvent(const QJsonObject &ev);
    void applyFetched(const QJsonArray &rows, bool reconnect, const QHash<QString, int> &asked);
    void loadFromCache();
    void failFetch(const Taos::Error &e);
    void setState(const QString &s, const QString &err = {});
    void scheduleRebuild();
    void rebuild();
    void updateChoices();
    void setActionError(const QString &e);
    void showSavedHideFinished();
    void keepOffHiddenCards(const QList<QString> was[3]);
    QString nextVisible(int col, int row) const;
    void runOps(const QString &id, const QList<Op> &ops, int at, const Card &confirmed, int gen);
    void noteRemoteEdit(const Card &before, const Card &after);
    void rollback(const QString &id, const Card &original, const Taos::Error &e);
    QString display(const QString &actor) const;
    QString projectOf(const QString &cardId) const;

    QPointer<Taos::Client> m_client;
    bool m_running = false;
    bool m_active = true;
    ProjectModel m_projects;
    CardModel m_ready, m_progress, m_done, m_tray;
    LaneModel m_lanes;
    QHash<QString, Card> m_cards;
    QString m_projectId;
    bool m_mine = false;
    QString m_selected;
    QString m_viewMode = QStringLiteral("kanban");
    QString m_groupBy = QStringLiteral("assignee");
    QString m_state = QStringLiteral("loading");
    QString m_error;
    bool m_loading = false;
    bool m_live = false;
    bool m_reconnecting = false;
    bool m_stale = false;
    double m_cacheTime = 0;
    int m_changedAway = 0;
    int m_counts[4] = {0, 0, 0, 0};
    int m_quarantined = 0, m_parked = 0;
    int m_doneLimit = 50;
    Filters m_filters;
    QVariantList m_assigneeChoices, m_labelChoices;
    QString m_userId;
    QSet<QString> m_pending;
    QHash<QString, int> m_cardRev; ///< counts changes per card, so that a late read is known for one
    QString m_lastProject;         ///< the project open before My work
    QPointer<Taos::EventStream> m_stream;
    int m_connects = 0;
    int m_loadSeq = 0;
    int m_detailSeq = 0;
    int m_detailLoading = 0;
    QVariantList m_comments, m_checklist, m_activity, m_ancestry;
    QString m_actionError;
    QString m_editing;
    QList<QString> m_order[3];   ///< the card ids of the three columns, as shown (keyboard moves)
    QTimer m_rebuildTimer, m_clock, m_retry;
    QHash<QString, qint64> m_ownTouch;
    QString m_wantProject, m_wantCard;
    QStringList m_flags;
    QString m_cursor;            ///< the keyboard cursor of the desktop layout
    bool m_launchHide = false;   ///< --hide-finished: on for this start, for one project, not saved
    QString m_launchHideProject;
    bool m_loaded = false;
    int m_gen = 0;   ///< bumped on every project switch: replies of an older project are dropped
    int m_session = 0;   ///< bumped on sign-out: replies asked for the previous person are dropped
};

} // namespace Taos::ProjectsApp
