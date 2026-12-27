// SPDX-License-Identifier: AGPL-3.0-or-later
#include "pillstore.h"

#include <QJsonArray>
#include <QJsonDocument>
#include <algorithm>

using namespace Qt::StringLiterals;

namespace Taos::Pilld {

PillStore::PillStore(QObject *parent) : QObject(parent) {}

void PillStore::setLocked(bool locked) {
    if (m_locked == locked) return;
    m_locked = locked;
    Q_EMIT lockedChanged(m_locked);
    Q_EMIT changed();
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

bool PillStore::remove(const QString &id) {
    cancelTimer(id);
    if (!m_items.remove(id)) return false;
    Q_EMIT changed();
    return true;
}

void PillStore::pushVolume(int percent, bool muted) {
    PillItem it;
    it.id = u"volume"_s;
    it.kind = PillKind::Volume;
    it.percent = qBound(0, percent, 150);
    it.muted = muted;
    it.ttlMs = m_volumeTtlMs;
    upsert(std::move(it));
}

void PillStore::pushBrightness(int percent) {
    PillItem it;
    it.id = u"brightness"_s;
    it.kind = PillKind::Brightness;
    it.percent = qBound(0, percent, 100);
    it.ttlMs = m_volumeTtlMs;
    upsert(std::move(it));
}

void PillStore::ingestNotification(quint32 notifyId, const QString &appName, const QString &title,
                                   const QString &body, const QStringList &actions, bool isQuestion) {
    PillItem it;
    it.id = u"notify:%1"_s.arg(notifyId);
    it.kind = isQuestion ? PillKind::Question : PillKind::Notification;
    it.notifyId = notifyId;
    it.appName = appName;
    it.title = title;
    it.body = body;
    it.actions = actions;
    upsert(std::move(it));

    // Login codes: extracted locally from notifications only, never logged, expire in 2 minutes or on use.
    const QString code = extractLoginCode(title, body);
    if (!code.isEmpty()) {
        PillItem ci;
        ci.id = u"code:%1"_s.arg(notifyId);
        ci.kind = PillKind::Code;
        ci.notifyId = notifyId;
        ci.appName = appName;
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

void PillStore::pushMedia(const QString &playerId, const QString &title, const QString &artist,
                          const QString &artUrl, bool playing, bool canControl) {
    PillItem it;
    it.id = u"media:%1"_s.arg(playerId.isEmpty() ? u"default"_s : playerId);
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

void PillStore::pushTimer(const QString &timerId, const QString &label, qint64 remainingMs, bool ended) {
    PillItem it;
    it.id = u"timer:%1"_s.arg(timerId.isEmpty() ? u"default"_s : timerId);
    it.kind = ended ? PillKind::TimerEnd : PillKind::Timer;
    it.title = label;
    it.remainingMs = qMax<qint64>(0, remainingMs);
    it.timerEnded = ended;
    upsert(std::move(it));
}

void PillStore::clearTimer(const QString &timerId) {
    remove(u"timer:%1"_s.arg(timerId.isEmpty() ? u"default"_s : timerId));
}

void PillStore::pushPrivacy(const QString &kind, bool active) {
    const QString id = u"privacy:%1"_s.arg(kind);
    if (!active) {
        remove(id);
        return;
    }
    PillItem it;
    it.id = id;
    it.kind = PillKind::Privacy;
    it.privacyKind = kind;
    upsert(std::move(it));
}

QString PillStore::consumeCode(const QString &id) {
    if (m_locked) return {};
    auto it = m_items.find(id);
    if (it == m_items.end() || it->kind != PillKind::Code) return {};
    const QString code = it->code;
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
