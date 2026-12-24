// SPDX-License-Identifier: AGPL-3.0-or-later
#include "cronwords.h"

#include <QCoreApplication>
#include <QDateTime>
#include <QJSEngine>
#include <QJsonArray>
#include <QJsonObject>
#include <QQmlEngine>
#include <QtQml/qqml.h>
#include <algorithm>
#include <cmath>

using namespace Qt::StringLiterals;

namespace Taos::ProjectsApp {

namespace {

// Common cron presets and their descriptions (UTC).
// minute hour day-of-month month day-of-week
struct Preset {
    QString pattern;
    QString text;
};

const Preset PRESETS[] = {
    {u"0 * * * *"_s,        u"Every hour"_s},
    {u"0 0 * * *"_s,        u"Every day at 00:00"_s},
    {u"0 1 * * *"_s,        u"Every day at 01:00"_s},
    {u"0 2 * * *"_s,        u"Every day at 02:00"_s},
    {u"0 3 * * *"_s,        u"Every day at 03:00"_s},
    {u"0 4 * * *"_s,        u"Every day at 04:00"_s},
    {u"0 5 * * *"_s,        u"Every day at 05:00"_s},
    {u"0 6 * * *"_s,        u"Every day at 06:00"_s},
    {u"0 7 * * *"_s,        u"Every day at 07:00"_s},
    {u"0 8 * * *"_s,        u"Every day at 08:00"_s},
    {u"0 9 * * *"_s,        u"Every day at 09:00"_s},
    {u"0 10 * * *"_s,       u"Every day at 10:00"_s},
    {u"0 11 * * *"_s,       u"Every day at 11:00"_s},
    {u"0 12 * * *"_s,       u"Every day at 12:00"_s},
    {u"0 13 * * *"_s,       u"Every day at 13:00"_s},
    {u"0 14 * * *"_s,       u"Every day at 14:00"_s},
    {u"0 15 * * *"_s,       u"Every day at 15:00"_s},
    {u"0 16 * * *"_s,       u"Every day at 16:00"_s},
    {u"0 17 * * *"_s,       u"Every day at 17:00"_s},
    {u"0 18 * * *"_s,       u"Every day at 18:00"_s},
    {u"0 19 * * *"_s,       u"Every day at 19:00"_s},
    {u"0 20 * * *"_s,       u"Every day at 20:00"_s},
    {u"0 21 * * *"_s,       u"Every day at 21:00"_s},
    {u"0 22 * * *"_s,       u"Every day at 22:00"_s},
    {u"0 23 * * *"_s,       u"Every day at 23:00"_s},
    {u"0 0 * * 0"_s,        u"Every Sunday at 00:00"_s},
    {u"0 0 * * 1"_s,        u"Every Monday at 00:00"_s},
    {u"0 0 * * 2"_s,        u"Every Tuesday at 00:00"_s},
    {u"0 0 * * 3"_s,        u"Every Wednesday at 00:00"_s},
    {u"0 0 * * 4"_s,        u"Every Thursday at 00:00"_s},
    {u"0 0 * * 5"_s,        u"Every Friday at 00:00"_s},
    {u"0 0 * * 6"_s,        u"Every Saturday at 00:00"_s},
    {u"0 0 1 * *"_s,        u"First day of every month at 00:00"_s},
    {u"0 12 1 * *"_s,       u"First day of every month at 12:00"_s},
    {u"0 0 * * 0#1"_s,      u"First Sunday of every month at 00:00"_s},
    {u"*/5 * * * *"_s,      u"Every 5 minutes"_s},
    {u"*/10 * * * *"_s,     u"Every 10 minutes"_s},
    {u"*/15 * * * *"_s,     u"Every 15 minutes"_s},
    {u"*/30 * * * *"_s,     u"Every 30 minutes"_s},
    {u"0 */2 * * *"_s,      u"Every 2 hours"_s},
    {u"0 */3 * * *"_s,      u"Every 3 hours"_s},
    {u"0 */4 * * *"_s,      u"Every 4 hours"_s},
    {u"0 */6 * * *"_s,      u"Every 6 hours"_s},
    {u"0 */8 * * *"_s,      u"Every 8 hours"_s},
    {u"0 */12 * * *"_s,     u"Every 12 hours"_s},
};

} // namespace

QString CronWords::describeImpl(const QString &cronExpr)
{
    QString trimmed = cronExpr.trimmed();
    // Try exact preset matches first
    for (const auto &p : PRESETS) {
        if (trimmed == p.pattern)
            return p.text;
    }
    // Try to parse common patterns: */n * * * *
    {
        static const QRegularExpression everyMin(u"^\\*/(\\d+)\\s+\\*\\s+\\*\\s+\\*\\s+\\*"_s);
        QRegularExpressionMatch m = everyMin.match(trimmed);
        if (m.hasMatch()) {
            int n = m.captured(1).toInt();
            if (n > 0 && n < 60)
                return u"Every %1 minutes"_s.arg(n);
        }
    }
    // 0 */n * * *
    {
        static const QRegularExpression everyHour(u"^0\\s+\\*/(\\d+)\\s+\\*\\s+\\*\\s+\\*"_s);
        QRegularExpressionMatch m = everyHour.match(trimmed);
        if (m.hasMatch()) {
            int n = m.captured(1).toInt();
            if (n > 0 && n < 24)
                return u"Every %1 hours"_s.arg(n);
        }
    }
    // 0 H * * * (specific hour)
    {
        static const QRegularExpression atHour(u"^0\\s+(\\d+)\\s+\\*\\s+\\*\\s+\\*"_s);
        QRegularExpressionMatch m = atHour.match(trimmed);
        if (m.hasMatch()) {
            int h = m.captured(1).toInt();
            if (h >= 0 && h < 24)
                return u"Every day at %1:%2"_s.arg(h, 2, 10, QChar(u'0')).arg(0, 2, 10, QChar(u'0'));
        }
    }
    // 0 H * * DOW
    {
        static const QRegularExpression atHourDow(u"^0\\s+(\\d+)\\s+\\*\\s+\\*\\s+(\\d)"_s);
        QRegularExpressionMatch m = atHourDow.match(trimmed);
        if (m.hasMatch()) {
            int h = m.captured(1).toInt();
            int d = m.captured(2).toInt();
            if (h >= 0 && h < 24 && d >= 0 && d <= 6) {
                static const QString days[] = {u"Sunday"_s, u"Monday"_s, u"Tuesday"_s, u"Wednesday"_s, u"Thursday"_s, u"Friday"_s, u"Saturday"_s};
                return u"Every %1 at %2:%3"_s.arg(days[d]).arg(h, 2, 10, QChar(u'0')).arg(0, 2, 10, QChar(u'0'));
            }
        }
    }
    // 0 0 D * * (day of month)
    {
        static const QRegularExpression dayOfMonth(u"^0\\s+0\\s+(\\d+)\\s+\\*\\s+\\*"_s);
        QRegularExpressionMatch m = dayOfMonth.match(trimmed);
        if (m.hasMatch()) {
            int d = m.captured(1).toInt();
            if (d >= 1 && d <= 31) {
                QString suffix;
                if (d % 10 == 1 && d != 11) suffix = u"st"_s;
                else if (d % 10 == 2 && d != 12) suffix = u"nd"_s;
                else if (d % 10 == 3 && d != 13) suffix = u"rd"_s;
                else suffix = u"th"_s;
                return u"Day %1%2 of every month at 00:00"_s.arg(d).arg(suffix);
            }
        }
    }
    // 0 H D * *
    {
        static const QRegularExpression atHourDom(u"^0\\s+(\\d+)\\s+(\\d+)\\s+\\*\\s+\\*"_s);
        QRegularExpressionMatch m = atHourDom.match(trimmed);
        if (m.hasMatch()) {
            int h = m.captured(1).toInt();
            int d = m.captured(2).toInt();
            if (h >= 0 && h < 24 && d >= 1 && d <= 31) {
                QString suffix;
                if (d % 10 == 1 && d != 11) suffix = u"st"_s;
                else if (d % 10 == 2 && d != 12) suffix = u"nd"_s;
                else if (d % 10 == 3 && d != 13) suffix = u"rd"_s;
                else suffix = u"th"_s;
                return u"Day %1%2 of every month at %3:00"_s.arg(d).arg(suffix).arg(h, 2, 10, QChar(u'0'));
            }
        }
    }
    // Custom: return the raw expression
    return trimmed;
}

// Very small croniter-like next fire computation for common patterns only.
// For unsupported patterns, returns 0.
double CronWords::computeNextFireImpl(const QString &cronExpr, double baseTs)
{
    // We only handle a subset of patterns here. The full controller uses croniter (Python).
    // This is a best-effort for the UI to show "next run" in local time.
    QString trimmed = cronExpr.trimmed();

    QDateTime base = QDateTime::fromSecsSinceEpoch(qint64(baseTs), Qt::UTC);
    QDateTime next = base;

    // */n * * * * - every n minutes
    {
        static const QRegularExpression re(u"^\\*/(\\d+)\\s+\\*\\s+\\*\\s+\\*\\s+\\*"_s);
        QRegularExpressionMatch m = re.match(trimmed);
        if (m.hasMatch()) {
            int n = m.captured(1).toInt();
            if (n > 0 && n < 60) {
                qint64 baseSecs = base.toSecsSinceEpoch();
                qint64 nextSecs = baseSecs + n * 60 - (baseSecs % (n * 60));
                return double(nextSecs);
            }
        }
    }
    // 0 */n * * * - every n hours
    {
        static const QRegularExpression re(u"^0\\s+\\*/(\\d+)\\s+\\*\\s+\\*\\s+\\*"_s);
        QRegularExpressionMatch m = re.match(trimmed);
        if (m.hasMatch()) {
            int n = m.captured(1).toInt();
            if (n > 0 && n < 24) {
                qint64 baseSecs = base.toSecsSinceEpoch();
                qint64 nextSecs = baseSecs + n * 3600 - (baseSecs % (n * 3600));
                return double(nextSecs);
            }
        }
    }
    // 0 H * * * - daily at hour H
    {
        static const QRegularExpression re(u"^0\\s+(\\d+)\\s+\\*\\s+\\*\\s+\\*"_s);
        QRegularExpressionMatch m = re.match(trimmed);
        if (m.hasMatch()) {
            int h = m.captured(1).toInt();
            if (h >= 0 && h < 24) {
                next.setTime(QTime(h, 0, 0));
                if (next <= base)
                    next = next.addDays(1);
                return double(next.toSecsSinceEpoch());
            }
        }
    }
    // 0 H * * DOW - weekly on day DOW at hour H
    {
        static const QRegularExpression re(u"^0\\s+(\\d+)\\s+\\*\\s+\\*\\s+(\\d)"_s);
        QRegularExpressionMatch m = re.match(trimmed);
        if (m.hasMatch()) {
            int h = m.captured(1).toInt();
            int targetDow = m.captured(2).toInt(); // 0=Sun, 6=Sat
            if (h >= 0 && h < 24 && targetDow >= 0 && targetDow <= 6) {
                next.setTime(QTime(h, 0, 0));
                int currentDow = (next.date().dayOfWeek() % 7); // Qt: 1=Mon, 7=Sun -> convert to 0=Sun, 6=Sat
                if (currentDow == 7) currentDow = 0;
                int daysAhead = (targetDow - currentDow + 7) % 7;
                if (daysAhead == 0 && next <= base)
                    daysAhead = 7;
                next = next.addDays(daysAhead);
                return double(next.toSecsSinceEpoch());
            }
        }
    }
    // 0 0 D * * - monthly on day D at 00:00
    {
        static const QRegularExpression re(u"^0\\s+0\\s+(\\d+)\\s+\\*\\s+\\*"_s);
        QRegularExpressionMatch m = re.match(trimmed);
        if (m.hasMatch()) {
            int d = m.captured(1).toInt();
            if (d >= 1 && d <= 31) {
                next.setTime(QTime(0, 0, 0));
                next.setDate(QDate(next.date().year(), next.date().month(), 1));
                int daysInMonth = next.date().daysInMonth();
                int day = std::min(d, daysInMonth);
                next.setDate(QDate(next.date().year(), next.date().month(), day));
                if (next <= base) {
                    next = next.addMonths(1);
                    daysInMonth = next.date().daysInMonth();
                    day = std::min(d, daysInMonth);
                    next.setDate(QDate(next.date().year(), next.date().month(), day));
                }
                return double(next.toSecsSinceEpoch());
            }
        }
    }
    // 0 H D * * - monthly on day D at hour H
    {
        static const QRegularExpression re(u"^0\\s+(\\d+)\\s+(\\d+)\\s+\\*\\s+\\*"_s);
        QRegularExpressionMatch m = re.match(trimmed);
        if (m.hasMatch()) {
            int h = m.captured(1).toInt();
            int d = m.captured(2).toInt();
            if (h >= 0 && h < 24 && d >= 1 && d <= 31) {
                next.setTime(QTime(h, 0, 0));
                next.setDate(QDate(next.date().year(), next.date().month(), 1));
                int daysInMonth = next.date().daysInMonth();
                int day = std::min(d, daysInMonth);
                next.setDate(QDate(next.date().year(), next.date().month(), day));
                if (next <= base) {
                    next = next.addMonths(1);
                    daysInMonth = next.date().daysInMonth();
                    day = std::min(d, daysInMonth);
                    next.setDate(QDate(next.date().year(), next.date().month(), day));
                }
                return double(next.toSecsSinceEpoch());
            }
        }
    }

    return 0.0; // unsupported pattern
}

CronWords::CronWords(QObject *parent) : QObject(parent) {}

void CronWords::registerTypes() { qmlRegisterSingletonType<CronWords>("Taos.Projects", 1, 0, "CronWords", [](QQmlEngine *, QJSEngine *) -> QObject * { return new CronWords; }); }

QVariantMap CronWords::describe(const QString &cronExpr) const
{
    QString text = describeImpl(cronExpr);
    bool isCustom = (text == cronExpr.trimmed());
    return QVariantMap{{u"text"_s, text}, {u"isCustom"_s, isCustom}, {u"raw"_s, cronExpr.trimmed()}};
}

double CronWords::nextFire(const QString &cronExpr, double baseTs) const
{
    return computeNextFireImpl(cronExpr, baseTs);
}

} // namespace Taos::ProjectsApp

namespace {
void registerCronWordsTypes() { Taos::ProjectsApp::CronWords::registerTypes(); }
}
Q_COREAPP_STARTUP_FUNCTION(registerCronWordsTypes)
