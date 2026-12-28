// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// Step two of "New project": the elements a person wants the new project to start with. The rows are kept here;
// once CreateEngine has made the project, send() posts them one after another, in the order of the rows
// (POST /api/projects/{id}/elements, routes/projects.py create_element). A refused row says why, the others are
// still sent, and a second send() posts only those that are not there yet.
#include <QAbstractListModel>
#include <QList>

#include "taosqt/client.h"

namespace Taos::ProjectsApp {

class CreateElements : public QAbstractListModel
{
    Q_OBJECT
    Q_PROPERTY(int count READ count NOTIFY changed)
    Q_PROPERTY(bool busy READ busy NOTIFY changed)
    /// Every named row has a short name, and at least one row is named.
    Q_PROPERTY(bool canSend READ canSend NOTIFY changed)
public:
    enum Role { NameRole = Qt::UserRole + 1, KindRole, SlugRole, ProblemRole, SentRole };

    explicit CreateElements(QObject *parent = nullptr) : QAbstractListModel(parent) {}

    int rowCount(const QModelIndex &parent = {}) const override { return parent.isValid() ? 0 : int(m_rows.size()); }
    QVariant data(const QModelIndex &index, int role) const override;
    QHash<int, QByteArray> roleNames() const override;

    int count() const { return int(m_rows.size()); }
    bool busy() const { return m_busy; }
    bool canSend() const;

    Q_INVOKABLE void add(const QString &name = {});
    Q_INVOKABLE void remove(int row);
    Q_INVOKABLE void setName(int row, const QString &name);
    Q_INVOKABLE void setKind(int row, const QString &kind);
    Q_INVOKABLE void send(const QString &projectId);
    /// No rows. An answer still on its way is dropped.
    Q_INVOKABLE void reset();

Q_SIGNALS:
    void changed();
    /// Every named row is in the project.
    void allSent();

private:
    struct Row { QString name; QString kind; QString slug; QString problem; bool sent = false; };
    Taos::Client *client() const { return Taos::defaultClient(); }
    void makeSlugs();
    void sendFrom(int row);
    void touch(int row);

    QList<Row> m_rows;
    QString m_projectId;
    bool m_busy = false;
    int m_gen = 0;
};

} // namespace Taos::ProjectsApp
