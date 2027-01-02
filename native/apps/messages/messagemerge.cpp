// SPDX-License-Identifier: AGPL-3.0-or-later
// MessageModel::merge and ChannelModel::setRows: apply a reload row by row. A model reset would make the view
// rebuild itself and lose the reader's place, a press and the focus.
#include "chatmodels.h"

#include <QSet>
#include <algorithm>

using namespace Qt::StringLiterals;

namespace Taos::Messages {

static QString keyOf(const Msg &m) { return m.localId.isEmpty() ? m.id : m.localId; }

void MessageModel::merge(QList<Msg> msgs, const QList<Msg> &locals)
{
    std::stable_sort(msgs.begin(), msgs.end(), [](const Msg &a, const Msg &b) { return a.createdAt < b.createdAt; });
    for (const Msg &l : locals) { // in flight: placed as add() places them
        int row = int(msgs.size());
        while (row > 0 && msgs[row - 1].createdAt > l.createdAt && msgs[row - 1].localId.isEmpty())
            --row;
        msgs.insert(row, l);
    }
    Q_EMIT aboutToMerge();
    QSet<QString> wanted;
    for (const Msg &m : std::as_const(msgs))
        wanted.insert(keyOf(m));
    for (int i = int(m_msgs.size()) - 1; i >= 0; --i)
        if (!wanted.contains(keyOf(m_msgs[i])))
            removeAt(i);
    for (int i = 0; i < msgs.size(); ++i) {
        Msg next = msgs[i];
        int at = i;
        while (at < m_msgs.size() && keyOf(m_msgs[at]) != keyOf(next))
            ++at;
        if (at < m_msgs.size()) {
            next.expanded = m_msgs[at].expanded; // the reader's, not the server's
            if (next.receipt.isEmpty())
                next.receipt = m_msgs[at].receipt;
            if (next.receiptAt <= 0)
                next.receiptAt = m_msgs[at].receiptAt;
            if (at != i) {
                beginMoveRows({}, at, at, {}, i);
                m_msgs.move(at, i);
                endMoveRows();
            }
            m_msgs[i] = next;
        } else {
            beginInsertRows({}, i, i);
            m_msgs.insert(i, next);
            endInsertRows();
        }
    }
    if (!m_msgs.isEmpty())
        Q_EMIT dataChanged(index(0), index(int(m_msgs.size()) - 1));
}

static QString keyOf(const ChannelRow &r) { return r.header ? u"section:"_s + r.section : u"chat:"_s + r.id; }

void ChannelModel::setRows(const QList<ChannelRow> &rows)
{
    QSet<QString> wanted;
    for (const ChannelRow &r : rows)
        wanted.insert(keyOf(r));
    for (int i = int(m_rows.size()) - 1; i >= 0; --i) {
        if (wanted.contains(keyOf(m_rows[i])))
            continue;
        beginRemoveRows({}, i, i);
        m_rows.removeAt(i);
        endRemoveRows();
    }
    for (int i = 0; i < rows.size(); ++i) {
        int at = i;
        while (at < m_rows.size() && keyOf(m_rows[at]) != keyOf(rows[i]))
            ++at;
        if (at == m_rows.size()) {
            beginInsertRows({}, i, i);
            m_rows.insert(i, rows[i]);
            endInsertRows();
            continue;
        }
        if (at != i) {
            beginMoveRows({}, at, at, {}, i);
            m_rows.move(at, i);
            endMoveRows();
        }
        if (m_rows[i].all() != rows[i].all()) {
            m_rows[i] = rows[i];
            Q_EMIT dataChanged(index(i), index(i));
        }
    }
    if (m_rows.size() > rows.size()) { // only when a row stood there twice
        beginRemoveRows({}, int(rows.size()), int(m_rows.size()) - 1);
        m_rows.resize(rows.size());
        endRemoveRows();
    }
}

} // namespace Taos::Messages
