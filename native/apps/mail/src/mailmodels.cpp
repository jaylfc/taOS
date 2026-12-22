// SPDX-License-Identifier: AGPL-3.0-or-later
#include "mailmodels.h"

#include <QRegularExpression>

using namespace Qt::StringLiterals;

namespace Taos::Mail {

QHash<int, QByteArray> FolderModel::roleNames() const
{
    return {{NameRole, "name"}, {TotalRole, "total"}, {UnreadRole, "unread"}, {IdRole, "folderId"}};
}

QVariant FolderModel::data(const QModelIndex &i, int role) const
{
    if (!i.isValid() || i.row() >= m_rows.size())
        return {};
    const FolderRow &r = m_rows[i.row()];
    switch (role) {
    case NameRole:
    case IdRole: return r.name;
    case TotalRole: return r.total;
    case UnreadRole: return r.unread;
    }
    return {};
}

void FolderModel::setRows(QList<FolderRow> rows)
{
    beginResetModel();
    m_rows = std::move(rows);
    endResetModel();
}

int FolderModel::indexOfName(const QString &name) const
{
    for (int i = 0; i < m_rows.size(); ++i)
        if (m_rows[i].name == name)
            return i;
    return -1;
}

QString MessageModel::initialsFor(const QString &from)
{
    QString name = from.trimmed();
    const int lt = name.indexOf(u'<');
    if (lt > 0)
        name = name.left(lt).trimmed();
    name.remove(u'"');
    if (name.isEmpty())
        name = from.trimmed();
    if (name.contains(u'@')) {
        name = name.left(name.indexOf(u'@'));
        name.replace(u'.', u' ');
        name.replace(u'_', u' ');
        name.replace(u'-', u' ');
    }
    const QStringList parts = name.split(QRegularExpression(u"\\s+"_s), Qt::SkipEmptyParts);
    if (parts.isEmpty())
        return u"?"_s;
    if (parts.size() == 1)
        return parts.first().left(2).toUpper();
    QString out;
    out += parts.first().front().toUpper();
    out += parts.last().front().toUpper();
    return out;
}

int MessageModel::colorIndexFor(const QString &from)
{
    const QByteArray b = from.toUtf8();
    uint h = 2166136261u;
    for (unsigned char c : b)
        h = (h ^ c) * 16777619u;
    return int(h % 6);
}

QHash<int, QByteArray> MessageModel::roleNames() const
{
    return {{UidRole, "uid"}, {FromRole, "from"}, {SubjectRole, "subject"}, {DateRole, "date"},
            {SnippetRole, "snippet"}, {SeenRole, "seen"}, {FlaggedRole, "flagged"},
            {AnsweredRole, "answered"}, {InitialsRole, "initials"}, {MonogramColorRole, "monogramColor"}};
}

QVariant MessageModel::data(const QModelIndex &i, int role) const
{
    if (!i.isValid() || i.row() >= m_rows.size())
        return {};
    const MessageRow &r = m_rows[i.row()];
    switch (role) {
    case UidRole: return r.uid;
    case FromRole: return r.from;
    case SubjectRole: return r.subject;
    case DateRole: return r.date;
    case SnippetRole: return r.snippet;
    case SeenRole: return r.seen;
    case FlaggedRole: return r.flagged;
    case AnsweredRole: return r.answered;
    case InitialsRole: return initialsFor(r.from);
    case MonogramColorRole: return colorIndexFor(r.from);
    }
    return {};
}

void MessageModel::setRows(QList<MessageRow> rows)
{
    beginResetModel();
    m_rows = std::move(rows);
    endResetModel();
}

void MessageModel::markSeen(const QString &uid, bool seen)
{
    const int row = indexOfUid(uid);
    if (row < 0)
        return;
    if (m_rows[row].seen == seen)
        return;
    m_rows[row].seen = seen;
    const QModelIndex idx = index(row);
    Q_EMIT dataChanged(idx, idx, {SeenRole});
}

int MessageModel::indexOfUid(const QString &uid) const
{
    for (int i = 0; i < m_rows.size(); ++i)
        if (m_rows[i].uid == uid)
            return i;
    return -1;
}

QHash<int, QByteArray> AccountModel::roleNames() const
{
    return {{IdRole, "accountId"}, {EmailRole, "email"}, {DisplayNameRole, "displayName"}};
}

QVariant AccountModel::data(const QModelIndex &i, int role) const
{
    if (!i.isValid() || i.row() >= m_rows.size())
        return {};
    const QJsonObject o = m_rows[i.row()].toObject();
    switch (role) {
    case IdRole: return o.value(u"id"_s).toString();
    case EmailRole: return o.value(u"email_address"_s).toString();
    case DisplayNameRole: {
        const QString dn = o.value(u"display_name"_s).toString();
        return dn.isEmpty() ? o.value(u"email_address"_s).toString() : dn;
    }
    }
    return {};
}

void AccountModel::setRows(QJsonArray rows)
{
    beginResetModel();
    m_rows = std::move(rows);
    endResetModel();
}

QString AccountModel::idAt(int row) const
{
    if (row < 0 || row >= m_rows.size())
        return {};
    return m_rows[row].toObject().value(u"id"_s).toString();
}

QString AccountModel::emailAt(int row) const
{
    if (row < 0 || row >= m_rows.size())
        return {};
    return m_rows[row].toObject().value(u"email_address"_s).toString();
}

int AccountModel::indexOfId(const QString &id) const
{
    for (int i = 0; i < m_rows.size(); ++i)
        if (m_rows[i].toObject().value(u"id"_s).toString() == id)
            return i;
    return -1;
}

} // namespace Taos::Mail
