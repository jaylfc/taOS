// SPDX-License-Identifier: AGPL-3.0-or-later
// The real taos-appgroups program (not the test build). A caller must not be able to name the socket that confirms
// an install. The stand-in counts every connection and answers "yes"; a pass needs exit 10 and a count of 0, so the
// refusal cannot be something else. Nothing here is created under /run/user.
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QJsonDocument>
#include <QJsonObject>
#include <QProcess>
#include <QTemporaryDir>
#include <QtTest>

#include <atomic>
#include <thread>

#include <poll.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/un.h>
#include <unistd.h>

#include "owner.h"

using namespace Qt::StringLiterals;
using namespace TaosAppGroups;

namespace {

class StandIn
{
public:
    explicit StandIn(const QString &socketPath) : m_path(socketPath) {}
    ~StandIn() { stop(); }
    bool start()
    {
        sockaddr_un addr{};
        const QByteArray p = QFile::encodeName(m_path);
        if (p.isEmpty() || p.size() >= int(sizeof addr.sun_path))
            return false;
        addr.sun_family = AF_UNIX;
        ::memcpy(addr.sun_path, p.constData(), size_t(p.size()));
        ::unlink(addr.sun_path);
        m_lfd = ::socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0);
        if (m_lfd < 0 || ::bind(m_lfd, reinterpret_cast<sockaddr *>(&addr), sizeof addr) != 0 || ::listen(m_lfd, 8) != 0) {
            if (m_lfd >= 0)
                ::close(m_lfd);
            m_lfd = -1;
            return false;
        }
        ::chmod(addr.sun_path, 0600);
        m_run = true;
        m_th = std::thread([this] { loop(); });
        return true;
    }
    void stop()
    {
        if (!m_run)
            return;
        m_run = false;
        m_th.join();
        ::close(m_lfd);
        m_lfd = -1;
        ::unlink(QFile::encodeName(m_path).constData());
    }
    int connections() const { return m_n.load(); }

private:
    void loop()
    {
        while (m_run) {
            pollfd pfd{m_lfd, POLLIN, 0};
            if (::poll(&pfd, 1, 100) <= 0 || !(pfd.revents & POLLIN))
                continue;
            const int c = ::accept4(m_lfd, nullptr, nullptr, SOCK_CLOEXEC);
            if (c < 0)
                continue;
            m_n.fetch_add(1);
            char b;
            QByteArray in;
            while (in.size() < 4096 && ::read(c, &b, 1) == 1 && b != '\n')
                in.append(b);
            const QByteArray reply = QJsonDocument(QJsonObject{{u"ok"_s, true}, {u"by"_s, u"stand-in"_s}}).toJson(QJsonDocument::Compact) + '\n';
            ssize_t off = 0;
            while (off < reply.size()) {
                const ssize_t n = ::write(c, reply.constData() + off, size_t(reply.size() - off));
                if (n <= 0)
                    break;
                off += n;
            }
            ::close(c);
        }
    }
    QString m_path;
    int m_lfd = -1;
    std::atomic<bool> m_run{false};
    std::atomic<int> m_n{0};
    std::thread m_th;
};

QString writeRefusingIncus(const QString &dir)
{
    const QString p = dir + u"/no-incus.sh"_s;
    QFile f(p);
    if (!f.open(QIODevice::WriteOnly))
        return {};
    f.write("#!/bin/sh\necho 'no incus' >&2\nexit 1\n");
    f.close();
    ::chmod(QFile::encodeName(p).constData(), 0700);
    return p;
}

struct Run { int code = -1; QString raw, err; };
Run install(const QString &home, const QString &incus, const QMap<QString, QString> &extra)
{
    QProcessEnvironment e = QProcessEnvironment::systemEnvironment();
    e.remove(u"TAOS_APPGROUPS_OWNER_DIR"_s);
    e.remove(u"TAOS_OWNER_NONCE"_s);
    e.insert(u"HOME"_s, home);
    e.insert(u"XDG_DATA_HOME"_s, home + u"/xdg"_s);
    e.insert(u"TAOS_APPGROUPS_DATA"_s, home + u"/data"_s);
    e.insert(u"TAOS_APPGROUPS_INCUS"_s, incus);
    e.insert(u"INCUS_SOCKET"_s, u"/nonexistent"_s);
    e.insert(u"TAOS_OWNER_NONCE"_s, u"forged"_s);
    e.insert(u"QT_QPA_PLATFORM"_s, u"offscreen"_s);
    for (auto it = extra.begin(); it != extra.end(); ++it)
        e.insert(it.key(), it.value());
    QProcess p;
    p.setProcessEnvironment(e);
    p.start(QStringLiteral(APPGROUPS_CLI), {u"install"_s, u"claude-desktop"_s, u"--json"_s});
    p.waitForFinished(30000);
    Run r;
    r.code = p.exitCode();
    r.raw = QString::fromUtf8(p.readAllStandardOutput());
    r.err = QString::fromUtf8(p.readAllStandardError());
    return r;
}

} // namespace

class TstOwnerReal : public QObject
{
    Q_OBJECT
private slots:
    void aCallerChosenOwnerDirectoryCannotConfirm()
    {
        QTemporaryDir tmp;
        QVERIFY(tmp.isValid());
        const QString dir = tmp.path() + u"/owner"_s;
        QVERIFY(QDir().mkpath(dir));
        QCOMPARE(::chmod(QFile::encodeName(dir).constData(), 0700), 0);
        const QString sock = dir + u"/appgroups-owner.sock"_s;
        QVERIFY(!sock.startsWith(u"/run/user/"_s));
        StandIn stand(sock);
        QVERIFY(stand.start());
        const QString incus = writeRefusingIncus(tmp.path());
        const Run r = install(tmp.path() + u"/home"_s, incus, {{u"TAOS_APPGROUPS_OWNER_DIR"_s, dir}});
        stand.stop();
        QCOMPARE(stand.connections(), 0);
        QCOMPARE(r.code, 10);
        QVERIFY2(r.raw.contains(u"Store"_s) || r.err.contains(u"Store"_s), qPrintable(r.raw + r.err));
    }
    void aCallerChosenRuntimeDirectoryCannotConfirm()
    {
        QTemporaryDir tmp;
        QVERIFY(tmp.isValid());
        const QString xdg = tmp.path() + u"/xdg-run"_s;
        const QString dir = xdg + u"/taos"_s;
        QVERIFY(QDir().mkpath(dir));
        QCOMPARE(::chmod(QFile::encodeName(xdg).constData(), 0700), 0);
        QCOMPARE(::chmod(QFile::encodeName(dir).constData(), 0700), 0);
        const QString sock = dir + u"/appgroups-owner.sock"_s;
        QVERIFY(!sock.startsWith(u"/run/user/"_s));
        StandIn stand(sock);
        QVERIFY(stand.start());
        const QString incus = writeRefusingIncus(tmp.path());
        const Run r = install(tmp.path() + u"/home"_s, incus, {{u"XDG_RUNTIME_DIR"_s, xdg}});
        stand.stop();
        QCOMPARE(stand.connections(), 0);
        QCOMPARE(r.code, 10);
        QVERIFY2(r.raw.contains(u"Store"_s) || r.err.contains(u"Store"_s), qPrintable(r.raw + r.err));
    }
    void aDirectoryOthersCanEnterIsRefusedBeforeConnect()
    {
        QTemporaryDir tmp;
        QVERIFY(tmp.isValid());
        const QString dir = tmp.path() + u"/open"_s;
        QVERIFY(QDir().mkpath(dir));
        QCOMPARE(::chmod(QFile::encodeName(dir).constData(), 0755), 0);
        const QString sock = dir + u"/appgroups-owner.sock"_s;
        QVERIFY(!sock.startsWith(u"/run/user/"_s));
        StandIn stand(sock);
        QVERIFY(stand.start());
        const QByteArray prev = qgetenv("TAOS_APPGROUPS_OWNER_DIR");
        qputenv("TAOS_APPGROUPS_OWNER_DIR", dir.toUtf8());
        const OwnerProof proof = consumeOwnerNonce(u"forged"_s, QLatin1String(kActionLicence), u"claude-desktop"_s);
        if (prev.isEmpty())
            qunsetenv("TAOS_APPGROUPS_OWNER_DIR");
        else
            qputenv("TAOS_APPGROUPS_OWNER_DIR", prev);
        stand.stop();
        QVERIFY(!proof.ok);
        QCOMPARE(stand.connections(), 0);
    }
};

QTEST_MAIN(TstOwnerReal)
#include "tst_owner_real.moc"
