// SPDX-License-Identifier: AGPL-3.0-or-later
#include "logindsource.h"

#include <QProcess>
#include <QRegularExpression>
#include <QTextStream>

namespace Taos::IdleWatch {

LogindSource::LogindSource(QObject *parent) : QObject(parent) {}

QVariantList LogindSource::parseInhibitList(const QString &text)
{
    QVariantList rows;
    // Real shape (captured on taosdesktop, systemd 257): header with aligned
    // columns, then one data row per inhibitor: WHO UID USER PID COMM WHAT WHY
    // MODE. Data rows are space-separated with SINGLE spaces, and WHY may
    // contain spaces, so the row is parsed from both ends: WHAT is one of the
    // fixed inhibitor operations, MODE is the trailing block/allow/delay token,
    // everything between them is WHY.
    const QStringList knownWhat = {
        QStringLiteral("idle"), QStringLiteral("sleep"), QStringLiteral("shutdown"),
        QStringLiteral("handle-power-key"), QStringLiteral("handle-suspend-key"),
        QStringLiteral("handle-hibernate-key"), QStringLiteral("handle-lid-switch")};
    const QStringList lines = text.split(QLatin1Char('\n'), Qt::SkipEmptyParts);
    for (const QString &line : lines) {
        const QString trimmed = line.trimmed();
        if (trimmed.isEmpty() || trimmed.startsWith(QLatin1String("WHO")))
            continue;
        if (trimmed.contains(QLatin1String("inhibitors listed")))
            continue;
        const QStringList cols = trimmed.split(QLatin1Char(' '), Qt::SkipEmptyParts);
        if (cols.size() < 7)
            continue;
        int whatIdx = -1;
        for (int i = 5; i < cols.size(); ++i) {
            if (knownWhat.contains(cols.at(i))) {
                whatIdx = i;
                break;
            }
        }
        if (whatIdx < 0)
            continue;
        const QString mode = cols.last();
        const QStringList modes = {QStringLiteral("block"), QStringLiteral("allow"),
                                   QStringLiteral("delay")};
        const bool hasMode = modes.contains(mode);
        const QString why = hasMode
            ? cols.mid(whatIdx + 1, cols.size() - whatIdx - 2).join(QLatin1Char(' '))
            : cols.mid(whatIdx + 1).join(QLatin1Char(' '));
        QVariantMap row;
        const QString who = cols.at(0);
        const QString pid = cols.at(3);
        const QString comm = cols.at(4);
        row.insert(QStringLiteral("id"), QStringLiteral("logind:%1:%2").arg(who, pid));
        row.insert(QStringLiteral("appId"), comm);
        row.insert(QStringLiteral("appGroup"), comm);
        QString title = QStringLiteral("%1 inhibits %2").arg(who, cols.at(whatIdx));
        if (!why.isEmpty())
            title += QStringLiteral(": %1").arg(why);
        row.insert(QStringLiteral("title"), title);
        rows.append(row);
    }
    return rows;
}

bool LogindSource::refresh(QString *error)
{
    QProcess p;
    p.start(QStringLiteral("systemd-inhibit"), {QStringLiteral("--list"), QStringLiteral("--no-pager")});
    if (!p.waitForStarted(3000)) {
        if (error) *error = QStringLiteral("cannot start systemd-inhibit");
        return false;
    }
    if (!p.waitForFinished(5000)) {
        p.kill();
        if (error) *error = QStringLiteral("systemd-inhibit timed out");
        return false;
    }
    if (p.exitStatus() != QProcess::NormalExit || p.exitCode() != 0) {
        if (error) *error = QStringLiteral("systemd-inhibit exited %1").arg(p.exitCode());
        return false;
    }
    const QString out = QString::fromLocal8Bit(p.readAllStandardOutput());
    const QVariantList rows = parseInhibitList(out);
    if (rows != m_rows) {
        m_rows = rows;
        emit inhibitorsChanged();
    }
    return true;
}

bool LogindSource::refreshFromLogind(QString *error)
{
    // logind's ListInhibitors reply shape (verified on taosdesktop's systemd 257,
    // dbus-send --print-reply=literal): one struct per inhibitor:
    //   struct { what who why mode uint32 uid uint32 pid }
    // e.g. "idle taos-probe probe test block uint32 996 uint32 331435".
    QProcess p;
    p.start(QStringLiteral("dbus-send"),
            {QStringLiteral("--system"), QStringLiteral("--dest=org.freedesktop.login1"),
             QStringLiteral("--print-reply=literal"), QStringLiteral("/org/freedesktop/login1"),
             QStringLiteral("org.freedesktop.login1.Manager.ListInhibitors")});
    if (!p.waitForStarted(3000)) {
        if (error) *error = QStringLiteral("cannot start dbus-send");
        return false;
    }
    if (!p.waitForFinished(5000)) {
        p.kill();
        if (error) *error = QStringLiteral("dbus-send timed out");
        return false;
    }
    if (p.exitStatus() != QProcess::NormalExit) {
        if (error) *error = QStringLiteral("dbus-send failed to reach logind");
        return false;
    }
    const QString out = QString::fromLocal8Bit(p.readAllStandardOutput());
    QVariantList rows;
    // Each struct line: what who why mode (four bare words), then uint32 uid, uint32 pid.
    // why can contain spaces, so take the first three words as what/who/why-start and
    // the last two numeric tokens as uid/pid; the middle remainder is why.
    const QRegularExpression lineRe(QStringLiteral("^\\s+([a-z-]+)\\s+(\\S+)\\s+(.+?)\\s+(block|allow|deny)\\s+uint32\\s+(\\d+)\\s+uint32\\s+(\\d+)\\s*$"));
    const QStringList lines = out.split(QLatin1Char('\n'));
    int n = 0;
    for (const QString &line : lines) {
        const auto m = lineRe.match(line);
        if (!m.hasMatch())
            continue;
        QVariantMap row;
        const QString what = m.captured(1);
        const QString who = m.captured(2);
        const QString why = m.captured(3);
        const QString pid = m.captured(6);
        row.insert(QStringLiteral("id"), QStringLiteral("logind:%1:%2").arg(who, pid));
        row.insert(QStringLiteral("appId"), QString());
        row.insert(QStringLiteral("appGroup"), QString());
        row.insert(QStringLiteral("title"),
                   QStringLiteral("%1 inhibits %2: %3").arg(who, what, why));
        rows.append(row);
        ++n;
    }
    if (rows != m_rows) {
        m_rows = rows;
        emit inhibitorsChanged();
    }
    return true;
}

}  // namespace Taos::IdleWatch
