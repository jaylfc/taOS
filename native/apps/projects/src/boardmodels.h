// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// The list models of the Projects board. CardModel updates itself by card id (insert, remove, move,
// change in place) so a live event animates one tile instead of rebuilding a column.
#include <QAbstractListModel>
#include <QPointer>

#include "boardlogic.h"

namespace Taos::ProjectsApp {

class CardModel : public QAbstractListModel
{
    Q_OBJECT
    Q_PROPERTY(int count READ count NOTIFY countChanged)
public:
    enum Roles { IdRole = Qt::UserRole + 1, TitleRole, StatusRole, PriorityRole, PriorityNameRole, LabelsRole, HolderRole,
                 AgeRole, HeldRole, StrikesRole, StrikeStepRole, PendingRole, PendingTextRole, ErrorRole, BlockedRole,
                 NewRole, ParentRole, CommentsRole, PreviewRole, ColumnRole };
    explicit CardModel(QObject *parent = nullptr) : QAbstractListModel(parent) {}
    int rowCount(const QModelIndex &p = {}) const override { return p.isValid() ? 0 : m_cards.size(); }
    QVariant data(const QModelIndex &i, int role) const override;
    QHash<int, QByteArray> roleNames() const override;
    int count() const { return m_cards.size(); }
    const QList<Card> &cards() const { return m_cards; }
    /// Make the model show `cards` in this order, touching only what differs.
    void setCards(const QList<Card> &cards);
    /// The relative times changed: tell the views.
    void touchAges();
    Q_INVOKABLE QString idAt(int row) const { return row >= 0 && row < m_cards.size() ? m_cards[row].id : QString(); }
    Q_INVOKABLE int indexOfId(const QString &id) const;
    void setNow(qint64 ms) { m_now = ms; }
Q_SIGNALS:
    void countChanged();
private:
    QList<Card> m_cards;
    qint64 m_now = 0;
};

/// The groups of the Lanes view: one row per lane, each holding the three column models.
class LaneModel : public QAbstractListModel
{
    Q_OBJECT
    Q_PROPERTY(int count READ count NOTIFY countChanged)
public:
    enum Roles { KeyRole = Qt::UserRole + 1, TitleRole, SubtitleRole, CountRole, ReadyRole, ProgressRole, DoneRole, DoneTotalRole };
    struct Lane { QString key, title, subtitle; int total = 0, doneTotal = 0; CardModel *ready, *progress, *done; };
    explicit LaneModel(QObject *parent = nullptr) : QAbstractListModel(parent) {}
    int rowCount(const QModelIndex &p = {}) const override { return p.isValid() ? 0 : m_lanes.size(); }
    QVariant data(const QModelIndex &i, int role) const override;
    QHash<int, QByteArray> roleNames() const override;
    int count() const { return m_lanes.size(); }
    /// Replace the lanes (keys decide which models are kept).
    void setLanes(const QList<Lane> &lanes, const QList<QList<Card>> &ready, const QList<QList<Card>> &progress,
                  const QList<QList<Card>> &done);
    void touchAges();
    void setNow(qint64 ms);
Q_SIGNALS:
    void countChanged();
private:
    QList<Lane> m_lanes;
    qint64 m_now = 0;
};

/// The projects in the sidebar.
class ProjectModel : public QAbstractListModel
{
    Q_OBJECT
    Q_PROPERTY(int count READ count NOTIFY countChanged)
public:
    enum Roles { IdRole = Qt::UserRole + 1, NameRole, SlugRole, ReadyRole, ProgressRole, StatusRole, LeadRole };
    struct Row { QString id, name, slug, status, lead; int ready = -1, progress = -1; };
    explicit ProjectModel(QObject *parent = nullptr) : QAbstractListModel(parent) {}
    int rowCount(const QModelIndex &p = {}) const override { return p.isValid() ? 0 : m_rows.size(); }
    QVariant data(const QModelIndex &i, int role) const override;
    QHash<int, QByteArray> roleNames() const override;
    int count() const { return m_rows.size(); }
    void setRows(const QList<Row> &rows);
    void setCounts(const QString &id, int ready, int progress);
    const QList<Row> &rows() const { return m_rows; }
    Q_INVOKABLE QString nameOf(const QString &id) const;
Q_SIGNALS:
    void countChanged();
private:
    QList<Row> m_rows;
};

} // namespace Taos::ProjectsApp
