// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// One toast, whatever raised it, and the rule that decides whether it pops up. Pure (no Qt event loop), so the
// rules are tested on their own.
#include <QJsonObject>
#include <QList>
#include <QSet>
#include <QString>

struct ToastAction
{
    QString key, label;
    QString style; ///< "" | "primary" | "danger" (Approve and Deny use them)
};

struct Toast
{
    QString key;     ///< unique across sources: "fd:<id>" (taos-notifyd) or "c:<id>" (the controller)
    QString source;  ///< "fd" | "controller"
    QString app, appKey, icon, summary, body, location;
    QString error;                              ///< why the last answer was not taken (shown under the body)
    QString urgency = QStringLiteral("normal"); ///< low | normal | critical
    QList<ToastAction> actions;                 ///< buttons, in order (the surface shows up to 3)
    bool hasDefault = false;   ///< a click on the toast is an action of its own
    bool inlineReply = false;  ///< it takes a typed reply
    QString replyPlaceholder;
    bool awaitsAnswer = false; ///< it stays until its answer is taken (a controller item): quiet and paused meanwhile
    int expireMs = -1;         ///< -1: the person's timeout; 0: until handled; > 0: that long
    qint64 postedAt = 0;

    bool critical() const { return urgency == QLatin1String("critical"); }
};

/// The keys of a controller item's one approving and one refusing answer, when those two are all it has: the only
/// case drawn as a tick and a cross. Never an app's actions (only the controller's items await an answer).
struct ApprovalPair
{
    QString approve, reject; ///< both empty: not such a pair
};
ApprovalPair approvalPair(const Toast &t);

/// A toast from the JSON taos-notifyd's presenter interface sends (Show, Register).
Toast toastFromPresenter(const QJsonObject &j);

enum class Verdict { Show, Muted, DoNotDisturb };
/// Muted apps never pop up; Do Not Disturb holds back everything but critical ones. Either way the
/// notification is already in the history: this only decides what is drawn.
Verdict decide(const Toast &t, bool dnd, const QSet<QString> &muted);

/// How long a toast stays: 0 means until the person handles it.
int lifetimeMs(const Toast &t, int timeoutSeconds);
