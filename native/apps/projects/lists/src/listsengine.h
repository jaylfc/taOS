// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// The project's lists and their entries, with no UI in it. Every call goes through the app's client, so it
// follows the active controller. Routes: /api/projects/{id}/lists and everything under it
// (tinyagentos/routes/project_lists.py). There is no live stream for lists: the page asks again when it comes
// on screen and on F5.
#include <QHash>
#include <QJsonArray>
#include <QPair>
#include <QPointer>
#include <QVariantList>
#include <QVariantMap>

#include "taosqt/client.h"
#include "listorder.h"

namespace Taos::ProjectsApp {

class ListsEngine : public QObject
{
    Q_OBJECT
    Q_PROPERTY(QString projectId READ projectId WRITE setProjectId NOTIFY projectIdChanged)
    /// True while the tab is on screen. Nothing is asked while it is false.
    Q_PROPERTY(bool active READ active WRITE setActive NOTIFY activeChanged)
    /// loading | ready | error: the lists in the rail.
    Q_PROPERTY(QString state READ state NOTIFY stateChanged)
    Q_PROPERTY(QString errorText READ errorText NOTIFY stateChanged)
    /// A refresh that failed while rows were on screen: one plain line. Empty otherwise.
    Q_PROPERTY(QString refreshError READ refreshError NOTIFY refreshErrorChanged)
    /// [{id, title, description, status, openCount, entryCount, countsKnown, countText}], oldest first.
    Q_PROPERTY(QVariantList lists READ lists NOTIFY listsChanged)
    Q_PROPERTY(QString selectedListId READ selectedListId NOTIFY selectionChanged)
    Q_PROPERTY(QVariantMap selectedList READ selectedList NOTIFY selectionChanged)
    /// The entries of the selected list in their stored order: [{id, text, originalText, done, status, category, position, pending}].
    Q_PROPERTY(QVariantList entries READ entries NOTIFY entriesChanged)
    /// The entries the list is showing: the stored order, with the status filter and Hide done applied. The same
    /// ids as entries, in the same relative order; hidden entries are gone. Used to draw.
    Q_PROPERTY(QVariantList visibleEntries READ visibleEntries NOTIFY entriesChanged)
    /// Filter by status: all | new | seen | actioned | discuss. Saved per project.
    Q_PROPERTY(QString filterStatus READ filterStatus WRITE setFilterStatus NOTIFY filterChanged)
    /// Hide done entries. Saved per project.
    Q_PROPERTY(bool hideDone READ hideDone WRITE setHideDone NOTIFY filterChanged)
    /// How many entries the list holds in total and how many are hidden, for the filter row's count.
    Q_PROPERTY(QString filterNote READ filterNote NOTIFY entriesChanged)
    /// The last place the keyboard or a move put an entry, in plain words, for the screen reader.
    Q_PROPERTY(QString moveAnnouncement READ moveAnnouncement NOTIFY moveAnnouncementChanged)
    /// The category words already used in the chosen list, in first-use order, for the category menu.
    /// Rebuilt after the entries change, and after an edit and its way back, so the signal is its own.
    Q_PROPERTY(QVariantList categories READ categories NOTIFY categoriesChanged)
    /// none | loading | ready | error
    Q_PROPERTY(QString entriesState READ entriesState NOTIFY entriesStateChanged)
    Q_PROPERTY(QString entriesError READ entriesError NOTIFY entriesStateChanged)
    /// A change the controller refused, in plain words.
    Q_PROPERTY(QString actionError READ actionError NOTIFY actionErrorChanged)
    Q_PROPERTY(bool creatingList READ creatingList NOTIFY busyChanged)
    Q_PROPERTY(bool addingEntry READ addingEntry NOTIFY busyChanged)
public:
    explicit ListsEngine(QObject *parent = nullptr);
    static void registerTypes();
    /// For tests: use this client instead of the default one.
    void setClient(Taos::Client *c) { m_client = c; }

    QString projectId() const { return m_projectId; }
    void setProjectId(const QString &id);
    bool active() const { return m_active; }
    void setActive(bool a);
    QString state() const { return m_state; }
    QString errorText() const { return m_error; }
    QString refreshError() const { return m_refreshError; }
    QVariantList lists() const { return m_lists; }
    QString selectedListId() const { return m_selected; }
    QVariantMap selectedList() const;
    QVariantList entries() const { return m_entries; }
    /// The entries shown with the current status filter and Hide done, in stored order.
    QVariantList visibleEntries() const { return m_filter.visible(m_entries); }
    QString filterStatus() const { return m_filter.status; }
    bool hideDone() const { return m_filter.hideDone; }
    /// How many entries the current settings hide, in plain words: empty when none are hidden.
    QString filterNote() const;
    QString moveAnnouncement() const { return m_moveAnnouncement; }
    QVariantList categories() const { return m_categories; }
    QString entriesState() const { return m_entriesState; }
    QString entriesError() const { return m_entriesError; }
    QString actionError() const { return m_actionError; }
    bool creatingList() const { return m_creating; }
    bool addingEntry() const { return m_adding > 0; }

    /// Asks for the lists, their open counts and the entries of the chosen list.
    Q_INVOKABLE void refresh();
    Q_INVOKABLE void selectList(const QString &listId);
    Q_INVOKABLE void createList(const QString &title);
    Q_INVOKABLE void deleteList(const QString &listId);
    /// Adds an entry at the end of the chosen list. It shows at once and goes away again if refused.
    Q_INVOKABLE void addEntry(const QString &text);
    /// Ticks an entry off or on. It shows at once and rolls back if refused.
    Q_INVOKABLE void setDone(const QString &entryId, bool done);
    /// Saves only the fields present in `fields` (text, status, category). A field that is left out stays
    /// as it is. "category": "" clears the category; a null value means do not change it. It shows at once
    /// and rolls back if refused. The original text is never changed.
    Q_INVOKABLE void setEntry(const QString &entryId, const QVariantMap &fields);
    /// Moves one entry up or down by one visible place, with Alt+Up or Alt+Down, or from a move menu.
    Q_INVOKABLE void moveEntry(const QString &entryId, bool up);
    /// Moves one entry to `targetVisibleIndex` among visible rows (used by drag-and-drop).
    Q_INVOKABLE void moveEntryTo(const QString &entryId, int targetVisibleIndex);
    /// The status filter for the chosen list's project: all | new | seen | actioned | discuss. It is kept
    /// per project and applies to the entries shown, not to the order the controller stores.
    Q_INVOKABLE void setFilterStatus(const QString &status);
    /// Shows or hides done entries for the chosen list's project. It is kept per project.
    Q_INVOKABLE void setHideDone(bool hide);
    /// Renames a list. It shows at once and rolls back if refused. A lists answer already on its way is
    /// dropped, so it cannot put the old name back.
    Q_INVOKABLE void renameList(const QString &listId, const QString &title);
    Q_INVOKABLE void deleteEntry(const QString &entryId);
    Q_INVOKABLE void clearActionError();
    /// One plain line on the page, for a note that is not a refused write (an editor whose entry is gone).
    Q_INVOKABLE void showNote(const QString &words) { setActionError(words); }

Q_SIGNALS:
    void projectIdChanged();
    void activeChanged();
    void stateChanged();
    void refreshErrorChanged();
    void listsChanged();
    void selectionChanged();
    void entriesChanged();
    void entriesStateChanged();
    void categoriesChanged();
    void filterChanged();
    void moveAnnouncementChanged();
    void actionErrorChanged();
    void busyChanged();
    /// A list was made: the page closes its form.
    void listCreated(const QString &listId);
    /// An entry was added: the quick add keeps or takes back the focus.
    void entryAdded();
    /// An entry could not be added: the text goes back into the quick add.
    void entryRefused(const QString &text, const QString &listId);

private:
    Taos::Client *client() const;
    void setState(const QString &s, const QString &err = {});
    void setRefreshError(const QString &e);
    void setEntriesState(const QString &s, const QString &err = {});
    void setActionError(const QString &e);
    void clearMoveAnnouncement();
    void applyLists(const QJsonArray &rows);
    void fetchCounts(int gen);
    void fetchEntries(const QString &listId, int gen);
    void applyEntries(const QJsonArray &rows);
    void rebuildCategories();
    void recount(const QString &listId);
    /// A write is about to make answers on their way out of date: an entries answer still coming is asked again later.
    void dropEntriesAnswers();
    /// Asks for the entries again, once, if a write dropped an answer that was on its way.
    void recoverEntries();
    /// A rename is about to make a lists answer on its way out of date. Does nothing when none is open,
    /// so a count already asked for another list is not thrown away.
    void dropListsAnswers();
    /// Asks for the lists again, once, if a rename dropped an answer that was on its way.
    void recoverLists();
    void applyReorder(const QVariantList &ordered, const QString &announcement);
    void flushReorder();
    void rollbackReorder(const QStringList &savedOrder);
    int listIndex(const QString &listId) const;
    int entryIndex(const QString &entryId) const;
    QString listsPath() const;

    QPointer<Taos::Client> m_client;
    QString m_projectId;
    bool m_active = false;
    bool m_stale = true;       ///< something changed while away, or nothing loaded yet: ask when on screen
    QString m_state = QStringLiteral("loading");
    QString m_error;
    QString m_refreshError;
    QVariantList m_lists;
    QString m_selected;
    QVariantList m_entries;
    QString m_entriesState = QStringLiteral("none");
    QString m_entriesError;
    QVariantList m_categories;   ///< the category words already used in the chosen list
    QString m_actionError;
    bool m_creating = false;
    int m_adding = 0;
    int m_pendingSeq = 0;
    int m_listsGen = 0;     ///< bumped on every lists request and project switch
    int m_listsOpenGen = -1;     ///< generation of the lists request still on its way, or -1
    bool m_listsMissed = false;  ///< a lists answer on its way was dropped by a rename: ask again
    int m_entriesGen = 0;   ///< bumped on every entries request, list choice and project switch
    int m_entriesOpenGen = -1;   ///< generation of the entries request still on its way, or -1
    bool m_entriesMissed = false; ///< an entries answer on its way was dropped by a write: ask again
    int m_ticksOut = 0;   ///< ticks and edits of entries still on their way
    int m_renamesOut = 0;   ///< renames of lists still on their way
    QHash<QString, int> m_countStamp;   ///< bumped when a list's count changes locally, so an older count answer is dropped
    QHash<QString, QPair<int, int>> m_counts;   ///< list id -> (open, all), from the last entries read
    ListOrder::FilterStore m_filter;   ///< the chosen list's project's filter, persisted in QSettings
    QString m_moveAnnouncement;
    bool m_reorderInFlight = false;
    bool m_reorderQueued = false;
    QStringList m_reorderRollback;   ///< non-pending entry id order before the in-flight reorder batch
    QStringList m_reorderSent;       ///< non-pending entry id order sent in the current in-flight request
};

} // namespace Taos::ProjectsApp
