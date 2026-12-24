// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// Convert common five-field cron expressions to human-readable words. Unknown patterns are
// returned as-is with a "Custom schedule" marker. The controller evaluates cron in UTC; the
// words say "UTC" beside them. Next run times are shown in the person's local time.
#include <QMap>
#include <QObject>
#include <QString>
#include <QVariantMap>

namespace Taos::ProjectsApp {

class CronWords : public QObject
{
    Q_OBJECT
public:
    explicit CronWords(QObject *parent = nullptr);
    static void registerTypes();

    /// Convert a cron expression to words. Returns a map with:
    /// - "text": the human-readable description (e.g., "Every day at 03:00")
    /// - "isCustom": true if the pattern was not recognized
    /// - "raw": the original cron expression
    Q_INVOKABLE QVariantMap describe(const QString &cronExpr) const;

    /// Compute the next fire time from a cron expression and a base timestamp (UTC).
    /// Returns the next fire as a Unix timestamp (seconds), or 0 on error.
    Q_INVOKABLE double nextFire(const QString &cronExpr, double baseTs) const;

private:
    static QString describeImpl(const QString &cronExpr);
    static double computeNextFireImpl(const QString &cronExpr, double baseTs);
};

} // namespace Taos::ProjectsApp
