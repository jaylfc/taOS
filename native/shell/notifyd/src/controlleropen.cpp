// SPDX-License-Identifier: AGPL-3.0-or-later
// Questions that were open before this computer connected (raised before sign-in, or while it was away for longer
// than the stream replays) are asked for and shown as the stream would have shown them. One that was shown once and
// dismissed stays dismissed.
#include "controllerfeed.h"

#include <QDateTime>
#include <QJsonArray>
#include <QJsonDocument>

#include "controllerhttp.h"

using namespace Qt::StringLiterals;

namespace Taos::Notifyd {

namespace {
constexpr int kMaxOpen = 10; // the newest; the pill and the Decisions icon carry the number of the rest
} // namespace

void ControllerFeed::fetchOpen()
{
    // The bell rows first: a question shown with its row is marked read when it is closed.
    m_http->get(u"/api/notifications"_s, guarded([this](int status, const QByteArray &body) {
        QHash<QString, QList<QJsonObject>> rows;
        if (status == 200) {
            for (const QJsonValue &v : QJsonDocument::fromJson(body).array()) {
                const QJsonObject row = v.toObject(), data = row[u"data"_s].toObject();
                if (row[u"source"_s].toString() == u"decisions"_s && data[u"kind"_s].toString() == u"decision"_s
                    && !row[u"read"_s].toBool())
                    rows[data[u"decision_id"_s].toString()].append(row);
            }
        }
        m_http->get(u"/api/decisions?status=pending"_s, guarded([this, rows](int status, const QByteArray &body) {
            const QJsonValue items = QJsonDocument::fromJson(body).object()[u"items"_s];
            if (status != 200 || !items.isArray()) {
                m_unfetched = true; // unknown is not "none": asked again
                m_recheck.start();
                return;
            }
            m_unfetched = false;
            showOpen(items.toArray(), rows);
        }));
    }));
}

void ControllerFeed::showOpen(const QJsonArray &items, const QHash<QString, QList<QJsonObject>> &rows)
{
    QList<QJsonObject> news;
    const QString person = m_person.value_or(QString());
    for (const QJsonValue &v : items) { // newest first
        const QJsonObject d = v.toObject();
        const QString id = d[u"id"_s].toString(), owner = d[u"user_id"_s].toString();
        // An administrator is listed everybody's questions: only one's own are raised here.
        if (id.isEmpty() || d[u"status"_s].toString() != u"pending"_s || m_offered.contains(id) || m_closed.contains(id)
            || (!person.isEmpty() && !owner.isEmpty() && owner != person))
            continue;
        news.append(d);
        if (news.size() == kMaxOpen)
            break;
    }
    for (auto it = news.crbegin(); it != news.crend(); ++it) { // oldest of them first: the newest ends on top
        const QString id = (*it)[u"id"_s].toString();
        const QList<QJsonObject> own = rows.value(id);
        for (qsizetype i = 1; i < own.size(); ++i)
            m_bellRows[id].append(own.at(i)[u"id"_s].toInteger());
        onNotification(own.isEmpty() ? rowFor(*it) : own.first());
    }
}

QJsonObject ControllerFeed::rowFor(const QJsonObject &d) const
{
    const QString level = d[u"priority"_s].toString() == u"blocking"_s ? u"warning"_s : u"info"_s;
    return {{u"title"_s, tr("Decision needed")},
            {u"message"_s, d[u"question"_s].toString()},
            {u"level"_s, level},
            {u"source"_s, u"decisions"_s},
            {u"timestamp"_s, d[u"created_at"_s].toDouble(double(QDateTime::currentSecsSinceEpoch()))},
            {u"data"_s, QJsonObject{{u"kind"_s, u"decision"_s}, {u"decision_id"_s, d[u"id"_s]},
                                    {u"options"_s, d[u"options"_s]}}}};
}

} // namespace Taos::Notifyd
