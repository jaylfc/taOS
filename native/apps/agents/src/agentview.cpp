// SPDX-License-Identifier: AGPL-3.0-or-later
#include "agentdirectory.h"

#include <QJsonArray>
#include <QSet>
#include <QUrl>

using namespace Qt::StringLiterals;

namespace Taos::Apps {

void AgentDirectory::setViewActionError(const QString &text)
{
    if (m_viewActionError == text)
        return;
    m_viewActionError = text;
    Q_EMIT viewActionErrorChanged();
}

void AgentDirectory::clearViewActionError()
{
    setViewActionError({});
}

QVariantList AgentDirectory::agentLabelIds(const QString &agentId) const
{
    if (agentId.isEmpty())
        return {};
    if (m_wantedLabels.contains(agentId))
        return m_wantedLabels.value(agentId);
    if (!m_model)
        return {};
    for (int i = 0; i < m_model->rowCount(); ++i) {
        const QJsonObject row = m_model->row(i);
        if (row.value(u"id"_s).toString() == agentId) {
            QVariantList out;
            for (const QJsonValue &lv : row.value(u"labelIds"_s).toArray()) {
                const int lid = lv.toInt();
                if (lid > 0)
                    out.append(lid);
            }
            return out;
        }
    }
    return {};
}

int AgentDirectory::labelUsageCount(int labelId) const
{
    if (labelId <= 0)
        return 0;
    return m_labelUsage.value(labelId, 0);
}

void AgentDirectory::enqueueViewWrite(ViewWriteOp op)
{
    if (!op.isUndo)
        clearUndo();
    const bool wasBusy = isGroupWriteBusy();
    if (op.prepend)
        m_viewWriteQueue.prepend(std::move(op));
    else
        m_viewWriteQueue.append(std::move(op));
    if (isGroupWriteBusy() != wasBusy)
        Q_EMIT stateChanged();
    drainViewWriteQueue();
}

void AgentDirectory::drainViewWriteQueue()
{
    if (m_viewWriteInFlight || m_viewWriteQueue.isEmpty())
        return;
    Taos::Client *c = client();
    if (!c) {
        const bool wasBusy = isGroupWriteBusy();
        m_viewWriteQueue.clear();
        if (wasBusy)
            Q_EMIT stateChanged();
        return;
    }

    ViewWriteOp op = m_viewWriteQueue.takeFirst();
    const int revBefore = m_viewRevision;
    if (op.isLayout)
        op.body.insert(u"revision"_s, op.expectedRevision);

    m_viewWriteInFlight = true;
    m_inFlightGroupStructural = op.isGroupStructural;
    c->http(op.method, op.path, {}, op.body)
        ->then(this, [this, op = std::move(op), revBefore](const Taos::Result &r) {
            const bool wasBusy = isGroupWriteBusy();
            m_viewWriteInFlight = false;
            m_inFlightGroupStructural = false;
            auto finishQueue = [this, wasBusy](bool doRefresh) {
                if (isGroupWriteBusy() != wasBusy)
                    Q_EMIT stateChanged();
                if (doRefresh && m_running)
                    fetchDirectory();
                drainViewWriteQueue();
            };
            if (!r.ok()) {
                if (op.isLayout && (r.error.kind() == Taos::Error::Conflict || r.error.httpStatus() == 409)) {
                    // Drop any queued layout ops; never auto-retry a stale layout.
                    for (int i = m_viewWriteQueue.size() - 1; i >= 0; --i) {
                        if (m_viewWriteQueue.at(i).isLayout)
                            m_viewWriteQueue.removeAt(i);
                    }
                    clearWantedLayout();
                    const QJsonObject fields = r.error.fields().toObject();
                    if (fields.contains(u"current"_s) && fields.value(u"current"_s).isObject())
                        applyViewSnapshot(fields.value(u"current"_s).toObject());
                    setViewActionError(tr("Order changed on another device; reloaded the latest layout."));
                    finishQueue(true);
                    return;
                }
                if (op.isLayout && r.error.httpStatus() == 503) {
                    clearWantedLayout();
                    const QString msg = r.error.message().trimmed();
                    setViewActionError(msg.isEmpty()
                                           ? tr("Agent list is incomplete; wait for all devices to load before reordering.")
                                           : r.error.userMessage());
                    finishQueue(true);
                    return;
                }
                if (op.isLayout)
                    clearWantedLayout();
                setViewActionError(r.error.userMessage());
                if (op.isLabelPatch && !op.labelAgentId.isEmpty()) {
                    m_wantedLabels.remove(op.labelAgentId);
                    m_wantedLabelSeq.remove(op.labelAgentId);
                    ++m_revision;
                    Q_EMIT stateChanged();
                    Q_EMIT viewChanged();
                }
                if (op.onDone)
                    op.onDone(r);
                finishQueue(true);
                return;
            }

            setViewActionError({});
            const QJsonObject snap = r.value.toObject();
            bool moreLayout = false;
            for (const ViewWriteOp &queued : m_viewWriteQueue) {
                if (queued.isLayout) {
                    moreLayout = true;
                    break;
                }
            }
            if (snap.contains(u"revision"_s)) {
                const int newRev = snap.value(u"revision"_s).toInt();
                if (newRev > 0) {
                    m_lastWriteFetchSeq = m_fetchSeq;
                    // Strict chaining: advance queued layouts ONLY when newRev == revBefore + 1.
                    if (moreLayout && revBefore > 0 && newRev != revBefore + 1) {
                        for (int i = m_viewWriteQueue.size() - 1; i >= 0; --i) {
                            if (m_viewWriteQueue.at(i).isLayout)
                                m_viewWriteQueue.removeAt(i);
                        }
                        clearWantedLayout();
                        applyViewSnapshot(snap);
                        setViewActionError(tr("Order changed on another device; reloaded the latest layout."));
                        finishQueue(true);
                        return;
                    }
                    if (op.isLayout && !moreLayout) {
                        // Last layout write finished: clear optimistic state and apply server snapshot together.
                        clearWantedLayout();
                        applyViewSnapshot(snap);
                    } else if (!m_wantedLayout.active) {
                        // Apply the snapshot TOGETHER with m_viewRevision so rows never lag behind revision.
                        applyViewSnapshot(snap);
                    } else {
                        m_viewRevision = newRev;
                        for (ViewWriteOp &queued : m_viewWriteQueue) {
                            if (queued.isLayout && queued.expectedRevision == revBefore)
                                queued.expectedRevision = newRev;
                        }
                    }
                    if (m_dragging && newRev == m_dragBaseRevision + 1)
                        m_dragBaseRevision = newRev;
                    if (op.isLayout && op.recordUndo && !moreLayout) {
                        m_undo.available = true;
                        m_undo.expectedRevision = newRev;
                        m_undo.groups = op.undoGroups;
                        m_undo.ungrouped = op.undoUngrouped;
                        m_undo.label = op.undoLabel;
                        Q_EMIT undoChanged();
                    }
                }
            } else if (op.isLayout && !moreLayout) {
                clearWantedLayout();
            }
            if (op.isLabelPatch && !op.labelAgentId.isEmpty()) {
                bool moreForAgent = false;
                for (const ViewWriteOp &queued : m_viewWriteQueue) {
                    if (queued.isLabelPatch && queued.labelAgentId == op.labelAgentId) {
                        moreForAgent = true;
                        break;
                    }
                }
                if (!moreForAgent)
                    m_wantedLabelSeq.insert(op.labelAgentId, m_fetchSeq);
            }
            if (op.onDone)
                op.onDone(r);
            finishQueue(m_viewWriteQueue.isEmpty());
        });
}

void AgentDirectory::renameAgent(const QString &agentId, const QString &shownName)
{
    if (agentId.isEmpty())
        return;
    // Send ONLY shown_name so unrelated view fields are never touched.
    ViewWriteOp op;
    op.method = u"PATCH"_s;
    op.path = u"/api/agents/view/agents/"_s + QString::fromUtf8(QUrl::toPercentEncoding(agentId));
    op.body = QJsonObject{{u"shown_name"_s, shownName.trimmed()}};
    enqueueViewWrite(std::move(op));
}

void AgentDirectory::setAgentColour(const QString &agentId, const QString &colour)
{
    if (agentId.isEmpty())
        return;
    ViewWriteOp op;
    op.method = u"PATCH"_s;
    op.path = u"/api/agents/view/agents/"_s + QString::fromUtf8(QUrl::toPercentEncoding(agentId));
    op.body = QJsonObject{{u"colour"_s, colour.trimmed()}};
    enqueueViewWrite(std::move(op));
}

void AgentDirectory::setAgentHidden(const QString &agentId, bool hidden)
{
    if (agentId.isEmpty())
        return;
    ViewWriteOp op;
    op.method = u"PATCH"_s;
    op.path = u"/api/agents/view/agents/"_s + QString::fromUtf8(QUrl::toPercentEncoding(agentId));
    op.body = QJsonObject{{u"hidden"_s, hidden}};
    op.onDone = [this, agentId, hidden](const Taos::Result &r) {
        if (r.ok() && hidden)
            Q_EMIT agentHiddenSucceeded(agentId);
    };
    enqueueViewWrite(std::move(op));
}

void AgentDirectory::setAgentLabels(const QString &agentId, const QVariantList &labelIds)
{
    if (agentId.isEmpty())
        return;
    QVariantList clean;
    QJsonArray ids;
    QSet<int> seen;
    for (const QVariant &v : labelIds) {
        const int lid = v.toInt();
        if (lid > 0 && !seen.contains(lid)) {
            seen.insert(lid);
            clean.append(lid);
            ids.append(lid);
        }
    }
    m_wantedLabels.insert(agentId, clean);
    m_wantedLabelSeq.insert(agentId, 0x7fffffff);
    ++m_revision;
    Q_EMIT stateChanged();
    Q_EMIT viewChanged();

    ViewWriteOp op;
    op.method = u"PATCH"_s;
    op.path = u"/api/agents/view/agents/"_s + QString::fromUtf8(QUrl::toPercentEncoding(agentId));
    op.body = QJsonObject{{u"labels"_s, ids}};
    op.isLabelPatch = true;
    op.labelAgentId = agentId;
    enqueueViewWrite(std::move(op));
}

void AgentDirectory::createLabel(const QString &text, const QString &colour, const QString &attachAgentId)
{
    const QString trimmed = text.trimmed();
    if (trimmed.isEmpty())
        return;
    QSet<int> existingIds;
    for (const QVariant &v : m_allLabels)
        existingIds.insert(v.toMap().value(u"id"_s).toInt());
    ViewWriteOp op;
    op.method = u"POST"_s;
    op.path = u"/api/agents/view/labels"_s;
    op.body = QJsonObject{{u"text"_s, trimmed}, {u"colour"_s, colour}};
    op.onDone = [this, existingIds, trimmed, attachAgentId](const Taos::Result &r) {
        if (!r.ok() || attachAgentId.isEmpty())
            return;
        const QJsonObject snap = r.value.toObject();
        int newId = 0;
        for (const QJsonValue &lv : snap.value(u"labels"_s).toArray()) {
            const QJsonObject lo = lv.toObject();
            const int lid = lo.value(u"id"_s).toInt();
            if (lid > 0 && !existingIds.contains(lid) && lo.value(u"text"_s).toString() == trimmed)
                newId = lid;
        }
        if (newId == 0) {
            for (const QJsonValue &lv : snap.value(u"labels"_s).toArray()) {
                const QJsonObject lo = lv.toObject();
                const int lid = lo.value(u"id"_s).toInt();
                if (lid > newId && !existingIds.contains(lid))
                    newId = lid;
            }
        }
        if (newId > 0) {
            QVariantList next = agentLabelIds(attachAgentId);
            if (!next.contains(newId))
                next.append(newId);
            QJsonArray ids;
            for (const QVariant &v : next) {
                if (v.toInt() > 0)
                    ids.append(v.toInt());
            }
            m_wantedLabels.insert(attachAgentId, next);
            m_wantedLabelSeq.insert(attachAgentId, 0x7fffffff);
            ++m_revision;
            Q_EMIT stateChanged();
            Q_EMIT viewChanged();
            // Drop any older queued label PATCH for this agent since `next` is the superset.
            for (int i = m_viewWriteQueue.size() - 1; i >= 0; --i) {
                if (m_viewWriteQueue.at(i).isLabelPatch && m_viewWriteQueue.at(i).labelAgentId == attachAgentId)
                    m_viewWriteQueue.removeAt(i);
            }
            // Chain label attach at the front of the unified queue.
            ViewWriteOp attachOp;
            attachOp.method = u"PATCH"_s;
            attachOp.path = u"/api/agents/view/agents/"_s + QString::fromUtf8(QUrl::toPercentEncoding(attachAgentId));
            attachOp.body = QJsonObject{{u"labels"_s, ids}};
            attachOp.isLabelPatch = true;
            attachOp.labelAgentId = attachAgentId;
            attachOp.prepend = true;
            m_viewWriteQueue.prepend(std::move(attachOp));
        }
    };
    enqueueViewWrite(std::move(op));
}

void AgentDirectory::updateLabel(int labelId, const QString &text, const QString &colour)
{
    if (labelId <= 0)
        return;
    ViewWriteOp op;
    op.method = u"PATCH"_s;
    op.path = u"/api/agents/view/labels/"_s + QString::number(labelId);
    op.body = QJsonObject{{u"text"_s, text.trimmed()}, {u"colour"_s, colour}};
    enqueueViewWrite(std::move(op));
}

void AgentDirectory::deleteLabel(int labelId)
{
    if (labelId <= 0)
        return;
    ViewWriteOp op;
    op.method = u"DELETE"_s;
    op.path = u"/api/agents/view/labels/"_s + QString::number(labelId);
    op.onDone = [this, labelId](const Taos::Result &r) {
        if (r.ok() && m_labelFilter == labelId)
            setLabelFilter(0);
    };
    enqueueViewWrite(std::move(op));
}

} // namespace Taos::Apps
