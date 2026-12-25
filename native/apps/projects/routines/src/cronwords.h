// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// Convert five-field cron expressions to human-readable words. The text is split into exactly five fields,
// each matched whole; everything that is not matched is shown as it is, marked "Custom schedule". The
// controller evaluates cron in UTC; the words say "UTC" beside them. Next run times come from the
// controller's next_fire and are shown in the person's local time.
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

    /// The controller's next run (Unix seconds) in the person's local time: "Today 17:00",
    /// "Tomorrow 04:00", "Mon 28 Dec, 04:00". 0 or less reads "Not planned". nowMs is for tests.
    Q_INVOKABLE QString nextRunWords(double nextFire, double nowMs = -1) const;
};

} // namespace Taos::ProjectsApp
