// SPDX-License-Identifier: AGPL-3.0-or-later
// taos-session, the command line face of the desktop's shared sign-in, run as a real process against the
// fake controller: login writes the owner-only session file, status reads it, a second login-less app can use
// it, logout revokes it at the controller and removes it, and a refused or missing session is "signed out".
#include <QDir>
#include <QFileInfo>
#include <QJsonDocument>
#include <QJsonObject>
#include <QProcess>
#include <QTemporaryDir>
#include <QtTest>
#include <memory>

#include <unistd.h>

#include "fakecontroller.h"
#include "taosqt/desktopsession.h"
#include "taosqt/session.h"

using namespace Qt::StringLiterals;
using namespace Taos;

// `sso --wait` (a phone): the session can be up before the sign-in service, so it waits instead of ending.
struct Waiting
{
    QTemporaryDir rt, sd;
    QProcess svc;
    QString sock = sd.filePath(u"run/s.sock"_s), mode = sd.filePath(u"mode"_s), file = rt.filePath(u"taos/session"_s);
    bool start(const QUrl &url, int longestPauseMs)
    {
        QFile::setPermissions(rt.path(), QFileDevice::ReadOwner | QFileDevice::WriteOwner | QFileDevice::ExeOwner);
        QProcessEnvironment env;
        env.insert(u"XDG_RUNTIME_DIR"_s, rt.path());
        env.insert(u"TAOS_URL"_s, url.toString());
        env.insert(u"TAOS_DESKTOP_SSO_SOCKET"_s, sock);
        env.insert(u"TAOS_SSO_RETRY_MS"_s, QString::number(longestPauseMs));
        env.insert(u"QT_QPA_PLATFORM"_s, u"offscreen"_s);
        svc.setProcessEnvironment(env);
        svc.setProcessChannelMode(QProcess::MergedChannels);
        svc.start(QStringLiteral(TAOS_SESSION_BIN), {u"sso"_s, u"--wait"_s});
        return svc.waitForStarted();
    }
    void answer(const QByteArray &m) { QFile f(mode); if (f.open(QIODevice::WriteOnly)) f.write(m); }
    int asked() { QFile f(mode + u".asked"_s); return f.open(QIODevice::ReadOnly) ? int(f.readAll().count('\n')) : 0; }
    bool endsBy(int seconds) { return svc.state() == QProcess::NotRunning || svc.waitForFinished(seconds * 1000); }
};

class TstSessionCli : public QObject
{
    Q_OBJECT
    FakeController fake;

    struct Run { int code; QString out; };
    QString m_sock;
    // the fake desktop sign-in socket; `unlinked` answers every request with a refusal
    QProcess *startSso(const QString &sock, bool unlinked = false, const QString &mode = {})
    {
        auto *p = new QProcess;
        p->setProgram(u"python3"_s);
        QStringList a{QStringLiteral(FAKE_SSO_PY), sock, fake.url().toString()};
        if (unlinked)
            a << u"unlinked"_s;
        else if (!mode.isEmpty())
            a << mode;
        p->setArguments(a);
        p->start();
        if (!p->waitForReadyRead(10000) || !p->readLine().startsWith("READY")) { delete p; return nullptr; }
        return p;
    }
    Run run(const QString &runtimeDir, const QStringList &args, const QByteArray &stdinText = {}, const QUrl &url = {})
    {
        QProcess p;
        QProcessEnvironment env;
        if (!m_sock.isEmpty())
            env.insert(u"TAOS_DESKTOP_SSO_SOCKET"_s, m_sock);
        env.insert(u"XDG_RUNTIME_DIR"_s, runtimeDir);
        env.insert(u"TAOS_URL"_s, (url.isEmpty() ? fake.url() : url).toString());
        env.insert(u"QT_QPA_PLATFORM"_s, u"offscreen"_s);
        p.setProcessEnvironment(env);
        p.start(QStringLiteral(TAOS_SESSION_BIN), args);
        if (!stdinText.isEmpty())
            p.write(stdinText);
        p.closeWriteChannel();
        if (!p.waitForFinished(30000)) {
            p.kill();
            return {-1, u"timeout"_s};
        }
        return {p.exitCode(), QString::fromUtf8(p.readAllStandardOutput()) + QString::fromUtf8(p.readAllStandardError())};
    }

private Q_SLOTS:
    void initTestCase() { QVERIFY2(fake.ok(), "python3 fake controller did not start"); }
    void init() { fake.reset(); }

    void signedOutWithNothingStored()
    {
        QTemporaryDir rt;
        const Run r = run(rt.path(), {u"status"_s});
        QCOMPARE(r.code, 1);
        QVERIFY2(r.out.contains(u"signed out"_s), qPrintable(r.out));
    }

    void loginWritesAnOwnerOnlySessionThatStatusAndLogoutUse()
    {
        QTemporaryDir rt;
        QVERIFY(QFile::setPermissions(rt.path(), QFileDevice::ReadOwner | QFileDevice::WriteOwner | QFileDevice::ExeOwner));
        const QString file = rt.filePath(u"taos/session"_s);

        // wrong password: refused, nothing stored
        Run r = run(rt.path(), {u"login"_s}, "wrong-password\n");
        QCOMPARE(r.code, 1);
        QVERIFY(!QFileInfo::exists(file));

        // the password is read from stdin only
        r = run(rt.path(), {u"login"_s, u"--user"_s, u"alex"_s}, FAKE_PASSWORD.toUtf8() + "\n");
        QCOMPARE(r.code, 0);
        QVERIFY2(r.out.contains(u"signed in as"_s), qPrintable(r.out));
        QVERIFY(!r.out.contains(FAKE_PASSWORD));
        QVERIFY(QFileInfo::exists(file));
        const auto others = QFileDevice::ReadGroup | QFileDevice::WriteGroup | QFileDevice::ExeGroup
            | QFileDevice::ReadOther | QFileDevice::WriteOther | QFileDevice::ExeOther;
        QVERIFY(!(QFileInfo(file).permissions() & others));
        QVERIFY(!(QFileInfo(rt.filePath(u"taos"_s)).permissions() & others));
        QCOMPARE(QFileInfo(file).ownerId(), ::getuid());

        // status uses the stored session, without printing it
        r = run(rt.path(), {u"status"_s});
        QCOMPARE(r.code, 0);
        QVERIFY2(r.out.contains(u"signed in as"_s), qPrintable(r.out));
        QFile f(file);
        QVERIFY(f.open(QIODevice::ReadOnly));
        const QByteArray saved = f.readAll().trimmed();
        f.close();
        QVERIFY(!saved.isEmpty());
        QVERIFY(!r.out.contains(QString::fromUtf8(saved)));

        // logout: the controller forgets the session AND the file is gone
        r = run(rt.path(), {u"logout"_s});
        QCOMPARE(r.code, 0);
        QVERIFY(!QFileInfo::exists(file));
        Session replay(fastOptions(fake.url()));
        replay.setTokenSource(new SavedSessionTokenSource(saved));
        QSignalSpy need(&replay, &Session::signInRequired);
        replay.start();
        QTRY_COMPARE(need.size(), 1); // the old cookie is refused at the controller
        QCOMPARE(run(rt.path(), {u"status"_s}).code, 1);
    }

    void aRefusedSessionIsDroppedAndReportedSignedOut()
    {
        QTemporaryDir rt;
        QVERIFY(QFile::setPermissions(rt.path(), QFileDevice::ReadOwner | QFileDevice::WriteOwner | QFileDevice::ExeOwner));
        QCOMPARE(run(rt.path(), {u"login"_s}, FAKE_PASSWORD.toUtf8() + "\n").code, 0);
        fake.config({{u"expire"_s, true}});
        const Run r = run(rt.path(), {u"status"_s});
        QCOMPARE(r.code, 1);
        QVERIFY(!QFileInfo::exists(rt.filePath(u"taos/session"_s)));
    }

    void desktopSignInNeedsNoPasswordAndUsesTheKernelsAnswer()
    {
        QTemporaryDir rt, sd;
        QVERIFY(QFile::setPermissions(rt.path(), QFileDevice::ReadOwner | QFileDevice::WriteOwner | QFileDevice::ExeOwner));
        m_sock = sd.filePath(u"s.sock"_s);
        std::unique_ptr<QProcess> sso(startSso(m_sock));
        QVERIFY(sso);
        const QString file = rt.filePath(u"taos/session"_s);
        Run r = run(rt.path(), {u"acquire"_s});
        QCOMPARE(r.code, 0);
        QVERIFY2(r.out.contains(u"desktop sign-in"_s), qPrintable(r.out));
        const auto others = QFileDevice::ReadGroup | QFileDevice::WriteGroup | QFileDevice::ExeGroup
            | QFileDevice::ReadOther | QFileDevice::WriteOther | QFileDevice::ExeOther;
        QVERIFY(QFileInfo::exists(file));
        QVERIFY(!(QFileInfo(file).permissions() & others));
        // the controller accepts it: status verifies it with /auth/me
        r = run(rt.path(), {u"status"_s});
        QCOMPARE(r.code, 0);
        QVERIFY2(r.out.contains(u"signed in as"_s), qPrintable(r.out));
        // a password sign-in already stored is never overwritten
        QCOMPARE(run(rt.path(), {u"login"_s}, FAKE_PASSWORD.toUtf8() + "\n").code, 0);
        QCOMPARE(run(rt.path(), {u"acquire"_s}).code, 1);
        m_sock.clear();
    }

    // Pair once, then signed in everywhere (tsk-4j6xcg): on a paired worker node the socket is served by the
    // node sign-in service and the session belongs to the hub it names, not to TAOS_URL (nothing local).
    void aPairedNodeSignsInToTheHubTheSocketNames()
    {
        QTemporaryDir rt, sd;
        QVERIFY(QFile::setPermissions(rt.path(), QFileDevice::ReadOwner | QFileDevice::WriteOwner | QFileDevice::ExeOwner));
        m_sock = sd.filePath(u"s.sock"_s);
        std::unique_ptr<QProcess> sso(startSso(m_sock, false, u"node"_s));
        QVERIFY(sso);
        const QUrl nothingLocal(u"http://127.0.0.1:9"_s); // no local controller on this machine
        Run r = run(rt.path(), {u"acquire"_s}, {}, nothingLocal);
        QCOMPARE(r.code, 0);
        QFile f(rt.filePath(u"taos/session"_s));
        QVERIFY(f.open(QIODevice::ReadOnly));
        const QJsonObject snap = QJsonDocument::fromJson(f.readAll()).object();
        QCOMPARE(QUrl(snap.value(u"base_url"_s).toString()), fake.url());
        // every app restoring it is signed in to the hub with no form
        r = run(rt.path(), {u"status"_s}, {}, nothingLocal);
        QCOMPARE(r.code, 0);
        QVERIFY2(r.out.contains(u"signed in as"_s), qPrintable(r.out));
        m_sock.clear();
    }

    void waitingForTheOwnersApprovalStoresNothingAndKeepsAsking()
    {
        QTemporaryDir rt, sd;
        QVERIFY(QFile::setPermissions(rt.path(), QFileDevice::ReadOwner | QFileDevice::WriteOwner | QFileDevice::ExeOwner));
        m_sock = sd.filePath(u"s.sock"_s);
        std::unique_ptr<QProcess> sso(startSso(m_sock, false, u"pending"_s));
        QVERIFY(sso);
        const Run r = run(rt.path(), {u"acquire"_s});
        QCOMPARE(r.code, 1);
        QVERIFY2(r.out.contains(u"approve"_s), qPrintable(r.out));
        QVERIFY(!QFileInfo::exists(rt.filePath(u"taos/session"_s)));
        QVERIFY(QFileInfo::exists(rt.filePath(u"taos/sso-pending"_s))); // the form says "waiting for approval"
        QVERIFY(!QFileInfo::exists(rt.filePath(u"taos/sso-unlinked"_s)));
        // the service keeps running so it signs in by itself once the owner approves
        QProcess svc;
        QProcessEnvironment env;
        env.insert(u"XDG_RUNTIME_DIR"_s, rt.path());
        env.insert(u"TAOS_URL"_s, fake.url().toString());
        env.insert(u"TAOS_DESKTOP_SSO_SOCKET"_s, m_sock);
        env.insert(u"QT_QPA_PLATFORM"_s, u"offscreen"_s);
        svc.setProcessEnvironment(env);
        svc.start(QStringLiteral(TAOS_SESSION_BIN), {u"sso"_s});
        QVERIFY(svc.waitForStarted());
        QVERIFY(!svc.waitForFinished(3000));
        svc.terminate();
        QVERIFY(svc.waitForFinished(5000));
        // Stopped by a signal is not "nothing to do": a supervisor for which a clean exit is final must see a
        // failure and start it again (the software update ends the running pieces with SIGTERM).
        QCOMPARE(svc.exitStatus(), QProcess::CrashExit);
        m_sock.clear();
    }

    void aRefusalIsNotPresentedAsWaiting()
    {
        QTemporaryDir rt, sd;
        QVERIFY(QFile::setPermissions(rt.path(), QFileDevice::ReadOwner | QFileDevice::WriteOwner | QFileDevice::ExeOwner));
        m_sock = sd.filePath(u"s.sock"_s);
        std::unique_ptr<QProcess> sso(startSso(m_sock, false, u"denied"_s));
        QVERIFY(sso);
        const Run r = run(rt.path(), {u"acquire"_s});
        QCOMPARE(r.code, 1);
        QVERIFY2(r.out.contains(u"refused"_s), qPrintable(r.out));
        QVERIFY(!QFileInfo::exists(rt.filePath(u"taos/session"_s)));
        QVERIFY(!QFileInfo::exists(rt.filePath(u"taos/sso-pending"_s))); // never "waiting for approval"
        QCOMPARE(run(rt.path(), {u"sso"_s}).code, 0); // the service stops; the sign-in form is the way in
        m_sock.clear();
    }

    void anUnpairedNodeLeavesTheSharedSignInAsTheFallback()
    {
        QTemporaryDir rt, sd;
        QVERIFY(QFile::setPermissions(rt.path(), QFileDevice::ReadOwner | QFileDevice::WriteOwner | QFileDevice::ExeOwner));
        m_sock = sd.filePath(u"s.sock"_s);
        std::unique_ptr<QProcess> sso(startSso(m_sock, false, u"unpaired"_s));
        QVERIFY(sso);
        const Run r = run(rt.path(), {u"acquire"_s});
        QCOMPARE(r.code, 1);
        QVERIFY2(r.out.contains(u"not paired"_s), qPrintable(r.out));
        QVERIFY(!QFileInfo::exists(rt.filePath(u"taos/session"_s)));
        QVERIFY(!QFileInfo::exists(rt.filePath(u"taos/sso-pending"_s)));
        // nothing to serve: the service exits cleanly and the sign-in form is the way in
        QCOMPARE(run(rt.path(), {u"sso"_s}).code, 0);
        m_sock.clear();
    }

    void anUnlinkedAccountOrNoSocketLeavesTheSharedSignInAsTheFallback()
    {
        QTemporaryDir rt, sd;
        QVERIFY(QFile::setPermissions(rt.path(), QFileDevice::ReadOwner | QFileDevice::WriteOwner | QFileDevice::ExeOwner));
        m_sock = sd.filePath(u"s.sock"_s);
        QCOMPARE(run(rt.path(), {u"acquire"_s}).code, 1); // no socket
        std::unique_ptr<QProcess> sso(startSso(m_sock, true));
        QVERIFY(sso);
        const Run r = run(rt.path(), {u"acquire"_s});
        QCOMPARE(r.code, 1);
        QVERIFY2(r.out.contains(u"not linked"_s), qPrintable(r.out));
        QVERIFY(!QFileInfo::exists(rt.filePath(u"taos/session"_s)));
        QVERIFY(QFileInfo::exists(rt.filePath(u"taos/sso-unlinked"_s))); // the sign-in form can say why it is asked
        // the service has nothing to do and exits cleanly (the supervisor does not restart a clean exit)
        const Run d = run(rt.path(), {u"sso"_s});
        QCOMPARE(d.code, 0);
        m_sock.clear();
    }

    void theServiceSignsInAtLoginAndKeepsASignOut()
    {
        QTemporaryDir rt, sd;
        QVERIFY(QFile::setPermissions(rt.path(), QFileDevice::ReadOwner | QFileDevice::WriteOwner | QFileDevice::ExeOwner));
        m_sock = sd.filePath(u"s.sock"_s);
        std::unique_ptr<QProcess> fakeSso(startSso(m_sock));
        QVERIFY(fakeSso);
        const QString file = rt.filePath(u"taos/session"_s);
        QProcess svc;
        QProcessEnvironment env;
        env.insert(u"XDG_RUNTIME_DIR"_s, rt.path());
        env.insert(u"TAOS_URL"_s, fake.url().toString());
        env.insert(u"TAOS_DESKTOP_SSO_SOCKET"_s, m_sock);
        env.insert(u"QT_QPA_PLATFORM"_s, u"offscreen"_s);
        svc.setProcessEnvironment(env);
        svc.start(QStringLiteral(TAOS_SESSION_BIN), {u"sso"_s});
        QVERIFY(svc.waitForStarted());
        QTRY_VERIFY_WITH_TIMEOUT(QFileInfo::exists(file), 10000); // signed in at login, no password
        QCOMPARE(run(rt.path(), {u"status"_s}).code, 0);
        // a sign-out stays a sign-out: the service does not sign the person back in
        QCOMPARE(run(rt.path(), {u"logout"_s}).code, 0);
        QVERIFY(!QFileInfo::exists(file));
        QTest::qWait(6500);
        QVERIFY(!QFileInfo::exists(file));
        // asking for it by hand is a sign-in again; stopping the service is not a sign-out
        QCOMPARE(run(rt.path(), {u"acquire"_s}).code, 0);
        QVERIFY(QFileInfo::exists(file));
        svc.terminate();
        QVERIFY(svc.waitForFinished(10000));
        QCOMPARE(svc.exitStatus(), QProcess::CrashExit); // ended by the signal, so it is started again
        QVERIFY(QFileInfo::exists(file)); // restarting the shell pieces never signs anyone out
        m_sock.clear();
    }

    void aWaitingServiceSignsInAsSoonAsTheSocketAppears()
    {
        Waiting w;
        QVERIFY(w.start(fake.url(), 1800000)); // the first pause is a minute: only the watch can be in time
        QTest::qWait(1500);
        QCOMPARE(w.svc.state(), QProcess::Running);
        QVERIFY(QDir(w.sd.path()).mkdir(u"run"_s)); // its folder is new too
        QTest::qWait(300);
        w.answer("node");
        std::unique_ptr<QProcess> sso(startSso(w.sock, false, u"@"_s + w.mode));
        QVERIFY(sso);
        QTRY_VERIFY_WITH_TIMEOUT(QFileInfo::exists(w.file), 2000);
        // one stop signal ends it at once, by that signal, and is no sign-out
        w.svc.terminate();
        QVERIFY(w.endsBy(2));
        QCOMPARE(w.svc.exitStatus(), QProcess::CrashExit);
        QVERIFY(QFileInfo::exists(w.file));
        QFile f(w.file);
        QVERIFY(f.open(QIODevice::ReadOnly));
        const QByteArray token = QJsonDocument::fromJson(f.readAll()).object().value(u"session"_s).toString().toUtf8();
        QVERIFY(!token.isEmpty());
        QVERIFY(!w.svc.readAll().contains(token)); // never in a log
    }

    void aWaitingServiceGoesFromUnpairedToPairedAndBack()
    {
        Waiting w;
        QVERIFY(QDir(w.sd.path()).mkdir(u"run"_s));
        w.answer("unpaired");
        std::unique_ptr<QProcess> sso(startSso(w.sock, false, u"@"_s + w.mode));
        QVERIFY(sso);
        QVERIFY(w.start(fake.url(), 1200)); // pauses 40, 100, 200, 600, then 1200 ms
        QTRY_VERIFY_WITH_TIMEOUT(w.asked() >= 5, 5000);
        const int before = w.asked();
        QTest::qWait(3000);
        QVERIFY2(w.asked() - before <= 3, qPrintable(QString::number(w.asked() - before))); // the pauses stay long
        QVERIFY(!QFileInfo::exists(w.file));
        w.answer("node");
        QTRY_VERIFY_WITH_TIMEOUT(QFileInfo::exists(w.file), 3000);
        // removed at the hub: an app deletes the dead session, the service asks again and hears "unpaired"
        w.answer("unpaired");
        QVERIFY(QFile::remove(w.file));
        const int signedIn = w.asked();
        QTRY_VERIFY_WITH_TIMEOUT(w.asked() > signedIn + 1, 8000);
        QVERIFY(!QFileInfo::exists(w.file));
        w.answer("node");
        QTRY_VERIFY_WITH_TIMEOUT(QFileInfo::exists(w.file), 3000);
    }

    void aWaitingServiceEndsWhenTheAccountMayNeverSignIn_data()
    {
        QTest::addColumn<QByteArray>("answer");
        QTest::newRow("not linked") << QByteArray("unlinked");
        QTest::newRow("refused") << QByteArray("denied");
    }
    void aWaitingServiceEndsWhenTheAccountMayNeverSignIn()
    {
        QFETCH(QByteArray, answer);
        Waiting w;
        QVERIFY(QDir(w.sd.path()).mkdir(u"run"_s));
        w.answer("unpaired");
        std::unique_ptr<QProcess> sso(startSso(w.sock, false, u"@"_s + w.mode));
        QVERIFY(sso);
        QVERIFY(w.start(fake.url(), 1200));
        QTRY_VERIFY_WITH_TIMEOUT(w.asked() >= 2, 5000);
        w.answer(answer);
        QVERIFY(w.endsBy(5));
        QCOMPARE(w.svc.exitStatus(), QProcess::NormalExit);
        QCOMPARE(w.svc.exitCode(), 0);
    }

    void aStopWhileItWaitsEndsItByThatSignal()
    {
        Waiting w;
        QVERIFY(w.start(fake.url(), 60000));
        QTest::qWait(700);
        QCOMPARE(w.svc.state(), QProcess::Running);
        w.svc.terminate();
        QVERIFY(w.endsBy(2));
        QCOMPARE(w.svc.exitStatus(), QProcess::CrashExit);
    }

    void anUnreachableControllerIsNotSignedOut()
    {
        QTemporaryDir rt;
        QVERIFY(QFile::setPermissions(rt.path(), QFileDevice::ReadOwner | QFileDevice::WriteOwner | QFileDevice::ExeOwner));
        // a stored session names its own controller, so make that controller go away
        auto *gone = new FakeController;
        QVERIFY(gone->ok());
        QCOMPARE(run(rt.path(), {u"login"_s}, FAKE_PASSWORD.toUtf8() + "\n", gone->url()).code, 0);
        delete gone;
        const Run r = run(rt.path(), {u"status"_s});
        QCOMPARE(r.code, 2);
        QVERIFY2(r.out.contains(u"unreachable"_s), qPrintable(r.out));
        // the stored session is kept: the controller may simply be restarting
        QVERIFY(QFileInfo::exists(rt.filePath(u"taos/session"_s)));
    }
};

QTEST_MAIN(TstSessionCli)
#include "tst_sessioncli.moc"
