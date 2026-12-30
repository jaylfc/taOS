// SPDX-License-Identifier: AGPL-3.0-or-later
// taos-session: the command line face of the desktop's shared taOS sign-in.
//
//   taos-session status              signed in as <user> / signed out / controller unreachable
//   taos-session login [--user U]    read the password from stdin (one line), sign in, store the session
//   taos-session logout              sign out at the controller, then remove the stored session
//   taos-session acquire             one request to the controller's desktop sign-in socket (no password)
//   taos-session sso                 the desktop session service: acquire at login, renew, release on stop
//
// Exit status: 0 signed in (or done), 1 signed out / refused, 2 controller unreachable, 3 bad usage.
// `sso` stopped by SIGTERM or SIGINT releases the session and then ends BY that signal: exit 0 means "nothing to
// serve here" to its supervisor, which would not start it again.
// The session lives in $XDG_RUNTIME_DIR/taos/session (directory 0700, file 0600). The token is never
// printed, never taken from argv or the environment, and never logged.
#include <QCoreApplication>
#include <QFile>
#include <QSocketNotifier>
#include <QTextStream>
#include <QTimer>

#include <atomic>
#include <csignal>
#include <cstdio>

#include <fcntl.h>
#include <unistd.h>

#include "taosqt/desktopsession.h"
#include "taosqt/desktopsso.h"
#include "taosqt/session.h"

using namespace Qt::StringLiterals;
using namespace Taos;

namespace {
QTextStream &out()
{
    static QTextStream s(stdout);
    return s;
}
constexpr int kTimeoutMs = 15000;
std::atomic<int> g_stop{0};          // the signal that asked us to stop
int g_wake[2] = {-1, -1};            // a signal wakes the event loop through this pipe
void onSignal(int sig)
{
    g_stop = sig;
    [[maybe_unused]] const auto written = ::write(g_wake[1], "", 1);
}
// exit() before the event loop runs does nothing, and the token source may answer inside start().
void finish(int code) { QMetaObject::invokeMethod(QCoreApplication::instance(), [code] { QCoreApplication::exit(code); }, Qt::QueuedConnection); }
} // namespace

int main(int argc, char **argv)
{
    QCoreApplication app(argc, argv);
    const QStringList args = app.arguments().mid(1);
    if (args.isEmpty() || (args.first() != u"status"_s && args.first() != u"login"_s && args.first() != u"logout"_s
                              && args.first() != u"acquire"_s && args.first() != u"sso"_s)) {
        QTextStream(stderr) << "usage: taos-session status | login [--user NAME] (password on stdin) | logout | acquire | sso [--wait]\n";
        return 3;
    }
    const QString cmd = args.first();
    QString user;
    const int ui = args.indexOf(u"--user"_s);
    if (ui >= 0 && ui + 1 < args.size())
        user = args.at(ui + 1);

    ClientOptions options;
    if (qEnvironmentVariableIsSet("TAOS_URL"))
        options.baseUrl = QUrl(qEnvironmentVariable("TAOS_URL"));
    Session session(options);
    auto *source = new DesktopSessionTokenSource;
    session.setTokenSource(source);
    if (source->path().isEmpty()) {
        QTextStream(stderr) << "taos-session: no XDG_RUNTIME_DIR, nothing can be stored\n";
        return 3;
    }

    if (cmd == u"acquire"_s || cmd == u"sso"_s) {
        DesktopSso sso(DesktopSso::defaultSocketPath(), options.baseUrl, source, cmd == u"sso"_s ? u"desktop"_s : u"cli"_s);
        if (cmd == u"acquire"_s) {
            source->clearSignedOut(); // asking for it by hand is a sign-in
            DesktopSso::Result res = DesktopSso::Failed;
            QObject::connect(&sso, &DesktopSso::finished, &app, [&](DesktopSso::Result r) { res = r; });
            sso.acquire();
            switch (res) {
            case DesktopSso::Issued: out() << "signed in through the desktop sign-in\n"; break;
            case DesktopSso::Unlinked: out() << "this Linux account is not linked to a taOS person\n"; break;
            case DesktopSso::NoSocket: out() << "no desktop sign-in socket\n"; break;
            case DesktopSso::NotOurs: out() << "a session from a password sign-in is already stored\n"; break;
            case DesktopSso::Pending: out() << "waiting for the hub owner to approve sign-in from this computer\n"; break;
            case DesktopSso::Unpaired: out() << "this computer is not paired with a taOS hub\n"; break;
            case DesktopSso::Refused: out() << "the hub refused sign-in from this computer for this account\n"; break;
            default: out() << "failed\n"; break;
            }
            out().flush();
            return res == DesktopSso::Issued ? 0 : 1;
        }
        // The service: a new login starts signed in (the sign-out mark belongs to the login before it).
        source->clearSignedOut();
        const bool wait = args.contains(u"--wait"_s);
        sso.setWait(wait);
        if (::pipe2(g_wake, O_NONBLOCK | O_CLOEXEC) != 0) {
            QTextStream(stderr) << "taos-session: no pipe for the stop signal\n";
            return 2;
        }
        std::signal(SIGTERM, onSignal);
        std::signal(SIGINT, onSignal);
        bool first = true;
        int code = 0;
        QObject::connect(&sso, &DesktopSso::finished, &app, [&](DesktopSso::Result r) {
            const bool never = r == DesktopSso::Unlinked || r == DesktopSso::Refused;
            const bool notYet = r == DesktopSso::NoSocket || r == DesktopSso::Unpaired;
            if (wait ? never : first && (never || notYet)) {
                // Nothing to serve here (remote controller, or this account is not linked): exit 0, not restarted.
                code = 0;
                finish(0);
            }
            first = false;
        });
        QSocketNotifier stopped(g_wake[0], QSocketNotifier::Read);
        QObject::connect(&stopped, &QSocketNotifier::activated, &app, [&] { stopped.setEnabled(false); finish(0); });
        sso.run();
        if (g_stop)
            finish(0); // the first request has an event loop of its own, which took the wake-up
        const int rc = app.exec();
        sso.stop();
        if (const int sig = g_stop) {
            std::signal(sig, SIG_DFL);
            std::raise(sig);
        }
        return rc != 0 ? rc : code;
    }

    QTimer::singleShot(cmd == u"logout"_s ? 5000 : kTimeoutMs, &app, [] { out() << "controller unreachable\n"; out().flush(); finish(2); });

    if (cmd == u"login"_s) {
        QFile in;
        in.open(stdin, QIODevice::ReadOnly);
        QString password = QString::fromUtf8(in.readLine()).trimmed();
        if (password.isEmpty()) {
            QTextStream(stderr) << "taos-session: the password is read from stdin\n";
            return 3;
        }
        QObject::connect(&session, &Session::signedIn, &app, [&] {
            out() << "signed in as " << session.userName() << "\n"; out().flush();
            QTimer::singleShot(200, &app, [] { QCoreApplication::exit(0); });
        });
        QObject::connect(&session, &Session::signInFailed, &app, [&](const Error &e) {
            out() << (e.kind() == Error::Network ? u"controller unreachable"_s : e.userMessage()) << "\n"; out().flush();
            finish(e.kind() == Error::Network ? 2 : 1);
        });
        session.signIn(user, password);
        password.fill(QLatin1Char('\0'));
        return app.exec();
    }

    // status and logout start from whatever is stored; a refused session is dropped by the token source.
    QObject::connect(&session, &Session::signInRequired, &app, [&] {
        out() << "signed out\n"; out().flush();
        finish(cmd == u"logout"_s ? 0 : 1);
    });
    QObject::connect(&session, &Session::signInFailed, &app, [&](const Error &e) {
        if (e.kind() == Error::Network && cmd == u"logout"_s) {
            // Cannot tell the controller: still remove the local copy, and say so.
            source->forget();
            out() << "controller unreachable: local session removed, the controller was not told\n"; out().flush();
            finish(2);
            return;
        }
        out() << (e.kind() == Error::Network ? u"controller unreachable"_s : e.userMessage()) << "\n"; out().flush();
        finish(e.kind() == Error::Network ? 2 : 1);
    });
    QObject::connect(&session, &Session::signedIn, &app, [&] {
        if (cmd == u"status"_s) {
            out() << "signed in as " << session.userName() << "\n"; out().flush();
            finish(0);
            return;
        }
        session.client()->call(u"auth.logout"_s)->then(&app, [&](const Result &r) {
            source->forget();
            session.client()->forgetCredentials();
            out() << (r.ok() ? u"signed out"_s : u"local session removed, the controller did not confirm"_s) << "\n"; out().flush();
            finish(r.ok() ? 0 : 2);
        });
    });
    session.start();
    return app.exec();
}
