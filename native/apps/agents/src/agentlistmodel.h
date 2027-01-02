// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once

#include <QAbstractListModel>
#include <QVariantList>
#include <QVariantMap>

namespace Taos::Apps {

struct AgentListEntry {
    QString rowKey;
    QString rowKind; // "group", "not-grouped", or "agent"

    // Agent fields
    QString id;
    QString name;
    QString title;
    QString agentState;
    QString busy;
    QString actionError;
    QString ownerLabel;
    QString colour;
    QString deviceName;
    QString deviceKind;
    QString deviceReach;
    QVariantList labels;

    // Group heading fields
    int groupId = 0;
    QString groupName;
    QString groupColour;
    int groupCount = 0;
    bool groupCollapsed = false;
    int groupIndex = -1;

    bool sameContent(const AgentListEntry &o) const;
};

/// Diff-updated flat list model backing AgentList.qml.
/// Updates rows in place by stable rowKey (remove/move/insert/dataChanged) and
/// never calls beginResetModel() on refresh/poll so focus and presses survive.
class AgentListModel : public QAbstractListModel
{
    Q_OBJECT
public:
    enum Roles {
        RowKeyRole = Qt::UserRole + 1,
        RowKindRole,
        IdRole,
        NameRole,
        TitleRole,
        AgentStateRole,
        BusyRole,
        ActionErrorRole,
        OwnerLabelRole,
        ColourRole,
        DeviceNameRole,
        DeviceKindRole,
        DeviceReachRole,
        LabelsRole,
        GroupIdRole,
        GroupNameRole,
        GroupColourRole,
        GroupCountRole,
        GroupCollapsedRole,
        GroupIndexRole,
    };

    explicit AgentListModel(QObject *parent = nullptr);

    int rowCount(const QModelIndex &parent = QModelIndex()) const override;
    QVariant data(const QModelIndex &index, int role = Qt::DisplayRole) const override;
    QHash<int, QByteArray> roleNames() const override;

    void setEntries(const QList<AgentListEntry> &next);
    int indexOfKey(const QString &key) const;
    const QList<AgentListEntry> &entries() const { return m_entries; }

private:
    QList<AgentListEntry> m_entries;
};

} // namespace Taos::Apps
