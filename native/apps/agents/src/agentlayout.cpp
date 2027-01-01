// SPDX-License-Identifier: AGPL-3.0-or-later
#include "agentdirectory.h"

#include <QJsonArray>
#include <QSet>
#include <algorithm>

using namespace Qt::StringLiterals;

namespace Taos::Apps {

namespace {
struct AgentSortEntry {
    QString id;
    QString shownName;
    int groupId = 0;
    bool hasPosition = false;
    int position = 0;
};

bool agentLessThan(const AgentSortEntry &a, const AgentSortEntry &b)
{
    if (a.hasPosition != b.hasPosition)
        return a.hasPosition;
    if (a.hasPosition && a.position != b.position)
        return a.position < b.position;
    const int c = a.shownName.toLower().compare(b.shownName.toLower());
    if (c != 0)
        return c < 0;
    return a.id < b.id;
}
} // namespace

bool AgentDirectory::isGroupWriteBusy() const
{
    if (m_inFlightGroupStructural)
        return true;
    for (const ViewWriteOp &op : m_viewWriteQueue) {
        if (op.isGroupStructural)
            return true;
    }
    return false;
}

void AgentDirectory::applyViewSnapshot(const QJsonObject &snap)
{
    if (snap.contains(u"revision"_s))
        m_viewRevision = snap.value(u"revision"_s).toInt();

    QHash<QString, QJsonObject> agentUpdates;
    for (const QJsonValue &av : snap.value(u"agents"_s).toArray()) {
        const QJsonObject ao = av.toObject();
        const QString aid = ao.value(u"agent_id"_s).toString();
        if (!aid.isEmpty())
            agentUpdates.insert(aid, ao);
    }

    QHash<int, int> groupCounts;
    if (m_model && !agentUpdates.isEmpty()) {
        QJsonArray nextRows;
        for (int i = 0; i < m_model->rowCount(); ++i) {
            QJsonObject row = m_model->row(i);
            const QString id = row.value(u"id"_s).toString();
            if (agentUpdates.contains(id)) {
                const QJsonObject u = agentUpdates.value(id);
                if (u.contains(u"group_id"_s))
                    row.insert(u"group_id"_s, u.value(u"group_id"_s));
                if (u.contains(u"position"_s))
                    row.insert(u"position"_s, u.value(u"position"_s));
                if (u.contains(u"colour"_s))
                    row.insert(u"colour"_s, u.value(u"colour"_s));
                if (u.contains(u"shown_name"_s) && !u.value(u"shown_name"_s).toString().isEmpty())
                    row.insert(u"shown_name"_s, u.value(u"shown_name"_s));
            }
            if (id != u"taos-agent"_s) {
                const int gid = row.value(u"group_id"_s).toInt(0);
                if (gid > 0)
                    groupCounts[gid] = groupCounts.value(gid, 0) + 1;
            }
            nextRows.append(row);
        }
        m_model->setRows(nextRows);
    }

    QList<QVariantMap> parsedGroups;
    for (const QJsonValue &gv : snap.value(u"groups"_s).toArray()) {
        const QJsonObject go = gv.toObject();
        const int gid = go.value(u"id"_s).toInt();
        if (gid <= 0)
            continue;
        parsedGroups.append(QVariantMap{
            {u"id"_s, gid},
            {u"name"_s, go.value(u"name"_s).toString()},
            {u"colour"_s, go.value(u"colour"_s).toString()},
            {u"position"_s, go.value(u"position"_s).toInt()},
            {u"collapsed"_s, go.value(u"collapsed"_s).toBool(false)},
            {u"count"_s, groupCounts.value(gid, 0)},
        });
    }
    std::sort(parsedGroups.begin(), parsedGroups.end(), [](const QVariantMap &a, const QVariantMap &b) {
        const int pa = a.value(u"position"_s).toInt();
        const int pb = b.value(u"position"_s).toInt();
        if (pa != pb)
            return pa < pb;
        return a.value(u"id"_s).toInt() < b.value(u"id"_s).toInt();
    });
    m_groups.clear();
    for (const QVariantMap &g : parsedGroups)
        m_groups.append(g);

    rebuildFlatModel();
    ++m_revision;
    Q_EMIT stateChanged();
    Q_EMIT viewChanged();
}

void AgentDirectory::commitWantedLayout(const QList<QPair<int, QStringList>> &groups,
                                        const QStringList &ungrouped)
{
    m_wantedLayout.active = true;
    m_wantedLayout.groups = groups;
    m_wantedLayout.ungrouped = ungrouped;

    // Update effective m_groups order and counts immediately for UI responsiveness.
    QHash<int, QVariantMap> groupMap;
    for (const QVariant &gv : m_groups) {
        const QVariantMap gm = gv.toMap();
        groupMap.insert(gm.value(u"id"_s).toInt(), gm);
    }
    QVariantList reordered;
    for (int i = 0; i < groups.size(); ++i) {
        const int gid = groups.at(i).first;
        if (groupMap.contains(gid)) {
            QVariantMap gm = groupMap.value(gid);
            gm.insert(u"position"_s, i);
            gm.insert(u"count"_s, groups.at(i).second.size());
            reordered.append(gm);
        }
    }
    if (!reordered.isEmpty())
        m_groups = reordered;

    rebuildFlatModel();
    ++m_revision;
    Q_EMIT stateChanged();
    Q_EMIT viewChanged();
}

void AgentDirectory::clearWantedLayout()
{
    m_wantedLayout.active = false;
    m_wantedLayout.groups.clear();
    m_wantedLayout.ungrouped.clear();
    rebuildFlatModel();
}

void AgentDirectory::rebuildFlatModel()
{
    if (!m_flatModel || !m_proxy)
        return;

    const bool filterActive = !m_text.isEmpty() || !m_state.isEmpty() || !m_device.isEmpty() || m_labelFilter > 0;
    const int nProxy = m_proxy->rowCount();
    const bool useCustomGroups = !m_groups.isEmpty() && !m_group;

    auto entryFromProxyRow = [this](int pr) {
        AgentListEntry e;
        const QModelIndex idx = m_proxy->index(pr, 0);
        auto roleVal = [this, &idx](const char *role) {
            const int r = m_proxy->roleOf(role);
            return r >= 0 ? m_proxy->data(idx, r) : QVariant();
        };
        e.rowKind = u"agent"_s;
        e.id = roleVal("id").toString();
        e.name = roleVal("name").toString();
        e.rowKey = (e.name == u"taos-agent"_s) ? u"taos-agent"_s : (u"agent:"_s + e.name);
        e.title = roleVal("title").toString();
        e.agentState = roleVal("agentState").toString();
        e.busy = roleVal("busy").toString();
        e.actionError = roleVal("actionError").toString();
        e.ownerLabel = roleVal("ownerLabel").toString();
        e.colour = roleVal("colour").toString();
        e.deviceName = roleVal("deviceName").toString();
        e.deviceKind = roleVal("deviceKind").toString();
        e.deviceReach = roleVal("deviceReach").toString();
        e.labels = roleVal("labels").toList();
        e.groupId = roleVal("group_id").toInt(0);
        return e;
    };

    QList<AgentListEntry> out;
    if (!useCustomGroups) {
        for (int i = 0; i < nProxy; ++i)
            out.append(entryFromProxyRow(i));
        m_flatModel->setEntries(out);
        return;
    }

    // Index all visible proxy agents by id and preserve taOS Agent pinned first.
    QHash<QString, AgentListEntry> byId;
    QStringList proxyIds;
    bool hasTaos = false;
    AgentListEntry taosEntry;
    for (int i = 0; i < nProxy; ++i) {
        AgentListEntry e = entryFromProxyRow(i);
        if (e.name == u"taos-agent"_s || e.id == u"taos-agent"_s) {
            hasTaos = true;
            taosEntry = e;
            continue;
        }
        byId.insert(e.id, e);
        proxyIds.append(e.id);
    }
    if (hasTaos)
        out.append(taosEntry);

    QList<QPair<int, QStringList>> layoutGroups;
    QStringList layoutUngrouped;
    buildVisibleLayout(layoutGroups, layoutUngrouped);

    QHash<int, QVariantMap> groupMeta;
    for (const QVariant &gv : m_groups) {
        const QVariantMap gm = gv.toMap();
        groupMeta.insert(gm.value(u"id"_s).toInt(), gm);
    }

    QSet<QString> placed;
    for (int gi = 0; gi < layoutGroups.size(); ++gi) {
        const int gid = layoutGroups.at(gi).first;
        const QVariantMap gm = groupMeta.value(gid);
        QList<AgentListEntry> members;
        for (const QString &aid : layoutGroups.at(gi).second) {
            if (byId.contains(aid)) {
                AgentListEntry e = byId.value(aid);
                e.groupId = gid;
                members.append(e);
                placed.insert(aid);
            }
        }
        if (filterActive && members.isEmpty())
            continue;
        AgentListEntry head;
        head.rowKey = u"group:"_s + QString::number(gid);
        head.rowKind = u"group"_s;
        head.groupId = gid;
        head.groupName = gm.value(u"name"_s).toString();
        head.groupColour = gm.value(u"colour"_s).toString();
        head.groupCount = filterActive ? members.size() : layoutGroups.at(gi).second.size();
        head.groupCollapsed = gm.value(u"collapsed"_s).toBool();
        head.groupIndex = gi;
        out.append(head);
        if (!head.groupCollapsed) {
            for (const AgentListEntry &m : members)
                out.append(m);
        }
    }

    QList<AgentListEntry> loose;
    for (const QString &aid : layoutUngrouped) {
        if (byId.contains(aid) && !placed.contains(aid)) {
            AgentListEntry e = byId.value(aid);
            e.groupId = 0;
            loose.append(e);
            placed.insert(aid);
        }
    }
    for (const QString &aid : proxyIds) {
        if (!placed.contains(aid)) {
            AgentListEntry e = byId.value(aid);
            e.groupId = 0;
            loose.append(e);
        }
    }
    if (!loose.isEmpty()) {
        AgentListEntry head;
        head.rowKey = u"not-grouped"_s;
        head.rowKind = u"not-grouped"_s;
        head.groupId = 0;
        head.groupName = tr("Not grouped");
        head.groupCount = loose.size();
        head.groupCollapsed = m_notGroupedCollapsed;
        out.append(head);
        if (!m_notGroupedCollapsed) {
            for (const AgentListEntry &m : loose)
                out.append(m);
        }
    }

    m_flatModel->setEntries(out);
}

void AgentDirectory::buildVisibleLayout(QList<QPair<int, QStringList>> &groupsOut, QStringList &ungroupedOut) const
{
    if (m_wantedLayout.active) {
        groupsOut = m_wantedLayout.groups;
        ungroupedOut = m_wantedLayout.ungrouped;
        return;
    }
    groupsOut.clear();
    ungroupedOut.clear();
    QHash<int, int> groupIndex;
    QSet<int> validGroups;
    for (const QVariant &gv : m_groups) {
        const QVariantMap gm = gv.toMap();
        const int gid = gm.value(u"id"_s).toInt();
        if (gid > 0 && !validGroups.contains(gid)) {
            validGroups.insert(gid);
            groupIndex.insert(gid, groupsOut.size());
            groupsOut.append(QPair<int, QStringList>(gid, QStringList{}));
        }
    }
    if (!m_model)
        return;

    QHash<int, QList<AgentSortEntry>> byGroup;
    QList<AgentSortEntry> loose;
    for (int i = 0; i < m_model->rowCount(); ++i) {
        const QJsonObject row = m_model->row(i);
        const QString id = row.value(u"id"_s).toString();
        const QString name = row.value(u"name"_s).toString();
        // taOS Agent stays pinned at the top and is never included in layout calls.
        if (id.isEmpty() || id == u"taos-agent"_s || name == u"taos-agent"_s)
            continue;
        if (row.value(u"hidden"_s).toBool(false))
            continue;
        AgentSortEntry e;
        e.id = id;
        e.shownName = row.value(u"shown_name"_s).toString();
        if (e.shownName.isEmpty())
            e.shownName = name;
        const QJsonValue gv = row.value(u"group_id"_s);
        e.groupId = (gv.isNull() || gv.isUndefined()) ? 0 : gv.toInt(0);
        const QJsonValue pv = row.value(u"position"_s);
        if (!pv.isNull() && !pv.isUndefined() && pv.isDouble()) {
            e.hasPosition = true;
            e.position = pv.toInt();
        }
        if (e.groupId > 0 && validGroups.contains(e.groupId))
            byGroup[e.groupId].append(e);
        else
            loose.append(e);
    }

    for (auto &pair : groupsOut) {
        auto &members = byGroup[pair.first];
        std::sort(members.begin(), members.end(), agentLessThan);
        for (const AgentSortEntry &e : members)
            pair.second.append(e.id);
    }
    std::sort(loose.begin(), loose.end(), agentLessThan);
    for (const AgentSortEntry &e : loose)
        ungroupedOut.append(e.id);
}

void AgentDirectory::enqueueLayoutFromLists(int expectedRevision,
                                            const QList<QPair<int, QStringList>> &groups,
                                            const QStringList &ungrouped,
                                            bool recordUndo, bool isUndo,
                                            const QString &undoLabel,
                                            const QList<QPair<int, QStringList>> &undoGroups,
                                            const QStringList &undoUngrouped)
{
    QJsonArray groupsJson;
    for (const auto &pair : groups) {
        QJsonArray members;
        for (const QString &aid : pair.second) {
            if (!aid.isEmpty() && aid != u"taos-agent"_s)
                members.append(aid);
        }
        groupsJson.append(QJsonObject{{u"id"_s, pair.first}, {u"agents"_s, members}});
    }
    QJsonArray ungroupedJson;
    for (const QString &aid : ungrouped) {
        if (!aid.isEmpty() && aid != u"taos-agent"_s)
            ungroupedJson.append(aid);
    }

    commitWantedLayout(groups, ungrouped);
    ViewWriteOp op;
    op.method = u"PUT"_s;
    op.path = u"/api/agents/view/layout"_s;
    op.body = QJsonObject{
        {u"revision"_s, expectedRevision},
        {u"groups"_s, groupsJson},
        {u"ungrouped"_s, ungroupedJson},
    };
    op.isLayout = true;
    op.expectedRevision = expectedRevision;
    op.recordUndo = recordUndo;
    op.isUndo = isUndo;
    op.undoLabel = undoLabel;
    op.undoGroups = undoGroups;
    op.undoUngrouped = undoUngrouped;
    enqueueViewWrite(std::move(op));
}

void AgentDirectory::putLayout(int expectedRevision, const QVariantList &groups, const QVariantList &ungrouped)
{
    QList<QPair<int, QStringList>> gList;
    for (const QVariant &gv : groups) {
        const QVariantMap gm = gv.toMap();
        const int gid = gm.value(u"id"_s).toInt();
        if (gid <= 0)
            continue;
        QStringList members;
        for (const QVariant &mv : gm.value(u"agents"_s).toList()) {
            const QString aid = mv.toString();
            if (!aid.isEmpty() && aid != u"taos-agent"_s)
                members.append(aid);
        }
        gList.append({gid, members});
    }
    QStringList uList;
    for (const QVariant &uv : ungrouped) {
        const QString aid = uv.toString();
        if (!aid.isEmpty() && aid != u"taos-agent"_s)
            uList.append(aid);
    }
    enqueueLayoutFromLists(expectedRevision, gList, uList);
}

void AgentDirectory::createGroup(const QString &name, const QString &colour, const QVariantList &agentIds)
{
    const QString trimmed = name.trimmed();
    if (trimmed.isEmpty())
        return;
    QJsonArray members;
    for (const QVariant &v : agentIds) {
        const QString aid = v.toString();
        if (!aid.isEmpty() && aid != u"taos-agent"_s)
            members.append(aid);
    }
    ViewWriteOp op;
    op.method = u"POST"_s;
    op.path = u"/api/agents/view/groups"_s;
    op.body = QJsonObject{{u"name"_s, trimmed}, {u"colour"_s, colour.trimmed()}, {u"agents"_s, members}};
    op.isGroupStructural = true;
    enqueueViewWrite(std::move(op));
}

void AgentDirectory::patchGroup(int groupId, const QJsonObject &body)
{
    if (groupId <= 0 || body.isEmpty())
        return;
    ViewWriteOp op;
    op.method = u"PATCH"_s;
    op.path = u"/api/agents/view/groups/"_s + QString::number(groupId);
    op.body = body;
    enqueueViewWrite(std::move(op));
}

void AgentDirectory::renameGroup(int groupId, const QString &name)
{
    const QString trimmed = name.trimmed();
    if (trimmed.isEmpty())
        return;
    patchGroup(groupId, QJsonObject{{u"name"_s, trimmed}});
}

void AgentDirectory::setGroupColour(int groupId, const QString &colour)
{
    patchGroup(groupId, QJsonObject{{u"colour"_s, colour.trimmed()}});
}

void AgentDirectory::setGroupCollapsed(int groupId, bool collapsed)
{
    if (groupId <= 0)
        return;
    for (int i = 0; i < m_groups.size(); ++i) {
        QVariantMap gm = m_groups.at(i).toMap();
        if (gm.value(u"id"_s).toInt() == groupId) {
            gm.insert(u"collapsed"_s, collapsed);
            m_groups[i] = gm;
            rebuildFlatModel();
            ++m_revision;
            Q_EMIT stateChanged();
            Q_EMIT viewChanged();
            break;
        }
    }
    patchGroup(groupId, QJsonObject{{u"collapsed"_s, collapsed}});
}

void AgentDirectory::deleteGroup(int groupId)
{
    if (groupId <= 0)
        return;
    ViewWriteOp op;
    op.method = u"DELETE"_s;
    op.path = u"/api/agents/view/groups/"_s + QString::number(groupId);
    op.isGroupStructural = true;
    enqueueViewWrite(std::move(op));
}

void AgentDirectory::addAgentToGroup(const QString &agentId, int groupId)
{
    if (agentId.isEmpty() || agentId == u"taos-agent"_s || groupId <= 0)
        return;
    QList<QPair<int, QStringList>> groups;
    QStringList ungrouped;
    buildVisibleLayout(groups, ungrouped);
    ungrouped.removeAll(agentId);
    bool targetExists = false;
    for (auto &pair : groups) {
        pair.second.removeAll(agentId);
        if (pair.first == groupId) {
            pair.second.append(agentId);
            targetExists = true;
        }
    }
    if (!targetExists)
        return;
    enqueueLayoutFromLists(m_viewRevision, groups, ungrouped);
}

void AgentDirectory::removeAgentFromGroup(const QString &agentId)
{
    if (agentId.isEmpty() || agentId == u"taos-agent"_s)
        return;
    QList<QPair<int, QStringList>> groups;
    QStringList ungrouped;
    buildVisibleLayout(groups, ungrouped);
    bool removed = false;
    for (auto &pair : groups) {
        if (pair.second.removeAll(agentId) > 0)
            removed = true;
    }
    if (!removed && ungrouped.contains(agentId))
        return;
    if (!ungrouped.contains(agentId))
        ungrouped.append(agentId);
    enqueueLayoutFromLists(m_viewRevision, groups, ungrouped);
}

bool AgentDirectory::canMoveAgentUp(const QString &agentId) const
{
    if (agentId.isEmpty() || agentId == u"taos-agent"_s)
        return false;
    QList<QPair<int, QStringList>> groups;
    QStringList ungrouped;
    buildVisibleLayout(groups, ungrouped);
    for (const auto &pair : groups) {
        const int idx = pair.second.indexOf(agentId);
        if (idx >= 0)
            return idx > 0;
    }
    const int idx = ungrouped.indexOf(agentId);
    return idx > 0;
}

bool AgentDirectory::canMoveAgentDown(const QString &agentId) const
{
    if (agentId.isEmpty() || agentId == u"taos-agent"_s)
        return false;
    QList<QPair<int, QStringList>> groups;
    QStringList ungrouped;
    buildVisibleLayout(groups, ungrouped);
    for (const auto &pair : groups) {
        const int idx = pair.second.indexOf(agentId);
        if (idx >= 0)
            return idx < pair.second.size() - 1;
    }
    const int idx = ungrouped.indexOf(agentId);
    return idx >= 0 && idx < ungrouped.size() - 1;
}

void AgentDirectory::moveAgentUp(const QString &agentId)
{
    if (agentId.isEmpty() || agentId == u"taos-agent"_s)
        return;
    QList<QPair<int, QStringList>> groups;
    QStringList ungrouped;
    buildVisibleLayout(groups, ungrouped);
    for (auto &pair : groups) {
        const int idx = pair.second.indexOf(agentId);
        if (idx > 0) {
            pair.second.swapItemsAt(idx - 1, idx);
            enqueueLayoutFromLists(m_viewRevision, groups, ungrouped);
            return;
        }
        if (idx == 0)
            return;
    }
    const int idx = ungrouped.indexOf(agentId);
    if (idx > 0) {
        ungrouped.swapItemsAt(idx - 1, idx);
        enqueueLayoutFromLists(m_viewRevision, groups, ungrouped);
    }
}

void AgentDirectory::moveAgentDown(const QString &agentId)
{
    if (agentId.isEmpty() || agentId == u"taos-agent"_s)
        return;
    QList<QPair<int, QStringList>> groups;
    QStringList ungrouped;
    buildVisibleLayout(groups, ungrouped);
    for (auto &pair : groups) {
        const int idx = pair.second.indexOf(agentId);
        if (idx >= 0 && idx < pair.second.size() - 1) {
            pair.second.swapItemsAt(idx, idx + 1);
            enqueueLayoutFromLists(m_viewRevision, groups, ungrouped);
            return;
        }
        if (idx >= 0)
            return;
    }
    const int idx = ungrouped.indexOf(agentId);
    if (idx >= 0 && idx < ungrouped.size() - 1) {
        ungrouped.swapItemsAt(idx, idx + 1);
        enqueueLayoutFromLists(m_viewRevision, groups, ungrouped);
    }
}

bool AgentDirectory::canMoveGroupUp(int groupId) const
{
    QList<QPair<int, QStringList>> groups;
    QStringList ungrouped;
    buildVisibleLayout(groups, ungrouped);
    for (int i = 0; i < groups.size(); ++i) {
        if (groups.at(i).first == groupId)
            return i > 0;
    }
    return false;
}

bool AgentDirectory::canMoveGroupDown(int groupId) const
{
    QList<QPair<int, QStringList>> groups;
    QStringList ungrouped;
    buildVisibleLayout(groups, ungrouped);
    for (int i = 0; i < groups.size(); ++i) {
        if (groups.at(i).first == groupId)
            return i < groups.size() - 1;
    }
    return false;
}

void AgentDirectory::moveGroupUp(int groupId)
{
    QList<QPair<int, QStringList>> groups;
    QStringList ungrouped;
    buildVisibleLayout(groups, ungrouped);
    for (int i = 1; i < groups.size(); ++i) {
        if (groups.at(i).first == groupId) {
            groups.swapItemsAt(i - 1, i);
            enqueueLayoutFromLists(m_viewRevision, groups, ungrouped);
            return;
        }
    }
}

void AgentDirectory::moveGroupDown(int groupId)
{
    QList<QPair<int, QStringList>> groups;
    QStringList ungrouped;
    buildVisibleLayout(groups, ungrouped);
    for (int i = 0; i < groups.size() - 1; ++i) {
        if (groups.at(i).first == groupId) {
            groups.swapItemsAt(i, i + 1);
            enqueueLayoutFromLists(m_viewRevision, groups, ungrouped);
            return;
        }
    }
}

void AgentDirectory::clearUndo()
{
    if (!m_undo.available)
        return;
    m_undo = {};
    Q_EMIT undoChanged();
}

void AgentDirectory::dismissUndo()
{
    clearUndo();
}

void AgentDirectory::beginDrag()
{
    m_dragBaseRevision = m_viewRevision;
    m_hasDeferredLoaded = false;
    m_deferredObj = {};
    m_deferredFetchSeq = 0;
    if (!m_dragging) {
        m_dragging = true;
        Q_EMIT dragChanged();
    }
}

void AgentDirectory::cancelDrag()
{
    if (!m_dragging)
        return;
    m_dragging = false;
    Q_EMIT dragChanged();
    if (m_hasDeferredLoaded) {
        const QJsonObject obj = m_deferredObj;
        const int seq = m_deferredFetchSeq;
        m_hasDeferredLoaded = false;
        m_deferredObj = {};
        m_deferredFetchSeq = 0;
        onLoaded(obj, seq);
    }
}

bool AgentDirectory::flatModelContainsKey(const QString &rowKey) const
{
    if (!m_flatModel || rowKey.isEmpty())
        return false;
    return m_flatModel->indexOfKey(rowKey) >= 0;
}

QVariantMap AgentDirectory::flatRowInfo(int flatRow) const
{
    if (!m_flatModel)
        return {};
    const auto &entries = m_flatModel->entries();
    if (flatRow < 0 || flatRow >= entries.size())
        return {};
    const AgentListEntry &e = entries.at(flatRow);
    return QVariantMap{
        {u"rowKey"_s, e.rowKey},
        {u"rowKind"_s, e.rowKind},
        {u"id"_s, e.id},
        {u"name"_s, e.name},
        {u"title"_s, e.title},
        {u"groupId"_s, e.groupId},
        {u"groupName"_s, e.groupName},
        {u"groupColour"_s, e.groupColour},
    };
}

QVariantMap AgentDirectory::dropTargetForFlatRow(int flatRow, bool lowerHalf, bool draggingGroup) const
{
    QVariantMap out{
        {u"targetGroupId"_s, -1},
        {u"targetIndex"_s, 0},
        {u"onHeader"_s, false},
        {u"lineAfterRow"_s, -1},
    };
    if (!m_flatModel)
        return out;
    const auto &entries = m_flatModel->entries();
    const int n = entries.size();
    if (n == 0)
        return out;

    // Never allow dropping above taOS Agent.
    int firstNonTaos = 0;
    while (firstNonTaos < n && entries.at(firstNonTaos).rowKey == u"taos-agent"_s)
        ++firstNonTaos;
    if (firstNonTaos >= n)
        return out;

    int row = qBound(firstNonTaos, flatRow, n - 1);
    const AgentListEntry &cur = entries.at(row);

    if (draggingGroup) {
        int groupIdx = 0;
        int curGroupIdx = -1;
        int lastRowOfPrevGroup = -1;
        int firstRowOfGroup = -1;
        int seenGroups = 0;
        for (int i = firstNonTaos; i < n; ++i) {
            const AgentListEntry &e = entries.at(i);
            if (e.rowKind == u"group"_s) {
                ++seenGroups;
                if (i <= row) {
                    curGroupIdx = seenGroups - 1;
                    firstRowOfGroup = i;
                }
            } else if (e.rowKind == u"not-grouped"_s) {
                break;
            }
            if (curGroupIdx >= 0 && e.rowKind != u"not-grouped"_s) {
                // Track the last visible member of the group containing `row`.
                bool inSameGroup = (i == firstRowOfGroup) || (e.rowKind == u"agent"_s);
                if (inSameGroup && i >= firstRowOfGroup)
                    lastRowOfPrevGroup = i;
            }
        }
        if (seenGroups == 0)
            return out;
        if (curGroupIdx < 0)
            return out;
        if (lowerHalf) {
            groupIdx = curGroupIdx + 1;
            // Find the last row belonging to curGroupIdx (heading + all its visible members).
            int endRow = firstRowOfGroup;
            for (int i = firstRowOfGroup + 1; i < n; ++i) {
                if (entries.at(i).rowKind == u"agent"_s)
                    endRow = i;
                else
                    break;
            }
            out.insert(u"targetGroupId"_s, cur.groupId);
            out.insert(u"targetIndex"_s, groupIdx);
            out.insert(u"onHeader"_s, false);
            out.insert(u"lineAfterRow"_s, endRow);
        } else {
            groupIdx = curGroupIdx;
            out.insert(u"targetGroupId"_s, cur.groupId);
            out.insert(u"targetIndex"_s, groupIdx);
            out.insert(u"onHeader"_s, false);
            out.insert(u"lineAfterRow"_s, firstRowOfGroup - 1);
        }
        return out;
    }

    // Dragging an agent: determine owning groupId and member index purely from m_flatModel.
    if (cur.rowKind == u"group"_s) {
        out.insert(u"targetGroupId"_s, cur.groupId);
        out.insert(u"targetIndex"_s, 0);
        out.insert(u"onHeader"_s, true);
        out.insert(u"lineAfterRow"_s, -1);
        return out;
    }
    if (cur.rowKind == u"not-grouped"_s) {
        out.insert(u"targetGroupId"_s, 0);
        out.insert(u"targetIndex"_s, 0);
        out.insert(u"onHeader"_s, true);
        out.insert(u"lineAfterRow"_s, -1);
        return out;
    }

    // cur.rowKind == "agent": walk back to find its heading and count preceding members.
    int ownerGroupId = cur.groupId;
    int memberIdx = 0;
    for (int i = row - 1; i >= firstNonTaos; --i) {
        const AgentListEntry &prev = entries.at(i);
        if (prev.rowKind == u"group"_s) {
            ownerGroupId = prev.groupId;
            break;
        }
        if (prev.rowKind == u"not-grouped"_s) {
            ownerGroupId = 0;
            break;
        }
        if (prev.rowKind == u"agent"_s)
            ++memberIdx;
    }
    out.insert(u"targetGroupId"_s, ownerGroupId);
    out.insert(u"targetIndex"_s, lowerHalf ? memberIdx + 1 : memberIdx);
    out.insert(u"onHeader"_s, false);
    out.insert(u"lineAfterRow"_s, lowerHalf ? row : row - 1);
    return out;
}

void AgentDirectory::dropAgentAt(const QString &agentId, int targetGroupId, int targetIndexInGroup)
{
    if (agentId.isEmpty() || agentId == u"taos-agent"_s || m_incomplete || isGroupWriteBusy()) {
        cancelDrag();
        return;
    }
    const int baseRev = m_dragging ? m_dragBaseRevision : m_viewRevision;

    QList<QPair<int, QStringList>> prevGroups;
    QStringList prevUngrouped;
    buildVisibleLayout(prevGroups, prevUngrouped);

    int curGroupId = -1;
    int curIdx = -1;
    for (const auto &pair : prevGroups) {
        const int idx = pair.second.indexOf(agentId);
        if (idx >= 0) {
            curGroupId = pair.first;
            curIdx = idx;
            break;
        }
    }
    if (curGroupId < 0) {
        const int idx = prevUngrouped.indexOf(agentId);
        if (idx >= 0) {
            curGroupId = 0;
            curIdx = idx;
        }
    }
    if (curGroupId < 0) {
        cancelDrag();
        return;
    }

    int targetPairIdx = -1;
    if (targetGroupId > 0) {
        for (int i = 0; i < prevGroups.size(); ++i) {
            if (prevGroups.at(i).first == targetGroupId) {
                targetPairIdx = i;
                break;
            }
        }
        if (targetPairIdx < 0) {
            cancelDrag();
            return;
        }
    }

    QList<QPair<int, QStringList>> nextGroups = prevGroups;
    QStringList nextUngrouped = prevUngrouped;
    if (curGroupId == 0) {
        nextUngrouped.removeAll(agentId);
    } else {
        for (auto &pair : nextGroups)
            pair.second.removeAll(agentId);
    }

    int insertIdx = targetIndexInGroup;
    if (curGroupId == targetGroupId && targetIndexInGroup > curIdx)
        insertIdx = targetIndexInGroup - 1;
    if (targetGroupId == 0) {
        insertIdx = qBound(0, insertIdx, nextUngrouped.size());
        nextUngrouped.insert(insertIdx, agentId);
    } else {
        auto &dest = nextGroups[targetPairIdx].second;
        insertIdx = qBound(0, insertIdx, dest.size());
        dest.insert(insertIdx, agentId);
    }

    if (nextGroups == prevGroups && nextUngrouped == prevUngrouped) {
        cancelDrag();
        return;
    }

    const bool wasDragging = m_dragging;
    m_dragging = false;
    m_hasDeferredLoaded = false;
    m_deferredObj = {};
    m_deferredFetchSeq = 0;
    if (wasDragging)
        Q_EMIT dragChanged();

    QString agentTitle = agentId;
    if (m_model) {
        for (int i = 0; i < m_model->rowCount(); ++i) {
            const QJsonObject row = m_model->row(i);
            if (row.value(u"id"_s).toString() == agentId) {
                const QString sn = row.value(u"shown_name"_s).toString();
                const QString dn = row.value(u"display_name"_s).toString();
                const QString nm = row.value(u"name"_s).toString();
                agentTitle = !sn.isEmpty() ? sn : (!dn.isEmpty() ? dn : (!nm.isEmpty() ? nm : agentId));
                break;
            }
        }
    }

    enqueueLayoutFromLists(baseRev, nextGroups, nextUngrouped,
                           /*recordUndo=*/true, /*isUndo=*/false,
                           tr("Moved %1").arg(agentTitle), prevGroups, prevUngrouped);
}

void AgentDirectory::dropGroupAt(int groupId, int targetGroupIndex)
{
    if (groupId <= 0 || m_incomplete || isGroupWriteBusy()) {
        cancelDrag();
        return;
    }
    const int baseRev = m_dragging ? m_dragBaseRevision : m_viewRevision;

    QList<QPair<int, QStringList>> prevGroups;
    QStringList prevUngrouped;
    buildVisibleLayout(prevGroups, prevUngrouped);

    int curIdx = -1;
    for (int i = 0; i < prevGroups.size(); ++i) {
        if (prevGroups.at(i).first == groupId) {
            curIdx = i;
            break;
        }
    }
    if (curIdx < 0) {
        cancelDrag();
        return;
    }

    QList<QPair<int, QStringList>> nextGroups = prevGroups;
    const auto moving = nextGroups.takeAt(curIdx);
    int insertIdx = (targetGroupIndex > curIdx) ? targetGroupIndex - 1 : targetGroupIndex;
    insertIdx = qBound(0, insertIdx, nextGroups.size());
    nextGroups.insert(insertIdx, moving);

    if (nextGroups == prevGroups) {
        cancelDrag();
        return;
    }

    const bool wasDragging = m_dragging;
    m_dragging = false;
    m_hasDeferredLoaded = false;
    m_deferredObj = {};
    m_deferredFetchSeq = 0;
    if (wasDragging)
        Q_EMIT dragChanged();

    QString gName = tr("group");
    for (const QVariant &gv : m_groups) {
        const QVariantMap gm = gv.toMap();
        if (gm.value(u"id"_s).toInt() == groupId) {
            gName = gm.value(u"name"_s).toString();
            break;
        }
    }

    enqueueLayoutFromLists(baseRev, nextGroups, prevUngrouped,
                           /*recordUndo=*/true, /*isUndo=*/false,
                           tr("Moved %1").arg(gName), prevGroups, prevUngrouped);
}

void AgentDirectory::undoLastDrag()
{
    if (!m_undo.available || m_incomplete || isGroupWriteBusy())
        return;
    const int expectedRev = m_undo.expectedRevision;
    const QList<QPair<int, QStringList>> groups = m_undo.groups;
    const QStringList ungrouped = m_undo.ungrouped;
    clearUndo();
    enqueueLayoutFromLists(expectedRev, groups, ungrouped,
                           /*recordUndo=*/false, /*isUndo=*/true);
}

} // namespace Taos::Apps
