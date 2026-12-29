// SPDX-License-Identifier: AGPL-3.0-or-later
// The presenter hub's copy of the live set in taos-pilld, the dock pill's daemon.
#include "presenter.h"

#include <QDBusMessage>
#include <QDBusPendingCall>
#include <QJsonArray>

#include "shellcaller.h"

using namespace Qt::StringLiterals;

namespace Taos::Notifyd {

static const QString kDefault = u"default"_s;
static const QString kReply = u"inline-reply"_s;

void PresenterHub::refreshPilldOwner(const QString &newOwner)
{
    if (newOwner.isEmpty()) {
        m_pilldUnique.clear();
        return;
    }
    if (newOwner == m_pilldUnique) return;
    m_pilldUnique.clear();
    if (!Taos::ShellCaller::isTrustedCaller(m_bus, newOwner, m_trustedDirs)) return;
    m_pilldUnique = newOwner;
    // Replay every live notification to the verified taos-pilld unique name.
    for (quint32 id : std::as_const(m_order)) {
        if (m_live.contains(id)) pushToPilld(id, m_live.value(id));
    }
}

void PresenterHub::pushToPilld(quint32 id, const Live &l)
{
    if (!m_bus.isConnected() || m_pilldUnique.isEmpty()) return;
    QStringList encodedActions;
    const QJsonArray arr = l.json[u"actions"_s].toArray();
    for (const QJsonValue &av : arr) {
        const QJsonObject ao = av.toObject();
        const QString key = ao[u"key"_s].toString();
        const QString label = ao[u"label"_s].toString();
        if (!key.isEmpty() && key != kDefault && key != kReply) {
            // key, label and, for the controller's answers, the role (controllerfeed.cpp). The tab separates them, so
            // none may carry one: an app's label must not pass itself off as the approving answer.
            QStringList parts{key, label.isEmpty() ? key : label};
            for (QString &p : parts) p.replace(QLatin1Char('\t'), QLatin1Char(' '));
            const QString role = ao[u"style"_s].toString();
            if (!role.isEmpty()) parts << role;
            encodedActions << parts.join(QLatin1Char('\t'));
        }
    }
    const bool isQuestion = l.json[u"question"_s].toBool() || (l.external && (!encodedActions.isEmpty() || l.inlineReply)) || l.inlineReply;
    const QString appName = l.json[u"app"_s].toString();
    QString appKey = l.json[u"app_key"_s].toString();
    if (appKey.isEmpty()) appKey = appName.toLower();
    const QString urgency = l.json[u"urgency"_s].toString();
    QDBusMessage pm = QDBusMessage::createMethodCall(m_pilldUnique, u"/my/taos/Pilld"_s, u"my.taos.Pilld1"_s, u"PushNotification"_s);
    pm.setArguments({id, appName, l.json[u"summary"_s].toString(),
                     l.json[u"body"_s].toString(), encodedActions, isQuestion,
                     appKey, urgency.isEmpty() ? u"normal"_s : urgency});
    m_bus.asyncCall(pm);
}

void PresenterHub::closeInPilld(quint32 id, quint32 reason)
{
    if (!m_bus.isConnected() || m_pilldUnique.isEmpty()) return;
    // A pop-up whose time ran out (1) folds away: a login code it carried stays in the pill until it is copied.
    QDBusMessage pm = QDBusMessage::createMethodCall(m_pilldUnique, u"/my/taos/Pilld"_s, u"my.taos.Pilld1"_s,
                                                     reason == 1 ? u"ExpireNotification"_s : u"CloseNotification"_s);
    pm.setArguments({id});
    auto *watch = new QDBusPendingCallWatcher(m_bus.asyncCall(pm), this);
    connect(watch, &QDBusPendingCallWatcher::finished, this, [this, id, reason, watch] {
        watch->deleteLater();
        // A taos-pilld from before this one does not know ExpireNotification: the message must still leave.
        if (reason == 1 && watch->isError())
            closeInPilld(id, 2);
    });
}

} // namespace Taos::Notifyd
