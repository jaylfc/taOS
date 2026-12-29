// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QJsonValue>
#include <QString>
#include <QtGlobal>
#include <unistd.h>

// What dock.json's "size" and "magnify" may say, and the running dock's socket. Header only: the Settings app reads the
// same file and talks to the same socket.
//   size:    "small" (28), "medium" (36), "large" (48), or a number of pixels, 20 to 64
//   magnify: true (55), false (0), or a number 0 (off) to 100: the percent an icon under the pointer grows by
// Both are carried as the word the file used, so writing another key leaves them as they were.
namespace DockValues {

inline constexpr int kMinSize = 20, kMaxSize = 64, kDefaultSize = 28;
inline constexpr int kMagnifyOn = 55, kMaxMagnify = 100;

inline bool isWholeNumber(const QString &t, int *out) {
    bool ok = false;
    const int v = t.toInt(&ok);
    if (ok) *out = v;
    return ok;
}

// The pixels `token` stands for; -1 when it is neither a size word nor a number in range.
inline int sizePx(const QString &token) {
    if (token == QLatin1String("small")) return 28;
    if (token == QLatin1String("medium")) return 36;
    if (token == QLatin1String("large")) return 48;
    int v = 0;
    return isWholeNumber(token, &v) && v >= kMinSize && v <= kMaxSize ? v : -1;
}

// The level `token` stands for; -1 when it is neither true, false nor a number in range.
inline int magnifyLevel(const QString &token) {
    if (token == QLatin1String("true")) return kMagnifyOn;
    if (token == QLatin1String("false")) return 0;
    int v = 0;
    return isWholeNumber(token, &v) && v >= 0 && v <= kMaxMagnify ? v : -1;
}

// From the file: a number out of range is held to the range; anything else that makes no sense is the default.
inline QString sizeToken(const QJsonValue &v) {
    if (v.isDouble()) return QString::number(qRound(qBound(double(kMinSize), v.toDouble(), double(kMaxSize))));
    const QString word = v.toString();
    return word == QLatin1String("medium") || word == QLatin1String("large") ? word : QStringLiteral("small");
}

inline QString magnifyToken(const QJsonValue &v) {
    if (v.isDouble()) return QString::number(qRound(qBound(0.0, v.toDouble(), double(kMaxMagnify))));
    return v.toBool(false) ? QStringLiteral("true") : QStringLiteral("false");
}

inline QJsonValue sizeJson(const QString &token) {
    int v = 0;
    return isWholeNumber(token, &v) ? QJsonValue(v) : QJsonValue(token);
}

inline QJsonValue magnifyJson(const QString &token) {
    int v = 0;
    return isWholeNumber(token, &v) ? QJsonValue(v) : QJsonValue(token == QLatin1String("true"));
}

inline QString socketPath() {
    const QString run = qEnvironmentVariable("XDG_RUNTIME_DIR");
    const QString dir = run.isEmpty() ? QStringLiteral("/tmp/taos-shell-%1").arg(getuid()) : run + QStringLiteral("/taos-shell");
    return dir + QStringLiteral("/dock.sock");
}

}  // namespace DockValues
