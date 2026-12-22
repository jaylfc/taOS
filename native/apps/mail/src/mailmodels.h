// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QAbstractListModel>
#include <QHash>
#include <QJsonArray>
#include <QJsonObject>
#include <QList>
#include <QStringList>

namespace Taos::Mail {

struct FolderRow
{
    QString name;
    int total = 0;
    int unread = 0;
};

class FolderModel : public QAbstractListModel
{
    Q_OBJECT
public:
    enum Role { NameRole = Qt::UserRole + 1, TotalRole, UnreadRole, IdRole };
    explicit FolderModel(QObject *parent = nullptr) : QAbstractListModel(parent) {}
    int rowCount(const QModelIndex &p = {}) const override { return p.isValid() ? 0 : int(m_rows.size()); }
    QVariant data(const QModelIndex &i, int role) const override;
    QHash<int, QByteArray> roleNames() const override;
    void setRows(QList<FolderRow> rows);
    int indexOfName(const QString &name) const;
    const QList<FolderRow> &rows() const { return m_rows; }

private:
    QList<FolderRow> m_rows;
};

struct MessageRow
{
    QString uid;
    QString from;
    QString subject;
    QString date;
    QString snippet;
    bool seen = false;
    bool flagged = false;
    bool answered = false;
};

class MessageModel : public QAbstractListModel
{
    Q_OBJECT
public:
    enum Role {
        UidRole = Qt::UserRole + 1, FromRole, SubjectRole, DateRole, SnippetRole,
        SeenRole, FlaggedRole, AnsweredRole, InitialsRole, MonogramColorRole
    };
    explicit MessageModel(QObject *parent = nullptr) : QAbstractListModel(parent) {}
    int rowCount(const QModelIndex &p = {}) const override { return p.isValid() ? 0 : int(m_rows.size()); }
    QVariant data(const QModelIndex &i, int role) const override;
    QHash<int, QByteArray> roleNames() const override;
    void setRows(QList<MessageRow> rows);
    void markSeen(const QString &uid, bool seen);
    int indexOfUid(const QString &uid) const;
    const QList<MessageRow> &rows() const { return m_rows; }
    static QString initialsFor(const QString &from);
    static int colorIndexFor(const QString &from);

private:
    QList<MessageRow> m_rows;
};

class AccountModel : public QAbstractListModel
{
    Q_OBJECT
public:
    enum Role { IdRole = Qt::UserRole + 1, EmailRole, DisplayNameRole };
    explicit AccountModel(QObject *parent = nullptr) : QAbstractListModel(parent) {}
    int rowCount(const QModelIndex &p = {}) const override { return p.isValid() ? 0 : int(m_rows.size()); }
    QVariant data(const QModelIndex &i, int role) const override;
    QHash<int, QByteArray> roleNames() const override;
    void setRows(QJsonArray rows);
    QString idAt(int row) const;
    QString emailAt(int row) const;
    int indexOfId(const QString &id) const;

private:
    QJsonArray m_rows;
};

} // namespace Taos::Mail
