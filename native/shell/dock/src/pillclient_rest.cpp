// SPDX-License-Identifier: AGPL-3.0-or-later
// The lock state and the resting pill's words. The count comes over HTTP, past taos-pilld's lock filter, so the lock
// is applied here.
#include "pillclient.h"
#include <algorithm>

#include "decisioncount.h"

void PillClient::setWaiting(int count) {
    count = count < 0 ? -1 : count;
    if (m_waiting == count) return;
    m_waiting = count;
    emit changed();
}

void PillClient::follow(DecisionCountSource *source) {
    if (source) connect(source, &DecisionCountSource::changed, this, &PillClient::setWaiting);
}

bool PillClient::decisionsWaiting() const { return m_lockKnown && !m_locked && m_waiting > 0; }

QString PillClient::restText() const {
    if (m_locked) return tr("Locked");
    // Not being told is not "nothing": unknown is said as unknown.
    if (!m_lockKnown || m_waiting < 0) return tr("Decisions unavailable");
    if (m_waiting == 0) return tr("Nothing needs you");
    return m_waiting == 1 ? tr("1 decision waiting") : tr("%1 decisions waiting").arg(m_waiting);
}

void PillClient::onLockedChanged(bool locked) {
    setLockedState(locked);
}

void PillClient::setLockedState(bool locked) {
    const bool told = !m_lockKnown;
    m_lockKnown = true;
    if (m_locked == locked) {
        if (told) emit changed();
        return;
    }
    m_locked = locked;
    m_copyFailed = false;
    if (locked) {
        // Drop the words at once: the filtered list from taos-pilld arrives a moment later.
        m_open = false;
        m_title.clear();
        m_body.clear();
        m_appName.clear();
        m_actions.clear();
        m_timer.clear();
        for (const char *key : {"title", "artist", "artUrl", "appName", "icon"}) m_media.remove(QLatin1String(key));
    }
    emit changed();
}

// The approving answer stands last, where the face paints it; the others keep their order.
void PillClient::primaryLast(QVariantList &actions) {
    std::stable_partition(actions.begin(), actions.end(), [](const QVariant &a) {
        return a.toMap().value(QStringLiteral("role")).toString() != QLatin1String("primary");
    });
}
