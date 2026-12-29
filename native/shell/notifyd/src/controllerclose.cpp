// SPDX-License-Identifier: AGPL-3.0-or-later
// The closing half of the controller feed: a question closed anywhere leaves every surface of this computer. Closing
// hides the toast, which takes it off the pill, and marks its bell row read. It can be done twice without harm.
#include "controllerfeed.h"

#include <QJsonArray>
#include <QJsonDocument>
#include <QUrl>

#include "controllerhttp.h"
#include "presenter.h"

using namespace Qt::StringLiterals;

namespace Taos::Notifyd {

namespace {
constexpr int kMaxClosed = 512;
QString seg(const QString &s) { return QString::fromLatin1(QUrl::toPercentEncoding(s)); }
bool ok(int status) { return status >= 200 && status < 300; }
} // namespace

void ControllerFeed::onClosing(const QString &type, const QJsonObject &payload)
{
    // decision.note shares the prefix and closes nothing: only the exact names do.
    const bool archived = type == u"notification.archived"_s;
    if (!archived && type != u"decision.answered"_s && type != u"decision.withdrawn"_s)
        return;
    closeDecision(payload[u"decision_id"_s].toString());
    if (!archived)
        return;
    for (const QJsonValue &v : payload[u"ids"_s].toArray()) {
        const qint64 row = v.toInteger();
        if (row <= 0)
            continue; // 0 is every item without a row of its own (a chat message)
        for (const quint32 id : m_items.keys())
            if (m_items.value(id).rowId == row)
                closeItem(id);
    }
}

void ControllerFeed::closeDecision(const QString &decisionId)
{
    if (decisionId.isEmpty())
        return;
    if (!m_closed.contains(decisionId)) {
        m_closed.insert(decisionId);
        m_closedOrder.append(decisionId);
        while (m_closedOrder.size() > kMaxClosed)
            m_closed.remove(m_closedOrder.takeFirst());
    }
    for (const quint32 id : m_items.keys())
        if (m_items.value(id).decisionId == decisionId)
            closeItem(id);
    markRead(decisionId);
}

void ControllerFeed::closeItem(quint32 id)
{
    m_pending.remove(id); // an answer still on its way has nothing left to bring back
    m_hub->closeExternal(id, 3);
    forget(id); // also when it was off screen already
}

void ControllerFeed::markRead(const QString &decisionId)
{
    for (const qint64 row : m_bellRows.take(decisionId)) {
        m_http->postJson(u"/api/notifications/"_s + QString::number(row) + u"/read"_s, {},
                         guarded([this, decisionId, row](int status, const QByteArray &) {
            if (status != 0 && status < 500)
                return; // taken, or refused for good (404: the row is gone)
            fprintf(stderr, "taos-notifyd: a bell row was not marked read (%d), trying again later\n", status);
            m_bellRows[decisionId].append(row);
            m_recheck.start();
        }));
    }
}

void ControllerFeed::reconcile()
{
    if (m_unfetched)
        fetchOpen();
    QSet<QString> open(m_byDecision.keyBegin(), m_byDecision.keyEnd());
    for (const QString &decisionId : m_bellRows.keys())
        open.insert(decisionId);
    for (const QString &decisionId : std::as_const(open)) {
        if (m_closed.contains(decisionId)) {
            markRead(decisionId);
            continue;
        }
        m_http->get(u"/api/decisions/"_s + seg(decisionId), guarded([this, decisionId](int status, const QByteArray &body) {
            const QString now = QJsonDocument::fromJson(body).object()[u"status"_s].toString();
            if (status == 404 || (ok(status) && !now.isEmpty() && now != u"pending"_s))
                closeDecision(decisionId);
            else if (!ok(status))
                m_recheck.start(); // unknown is not closed: kept, and asked again
        }));
    }
}

} // namespace Taos::Notifyd
