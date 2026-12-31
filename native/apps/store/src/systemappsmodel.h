// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// The programs of Flathub and Debian as one list for the pages: asked for in pages, in the order of the index. It
// brings the catalogues here, has the index built and says in words what is still missing. Nothing here waits.
#include "systemapps/storecatalogues.h"
#include "systemapps/sysindex.h"

#include <QAbstractListModel>

namespace Taos::Store {

class SystemAppsModel : public QAbstractListModel {
    Q_OBJECT
    Q_PROPERTY(int count READ count NOTIFY countChanged)
    /// There is more to ask for (more()).
    Q_PROPERTY(bool hasMore READ hasMore NOTIFY countChanged)
    /// An answer is on its way.
    Q_PROPERTY(bool busy READ busy NOTIFY busyChanged)
    /// There is an index to search in, perhaps an older one.
    Q_PROPERTY(bool usable READ usable NOTIFY stateChanged)
    /// The catalogues are on their way or the index is being built.
    Q_PROPERTY(bool preparing READ preparing NOTIFY stateChanged)
    /// What is missing, in a sentence ("" = nothing). retry() tries again.
    Q_PROPERTY(QString notice READ notice NOTIFY stateChanged)
    Q_PROPERTY(QString query READ query WRITE setQuery NOTIFY queryChanged)
    /// A chip of Apps ("graphics", "office" ...), "" or "all" = every one.
    Q_PROPERTY(QString category READ category WRITE setCategory NOTIFY categoryChanged)
public:
    enum Role { EntryRole = Qt::UserRole + 1 };
    /// Not given = the places of this computer.
    struct Places {
        QString index, stamp, indexer;
        QStringList flatpakRoots, debianRoots;
        bool given = false;
    };

    explicit SystemAppsModel(const Places &places, QObject *parent = nullptr);

    int rowCount(const QModelIndex &parent = {}) const override { return parent.isValid() ? 0 : int(m_apps.size()); }
    QVariant data(const QModelIndex &index, int role) const override;
    QHash<int, QByteArray> roleNames() const override { return {{EntryRole, "entry"}}; }

    int count() const { return int(m_apps.size()); }
    bool hasMore() const { return m_hasMore; }
    bool busy() const { return m_busy; }
    bool usable() const { return m_index.usable(); }
    bool preparing() const;
    QString notice() const;
    QString query() const { return m_query; }
    void setQuery(const QString &query);
    QString category() const { return m_category; }
    void setCategory(const QString &category);

    /// Looks whether the catalogues are there and fresh, and whether the index still fits them.
    void refresh();
    Q_INVOKABLE void retry();
    Q_INVOKABLE void more();

    /// One entry as the pages read it, from what is loaded (empty = ask with lookUp).
    QVariantMap find(const QString &id) const;
    void lookUp(const QString &id) { m_index.byId(id); }

Q_SIGNALS:
    void countChanged();
    void busyChanged();
    void stateChanged();
    void queryChanged();
    void categoryChanged();
    void lookedUp(const QVariantMap &entry);

private:
    enum Ask { FromTop, SamePlace, NextPage };
    void ask(Ask what);
    void answered(const QList<SysApp> &apps);
    void setBusy(bool busy);

    SysIndex m_index;
    StoreCatalogues m_catalogues;
    QList<SysApp> m_apps;
    QString m_query, m_category;
    Ask m_asked = FromTop;
    int m_limit = 0;
    quint64 m_number = 0;
    bool m_hasMore = false, m_busy = false;
    bool m_looked = false;      // the index has answered once
    bool m_fetching = false;    // Flathub's catalogue is on its way
    bool m_hasApt = false;
};

} // namespace Taos::Store
