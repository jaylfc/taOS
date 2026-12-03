// SPDX-License-Identifier: AGPL-3.0-or-later
// The link service. One unix socket per app group (and one for the host's own apps); a connection says only what it
// wants opened, and which group it came from is the socket it arrived on. One line in, one line out:
//   OPEN <url>   ->  OK opening <app> | OK asking ... | ERR <code> <words>
//   PING         ->  OK pong <group>
// The answer is immediate: opening happens in a child process (a sign-in forward can wait minutes), and so does
// asking the person. Access: the sockets are mode 0600 in a 0700 directory of this person. The container runtime's proxy
// reaches them under another uid, so (like the sign-in forward) the peer's uid is not a check here; the directory and
// the per-group socket are, plus the rate limit and what the broker refuses.
#include "broker.h"

#include <QCoreApplication>
#include <QJsonArray>
#include <QDir>
#include <QElapsedTimer>
#include <QProcess>
#include <QTextStream>

#include <algorithm>
#include <csignal>
#include <map>
#include <vector>
#include <cstring>
#include <poll.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/un.h>
#include <unistd.h>
#include <fcntl.h>

using namespace Qt::StringLiterals;

namespace TaosAppGroups {

namespace {

volatile std::sig_atomic_t gStop = 0;
void onSignal(int) { gStop = 1; }

constexpr int kMaxLine = 8300;      // a link is at most 8192 characters
constexpr int kMaxPending = 32;     // connections that have not sent their line yet
constexpr int kReadMs = 2000;

struct Listener { int fd; QString group; QString path; bool ours; };
struct Pending { int fd; QString group; QByteArray buf; qint64 deadline; };
struct Bucket { double tokens; qint64 at; };

QString groupOfName(const QString &n) { return n == u"host"_s ? QString() : n; }

int bindSocket(const QString &path, QString *err)
{
    const QByteArray p = QFile::encodeName(path);
    sockaddr_un a{};
    a.sun_family = AF_UNIX;
    if (p.size() >= int(sizeof a.sun_path)) { *err = u"socket path too long: %1"_s.arg(path); return -1; }
    std::memcpy(a.sun_path, p.constData(), size_t(p.size()));
    ::unlink(p.constData());
    const int fd = ::socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC | SOCK_NONBLOCK, 0);
    if (fd < 0) { *err = QString::fromLocal8Bit(std::strerror(errno)); return -1; }
    const mode_t old = ::umask(0177);
    const int br = ::bind(fd, reinterpret_cast<sockaddr *>(&a), sizeof a);
    ::umask(old);
    if (br != 0 || ::listen(fd, 16) != 0) { *err = QString::fromLocal8Bit(std::strerror(errno)); ::close(fd); return -1; }
    ::chmod(p.constData(), 0600);
    return fd;
}

void reply(int fd, const QString &text)
{
    QByteArray b = text.toUtf8();
    b.replace('\n', ' ').replace('\r', ' ');
    b += '\n';
    (void)!::write(fd, b.constData(), size_t(b.size()));
}

class Limiter {
public:
    Limiter()
    {
        const QStringList p = qEnvironmentVariable("TAOS_APPGROUPS_OPENURL_RATE").split(u',');
        if (p.size() == 2) { burst = p[0].toDouble(); perSec = p[1].toDouble(); }
    }
    bool take(const QString &group)
    {
        const qint64 now = m_clock.elapsed();
        Bucket &b = m_b.try_emplace(group, Bucket{burst, now}).first->second;
        b.tokens = std::min(burst, b.tokens + perSec * double(now - b.at) / 1000.0);
        b.at = now;
        if (b.tokens < 1.0)
            return false;
        b.tokens -= 1.0;
        return true;
    }
private:
    double burst = 10, perSec = 1;
    QElapsedTimer m_clock = [] { QElapsedTimer t; t.start(); return t; }();
    std::map<QString, Bucket> m_b;
};

QString handle(Engine &e, Limiter &lim, const QString &group, const QString &line)
{
    const QString who = group.isEmpty() ? u"host"_s : group;
    if (line == u"PING"_s)
        return u"OK pong "_s + who;
    if (!line.startsWith(u"OPEN "_s))
        return u"ERR 2 taOS did not understand that request"_s;
    const QString url = line.mid(5);
    if (!lim.take(group))
        return u"ERR 429 too many links at once from %1; wait a moment"_s.arg(who);
    const Result plan = e.planUrl(url, group);
    const QString self = QCoreApplication::applicationFilePath();
    QStringList from;
    if (!group.isEmpty())
        from = {u"--from"_s, group};
    if (plan.ok) {
        if (!QProcess::startDetached(self, QStringList{u"open-url"_s} + from + QStringList{url}))
            return u"ERR 1 taOS could not start the link opener"_s;
        return u"OK opening "_s + plan.data.value(u"app"_s).toString();
    }
    if (plan.exit == ExitUnavailable && plan.data.contains(u"ask"_s)) {
        if (plan.data.value(u"candidates"_s).toArray().isEmpty()) {
            Engine::notifyPerson(u"A link could not be opened: no web browser is installed. Add one in the Store."_s);
            return u"ERR 9 no web browser is installed to open this link; add one in the Store"_s;
        }
        if (Engine::pickerCommand().isEmpty()) {
            Engine::notifyPerson(u"A link could not be opened: no browser is chosen. Choose one in Settings, Default apps."_s);
            return u"ERR 9 no browser is chosen and taOS cannot ask you right now; choose one in Settings, Default apps"_s;
        }
        if (!QProcess::startDetached(self, QStringList{u"pick-and-open"_s} + from + QStringList{url}))
            return u"ERR 1 taOS could not start the picker"_s;
        return u"OK asking which app should open this link"_s;
    }
    return u"ERR %1 %2"_s.arg(plan.exit).arg(plan.error);
}

} // namespace

int serveLinks(Engine &e)
{
    const QString dir = Engine::openurlDir();
    QDir().mkpath(dir);
    ::chmod(QFile::encodeName(dir).constData(), 0700);
    std::signal(SIGTERM, onSignal);
    std::signal(SIGINT, onSignal);
    std::signal(SIGPIPE, SIG_IGN);
    std::vector<Listener> ls;
    // sockets handed over by systemd (socket activation), named by FileDescriptorName
    const int n = qEnvironmentVariableIntValue("LISTEN_FDS");
    if (qEnvironmentVariableIntValue("LISTEN_PID") == int(::getpid()) && n > 0) {
        const QStringList names = qEnvironmentVariable("LISTEN_FDNAMES").split(u':');
        for (int i = 0; i < n; ++i)
            ls.push_back({3 + i, groupOfName(names.value(i)), {}, false});
        qunsetenv("LISTEN_FDS");
    }
    auto ensure = [&](const QString &group) {
        for (const Listener &l : ls)
            if (l.group == group)
                return;
        QString err;
        const QString path = Engine::openurlSocket(group);
        const int fd = bindSocket(path, &err);
        if (fd < 0) {
            QTextStream(stderr) << "taos-appgroups: cannot listen on " << path << ": " << err << '\n';
            return;
        }
        ls.push_back({fd, group, path, true});
    };
    const bool activated = !ls.empty();
    Limiter lim;
    std::vector<Pending> pend;
    QElapsedTimer clock;
    clock.start();
    qint64 lastScan = -100000;
    while (!gStop) {
        if (!activated && clock.elapsed() - lastScan > 5000) {
            lastScan = clock.elapsed();
            ensure(QString());
            const Result g = e.groups();
            for (const QJsonValue &v : g.data.value(u"groups"_s).toArray())
                ensure(v.toObject().value(u"name"_s).toString());
        }
        std::vector<pollfd> pf;
        for (const Listener &l : ls) pf.push_back({l.fd, POLLIN, 0});
        for (const Pending &p : pend) pf.push_back({p.fd, POLLIN, 0});
        ::poll(pf.data(), pf.size(), 500);
        const qint64 now = clock.elapsed();
        for (size_t i = 0; i < ls.size(); ++i)
            if (pf[i].revents & POLLIN) {
                const int c = ::accept4(ls[i].fd, nullptr, nullptr, SOCK_CLOEXEC | SOCK_NONBLOCK);
                if (c < 0) continue;
                if (pend.size() >= size_t(kMaxPending)) { reply(c, u"ERR 429 taOS is busy; try again"_s); ::close(c); continue; }
                pend.push_back({c, ls[i].group, {}, now + kReadMs});
            }
        for (size_t k = 0; k < pend.size();) {
            Pending &p = pend[k];
            const short ev = pf.size() > ls.size() + k ? pf[ls.size() + k].revents : short(0);
            bool done = false;
            if (ev & (POLLIN | POLLHUP)) {
                char buf[1024];
                const ssize_t r = ::read(p.fd, buf, sizeof buf);
                if (r > 0) p.buf.append(buf, int(r));
                else if (r == 0 || (errno != EAGAIN && errno != EWOULDBLOCK)) done = true;
                const int nl = p.buf.indexOf('\n');
                if (nl >= 0) {
                    reply(p.fd, handle(e, lim, p.group, QString::fromUtf8(p.buf.left(nl))));
                    done = true;
                } else if (p.buf.size() > kMaxLine) {
                    reply(p.fd, u"ERR 5 that link is too long"_s);
                    done = true;
                }
            }
            if (!done && now > p.deadline) done = true;
            if (done) { ::close(p.fd); pend.erase(pend.begin() + long(k)); }
            else ++k;
        }
    }
    for (const Listener &l : ls)
        if (l.ours) { ::close(l.fd); ::unlink(QFile::encodeName(l.path).constData()); }
    return 0;
}

Result linkClient(const QString &url)
{
    const QByteArray p = QFile::encodeName(Engine::openurlSocket(QString()));
    sockaddr_un a{};
    a.sun_family = AF_UNIX;
    if (p.size() >= int(sizeof a.sun_path))
        return Result::fail(ExitFailed, u"the link service's socket path is too long"_s);
    std::memcpy(a.sun_path, p.constData(), size_t(p.size()));
    const int fd = ::socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0);
    if (fd < 0 || ::connect(fd, reinterpret_cast<sockaddr *>(&a), sizeof a) != 0) {
        if (fd >= 0) ::close(fd);
        return Result::fail(ExitFailed, u"the taOS link service is not running (taos-appgroups broker install)"_s);
    }
    const QByteArray line = (url.startsWith(u"PING"_s) ? url : u"OPEN "_s + url).toUtf8() + '\n';
    (void)!::write(fd, line.constData(), size_t(line.size()));
    pollfd pf{fd, POLLIN, 0};
    QByteArray out;
    if (::poll(&pf, 1, 15000) > 0) {
        char b[2048];
        const ssize_t n = ::read(fd, b, sizeof b);
        if (n > 0) out = QByteArray(b, int(n));
    }
    ::close(fd);
    const QString t = QString::fromUtf8(out).trimmed();
    if (t.startsWith(u"OK"_s)) {
        Result r;
        r.data[u"answer"_s] = t;
        return r;
    }
    return Result::fail(ExitFailed, t.isEmpty() ? u"the taOS link service did not answer"_s : t.section(u' ', 2));
}

} // namespace TaosAppGroups
