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
    // A question waits until it is answered, so it must hide nothing: a code and a level are shown over it, and of
    // a question, a message and a finished timer the newest is on top (PillStore::orderedItems).
    case PillKind::Code:         return 120;
    case PillKind::Volume:       return 110;
    case PillKind::Brightness:   return 110;
    case PillKind::Question:     return 100;
    case PillKind::TimerEnd:     return 100;
    case PillKind::Notification: return 100;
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

QString extractLoginCode(const QString &title, const QString &body, QString *matchedRaw) {
    if (matchedRaw) matchedRaw->clear();
    const QString combined = title + QLatin1Char(' ') + body;
    // Strong OTP phrases (bare "security", "token", "verify" alone are too weak).
    static const QRegularExpression kStrongOtpRe(
        uR"(\b(otp|passcode|pass-code|2fa|mfa|one[- ]?time|verification\s+code|security\s+code|login\s+code|sign[- ]?in\s+code|auth(?:entication)?\s+code|access\s+code|pin\s+code|confirm(?:ation)?\s+code)\b)"_s,
        QRegularExpression::CaseInsensitiveOption);
    // Standalone "code" counts only when NOT qualified by non-OTP words like error/discount/promo/zip/etc.
    static const QRegularExpression kBareCodeRe(
        uR"(\bcode\b)"_s, QRegularExpression::CaseInsensitiveOption);
    static const QRegularExpression kBadCodeQualifierRe(
        uR"(\b(error|status|http|exit|return|discount|promo|coupon|voucher|zip|postal|area|country|color|colour|source|qr|bar|postal|dialing|referral|invite|gift)\s+code\b)"_s,
        QRegularExpression::CaseInsensitiveOption);
    // Secondary sign-in phrase that counts only immediately after the number ("Use 739-204 to sign in").
    static const QRegularExpression kSignInAfterRe(
        uR"(\bto\s+(sign[- ]?in|log[- ]?in|verify|authenticate)\b)"_s,
        QRegularExpression::CaseInsensitiveOption);
    // Reject obvious non-OTP qualifiers immediately before the number.
    static const QRegularExpression kNonCodeBeforeRe(
        uR"(\b(in|on|at|port|order|room|year|ext|id|no|num|number|apt|suite|floor|line|page|step|item|update|version|release|error|status)\s+$)"_s,
        QRegularExpression::CaseInsensitiveOption);

    static const QRegularExpression kCodeRe(
        uR"((?<![\d$£€¥#\.\-])(\d{4,8}|\d{3}[-\s]\d{3})(?![\d\.\-]))"_s);
    auto it = kCodeRe.globalMatch(combined);
    while (it.hasNext()) {
        const auto m = it.next();
        const int start = m.capturedStart(1);
        const int end = m.capturedEnd(1);
        const QString beforeShort = combined.mid(qMax(0, start - 20), qMin(start, 20));
        if (kNonCodeBeforeRe.match(beforeShort).hasMatch()) continue;

        const QString windowBefore = combined.mid(qMax(0, start - 40), qMin(start, 40));
        const QString windowAfter = combined.mid(end, 28);
        const QString window = windowBefore + QLatin1Char(' ') + windowAfter;
        bool ok = kStrongOtpRe.match(window).hasMatch() || kSignInAfterRe.match(windowAfter).hasMatch();
        if (!ok && kBareCodeRe.match(window).hasMatch() && !kBadCodeQualifierRe.match(window).hasMatch()) {
            ok = true;
        }
        if (!ok) continue;

        const QString raw = m.captured(1);
        QString digits;
        digits.reserve(raw.size());
        for (const QChar c : raw) {
            if (c.isDigit()) digits.append(c);
        }
        if (digits.size() >= 4 && digits.size() <= 8) {
            if (matchedRaw) *matchedRaw = raw;
            return digits;
        }
    }
    return {};
}

QString redactLoginCode(const QString &text, const QString &code, const QString &matchedRaw) {
    if (text.isEmpty() || (code.isEmpty() && matchedRaw.isEmpty())) return text;
    QString out = text;
    const QString mask(qMax(code.size(), 4), QChar(0x2022));
    if (!matchedRaw.isEmpty()) out.replace(matchedRaw, mask);
    if (!code.isEmpty()) {
        out.replace(code, mask);
        if (code.size() == 6) {
            out.replace(code.left(3) + QLatin1Char('-') + code.mid(3), mask);
            out.replace(code.left(3) + QLatin1Char(' ') + code.mid(3), mask);
        }
    }
    return out;
}

QString sanitizeArtUrl(const QString &raw, qint64 maxFileBytes, qint64 maxDataBytes) {
    const QString trimmed = raw.trimmed();
    if (trimmed.isEmpty()) return {};
    const QUrl url(trimmed);
    if (!url.isValid()) return {};
    const QString scheme = url.scheme().toLower();
    if (scheme == u"file"_s) {
        const QString local = url.toLocalFile();
        if (local.isEmpty()) return {};
        const QFileInfo fi(local);
        if (!fi.exists() || !fi.isFile() || fi.size() <= 0 || fi.size() > maxFileBytes) return {};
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
        if (payloadLen <= 0 || estimatedBytes > maxDataBytes) return {};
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
                {u"canPlayPause"_s, item.canPlayPause},
                {u"canNext"_s, item.canNext},
                {u"canPrevious"_s, item.canPrevious},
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
        for (const PillAction &a : item.actions) {
            acts.append(QJsonObject{{u"key"_s, a.key}, {u"label"_s, a.label}, {u"role"_s, a.role}});
        }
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
        o.insert(u"canPlayPause"_s, item.canPlayPause);
        o.insert(u"canNext"_s, item.canNext);
        o.insert(u"canPrevious"_s, item.canPrevious);
        o.insert(u"canSeek"_s, item.canSeek);
        o.insert(u"track"_s, qint64(item.track));
        o.insert(u"positionMs"_s, item.positionMs);
        o.insert(u"positionAtMs"_s, item.positionAtMs);
        o.insert(u"lengthMs"_s, item.lengthMs);
        o.insert(u"appName"_s, item.appName);
        o.insert(u"icon"_s, item.icon);
        break;
    case PillKind::Timer:
    case PillKind::TimerEnd:
        o.insert(u"title"_s, item.title);
        o.insert(u"remainingMs"_s, item.remainingMs);
        o.insert(u"ended"_s, item.timerEnded);
        o.insert(u"paused"_s, item.paused);
        o.insert(u"endsAtMs"_s, item.endsAtMs);
        break;
    case PillKind::Privacy:
        o.insert(u"privacyKind"_s, item.privacyKind);
        break;
    }
    return o;
}

}  // namespace Taos::Pilld
