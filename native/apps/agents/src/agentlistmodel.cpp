// SPDX-License-Identifier: AGPL-3.0-or-later
#include "agentlistmodel.h"

namespace Taos::Apps {

bool AgentListEntry::sameContent(const AgentListEntry &o) const
{
    return rowKind == o.rowKind
        && id == o.id
        && name == o.name
        && title == o.title
        && agentState == o.agentState
        && busy == o.busy
        && actionError == o.actionError
        && ownerLabel == o.ownerLabel
        && colour == o.colour
        && deviceName == o.deviceName
        && deviceKind == o.deviceKind
        && deviceReach == o.deviceReach
        && labels == o.labels
        && groupId == o.groupId
        && groupName == o.groupName
        && groupColour == o.groupColour
        && groupCount == o.groupCount
        && groupCollapsed == o.groupCollapsed
        && groupIndex == o.groupIndex;
}

AgentListModel::AgentListModel(QObject *parent) : QAbstractListModel(parent) {}

int AgentListModel::rowCount(const QModelIndex &parent) const
{
    return parent.isValid() ? 0 : m_entries.size();
}

QVariant AgentListModel::data(const QModelIndex &index, int role) const
{
    if (!index.isValid() || index.row() < 0 || index.row() >= m_entries.size())
        return {};
    const AgentListEntry &e = m_entries.at(index.row());
    switch (role) {
    case RowKeyRole: return e.rowKey;
    case RowKindRole: return e.rowKind;
    case IdRole: return e.id;
    case NameRole: return e.name;
    case TitleRole: return e.title;
    case AgentStateRole: return e.agentState;
    case BusyRole: return e.busy;
    case ActionErrorRole: return e.actionError;
    case OwnerLabelRole: return e.ownerLabel;
    case ColourRole: return e.colour;
    case DeviceNameRole: return e.deviceName;
    case DeviceKindRole: return e.deviceKind;
    case DeviceReachRole: return e.deviceReach;
    case LabelsRole: return e.labels;
    case GroupIdRole: return e.groupId;
    case GroupNameRole: return e.groupName;
    case GroupColourRole: return e.groupColour;
    case GroupCountRole: return e.groupCount;
    case GroupCollapsedRole: return e.groupCollapsed;
    case GroupIndexRole: return e.groupIndex;
    default: return {};
    }
}

QHash<int, QByteArray> AgentListModel::roleNames() const
{
    return {
        {RowKeyRole, "rowKey"},
        {RowKindRole, "rowKind"},
        {IdRole, "id"},
        {NameRole, "name"},
        {TitleRole, "title"},
        {AgentStateRole, "agentState"},
        {BusyRole, "busy"},
        {ActionErrorRole, "actionError"},
        {OwnerLabelRole, "ownerLabel"},
        {ColourRole, "colour"},
        {DeviceNameRole, "deviceName"},
        {DeviceKindRole, "deviceKind"},
        {DeviceReachRole, "deviceReach"},
        {LabelsRole, "labels"},
        {GroupIdRole, "groupId"},
        {GroupNameRole, "groupName"},
        {GroupColourRole, "groupColour"},
        {GroupCountRole, "groupCount"},
        {GroupCollapsedRole, "groupCollapsed"},
        {GroupIndexRole, "groupIndex"},
    };
}

int AgentListModel::indexOfKey(const QString &key) const
{
    for (int i = 0; i < m_entries.size(); ++i) {
        if (m_entries.at(i).rowKey == key)
            return i;
    }
    return -1;
}

void AgentListModel::setEntries(const QList<AgentListEntry> &next)
{
    // 1. Remove keys absent from `next`.
    QSet<QString> nextKeys;
    nextKeys.reserve(next.size());
    for (const AgentListEntry &e : next)
        nextKeys.insert(e.rowKey);

    for (int i = m_entries.size() - 1; i >= 0; --i) {
        if (!nextKeys.contains(m_entries.at(i).rowKey)) {
            beginRemoveRows(QModelIndex(), i, i);
            m_entries.removeAt(i);
            endRemoveRows();
        }
    }

    // 2. Align order via move/insert, emitting dataChanged only when fields differ.
    for (int i = 0; i < next.size(); ++i) {
        const AgentListEntry &target = next.at(i);
        const int curIdx = indexOfKey(target.rowKey);
        if (curIdx < 0) {
            beginInsertRows(QModelIndex(), i, i);
            m_entries.insert(i, target);
            endInsertRows();
        } else {
            if (curIdx != i) {
                const int dest = curIdx < i ? i + 1 : i;
                beginMoveRows(QModelIndex(), curIdx, curIdx, QModelIndex(), dest);
                m_entries.move(curIdx, i);
                endMoveRows();
            }
            if (!m_entries.at(i).sameContent(target)) {
                m_entries[i] = target;
                const QModelIndex idx = index(i, 0);
                Q_EMIT dataChanged(idx, idx);
            }
        }
    }
}

} // namespace Taos::Apps
