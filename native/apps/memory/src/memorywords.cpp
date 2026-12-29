// SPDX-License-Identifier: AGPL-3.0-or-later
#include "memorywords.h"

#include <QCoreApplication>
#include <QDateTime>
#include <QLocale>
#include <QRegularExpression>

using namespace Qt::StringLiterals;

namespace Taos::Apps::Words {

QString masked(QString text)
{
    // whole secrets first, then "name: value" pairs, then a password inside an address
    static const QRegularExpression whole(
        u"-----BEGIN [A-Z ]*PRIVATE KEY-----[\\s\\S]*?(-----END [A-Z ]*-----|$)"
        "|\\b(?:sk|rk|pk)-[A-Za-z0-9_\\-]{8,}|\\bgh[pousr]_[A-Za-z0-9]{16,}|\\bgithub_pat_[A-Za-z0-9_]{20,}"
        "|\\bxox[abprs]-[A-Za-z0-9\\-]{10,}|\\bAKIA[0-9A-Z]{16}\\b"
        "|\\beyJ[A-Za-z0-9_\\-]{8,}\\.[A-Za-z0-9_\\-]{8,}\\.[A-Za-z0-9_\\-]{4,}"
        "|(?<=[Bb]earer )[A-Za-z0-9._\\-]{12,}"_s);
    static const QRegularExpression named(
        u"\\b(password|passwd|passphrase|secret|token|api[_ \\-]?key)(\"?\\s*[:=]\\s*|\\s+is\\s+)\"?[^\\s\",;]{4,}"_s,
        QRegularExpression::CaseInsensitiveOption);
    static const QRegularExpression inUrl(u"(://)[^/\\s:@]+:[^/\\s@]+@"_s);
    const QString hidden = u"[hidden]"_s;
    text.replace(whole, hidden);
    text.replace(named, u"\\1\\2"_s + hidden);
    text.replace(inUrl, u"\\1"_s);
    return text;
}

QString why(const Taos::Error &e)
{
    switch (e.kind()) {
    case Taos::Error::Network:
        return QCoreApplication::translate("Memory", "The controller cannot be reached.");
    case Taos::Error::Forbidden:
        return QCoreApplication::translate("Memory", "Only an administrator can see this.");
    case Taos::Error::Decode:
        return QCoreApplication::translate("Memory", "The controller answered in a way this app cannot read.");
    default:
        return QCoreApplication::translate("Memory", "The controller had a problem.");
    }
}

QString count(qint64 n) { return QLocale(QLocale::English).toString(n); }

QDate today() { return QDateTime::currentDateTimeUtc().date(); }

QDate date(const QString &text)
{
    return text.size() == 10 ? QDate::fromString(text, Qt::ISODate) : QDate();
}

QString day(const QDate &d, const QDate &now)
{
    if (!d.isValid())
        return {};
    if (d == now)
        return QCoreApplication::translate("Memory", "Today");
    if (d == now.addDays(-1))
        return QCoreApplication::translate("Memory", "Yesterday");
    return QLocale(QLocale::English).toString(d, d.year() == now.year() ? u"dddd d MMMM"_s : u"d MMMM yyyy"_s);
}

QString plural(qint64 n, const QString &one, const QString &many)
{
    return count(n) + u' ' + (n == 1 ? one : many);
}

QString cron(const QString &line)
{
    const QStringList f = line.simplified().split(u' ');
    if (f.size() != 5 || f[2] != u"*"_s || f[3] != u"*"_s)
        return {};
    bool mOk = false, hOk = false, dOk = false;
    const int minute = f[0].toInt(&mOk), hour = f[1].toInt(&hOk), weekday = f[4].toInt(&dOk);
    if (!mOk || minute < 0 || minute > 59)
        return {};
    if (f[1] == u"*"_s && f[4] == u"*"_s)
        return minute == 0 ? QCoreApplication::translate("Memory", "Every hour")
                           : QCoreApplication::translate("Memory", "Every hour at minute %1").arg(minute);
    if (!hOk || hour < 0 || hour > 23)
        return {};
    const QString at = u"%1:%2"_s.arg(hour, 2, 10, u'0').arg(minute, 2, 10, u'0');
    if (f[4] == u"*"_s)
        return QCoreApplication::translate("Memory", "Every day at %1").arg(at);
    if (!dOk || weekday < 0 || weekday > 7)
        return {};
    const QString name = QLocale(QLocale::English).dayName(weekday == 0 ? 7 : weekday);
    return QCoreApplication::translate("Memory", "Every %1 at %2").arg(name, at);
}

QString title(const QString &key)
{
    QString t = key;
    t.replace(u'_', u' ');
    if (!t.isEmpty())
        t[0] = t[0].toUpper();
    return t;
}

bool secretKey(const QString &key)
{
    static const QRegularExpression re(u"(token|secret|password|passphrase|api_?key|_key|^key)$"_s,
                                       QRegularExpression::CaseInsensitiveOption);
    return re.match(key).hasMatch();
}

} // namespace Taos::Apps::Words
