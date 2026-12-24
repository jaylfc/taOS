// SPDX-License-Identifier: AGPL-3.0-or-later
#include "cronwords.h"

#include <QCoreApplication>
#include <QDateTime>
#include <QJSEngine>
#include <QLocale>
#include <QQmlEngine>
#include <QRegularExpression>
#include <QtQml/qqml.h>

using namespace Qt::StringLiterals;

namespace Taos::ProjectsApp {

namespace {

// A whole field of one or two digits within [lo, hi]; -1 otherwise.
int number(const QString &field, int lo, int hi)
{
    static const QRegularExpression digits(u"^[0-9]{1,2}$"_s);
    if (!digits.match(field).hasMatch())
        return -1;
    const int n = field.toInt();
    return n >= lo && n <= hi ? n : -1;
}

// "*/n" whole, with n in [lo, hi]; -1 otherwise.
int step(const QString &field, int lo, int hi)
{
    if (!field.startsWith(u"*/"_s))
        return -1;
    return number(field.mid(2), lo, hi);
}

QString clock(int h, int m)
{
    return u"%1:%2"_s.arg(h, 2, 10, QChar(u'0')).arg(m, 2, 10, QChar(u'0'));
}

QString ordinal(int d)
{
    if (d % 10 == 1 && d != 11) return u"%1st"_s.arg(d);
    if (d % 10 == 2 && d != 12) return u"%1nd"_s.arg(d);
    if (d % 10 == 3 && d != 13) return u"%1rd"_s.arg(d);
    return u"%1th"_s.arg(d);
}

QString describeImpl(const QString &cronExpr)
{
    const QString raw = cronExpr.trimmed();
    // exactly five fields, separated by single spaces
    const QStringList f = raw.split(u' ');
    if (f.size() != 5)
        return raw;
    const QString &mi = f[0], &ho = f[1], &dom = f[2], &mon = f[3], &dow = f[4];
    if (mon != u"*")
        return raw;

    // */n * * * *
    if (ho == u"*" && dom == u"*" && dow == u"*") {
        const int n = step(mi, 1, 59);
        if (n == 1)
            return CronWords::tr("Every minute");
        if (n > 1)
            return CronWords::tr("Every %1 minutes").arg(n);
    }
    const int m = number(mi, 0, 59);
    if (m < 0)
        return raw;
    if (dom == u"*" && dow == u"*") {
        // m * * * *
        if (ho == u"*") {
            if (m == 0)
                return CronWords::tr("Every hour");
            return raw;
        }
        // m */n * * *
        const int n = step(ho, 2, 23);
        if (n > 0 && m == 0)
            return CronWords::tr("Every %1 hours").arg(n);
    }
    const int h = number(ho, 0, 23);
    if (h < 0)
        return raw;
    const QString at = clock(h, m);
    if (dom == u"*") {
        if (dow == u"*")
            return CronWords::tr("Every day at %1").arg(at);
        if (dow == u"1-5")
            return CronWords::tr("Every weekday at %1").arg(at);
        if (dow == u"0,6" || dow == u"6,0")
            return CronWords::tr("Every weekend day at %1").arg(at);
        const int d = number(dow, 0, 6);
        if (d >= 0) {
            const QString days[] = {CronWords::tr("Sunday"), CronWords::tr("Monday"), CronWords::tr("Tuesday"),
                                    CronWords::tr("Wednesday"), CronWords::tr("Thursday"), CronWords::tr("Friday"),
                                    CronWords::tr("Saturday")};
            return CronWords::tr("Every %1 at %2").arg(days[d], at);
        }
        return raw;
    }
    if (dow == u"*") {
        const int d = number(dom, 1, 31);
        if (d == 1)
            return CronWords::tr("First day of every month at %1").arg(at);
        if (d > 1)
            return CronWords::tr("Day %1 of every month at %2").arg(ordinal(d), at);
    }
    return raw;
}

} // namespace

CronWords::CronWords(QObject *parent) : QObject(parent) {}

void CronWords::registerTypes() { qmlRegisterSingletonType<CronWords>("Taos.Projects", 1, 0, "CronWords", [](QQmlEngine *, QJSEngine *) -> QObject * { return new CronWords; }); }

QVariantMap CronWords::describe(const QString &cronExpr) const
{
    QString text = describeImpl(cronExpr);
    bool isCustom = (text == cronExpr.trimmed());
    return QVariantMap{{u"text"_s, text}, {u"isCustom"_s, isCustom}, {u"raw"_s, cronExpr.trimmed()}};
}

QString CronWords::nextRunWords(double nextFire, double nowMs) const
{
    if (nextFire <= 0)
        return tr("Not planned");
    const QDateTime when = QDateTime::fromSecsSinceEpoch(qint64(nextFire)).toLocalTime();
    const QDate today = (nowMs >= 0 ? QDateTime::fromMSecsSinceEpoch(qint64(nowMs)) : QDateTime::currentDateTime()).toLocalTime().date();
    const QLocale en(QLocale::English, QLocale::UnitedKingdom);
    const QString time = en.toString(when.time(), u"HH:mm"_s);
    const qint64 days = today.daysTo(when.date());
    if (days == 0)
        return tr("Today %1").arg(time);
    if (days == 1)
        return tr("Tomorrow %1").arg(time);
    return tr("%1, %2").arg(en.toString(when.date(), u"ddd d MMM"_s), time);
}

} // namespace Taos::ProjectsApp

namespace {
void registerCronWordsTypes() { Taos::ProjectsApp::CronWords::registerTypes(); }
}
Q_COREAPP_STARTUP_FUNCTION(registerCronWordsTypes)
