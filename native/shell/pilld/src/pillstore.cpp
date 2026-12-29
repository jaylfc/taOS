// SPDX-License-Identifier: AGPL-3.0-or-later
#include "pillstore.h"

#include <QJsonArray>
#include <QJsonDocument>
#include <algorithm>

#include "toast.h"
#include "toastsettings.h"

using namespace Qt::StringLiterals;

namespace Taos::Pilld {

PillStore::PillStore(QObject *parent) : QObject(parent) {}

void PillStore::setLocked(bool locked) {
    if (m_locked == locked) return;
    m_locked = locked;
    Q_EMIT lockedChanged(m_locked);
    Q_EMIT changed();
}

void PillStore::setToastSettings(ToastSettings *settings) {
    m_toastSettings = settings;
}

void PillStore::cancelTimer(const QString &id) {
    if (QTimer *t = m_timers.take(id)) {
        t->stop();
        t->deleteLater();
    }
}

void PillStore::scheduleExpiry(const QString &id, int ttlMs) {
    cancelTimer(id);
    if (ttlMs <= 0) return;
    auto *t = new QTimer(this);
    t->setSingleShot(true);
    t->setInterval(ttlMs);
    connect(t, &QTimer::timeout, this, [this, id]() { remove(id); });
    m_timers.insert(id, t);
    t->start();
}

void PillStore::upsert(PillItem item) {
    if (item.id.isEmpty()) return;
    item.updatedAtMs = ++m_seq;
    const int ttl = item.ttlMs;
    m_items.insert(item.id, item);
    scheduleExpiry(item.id, ttl);
    Q_EMIT changed();
}

void PillStore::update(PillItem item) {
    const auto it = m_items.constFind(item.id);
    if (it == m_items.constEnd()) {
        upsert(std::move(item));
        return;
    }
    item.updatedAtMs = it->updatedAtMs;
    if (itemToJson(item, false) == itemToJson(*it, false) && item.trackId == it->trackId) return;
    const bool newChange = item.kind != PillKind::Media || item.playing != it->playing || item.title != it->title
                           || item.artist != it->artist || item.trackId != it->trackId;
    if (newChange) item.updatedAtMs = ++m_seq;
    m_items.insert(item.id, item);
    Q_EMIT changed();
}

bool PillStore::remove(const QString &id) {
    cancelTimer(id);
    if (!m_items.remove(id)) return false;
    Q_EMIT changed();
    return true;
}

int PillStore::removeBySender(const QString &sender) {
    if (sender.isEmpty()) return 0;
    QStringList gone;
    for (auto it = m_items.cbegin(); it != m_items.cend(); ++it) {
        if (it->kind != PillKind::Privacy && it->sender == sender) gone << it.key();
    }
    for (auto it = m_privacySenders.begin(); it != m_privacySenders.end();) {
        if (it.value().remove(sender) && it.value().isEmpty()) {
            const QString pid = u"privacy:%1"_s.arg(it.key());
            if (m_items.contains(pid)) gone << pid;
            it = m_privacySenders.erase(it);
        } else {
            ++it;
        }
    }
    if (gone.isEmpty()) return 0;
    for (const QString &id : gone) {
        cancelTimer(id);
        m_items.remove(id);
    }
    Q_EMIT changed();
    return int(gone.size());
}

void PillStore::pushVolume(int percent, bool muted, const QString &sender) {
    PillItem it;
    it.id = u"volume"_s;
    it.sender = sender;
    it.kind = PillKind::Volume;
    it.percent = qBound(0, percent, 150);
    it.muted = muted;
    it.ttlMs = m_volumeTtlMs;
    upsert(std::move(it));
}

void PillStore::pushBrightness(int percent, const QString &sender) {
    PillItem it;
    it.id = u"brightness"_s;
    it.sender = sender;
    it.kind = PillKind::Brightness;
    it.percent = qBound(0, percent, 100);
    it.ttlMs = m_volumeTtlMs;
    upsert(std::move(it));
}

void PillStore::ingestNotification(quint32 notifyId, const QString &appName, const QString &title,
                                   const QString &body, const QStringList &actions, bool isQuestion,
                                   const QString &sender, const QString &appKey, const QString &urgency) {
    // Apply the exact same Do Not Disturb and muted-app rule as taos-toasts (decide() in toasts/src/toast.cpp).
    // Turning DND on or muting an app affects new arrivals and replacements (replacing a shown notification
    // removes it), matching ToastModel::add() so already-shown items finish naturally.
    if (m_toastSettings) {
        Toast t;
        t.app = appName;
        t.appKey = appKey.isEmpty() ? appName.toLower() : appKey;
        t.urgency = (urgency == u"low"_s || urgency == u"critical"_s) ? urgency : u"normal"_s;
        const QStringList mutedList = m_toastSettings->muted();
        const Verdict v = decide(t, m_toastSettings->dnd(), QSet<QString>(mutedList.begin(), mutedList.end()));
        if (v != Verdict::Show) {
            closeNotification(notifyId);
            return;
        }
    }

    // Always drop any stale code item when a notification is replaced.
    const QString cid = u"code:%1"_s.arg(notifyId);
    cancelTimer(cid);
    m_items.remove(cid);

    // Login codes: extracted locally from notifications only, never logged, expire in 2 minutes or on use.
    // When a code is found, redact the exact matched text from the companion notification item.
    QString matchedRaw;
    const QString code = extractLoginCode(title, body, &matchedRaw);

    const QString safeApp = code.isEmpty() ? appName : redactLoginCode(appName, code, matchedRaw);

    PillItem it;
    it.id = u"notify:%1"_s.arg(notifyId);
    it.sender = sender;
    it.kind = isQuestion ? PillKind::Question : PillKind::Notification;
    it.notifyId = notifyId;
    it.appName = safeApp;
    it.title = code.isEmpty() ? title : redactLoginCode(title, code, matchedRaw);
    it.body = code.isEmpty() ? body : redactLoginCode(body, code, matchedRaw);
    for (const QString &entry : actions) {
        const QStringList parts = entry.split(QLatin1Char('\t'));   // key, label, role
        const QString key = parts.first();
        const QString label = parts.value(1, key);
        const QString role = parts.value(2) == u"primary"_s || parts.value(2) == u"danger"_s ? parts.value(2) : QString();
        if (key.isEmpty() || key == u"default"_s || key == u"inline-reply"_s) continue;
        it.actions.append(PillAction{key, label, role});
    }
    upsert(std::move(it));

    if (!code.isEmpty()) {
        PillItem ci;
        ci.id = cid;
        ci.sender = sender;
        ci.kind = PillKind::Code;
        ci.notifyId = notifyId;
        ci.appName = safeApp;
        ci.code = code;
        ci.ttlMs = m_codeTtlMs;
        upsert(std::move(ci));
    }
}

void PillStore::closeNotification(quint32 notifyId) {
    bool dirty = false;
    const QString nid = u"notify:%1"_s.arg(notifyId);
    const QString cid = u"code:%1"_s.arg(notifyId);
    cancelTimer(nid);
    cancelTimer(cid);
    if (m_items.remove(nid)) dirty = true;
    if (m_items.remove(cid)) dirty = true;
    if (dirty) Q_EMIT changed();
}

void PillStore::expireNotification(quint32 notifyId) {
    remove(u"notify:%1"_s.arg(notifyId));
}

void PillStore::pushMedia(const QString &playerId, const QString &title, const QString &artist,
                          const QString &artUrl, bool playing, bool canControl, const QString &sender) {
    PillItem it;
    it.id = u"media:%1"_s.arg(playerId.isEmpty() ? u"default"_s : playerId);
    it.sender = sender;
    it.kind = PillKind::Media;
    it.title = title;
    it.artist = artist;
    it.artUrl = sanitizeArtUrl(artUrl);
    it.playing = playing;
    it.canControl = canControl;
    upsert(std::move(it));
}

void PillStore::clearMedia(const QString &playerId) {
    remove(u"media:%1"_s.arg(playerId.isEmpty() ? u"default"_s : playerId));
}

void PillStore::pushTimer(const QString &timerId, const QString &label, qint64 remainingMs, bool ended,
                          const QString &sender) {
    PillItem it;
    it.id = u"timer:%1"_s.arg(timerId.isEmpty() ? u"default"_s : timerId);
    it.sender = sender;
    it.kind = ended ? PillKind::TimerEnd : PillKind::Timer;
    it.title = label;
    it.remainingMs = qMax<qint64>(0, remainingMs);
    it.timerEnded = ended;
    upsert(std::move(it));
}

void PillStore::clearTimer(const QString &timerId) {
    remove(u"timer:%1"_s.arg(timerId.isEmpty() ? u"default"_s : timerId));
}

void PillStore::pushPrivacy(const QString &kind, bool active, const QString &sender) {
    const QString id = u"privacy:%1"_s.arg(kind);
    if (!active) {
        auto it = m_privacySenders.find(kind);
        if (it == m_privacySenders.end() || !it.value().remove(sender)) return;
        if (it.value().isEmpty()) {
            m_privacySenders.erase(it);
            remove(id);
        }
        return;
    }
    m_privacySenders[kind].insert(sender);
    if (m_items.contains(id)) return;
    PillItem it;
    it.id = id;
    it.kind = PillKind::Privacy;
    it.privacyKind = kind;
    upsert(std::move(it));
}

QString PillStore::peekCode(const QString &id) const {
    if (m_locked) return {};
    const auto it = m_items.find(id);
    return it != m_items.end() && it->kind == PillKind::Code ? it->code : QString();
}

QString PillStore::consumeCode(const QString &id) {
    if (m_locked) return {};
    auto it = m_items.find(id);
    if (it == m_items.end() || it->kind != PillKind::Code) return {};
    const QString code = it->code;
    const QString message = u"notify:%1"_s.arg(it->notifyId);
    if (m_items.value(message).kind == PillKind::Notification) {
        cancelTimer(message); // it brought the code and has nothing more to say; a question still wants its answer
        m_items.remove(message);
    }
    remove(id);
    return code;
}

QList<PillItem> PillStore::orderedItems() const {
    QList<PillItem> out;
    out.reserve(m_items.size());
    for (const PillItem &it : m_items) {
        if (m_locked && it.kind != PillKind::Volume && it.kind != PillKind::Media) continue;
        out.append(it);
    }
    std::sort(out.begin(), out.end(), [](const PillItem &a, const PillItem &b) {
        const int pa = priorityFor(a.kind), pb = priorityFor(b.kind);
        if (pa != pb) return pa > pb;
        if (a.kind == PillKind::Media && a.playing != b.playing) return a.playing;
        return a.updatedAtMs > b.updatedAtMs;
    });
    return out;
}

QString PillStore::toJson() const {
    QJsonArray arr;
    for (const PillItem &it : orderedItems()) {
        const QJsonObject o = itemToJson(it, m_locked);
        if (!o.isEmpty()) arr.append(o);
    }
    return QString::fromUtf8(QJsonDocument(arr).toJson(QJsonDocument::Compact));
}

}  // namespace Taos::Pilld
