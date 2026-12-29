// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QJsonObject>
#include <QString>
#include <QStringList>

namespace Taos::Pilld {

constexpr qint64 kMaxArtBytes = 4 * 1024 * 1024;
constexpr qint64 kMaxDataArtBytes = 64 * 1024;
constexpr int kVolumeBrightnessTtlMs = 1500;
constexpr int kLoginCodeTtlMs = 120000;

enum class PillKind {
    Question,
    Code,
    Volume,
    Brightness,
    TimerEnd,
    Notification,
    Media,
    Privacy,
    Timer,
};

struct PillAction {
    QString key;
    QString label;
    QString role;   // "primary" (approves), "danger" (refuses) or empty
};

struct PillItem {
    QString id;
    QString sender;  // D-Bus unique name of the sender (items are removed when sender disconnects)
    PillKind kind = PillKind::Notification;
    qint64 updatedAtMs = 0;
    int ttlMs = 0;  // 0 = persistent until cleared

    // Shared display fields (PlainText only; untrusted input never interpreted as rich text)
    QString title;
    QString body;
    QString appName;

    // Notification / question fields (routed through notifyd's single id/answer path)
    quint32 notifyId = 0;
    QVector<PillAction> actions;

    // Login code (never logged, never written to clipboard, expires after 2 min or on use)
    QString code;

    // Volume / brightness
    int percent = 0;
    bool muted = false;

    // Media (MPRIS)
    QString artist;
    QString artUrl;  // sanitized: only file: (<= 4 MB) or data:image/... (<= 64 KB), never http(s)
    bool playing = false;
    bool canControl = false;
    bool canPlayPause = false;
    bool canNext = false;
    bool canPrevious = false;
    bool canSeek = false;
    qint64 positionMs = 0;    // where the track was at positionAtMs (never polled)
    qint64 positionAtMs = 0;  // wall clock
    qint64 lengthMs = 0;
    QString trackId;          // for SetPosition; never serialized
    quint32 track = 0;        // a number per track, so a seek can say which one it was drawn for
    QString icon;             // the player's desktop id, shown when there is no usable cover

    // Timer
    qint64 remainingMs = 0;
    bool timerEnded = false;
    bool paused = false;
    qint64 endsAtMs = 0;  // wall clock; 0 unless running

    // Privacy ("mic" or "camera")
    QString privacyKind;
};

int priorityFor(PillKind kind);
QString kindName(PillKind kind);

// Extracts a 4-8 digit login/verification code from a notification when an OTP context phrase
// appears within a few words of the number. If matchedRaw is non-null, stores the exact matched
// substring (including whitespace/hyphen separators) for redaction. Never logs the code.
QString extractLoginCode(const QString &title, const QString &body, QString *matchedRaw = nullptr);

// Replaces the extracted login code (and exact matchedRaw substring) in text so the companion
// notification item never broadcasts the secret in ItemsChanged / GetItems.
QString redactLoginCode(const QString &text, const QString &code, const QString &matchedRaw = QString());

// Allows only file: (local file <= maxFileBytes) or data:image/... (<= maxDataBytes). Rejects http(s) and other schemes.
QString sanitizeArtUrl(const QString &raw, qint64 maxFileBytes = kMaxArtBytes, qint64 maxDataBytes = kMaxDataArtBytes);

// Serializes one item for faces. When locked == true: only Volume and Media are permitted,
// and Media names/texts/art are redacted so no personal text leaks on the lock screen.
// Returns an empty QJsonObject when the item is hidden by the lock gate.
QJsonObject itemToJson(const PillItem &item, bool locked);

}  // namespace Taos::Pilld
