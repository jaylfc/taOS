// SPDX-License-Identifier: AGPL-3.0-or-later
// taos-idle-watch: who is keeping the screen awake. Owns org.taos.IdleWatch on the
// session bus and answers `taos-idle-watch status --json` from the same model.
#include <QCommandLineParser>
#include <QCoreApplication>
#include <QDBusConnection>
#include <QDBusInterface>
#include <QDBusReply>
#include <QJsonDocument>
#include <QSocketNotifier>
#include <QTextStream>
#include <QTimer>
#include <csignal>
#include <cstdio>
#include <unistd.h>

#include "blockers.h"
#include "idlestate.h"
#include "logindsource.h"
#include "service.h"

using namespace Taos::IdleWatch;
using namespace Qt::StringLiterals;

static int g_sig[2] = {-1, -1};
static void onSignal(int) { const char c = 1; const ssize_t r = write(g_sig[1], &c, 1); (void)r; }

/// The CLI mode: read the status from the running daemon (or print a local report
/// when the daemon is not up). `--json` prints the machine-readable report.
static int runStatus(bool json)
{
    QDBusInterface iface(u"org.taos.IdleWatch"_s, u"/org/taos/IdleWatch"_s, u"org.taos.IdleWatch"_s,
                         QDBusConnection::sessionBus());
    if (iface.isValid()) {
        const QDBusReply<QString> reply = iface.call(u"statusJson"_s);
        if (reply.isValid()) {
            QTextStream out(stdout);
            out << reply.value() << "\n";
            return 0;
        }
    }
    // No daemon: build a local report from logind alone (the Wayland feed needs the
    // daemon's compositor connection).
    BlockerList list;
    LogindSource logind;
    QString why;
    if (logind.refresh(&why))
        list.setLogindInhibitors(logind.inhibitors());
    list.setTimers(900, 900);
    QTextStream out(stdout);
    out << QString::fromUtf8(QJsonDocument(list.reportJson()).toJson()) << "\n";
    return 0;
}

// The daily health-check line (card item 4): print "screen did not sleep last night:
// kept awake by X" when the session never went idle because something held an inhibitor.
// Empty output (exit 0) means the screen slept or the daemon is down.
static int runOvernightReport()
{
    QDBusInterface iface(u"org.taos.IdleWatch"_s, u"/org/taos/IdleWatch"_s, u"org.taos.IdleWatch"_s,
                         QDBusConnection::sessionBus());
    QVariantMap status;
    if (iface.isValid()) {
        const QDBusReply<QVariantMap> reply = iface.call(u"status"_s);
        if (reply.isValid())
            status = reply.value();
    }
    if (status.isEmpty()) {
        // No daemon: fall back to logind alone (the Wayland feed needs the daemon).
        BlockerList list;
        LogindSource logind;
        QString why;
        Q_UNUSED(why);
        if (logind.refresh(&why))
            list.setLogindInhibitors(logind.inhibitors());
        const QJsonObject rep = list.reportJson();
        const QJsonDocument doc{rep};
        status = QJsonDocument::fromJson(doc.toJson()).object().toVariantMap();
    }
    const bool wentIdle = status.value(u"idle"_s).toBool();
    const QVariantList blockers = status.value(u"blockers"_s).toList();
    const QString line = BlockerList::overnightReportLine(blockers, wentIdle);
    if (!line.isEmpty()) {
        QTextStream out(stdout);
        out << line << "\n";
    }
    return 0;
}

int main(int argc, char **argv)
{
    if (argc >= 2 && QByteArray(argv[1]) == "--version") {
        printf("taos-idle-watch %s\n", TAOS_IDLEWATCH_VERSION);
        return 0;
    }
    QCoreApplication app(argc, argv);
    QCoreApplication::setApplicationName(u"taos-idle-watch"_s);
    QTextStream err(stderr);

    QCommandLineParser parser;
    parser.setApplicationDescription(u"Report who is keeping the screen awake."_s);
    parser.addHelpOption();
    const QCommandLineOption jsonOpt(u"json"_s, u"Print the machine-readable report."_s);
    const QCommandLineOption daemonOpt(u"daemon"_s, u"Run as the session service (default)."_s);
    parser.addOption(jsonOpt);
    parser.addOption(daemonOpt);
    parser.process(app);

    // `taos-idle-watch status --json` (the card's CLI) and bare `--json`.
    const QStringList args = parser.positionalArguments();
    if (!args.isEmpty() && args.first() == u"status"_s || parser.isSet(jsonOpt))
        return runStatus(parser.isSet(jsonOpt) || (args.size() > 1 && args.at(1) == u"--json"_s));
    if (!args.isEmpty() && args.first() == u"overnight-report"_s)
        return runOvernightReport();

    // Daemon mode: own the bus name, refresh logind periodically, run.
    BlockerList list;
    IdleState idle;
    LogindSource logind;
    Service svc(&list, &idle, &logind);

    QDBusConnection bus = QDBusConnection::sessionBus();
    QString why;
    if (!svc.start(bus, &why)) {
        err << u"taos-idle-watch: " << why << u"\n";
        return bus.isConnected() ? 0 : 1;
    }
    // Refresh the logind list on a timer (the Wayland inhibitor feed is pushed by the
    // KWin bridge over feedInhibitors()).
    auto *timer = new QTimer(&app);
    QObject::connect(timer, &QTimer::timeout, &app, [&logind, &list] {
        QString why;
        if (logind.refresh(&why))
            list.setLogindInhibitors(logind.inhibitors());
    });
    timer->start(15000);

    bus.connect(QString(), u"/org/freedesktop/DBus/Local"_s, u"org.freedesktop.DBus.Local"_s,
                u"Disconnected"_s, &app, SLOT(quit()));
    if (::pipe(g_sig) == 0) {
        auto *sn = new QSocketNotifier(g_sig[0], QSocketNotifier::Read, &app);
        QObject::connect(sn, &QSocketNotifier::activated, &app, [] { QCoreApplication::quit(); });
        std::signal(SIGTERM, onSignal);
        std::signal(SIGINT, onSignal);
    }
    return app.exec();
}
