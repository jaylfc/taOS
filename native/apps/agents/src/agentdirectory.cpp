// SPDX-License-Identifier: AGPL-3.0-or-later
#include "agentdirectory.h"

#include <QCoreApplication>
#include <QDesktopServices>
#include <QJsonArray>
#include <QProcess>
#include <QSettings>
#include <QStandardPaths>
#include <QUrl>
#include <QtQml/qqml.h>

using namespace Qt::StringLiterals;

namespace Taos::Apps {

namespace {
const QStringList kRoles = {u"id"_s, u"canonical_id"_s, u"name"_s, u"handle"_s, u"display_name"_s, u"shown_name"_s,
                            u"host"_s, u"color"_s, u"colour"_s, u"emoji"_s, u"framework"_s, u"origin"_s,
                            u"deployed"_s, u"model"_s, u"state"_s, u"status"_s, u"frozen"_s, u"vectors"_s,
                            u"paused"_s, u"owner_id"_s, u"actions"_s, u"protected"_s, u"device"_s, u"remote"_s,
                            u"machine"_s, u"container"_s, u"registry_canonical_id"_s, u"memory_mode"_s,
                            u"framework_version_sha"_s, u"labels"_s, u"labelIds"_s, u"ownName"_s,
                            u"group_id"_s, u"position"_s, u"hidden"_s};
const QStringList kVirtual = {u"title"_s, u"deviceName"_s, u"deviceKind"_s, u"deviceReach"_s, u"busy"_s,
                              u"actionError"_s, u"ownerLabel"_s, u"agentState"_s, u"chatModel"_s};
const QStringList kActions = {u"start"_s, u"stop"_s, u"restart"_s, u"pause"_s, u"resume"_s};
} // namespace

// ---- AgentProxy ----------------------------------------------------------------

AgentProxy::AgentProxy(QObject *parent) : QSortFilterProxyModel(parent)
{
    setDynamicSortFilter(true);
    setSortCaseSensitivity(Qt::CaseInsensitive);
}

void AgentProxy::setSourceModelChecked(QAbstractItemModel *m)
{
    setSourceModel(m);
    sort(0);
}

int AgentProxy::roleOf(const char *name) const
{
    const auto names = roleNames();
    for (auto it = names.cbegin(); it != names.cend(); ++it)
        if (it.value() == name)
            return it.key();
    return -1;
}

QHash<int, QByteArray> AgentProxy::roleNames() const
{
    QHash<int, QByteArray> r = sourceModel() ? sourceModel()->roleNames() : QHash<int, QByteArray>();
    for (int i = 0; i < kVirtual.size(); ++i)
        r.insert(kVirtualBase + i, kVirtual.at(i).toUtf8());
    return r;
}

QVariant AgentProxy::src(int sourceRow, const char *role) const
{
    if (!sourceModel())
        return {};
    const auto names = sourceModel()->roleNames();
    for (auto it = names.cbegin(); it != names.cend(); ++it)
        if (it.value() == role)
            return sourceModel()->data(sourceModel()->index(sourceRow, 0), it.key());
    return {};
}

void AgentProxy::setMachines(Taos::Machines *m)
{
    m_machines = m;
}

QString AgentProxy::deviceLabel(const QVariantMap &d) const
{
    return m_machines ? m_machines->label(d) : d.value(u"name"_s).toString();
}

int AgentProxy::deviceRank(const QVariantMap &d) const
{
    if (!m_machines)
        return 2;
    return m_machines->isHere(d) ? 0 : m_machines->isController(d) ? 1 : 2;
}

QVariant AgentProxy::data(const QModelIndex &index, int role) const
{
    if (!index.isValid() || role < kVirtualBase || role >= kVirtualBase + kVirtual.size())
        return QSortFilterProxyModel::data(index, role);
    const int sr = mapToSource(index).row();
    const QVariantMap dev = src(sr, "device").toMap();
    const QString name = src(sr, "name").toString();
    switch (role - kVirtualBase) {
    case 0: {
        const QString s = src(sr, "shown_name").toString();
        if (!s.isEmpty())
            return s;
        const QString d = src(sr, "display_name").toString();
        return d.isEmpty() ? name : d;
    }
    case 1: return deviceLabel(dev);
    case 2: return dev.value(u"kind"_s).toString();
    case 3: return dev.value(u"reach"_s).toString();
    case 4: return m_busy.value(name);
    case 5: return m_errors.value(name);
    case 6: return src(sr, "owner_id").toString();
    case 7: return src(sr, "state").toString();
    case 8: return src(sr, "model").toString();
    }
    return {};
}

void AgentProxy::setFilters(const QString &text, const QString &state, const QString &device, int labelId)
{
    m_text = text.trimmed().toLower();
    m_state = state;
    m_device = device;
    m_labelId = labelId;
    invalidateFilter();
}

void AgentProxy::setGroupByDevice(bool on)
{
    m_group = on;
    invalidate();
}

void AgentProxy::setBusy(const QString &name, const QString &action)
{
    if (action.isEmpty())
        m_busy.remove(name);
    else
        m_busy.insert(name, action);
    Q_EMIT dataChanged(index(0, 0), index(qMax(0, rowCount() - 1), 0), {kVirtualBase + 4});
}

void AgentProxy::setActionError(const QString &name, const QString &text)
{
    if (text.isEmpty())
        m_errors.remove(name);
    else
        m_errors.insert(name, text);
    Q_EMIT dataChanged(index(0, 0), index(qMax(0, rowCount() - 1), 0), {kVirtualBase + 5});
}

bool AgentProxy::filterAcceptsRow(int row, const QModelIndex &) const
{
    if (!m_state.isEmpty() && src(row, "state").toString() != m_state)
        return false;
    if (m_labelId > 0) {
        const QVariantList ids = src(row, "labelIds").toList();
        bool found = false;
        for (const QVariant &v : ids) {
            if (v.toInt() == m_labelId) {
                found = true;
                break;
            }
        }
        if (!found)
            return false;
    }
    const QVariantMap dev = src(row, "device").toMap();
    if (!m_device.isEmpty()) {
        const bool local = dev.value(u"local"_s).toBool();
        const bool deployed = src(row, "deployed").toBool();
        const QString dname = dev.value(u"name"_s).toString();
        if (m_device == u"@local"_s ? !local
            : m_device == u"@outside"_s ? (deployed || local || !dname.isEmpty())
            : (local || dname != m_device))
            return false;
    }
    if (m_text.isEmpty())
        return true;
    const QStringList hay = {src(row, "name").toString(), src(row, "shown_name").toString(),
                             src(row, "display_name").toString(), src(row, "handle").toString(),
                             src(row, "framework").toString(), src(row, "model").toString(),
                             deviceLabel(dev), src(row, "owner_id").toString()};
    for (const QString &h : hay)
        if (h.toLower().contains(m_text))
            return true;
    return false;
}

bool AgentProxy::lessThan(const QModelIndex &l, const QModelIndex &r) const
{
    if (m_group) {
        const QVariantMap dl = src(l.row(), "device").toMap(), dr = src(r.row(), "device").toMap();
        const int rl = deviceRank(dl), rr = deviceRank(dr);
        if (rl != rr)
            return rl < rr;
        const int c = dl.value(u"name"_s).toString().compare(dr.value(u"name"_s).toString(), Qt::CaseInsensitive);
        if (c != 0)
            return c < 0;
    }
    if (!m_group) {
        // Match server _sort_key: (position is None, position or 0, shown_name.casefold(), agent_id).
        const QVariant pl = src(l.row(), "position"), pr = src(r.row(), "position");
        const bool hasPl = pl.isValid() && !pl.isNull(), hasPr = pr.isValid() && !pr.isNull();
        if (hasPl != hasPr)
            return hasPl;
        if (hasPl && pl.toInt() != pr.toInt())
            return pl.toInt() < pr.toInt();
    }
    auto title = [this](int row) {
        const QString s = src(row, "shown_name").toString();
        if (!s.isEmpty())
            return s;
        const QString d = src(row, "display_name").toString();
        return d.isEmpty() ? src(row, "name").toString() : d;
    };
    const int c = title(l.row()).compare(title(r.row()), Qt::CaseInsensitive);
    if (c != 0)
        return c < 0;
    return src(l.row(), "id").toString() < src(r.row(), "id").toString();
}

// ---- AgentDirectory --------------------------------------------------------------

AgentDirectory::AgentDirectory(QObject *parent)
    : QObject(parent), m_proxy(new AgentProxy(this)), m_flatModel(new AgentListModel(this))
{
    m_notGroupedCollapsed = QSettings(u"taos"_s, u"taos-agents"_s).value(u"notGroupedCollapsed"_s, false).toBool();
    m_poll.setInterval(5000);
    connect(&m_poll, &QTimer::timeout, this, [this] {
        if (m_running && !m_loading)
            fetchDirectory();
    });
}

Taos::Client *AgentDirectory::client() const
{
    if (m_client)
        return m_client.data();
    if (m_session)
        return m_session->client();
    return Taos::defaultClient();
}

void AgentDirectory::setSession(Taos::Session *s)
{
    if (m_session == s)
        return;
    if (m_session)
        disconnect(m_session, nullptr, this, nullptr);
    m_session = s;
    if (s)
        connect(s, &Taos::Session::userChanged, this, [this] {
            // Admins also get the owner of every agent.
            if (m_running)
                fetchDirectory();
            Q_EMIT stateChanged();
        });
    Q_EMIT sessionChanged();
}

bool AgentDirectory::isAdmin() const
{
    return m_session && m_session->user().value(u"is_admin"_s).toBool();
}

void AgentDirectory::ensureQuery()
{
    if (m_model)
        return;
    Taos::Client *c = client();
    if (!c)
        return;
    m_model = new Taos::JsonListModel(kRoles, u"id"_s, this);
    m_machines = Taos::Machines::of(c);
    m_proxy->setMachines(m_machines);
    connect(m_machines, &Taos::Machines::changed, this, &AgentDirectory::machinesChanged);
    m_machines->refresh();
    m_proxy->setSourceModelChecked(m_model);
    m_stream = c->sharedOsEvents();
    if (m_stream) {
        m_live = m_stream->state() == Taos::EventStream::Live;
        connect(m_stream, &Taos::EventStream::stateChanged, this, [this](Taos::EventStream::State st) {
            const bool on = (st == Taos::EventStream::Live);
            if (m_live == on)
                return;
            m_live = on;
            Q_EMIT stateChanged();
        });
        connect(m_stream, &Taos::EventStream::connected, this, [this] {
            if (m_running)
                fetchDirectory();
        });
        connect(m_stream, &Taos::EventStream::eventReceived, this,
                [this](const QString &, const QString &, const QJsonValue &data) {
            const QString kind = data.toObject().value(u"kind"_s).toString();
            if (m_running && (kind == u"agents.status.changed"_s || kind == u"agents.view.changed"_s))
                fetchDirectory();
        });
        if (m_running)
            m_stream->start();
    }
    connect(m_proxy, &QAbstractItemModel::rowsInserted, this, [this] { rebuildFlatModel(); Q_EMIT viewChanged(); });
    connect(m_proxy, &QAbstractItemModel::rowsRemoved, this, [this] { rebuildFlatModel(); Q_EMIT viewChanged(); });
    connect(m_proxy, &QAbstractItemModel::modelReset, this, [this] { rebuildFlatModel(); Q_EMIT viewChanged(); });
    connect(m_proxy, &QAbstractItemModel::dataChanged, this, [this] { rebuildFlatModel(); });
}

void AgentDirectory::fetchDirectory()
{
    Taos::Client *c = client();
    if (!c)
        return;
    ensureQuery();
    if (m_loading) {
        m_pending = true;
        return;
    }
    m_loading = true;
    Q_EMIT stateChanged();
    const int fetchSeq = ++m_fetchSeq;
    c->call(u"agents.directory"_s, {{u"with_owners"_s, isAdmin()}})
        ->then(this, [this, fetchSeq](const Taos::Result &r) {
            m_loading = false;
            if (r.ok())
                onLoaded(r.value.toObject(), fetchSeq);
            else
                onFailed(r.error);
            if (m_pending && m_running) {
                m_pending = false;
                fetchDirectory();
            } else {
                m_pending = false;
            }
        });
}

void AgentDirectory::setRunning(bool on)
{
    if (m_running == on)
        return;
    m_running = on;
    if (on) {
        ensureQuery();
        fetchDirectory();
        loadTaosAgent();
        m_poll.start();
    } else {
        m_poll.stop();
        m_pending = false;
    }
    Q_EMIT runningChanged();
}

void AgentDirectory::refresh()
{
    if (m_machines)
        m_machines->refresh();
    fetchDirectory();
    loadTaosAgent();
}

void AgentDirectory::onLoaded(const QJsonObject &obj, int fetchSeq)
{
    // Drop stale directory reads that started before our last completed write whole.
    if (fetchSeq > 0 && fetchSeq <= m_lastWriteFetchSeq) {
        if (m_running && !m_viewWriteInFlight && m_viewWriteQueue.isEmpty())
            fetchDirectory();
        return;
    }
    if (m_machines)
        m_machines->refresh(); // a rename shows with the next list
    const QJsonArray incomplete = obj.value(u"incomplete"_s).toArray();
    QStringList missing;
    for (const QJsonValue &v : incomplete) {
        const QString part = v.toString();
        if (!part.isEmpty() && part != u"view"_s)
            missing << part;
    }
    if (!missing.isEmpty() && m_hasCompleteList) {
        // Keep the last complete list when one store cannot be read.
        m_incomplete = true;
        m_errorKind = u"incomplete"_s;
        m_errorText = tr("Agent list is incomplete (missing: %1). Showing the last complete list.").arg(missing.join(u", "_s));
        Q_EMIT stateChanged();
        return;
    }
    m_fallback = obj.value(u"fallback"_s).toBool(false);
    const bool staleFetch = (fetchSeq > 0 && fetchSeq <= m_lastWriteFetchSeq);
    if (!staleFetch && obj.contains(u"revision"_s))
        m_viewRevision = obj.value(u"revision"_s).toInt();
    m_incomplete = !missing.isEmpty();
    m_hiddenCount = obj.value(u"hidden_count"_s).toInt();
    m_otherOwnersCount = obj.value(u"other_owners_count"_s).toInt();
    // Parse view labels once so each agent row can hold resolved label objects alongside raw labelIds.
    QVariantList nextLabels;
    m_labelUsage.clear();
    QHash<int, QJsonObject> labelsById;
    for (const QJsonValue &lv : obj.value(u"labels"_s).toArray()) {
        const QJsonObject lo = lv.toObject();
        const int lid = lo.value(u"id"_s).toInt();
        if (lid <= 0)
            continue;
        const QString ltext = lo.value(u"text"_s).toString();
        const QString lcol = lo.value(u"colour"_s).toString();
        const QString tone = lcol.isEmpty() ? u"grey"_s : lcol;
        nextLabels.append(QVariantMap{{u"id"_s, lid},
                                      {u"text"_s, ltext},
                                      {u"colour"_s, lcol},
                                      {u"tone"_s, tone},
                                      {u"position"_s, lo.value(u"position"_s).toInt()}});
        labelsById.insert(lid, QJsonObject{{u"id"_s, lid},
                                           {u"text"_s, ltext},
                                           {u"colour"_s, lcol},
                                           {u"tone"_s, tone}});
    }
    const bool labelsChanged = (nextLabels != m_allLabels);
    m_allLabels = std::move(nextLabels);
    const QJsonArray raw = obj.value(u"agents"_s).toArray();
    // Pass 1: reserve "taos-agent" and every deployed agent's name (even hidden) so outside handles cannot collide.
    QSet<QString> usedNames = {u"taos-agent"_s};
    for (const QJsonValue &v : raw) {
        const QJsonObject row = v.toObject();
        if (row.value(u"deployed"_s).toBool(true)) {
            const QString dn = row.value(u"name"_s).toString();
            if (!dn.isEmpty())
                usedNames.insert(dn);
        }
    }
    QJsonArray normalized;
    QVariantList hiddenList;
    for (const QJsonValue &v : raw) {
        QJsonObject row = v.toObject();
        const bool deployed = row.value(u"deployed"_s).toBool(true);
        row.insert(u"deployed"_s, deployed);
        const QString id = row.value(u"id"_s).toString();
        QString name = row.value(u"name"_s).toString();
        if (!deployed) {
            QString candidate = name;
            if (candidate.isEmpty()) {
                const QString h = row.value(u"handle"_s).toString();
                candidate = h.startsWith(u'@') ? h.mid(1) : h;
            }
            if (candidate.isEmpty() || usedNames.contains(candidate))
                name = !id.isEmpty() ? id : candidate;
            else
                name = candidate;
            usedNames.insert(name);
            row.insert(u"name"_s, name);
            row.insert(u"actions"_s, QJsonArray{});
        } else {
            if (name.isEmpty()) {
                name = id;
                row.insert(u"name"_s, name);
            }
            // Keep only real lifecycle verbs; suspended/revoked allow stop only.
            static const QSet<QString> kLife = {u"start"_s, u"stop"_s, u"restart"_s, u"pause"_s, u"resume"_s};
            const QString dstatus = row.value(u"status"_s).toString();
            const bool stopOnly = (dstatus == u"suspended"_s || dstatus == u"revoked"_s);
            QJsonArray kept;
            for (const QJsonValue &av : row.value(u"actions"_s).toArray()) {
                const QString a = av.toString();
                if (!kLife.contains(a))
                    continue;
                if (stopOnly && a != u"stop"_s)
                    continue;
                kept.append(a);
            }
            row.insert(u"actions"_s, kept);
        }
        const QString effectiveId = id.isEmpty() ? name : id;
        const QString disp = row.value(u"display_name"_s).toString();
        const QString handle = row.value(u"handle"_s).toString();
        const QString ownName = !disp.isEmpty() ? disp : (!handle.isEmpty() ? handle : name);
        const QString shown = row.value(u"shown_name"_s).toString();
        // Count label usage across ALL agents (both visible and hidden) before skipping hidden rows.
        QSet<int> rowLabelIdsSeen;
        for (const QJsonValue &lv : row.value(u"labels"_s).toArray()) {
            const int lid = lv.isObject() ? lv.toObject().value(u"id"_s).toInt() : lv.toInt();
            if (lid > 0 && labelsById.contains(lid) && !rowLabelIdsSeen.contains(lid)) {
                rowLabelIdsSeen.insert(lid);
                m_labelUsage[lid] = m_labelUsage.value(lid, 0) + 1;
            }
        }
        if (row.value(u"hidden"_s).toBool(false)) {
            hiddenList.append(QVariantMap{{u"id"_s, effectiveId},
                                          {u"name"_s, name},
                                          {u"shownName"_s, shown.isEmpty() ? ownName : shown},
                                          {u"handle"_s, handle},
                                          {u"deployed"_s, deployed}});
            continue;
        }
        row.insert(u"id"_s, effectiveId);
        row.insert(u"ownName"_s, ownName);
        if (shown.isEmpty())
            row.insert(u"shown_name"_s, disp.isEmpty() ? name : disp);
        if (disp.isEmpty())
            row.insert(u"display_name"_s, row.value(u"shown_name"_s).toString());
        // Resolve row label IDs into label objects for display while keeping raw IDs for filtering.
        QJsonArray resolvedLabels;
        QJsonArray rawLabelIds;
        for (const QJsonValue &lv : row.value(u"labels"_s).toArray()) {
            if (lv.isObject()) {
                const QJsonObject lo = lv.toObject();
                const int lid = lo.value(u"id"_s).toInt();
                if (lid > 0) {
                    rawLabelIds.append(lid);
                    resolvedLabels.append(labelsById.contains(lid) ? labelsById.value(lid) : lo);
                }
            } else {
                const int lid = lv.toInt();
                if (lid > 0 && labelsById.contains(lid)) {
                    rawLabelIds.append(lid);
                    resolvedLabels.append(labelsById.value(lid));
                }
            }
        }
        row.insert(u"labels"_s, resolvedLabels);
        row.insert(u"labelIds"_s, rawLabelIds);
        normalized.append(row);
    }
    m_hiddenAgents = hiddenList;
    if (m_hiddenCount < m_hiddenAgents.size())
        m_hiddenCount = m_hiddenAgents.size();
    bool filterCleared = false;
    if (m_labelFilter > 0 && !labelsById.contains(m_labelFilter)) {
        m_labelFilter = 0;
        m_proxy->setFilters(m_text, m_state, m_device, 0);
        filterCleared = true;
    }
    // Retire optimistic m_wantedLabels entries only after a fetch started AFTER the last PATCH finished.
    for (auto it = m_wantedLabels.begin(); it != m_wantedLabels.end(); ) {
        const QString aid = it.key();
        bool busy = false;
        for (const ViewWriteOp &queued : m_viewWriteQueue) {
            if (queued.isLabelPatch && queued.labelAgentId == aid) {
                busy = true;
                break;
            }
        }
        if (!busy && !m_viewWriteInFlight && fetchSeq > m_wantedLabelSeq.value(aid, 0)) {
            m_wantedLabelSeq.remove(aid);
            it = m_wantedLabels.erase(it);
        } else {
            ++it;
        }
    }
    // Retire optimistic m_wantedLayout only after a fetch started AFTER the last layout PATCH finished.
    if (m_wantedLayout.active) {
        bool layoutBusy = false;
        for (const ViewWriteOp &queued : m_viewWriteQueue) {
            if (queued.isLayout) {
                layoutBusy = true;
                break;
            }
        }
        if (!layoutBusy && !m_viewWriteInFlight && fetchSeq > m_wantedLayoutSeq) {
            m_wantedLayout.active = false;
            m_wantedLayout.groups.clear();
            m_wantedLayout.ungrouped.clear();
            m_wantedLayoutSeq = 0;
        }
    }
    // Parse groups (sorted by position, id) and count visible non-hidden, non-taos agents per group.
    if (!staleFetch && !m_wantedLayout.active) {
        QHash<int, int> groupCounts;
        for (const QJsonValue &rv : normalized) {
            const QJsonObject ro = rv.toObject();
            const QString rid = ro.value(u"id"_s).toString();
            if (rid == u"taos-agent"_s || ro.value(u"name"_s).toString() == u"taos-agent"_s)
                continue;
            const int gid = ro.value(u"group_id"_s).toInt(0);
            if (gid > 0)
                groupCounts[gid] = groupCounts.value(gid, 0) + 1;
        }
        QList<QVariantMap> parsedGroups;
        for (const QJsonValue &gv : obj.value(u"groups"_s).toArray()) {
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
    }
    if (m_model)
        m_model->setRows(normalized);
    rebuildFlatModel();
    m_loaded = true;
    if (!missing.isEmpty()) {
        m_errorKind = u"incomplete"_s;
        m_errorText = tr("Some agents could not be loaded (missing: %1).").arg(missing.join(u", "_s));
    } else {
        m_hasCompleteList = true;
        m_errorText.clear();
        m_errorKind.clear();
    }
    ++m_revision;
    if (labelsChanged)
        Q_EMIT labelsCatalogChanged();
    Q_EMIT stateChanged();
    if (filterCleared)
        Q_EMIT filterChanged();
    Q_EMIT viewChanged();
}

void AgentDirectory::onFailed(const Taos::Error &e)
{
    // A failed refresh keeps the last list; the window says so.
    m_errorText = e.userMessage();
    switch (e.kind()) {
    case Taos::Error::Forbidden: m_errorKind = u"forbidden"_s; break;
    case Taos::Error::Unauthenticated: m_errorKind = u"unauthenticated"_s; break;
    case Taos::Error::Network: m_errorKind = u"network"_s; break;
    case Taos::Error::Server: m_errorKind = u"server"_s; break;
    default: m_errorKind = u"other"_s; break;
    }
    Q_EMIT stateChanged();
}

void AgentDirectory::loadTaosAgent()
{
    Taos::Client *c = client();
    if (!c)
        return;
    c->call(u"agents.taos_agent"_s)->then(this, [this](const Taos::Result &r) {
        if (!r.ok())
            return; // the pinned row then shows without a model
        const QJsonObject o = r.value.toObject();
        m_taos = {{u"name"_s, u"taos-agent"_s},
                  {u"model"_s, o.value(u"model"_s).toString()},
                  {u"framework"_s, o.value(u"framework"_s).toString()},
                  {u"permitted_models"_s, o.value(u"permitted_models"_s).toArray().toVariantList()}};
        Q_EMIT taosAgentChanged();
    });
}

int AgentDirectory::totalCount() const { return m_model ? m_model->rowCount() : 0; }

void AgentDirectory::setFilterText(const QString &t)
{
    if (m_text == t)
        return;
    m_text = t;
    m_proxy->setFilters(m_text, m_state, m_device, m_labelFilter);
    Q_EMIT filterChanged();
    Q_EMIT viewChanged();
}
void AgentDirectory::setStateFilter(const QString &s)
{
    if (m_state == s)
        return;
    m_state = s;
    m_proxy->setFilters(m_text, m_state, m_device, m_labelFilter);
    Q_EMIT filterChanged();
    Q_EMIT viewChanged();
}
void AgentDirectory::setDeviceFilter(const QString &d)
{
    if (m_device == d)
        return;
    m_device = d;
    m_proxy->setFilters(m_text, m_state, m_device, m_labelFilter);
    Q_EMIT filterChanged();
    Q_EMIT viewChanged();
}
void AgentDirectory::setLabelFilter(int id)
{
    if (m_labelFilter == id)
        return;
    m_labelFilter = id;
    m_proxy->setFilters(m_text, m_state, m_device, m_labelFilter);
    Q_EMIT filterChanged();
    Q_EMIT viewChanged();
}
void AgentDirectory::clearFilters()
{
    if (m_state.isEmpty() && m_device.isEmpty() && m_labelFilter == 0)
        return;
    m_state.clear();
    m_device.clear();
    m_labelFilter = 0;
    m_proxy->setFilters(m_text, m_state, m_device, m_labelFilter);
    Q_EMIT filterChanged();
    Q_EMIT viewChanged();
}
void AgentDirectory::setGroupByDevice(bool on)
{
    if (m_group == on)
        return;
    m_group = on;
    m_proxy->setGroupByDevice(on);
    rebuildFlatModel();
    Q_EMIT viewChanged();
}

void AgentDirectory::setNotGroupedCollapsed(bool on)
{
    if (m_notGroupedCollapsed == on)
        return;
    m_notGroupedCollapsed = on;
    QSettings(u"taos"_s, u"taos-agents"_s).setValue(u"notGroupedCollapsed"_s, on);
    rebuildFlatModel();
    Q_EMIT viewChanged();
}

QVariantList AgentDirectory::devices() const
{
    // [{value, label, kind, reach, count}], this computer, the controller, then by name.
    QMap<QString, QVariantMap> by;
    if (m_model) {
        for (int i = 0; i < m_model->rowCount(); ++i) {
            const QJsonObject row = m_model->row(i);
            const QVariantMap d = QJsonObject(row.value(u"device"_s).toObject()).toVariantMap();
            const bool deployed = row.value(u"deployed"_s).toBool(true);
            const bool local = d.value(u"local"_s).toBool();
            const QString dname = d.value(u"name"_s).toString();
            const bool isOutside = !deployed && !local && dname.isEmpty();
            const QString key = isOutside ? u"@outside"_s : (local ? u"@local"_s : dname);
            QVariantMap e = by.value(key);
            e.insert(u"value"_s, key);
            e.insert(u"label"_s, isOutside ? tr("Outside taOS") : m_proxy->deviceLabel(d));
            e.insert(u"rank"_s, isOutside ? 2 : m_proxy->deviceRank(d));
            e.insert(u"kind"_s, isOutside ? QVariant(u"outside"_s) : d.value(u"kind"_s));
            e.insert(u"reach"_s, isOutside ? QVariant(QString()) : d.value(u"reach"_s));
            e.insert(u"count"_s, e.value(u"count"_s).toInt() + 1);
            by.insert(key, e);
        }
    }
    QVariantList out;
    for (int rank = 0; rank <= 2; ++rank)
        for (auto it = by.cbegin(); it != by.cend(); ++it)
            if (it.value().value(u"rank"_s).toInt() == rank)
                out << it.value();
    return out;
}

QVariantMap AgentDirectory::stateCounts() const
{
    QVariantMap out;
    if (!m_model)
        return out;
    for (int i = 0; i < m_model->rowCount(); ++i) {
        const QString s = m_model->row(i).value(u"state"_s).toString();
        out.insert(s, out.value(s).toInt() + 1);
    }
    return out;
}

QVariantMap AgentDirectory::agent(const QString &name) const
{
    if (!m_model)
        return {};
    for (int i = 0; i < m_model->rowCount(); ++i)
        if (m_model->row(i).value(u"name"_s).toString() == name) {
            QVariantMap row = m_model->row(i).toVariantMap();
            QVariantMap d = row.value(u"device"_s).toMap();
            if (m_machines) {
                d.insert(u"label"_s, m_machines->label(d));
                d.insert(u"isController"_s, m_machines->isController(d));
                row.insert(u"device"_s, d);
            }
            return row;
        }
    return {};
}

QString AgentDirectory::controllerLabel() const
{
    return m_machines ? m_machines->label(m_machines->controller()) : tr("Controller");
}

void AgentDirectory::machinesChanged()
{
    m_proxy->invalidate();
    if (m_proxy->rowCount() > 0)
        Q_EMIT m_proxy->dataChanged(m_proxy->index(0, 0), m_proxy->index(m_proxy->rowCount() - 1, 0));
    ++m_revision;
    Q_EMIT stateChanged();
    Q_EMIT viewChanged();
}

QString AgentDirectory::progressLabel(const QString &action)
{
    if (action == u"start")
        return tr("Starting");
    if (action == u"stop")
        return tr("Stopping");
    if (action == u"restart")
        return tr("Restarting");
    if (action == u"pause")
        return tr("Pausing");
    if (action == u"resume")
        return tr("Resuming");
    return {};
}

QString AgentDirectory::refusalText(const Taos::Error &e, const QString &action) const
{
    switch (e.kind()) {
    case Taos::Error::Forbidden:
        return tr("You are not allowed to %1 this agent. The controller said: %2").arg(action, e.userMessage());
    case Taos::Error::NotFound:
        return tr("The controller cannot find this agent for you. %1").arg(e.userMessage());
    default:
        return e.userMessage();
    }
}

void AgentDirectory::act(const QString &name, const QString &action)
{
    Taos::Client *c = client();
    if (!c || !kActions.contains(action) || m_busy.contains(name))
        return;
    m_busy.insert(name, action);
    m_errors.remove(name);
    m_proxy->setBusy(name, action);
    m_proxy->setActionError(name, {});
    ++m_revision;
    Q_EMIT stateChanged();
    c->call(u"agents.act"_s, {{u"name"_s, name}, {u"action"_s, action}})
        ->then(this, [this, name, action](const Taos::Result &r) {
            QString text;
            bool ok = r.ok();
            if (!ok)
                text = refusalText(r.error, action);
            else if (!r.value.toObject().value(u"ok"_s).toBool(true)) {
                ok = false;
                text = r.value.toObject().value(u"message"_s).toString();
            }
            m_busy.remove(name);
            m_proxy->setBusy(name, {});
            if (!ok)
                m_proxy->setActionError(name, text), m_errors.insert(name, text);
            ++m_revision;
            Q_EMIT stateChanged();
            Q_EMIT actionFinished(name, action, ok, text);
            // Refetch first so the controls come back already showing the new state. Not when the list was
            // stopped meanwhile (the dock's panel was closed or the screen locked): nothing is read then.
            if (m_running)
                refresh();
        });
}

void AgentDirectory::clearActionError(const QString &name)
{
    m_errors.remove(name);
    m_proxy->setActionError(name, {});
    ++m_revision;
    Q_EMIT stateChanged();
}

bool AgentDirectory::canMessage() const
{
    return !QStandardPaths::findExecutable(u"taos-messages"_s, {QCoreApplication::applicationDirPath()}).isEmpty()
        || !QStandardPaths::findExecutable(u"taos-messages"_s).isEmpty();
}

bool AgentDirectory::messageAgent(const QString &name)
{
    QString exe = QStandardPaths::findExecutable(u"taos-messages"_s, {QCoreApplication::applicationDirPath()});
    if (exe.isEmpty())
        exe = QStandardPaths::findExecutable(u"taos-messages"_s);
    if (exe.isEmpty()) {
        Q_EMIT launchFailed(tr("The Messages app is not installed on this device."));
        return false;
    }
    if (!QProcess::startDetached(exe, {u"--agent"_s, name})) {
        Q_EMIT launchFailed(tr("Could not start the Messages app."));
        return false;
    }
    return true;
}

QString AgentDirectory::controllerUrl() const
{
    return qEnvironmentVariableIsSet("TAOS_URL") ? qEnvironmentVariable("TAOS_URL")
                                                 : QStringLiteral("http://127.0.0.1:6969");
}

bool AgentDirectory::openWebWizard()
{
    if (QDesktopServices::openUrl(QUrl(controllerUrl())))
        return true;
    Q_EMIT launchFailed(tr("Could not open the web app."));
    return false;
}

void AgentDirectory::loadActivity(const QString &name)
{
    Taos::Client *c = client();
    if (!c)
        return;
    m_activityFor = name;
    m_activityState = u"loading"_s;
    m_activity.clear();
    Q_EMIT activityChanged();
    c->http(u"GET"_s, u"/api/agents/"_s + QString::fromUtf8(QUrl::toPercentEncoding(name)) + u"/trace"_s,
            {{u"limit"_s, 6}})
        ->then(this, [this, name](const Taos::Result &r) {
            if (name != m_activityFor)
                return; // another agent was opened meanwhile
            m_activity.clear();
            if (!r.ok()) {
                m_activityState = r.error.kind() == Taos::Error::Forbidden ? u"forbidden"_s
                                : r.error.kind() == Taos::Error::NotFound ? u"empty"_s
                                : u"error"_s;
            } else {
                const QJsonArray ev = r.value.toObject().value(u"events"_s).toArray();
                for (const QJsonValue &v : ev) {
                    const QJsonObject o = v.toObject();
                    m_activity << QVariantMap{{u"kind"_s, o.value(u"kind"_s).toString()},
                                              {u"at"_s, o.value(u"created_at"_s).toDouble()},
                                              {u"model"_s, o.value(u"model"_s).toString()},
                                              {u"error"_s, o.value(u"error"_s).toString()}};
                }
                m_activityState = m_activity.isEmpty() ? u"empty"_s : u"ready"_s;
            }
            Q_EMIT activityChanged();
        });
}

void AgentDirectory::clearActivity()
{
    m_activityFor.clear();
    m_activity.clear();
    m_activityState.clear();
    Q_EMIT activityChanged();
}

void registerAgentsQmlTypes()
{
    qmlRegisterType<AgentDirectory>("Taos.Data", 1, 0, "AgentDirectory");
}

Q_COREAPP_STARTUP_FUNCTION(registerAgentsQmlTypes)

} // namespace Taos::Apps
