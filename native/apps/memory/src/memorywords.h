// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// The words the engine puts numbers, dates and times in, and the mask that keeps a
// secret found in a record out of the window.
#include <QDate>
#include <QString>

#include "taosqt/error.h"

namespace Taos::Apps::Words {

/// Why a read failed, in this app's own words: the controller's error text can
/// carry paths and is never shown.
QString why(const Taos::Error &e);
/// `text` with anything that looks like a key, token or password replaced.
QString masked(QString text);
/// 12480 -> "12,480".
QString count(qint64 n);
/// "Today", "Yesterday" or "Sunday 27 December"; the year is added when it is another one.
QString day(const QDate &d, const QDate &today);
/// "1 day", "4 days".
QString plural(qint64 n, const QString &one, const QString &many);
/// A cron line in words ("Every day at 02:00"), empty when it is not a simple one.
QString cron(const QString &line);
/// "default_strategy" -> "Default strategy".
QString title(const QString &key);
/// A setting whose value must not be shown.
bool secretKey(const QString &key);
/// Today in UTC, the day the catalog counts in.
QDate today();
/// A real `YYYY-MM-DD`, or an invalid date.
QDate date(const QString &text);

} // namespace Taos::Apps::Words
