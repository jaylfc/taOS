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

void AgentDirectory::patchAgentView(const QString &agentId, const QJsonObject &body,
                                    std::function<void(bool ok)> done)
{
    Taos::Client *c = client();
    if (!c || agentId.isEmpty()) {
        if (done)
            done(false);
        return;
    }
    const QString path = u"/api/agents/view/agents/"_s + QString::fromUtf8(QUrl::toPercentEncoding(agentId));
    c->http(u"PATCH"_s, path, {}, body)->then(this, [this, done = std::move(done)](const Taos::Result &r) {
        if (!r.ok()) {
            setViewActionError(r.error.userMessage());
            if (done)
                done(false);
            return;
        }
        setViewActionError({});
        if (done)
            done(true);
        if (m_running)
            fetchDirectory();
    });
}

void AgentDirectory::renameAgent(const QString &agentId, const QString &shownName)
{
    // Send ONLY shown_name so unrelated view fields are never touched.
    QJsonObject body;
    body.insert(u"shown_name"_s, shownName.trimmed());
    patchAgentView(agentId, body);
}

void AgentDirectory::setAgentHidden(const QString &agentId, bool hidden)
{
    QJsonObject body;
    body.insert(u"hidden"_s, hidden);
    patchAgentView(agentId, body, [this, agentId, hidden](bool ok) {
        if (ok && hidden)
            Q_EMIT agentHiddenSucceeded(agentId);
    });
}

void AgentDirectory::sendQueuedLabels(const QString &agentId)
{
    if (!m_queuedLabels.contains(agentId)) {
        m_labelPatchInFlight.remove(agentId);
        // Mark the fetch generation so only a fetch started AFTER this finishes drops m_wantedLabels.
        m_wantedLabelSeq.insert(agentId, m_fetchSeq);
        return;
    }
    const QVariantList next = m_queuedLabels.take(agentId);
    QJsonArray ids;
    for (const QVariant &v : next) {
        const int lid = v.toInt();
        if (lid > 0)
            ids.append(lid);
    }
    QJsonObject body;
    body.insert(u"labels"_s, ids);
    m_labelPatchInFlight.insert(agentId, true);
    patchAgentView(agentId, body, [this, agentId](bool ok) {
        if (!ok) {
            m_wantedLabels.remove(agentId);
            m_wantedLabelSeq.remove(agentId);
            m_queuedLabels.remove(agentId);
            m_labelPatchInFlight.remove(agentId);
            ++m_revision;
            Q_EMIT stateChanged();
            Q_EMIT viewChanged();
            if (m_running)
                fetchDirectory();
            return;
        }
        sendQueuedLabels(agentId);
    });
}

void AgentDirectory::setAgentLabels(const QString &agentId, const QVariantList &labelIds)
{
    if (agentId.isEmpty())
        return;
    QVariantList clean;
    QSet<int> seen;
    for (const QVariant &v : labelIds) {
        const int lid = v.toInt();
        if (lid > 0 && !seen.contains(lid)) {
            seen.insert(lid);
            clean.append(lid);
        }
    }
    // Optimistically record desired labels so rapid clicks & label creation compose cleanly.
    m_wantedLabels.insert(agentId, clean);
    m_wantedLabelSeq.insert(agentId, 0x7fffffff);
    m_queuedLabels.insert(agentId, clean);
    ++m_revision;
    Q_EMIT stateChanged();
    Q_EMIT viewChanged();
    if (m_labelPatchInFlight.value(agentId, false))
        return;
    sendQueuedLabels(agentId);
}

void AgentDirectory::createLabel(const QString &text, const QString &colour, const QString &attachAgentId)
{
    Taos::Client *c = client();
    if (!c)
        return;
    const QString trimmed = text.trimmed();
    if (trimmed.isEmpty())
        return;
    QSet<int> existingIds;
    for (const QVariant &v : m_allLabels)
        existingIds.insert(v.toMap().value(u"id"_s).toInt());
    QJsonObject body{{u"text"_s, trimmed}, {u"colour"_s, colour}};
    c->http(u"POST"_s, u"/api/agents/view/labels"_s, {}, body)
        ->then(this, [this, existingIds, trimmed, attachAgentId](const Taos::Result &r) {
            if (!r.ok()) {
                setViewActionError(r.error.userMessage());
                return;
            }
            setViewActionError({});
            if (!attachAgentId.isEmpty()) {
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
                    // Base on agentLabelIds() so optimistic clicks during POST are preserved.
                    QVariantList next = agentLabelIds(attachAgentId);
                    if (!next.contains(newId))
                        next.append(newId);
                    setAgentLabels(attachAgentId, next);
                    return;
                }
            }
            if (m_running)
                fetchDirectory();
        });
}

void AgentDirectory::updateLabel(int labelId, const QString &text, const QString &colour)
{
    Taos::Client *c = client();
    if (!c || labelId <= 0)
        return;
    QJsonObject body{{u"text"_s, text.trimmed()}, {u"colour"_s, colour}};
    c->http(u"PATCH"_s, u"/api/agents/view/labels/"_s + QString::number(labelId), {}, body)
        ->then(this, [this](const Taos::Result &r) {
            if (!r.ok()) {
                setViewActionError(r.error.userMessage());
                return;
            }
            setViewActionError({});
            if (m_running)
                fetchDirectory();
        });
}

void AgentDirectory::deleteLabel(int labelId)
{
    Taos::Client *c = client();
    if (!c || labelId <= 0)
        return;
    c->http(u"DELETE"_s, u"/api/agents/view/labels/"_s + QString::number(labelId))
        ->then(this, [this, labelId](const Taos::Result &r) {
            if (!r.ok()) {
                setViewActionError(r.error.userMessage());
                return;
            }
            setViewActionError({});
            if (m_labelFilter == labelId)
                setLabelFilter(0);
            if (m_running)
                fetchDirectory();
        });
}

} // namespace Taos::Apps
