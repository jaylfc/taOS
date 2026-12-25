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
    /// The category words already used in the chosen list, in first-use order, for the category menu.
    Q_PROPERTY(QVariantList categories READ categories NOTIFY entriesChanged)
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
    /// Saves an entry's text, status and category at once. It shows at once and rolls back if refused.
    /// The original text is never changed, so a later edit can still be shown against the first words.
    Q_INVOKABLE void setEntry(const QString &entryId, const QString &text, const QString &status,
                             const QString &category);
    /// Renames a list. It shows at once and rolls back if refused.
    Q_INVOKABLE void renameList(const QString &listId, const QString &title);
    Q_INVOKABLE void deleteEntry(const QString &entryId);
    Q_INVOKABLE void clearActionError();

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
    int m_entriesGen = 0;   ///< bumped on every entries request, list choice and project switch
    int m_entriesOpenGen = -1;   ///< generation of the entries request still on its way, or -1
    bool m_entriesMissed = false; ///< an entries answer on its way was dropped by a write: ask again
    int m_ticksOut = 0;           ///< ticks sent and not yet answered: entries answers wait for them
    QHash<QString, int> m_countStamp;   ///< bumped when a list's count changes locally, so an older count answer is dropped
    QHash<QString, QPair<int, int>> m_counts;   ///< list id -> (open, all), from the last entries read
};

} // namespace Taos::ProjectsApp
