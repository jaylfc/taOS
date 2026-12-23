// SPDX-License-Identifier: AGPL-3.0-or-later
#include "toast.h"

#include <QJsonArray>

#include "approvalkeys.h"

using namespace Qt::StringLiterals;

Toast toastFromPresenter(const QJsonObject &j)
{
    Toast t;
    t.key = u"fd:%1"_s.arg(j[u"id"_s].toInteger());
    t.source = u"fd"_s;
    t.app = j[u"app"_s].toString();
    t.appKey = j[u"app_key"_s].toString();
    if (t.appKey.isEmpty())
        t.appKey = t.app.toLower();
    if (t.app.isEmpty())
        t.app = j[u"desktop_entry"_s].toString();
    t.icon = j[u"icon"_s].toString();
    if (t.icon.isEmpty())
        t.icon = j[u"desktop_entry"_s].toString(); // an app's icon is usually named after its desktop entry
    t.summary = j[u"summary"_s].toString();
    t.body = j[u"body"_s].toString();
    // A refused answer: notifyd puts the reason under the text (for any presenter) and names it, so it can be shown
    // apart from the question.
    t.error = j[u"error"_s].toString();
    if (!t.error.isEmpty() && t.body.endsWith(u"\n\n"_s + t.error))
        t.body.chop(t.error.size() + 2);
    // An app's notification comes from an app running here; a controller item (taos-notifyd's feed) says where from.
    t.location = j[u"location"_s].toString();
    if (t.location.isEmpty())
        t.location = u"This computer"_s;
    const QString u = j[u"urgency"_s].toString();
    t.urgency = (u == u"low"_s || u == u"critical"_s) ? u : u"normal"_s;
    for (const QJsonValue &v : j[u"actions"_s].toArray()) {
        const QJsonObject a = v.toObject();
        const QString key = a[u"key"_s].toString();
        const QString style = a[u"style"_s].toString();
        if (!key.isEmpty())
            t.actions << ToastAction{key, a[u"label"_s].toString().isEmpty() ? key : a[u"label"_s].toString(),
                                     style == u"primary"_s || style == u"danger"_s ? style : QString()};
    }
    t.hasDefault = j[u"has_default"_s].toBool();
    t.inlineReply = j[u"inline_reply"_s].toBool();
    t.replyPlaceholder = j[u"reply_placeholder"_s].toString();
    t.awaitsAnswer = j[u"awaits_answer"_s].toBool();
    t.expireMs = j[u"expire_ms"_s].toInt(-1);
    t.postedAt = j[u"posted_at"_s].toInteger();
    return t;
}

ApprovalPair approvalPair(const Toast &t)
{
    ApprovalPair p;
    if (!t.awaitsAnswer || t.actions.size() != 2)
        return p;
    for (const ToastAction &a : t.actions) {
        if (Taos::approvesKey(a.key))
            p.approve = a.key;
        else if (Taos::refusesKey(a.key))
            p.reject = a.key;
    }
    return p.approve.isEmpty() || p.reject.isEmpty() ? ApprovalPair() : p;
}

Verdict decide(const Toast &t, bool dnd, const QSet<QString> &muted)
{
    if (muted.contains(t.appKey))
        return Verdict::Muted;          // the person said never, for this app: even a critical one waits in the history
    if (dnd && !t.critical())
        return Verdict::DoNotDisturb;   // a critical one (a dying battery) still gets through
    return Verdict::Show;
}

int lifetimeMs(const Toast &t, int timeoutSeconds)
{
    if (t.critical() || t.expireMs == 0)
        return 0;
    if (t.expireMs > 0)
        return qMax(t.expireMs, 1000); // never too short to read
    return qBound(2, timeoutSeconds, 60) * 1000;
}
