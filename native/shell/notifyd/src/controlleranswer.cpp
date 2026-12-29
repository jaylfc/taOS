// SPDX-License-Identifier: AGPL-3.0-or-later
// The answer half of the controller feed: what a press or a reply on one of its toasts does.
#include "controllerfeed.h"

#include <QJsonArray>
#include <QJsonDocument>
#include <QUrl>

#include "controllerhttp.h"
#include "decisionstarget.h"
#include "presenter.h"

using namespace Qt::StringLiterals;

namespace Taos::Notifyd {

namespace {
QString seg(const QString &s) { return QString::fromLatin1(QUrl::toPercentEncoding(s)); }
bool ok(int status) { return status >= 200 && status < 300; }
} // namespace

// ---- answers --------------------------------------------------------------------------------------------------

void ControllerFeed::launch(const Item &item)
{
    switch (item.kind) {
    case Item::Decision:
    case Item::OpenOnly:
        m_o.launcher(u"taos-decisions"_s,
                     item.decisionId.isEmpty() ? item.openArgs : taos::decisionsArgs({{u"item"_s, item.decisionId}}));
        break;
    case Item::Dm: m_o.launcher(u"taos-messages"_s, {u"--channel"_s, item.channelId}); break;
    case Item::Plain: m_o.launcher(u"taos-notifications"_s, {}); break;
    }
}

void ControllerFeed::onAction(quint32 id, const QString &key)
{
    sessionChanged(); // an answer only goes out for the person the toast was shown to
    const auto it = m_items.constFind(id);
    if (it == m_items.constEnd())
        return;
    if (key == u"default"_s) {
        launch(*it);
        m_hub->closeExternal(id, 2);
        return;
    }
    if (it->kind != Item::Decision)
        return;
    if (m_verifying) {
        failed(id, tr("Your sign-in changed. Try again."));
        return;
    }
    m_pending.insert(id);
    m_http->postJson(u"/api/decisions/"_s + seg(it->decisionId) + u"/answer"_s, {{u"value"_s, key}},
                     [this, id, decisionId = it->decisionId](int status, const QByteArray &body) {
        answered(id, decisionId, status, body);
    });
}

void ControllerFeed::onReply(quint32 id, const QString &text)
{
    sessionChanged();
    const auto it = m_items.constFind(id);
    if (it == m_items.constEnd())
        return;
    if (it->kind == Item::Dm) {
        if (m_verifying) {
            failed(id, tr("Your sign-in changed. Try again."));
            return;
        }
        const QJsonObject msg{{u"channel_id"_s, it->channelId}, {u"author_id"_s, u"user"_s}, {u"author_type"_s, u"user"_s},
                              {u"content"_s, text}, {u"content_type"_s, u"text"_s}};
        m_pending.insert(id);
        m_http->postJson(u"/api/chat/messages"_s, msg, [this, id](int status, const QByteArray &body) {
            sessionChanged();
            m_pending.remove(id);
            if (ok(status))
                done(id);
            else
                failed(id, tr("Could not send your reply (%1). Try again, or open Messages.").arg(ControllerHttp::reason(status, body)));
        });
        return;
    }
    if (it->kind != Item::Decision)
        return;
    if (m_verifying) {
        failed(id, tr("Your sign-in changed. Try again."));
        return;
    }
    const QJsonObject reply = QJsonDocument::fromJson(text.toUtf8()).object();
    const QString value = reply[u"value"_s].toString();
    const QString note = reply[u"note"_s].toString().trimmed();
    if (value.isEmpty())
        return; // text alone is never taken as a yes
    bool offered = false;
    for (const QJsonValue &a : it->json[u"actions"_s].toArray())
        if (a[u"key"_s].toString() == value) { offered = true; break; }
    if (!offered)
        return;
    QJsonObject payload{{u"value"_s, value}};
    if (!note.isEmpty())
        payload[u"note"_s] = note;
    m_pending.insert(id);
    m_http->postJson(u"/api/decisions/"_s + seg(it->decisionId) + u"/answer"_s, payload,
                     [this, id, decisionId = it->decisionId](int status, const QByteArray &body) {
        answered(id, decisionId, status, body);
    });
}

void ControllerFeed::answered(quint32 id, const QString &decisionId, int status, const QByteArray &body)
{
    sessionChanged(); // of another account by now: the item is gone and nothing below shows anything
    const QString why = tr("Could not send your answer (%1). Try again, or open Decisions.").arg(ControllerHttp::reason(status, body));
    if (status != 409) {
        m_pending.remove(id);
        if (ok(status))
            done(id);
        else
            failed(id, why);
        return;
    }
    // Refused as no longer open: if another device was first, the question just goes.
    m_http->get(u"/api/decisions/"_s + seg(decisionId), [this, id, decisionId, why](int now, const QByteArray &d) {
        sessionChanged();
        const QString state = QJsonDocument::fromJson(d).object()[u"status"_s].toString();
        if (now == 404 || (ok(now) && !state.isEmpty() && state != u"pending"_s)) {
            closeDecision(decisionId);
            return;
        }
        m_pending.remove(id);
        failed(id, why);
    });
}

void ControllerFeed::done(quint32 id)
{
    if (m_hub->isLive(id))
        m_hub->closeExternal(id, 2); // hidden() forgets it
    else
        forget(id);                  // dismissed while the answer was on its way
}

void ControllerFeed::failed(quint32 id, const QString &why)
{
    if (m_verifying) { // shown once it is known to be the same person, dropped otherwise
        m_held.append({id, why});
        return;
    }
    const auto it = m_items.constFind(id);
    if (it == m_items.constEnd())
        return;
    QJsonObject json = it->json; // the toast as first shown, with the reason under it (never stacked up)
    json[u"body"_s] = json[u"body"_s].toString() + u"\n\n"_s + why;
    json[u"error"_s] = why;
    m_hub->showExternal(id, json);
}

} // namespace Taos::Notifyd
