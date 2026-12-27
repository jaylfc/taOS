// SPDX-License-Identifier: AGPL-3.0-or-later
#include "pillitem.h"

#include <QFileInfo>
#include <QJsonArray>
#include <QRegularExpression>
#include <QUrl>

using namespace Qt::StringLiterals;

namespace Taos::Pilld {

int priorityFor(PillKind kind) {
    switch (kind) {
    case PillKind::Question:     return 100;
    case PillKind::Code:         return 90;
    case PillKind::Volume:       return 80;
    case PillKind::Brightness:   return 80;
    case PillKind::TimerEnd:     return 70;
    case PillKind::Notification: return 60;
    case PillKind::Media:        return 50;
    case PillKind::Privacy:      return 40;
    case PillKind::Timer:        return 30;
    }
    return 0;
}

QString kindName(PillKind kind) {
    switch (kind) {
    case PillKind::Question:     return u"question"_s;
    case PillKind::Code:         return u"code"_s;
    case PillKind::Volume:       return u"volume"_s;
    case PillKind::Brightness:   return u"brightness"_s;
    case PillKind::TimerEnd:     return u"timer_end"_s;
    case PillKind::Notification: return u"notification"_s;
    case PillKind::Media:        return u"media"_s;
    case PillKind::Privacy:      return u"privacy"_s;
    case PillKind::Timer:        return u"timer"_s;
    }
    return u"unknown"_s;
}

QString extractLoginCode(const QString &title, const QString &body) {
    const QString combined = title + QLatin1Char(' ') + body;
    static const QRegularExpression kContextRe(
        uR"(\b(code|otp|passcode|verify|verification|login|log in|sign[- ]?in|2fa|mfa|one[- ]?time|security code|pin|token|authenticate)\b)"_s,
        QRegularExpression::CaseInsensitiveOption);
    if (!kContextRe.match(combined).hasMatch()) return {};

    // Match 4 to 8 consecutive digits (optionally with a single middle space or hyphen like 123-456)
    // bounded so we do not match inside longer numbers, prices ($1234), or ISO dates (2026-12-27).
    static const QRegularExpression kCodeRe(
        uR"((?<![\d$£€¥\.\-])(\d{4,8}|\d{3}[-\s]\d{3})(?![\d\.\-]))"_s);
    auto it = kCodeRe.globalMatch(combined);
    while (it.hasNext()) {
        const QString raw = it.next().captured(1);
        QString digits;
        digits.reserve(raw.size());
        for (const QChar c : raw) {
            if (c.isDigit()) digits.append(c);
        }
        if (digits.size() >= 4 && digits.size() <= 8) return digits;
    }
    return {};
}

QString sanitizeArtUrl(const QString &raw, qint64 maxBytes) {
    const QString trimmed = raw.trimmed();
    if (trimmed.isEmpty()) return {};
    const QUrl url(trimmed);
    if (!url.isValid()) return {};
    const QString scheme = url.scheme().toLower();
    if (scheme == u"file"_s) {
        const QString local = url.toLocalFile();
        if (local.isEmpty()) return {};
        const QFileInfo fi(local);
        if (!fi.exists() || !fi.isFile() || fi.size() <= 0 || fi.size() > maxBytes) return {};
        return QUrl::fromLocalFile(fi.canonicalFilePath()).toString();
    }
    if (scheme == u"data"_s) {
        const int comma = trimmed.indexOf(QLatin1Char(','));
        if (comma < 0) return {};
        const QString header = trimmed.left(comma).toLower();
        if (!header.startsWith(u"data:image/"_s)) return {};
        const qint64 payloadLen = trimmed.size() - comma - 1;
        const bool isBase64 = header.endsWith(u";base64"_s);
        const qint64 estimatedBytes = isBase64 ? (payloadLen * 3) / 4 : payloadLen;
        if (payloadLen <= 0 || estimatedBytes > maxBytes) return {};
        return trimmed;
    }
    // http:, https:, ftp:, etc. are never fetched.
    return {};
}

QJsonObject itemToJson(const PillItem &item, bool locked) {
    if (locked) {
        // Locked screen: music and volume only; no names, texts, codes, or questions.
        if (item.kind == PillKind::Volume) {
            return QJsonObject{
                {u"id"_s, item.id},
                {u"kind"_s, kindName(item.kind)},
                {u"priority"_s, priorityFor(item.kind)},
                {u"percent"_s, item.percent},
                {u"muted"_s, item.muted},
            };
        }
        if (item.kind == PillKind::Media) {
            return QJsonObject{
                {u"id"_s, item.id},
                {u"kind"_s, kindName(item.kind)},
                {u"priority"_s, priorityFor(item.kind)},
                {u"playing"_s, item.playing},
                {u"canControl"_s, item.canControl},
            };
        }
        return {};
    }

    QJsonObject o{
        {u"id"_s, item.id},
        {u"kind"_s, kindName(item.kind)},
        {u"priority"_s, priorityFor(item.kind)},
    };
    switch (item.kind) {
    case PillKind::Question:
    case PillKind::Notification: {
        o.insert(u"notifyId"_s, qint64(item.notifyId));
        o.insert(u"appName"_s, item.appName);
        o.insert(u"title"_s, item.title);
        o.insert(u"body"_s, item.body);
        QJsonArray acts;
        for (const QString &a : item.actions) acts.append(a);
        o.insert(u"actions"_s, acts);
        break;
    }
    case PillKind::Code:
        o.insert(u"notifyId"_s, qint64(item.notifyId));
        o.insert(u"appName"_s, item.appName);
        o.insert(u"codeLength"_s, item.code.size());
        break;
    case PillKind::Volume:
        o.insert(u"percent"_s, item.percent);
        o.insert(u"muted"_s, item.muted);
        break;
    case PillKind::Brightness:
        o.insert(u"percent"_s, item.percent);
        break;
    case PillKind::Media:
        o.insert(u"title"_s, item.title);
        o.insert(u"artist"_s, item.artist);
        o.insert(u"artUrl"_s, item.artUrl);
        o.insert(u"playing"_s, item.playing);
        o.insert(u"canControl"_s, item.canControl);
        break;
    case PillKind::Timer:
    case PillKind::TimerEnd:
        o.insert(u"title"_s, item.title);
        o.insert(u"remainingMs"_s, item.remainingMs);
        o.insert(u"ended"_s, item.timerEnded);
        break;
    case PillKind::Privacy:
        o.insert(u"privacyKind"_s, item.privacyKind);
        break;
    }
    return o;
}

}  // namespace Taos::Pilld
