// SPDX-License-Identifier: AGPL-3.0-or-later
// The new look, rendered offscreen: every page, the phone's list, search, loading, refused and offline, dark and light,
// at 1240x800 and 390x844. Fake engines and temporary folders only.
//   look_shots <outdir>             everything below but the two states of a page that has never had an answer
//   look_shots <outdir> loading     Graphics and memory while the controller has not answered
//   look_shots <outdir> offline     the same page when the controller cannot be reached
//   look_shots <outdir> tall        the long pages in one tall window, to see below the fold
#include <QDir>
#include <QFontDatabase>
#include <QGuiApplication>
#include <QImage>
#include <QLinearGradient>
#include <QPainter>
#include <QQmlApplicationEngine>
#include <QQuickItem>
#include <QQuickWindow>
#include <QTcpServer>
#include <QTest>
#include <QtQml/qqml.h>

#include <fcntl.h>
#include <sys/file.h>
#include <unistd.h>

#include "apphost.h"
#include "fakebluez.h"
#include "fakenm.h"
#include "rig.h"
#include "storeengine.h"
#include "taosqt/appcontext.h"
#include "taosqt/qmlregister.h"
#include "taosqt/session.h"

using namespace Qt::StringLiterals;

static void wallpapers(const QString &dir)
{
    QStringList entries;
    const QList<std::pair<QString, QColor>> all{{u"neural"_s, QColor(70, 55, 140)}, {u"fjord"_s, QColor(30, 110, 140)},
                                                {u"dune"_s, QColor(170, 100, 50)}};
    for (const auto &[id, colour] : all) {
        QDir().mkpath(dir + u'/' + id);
        for (const QString &variant : {u"dark"_s, u"light"_s}) {
            QImage img(640, 360, QImage::Format_RGB32);
            QPainter p(&img);
            QLinearGradient g(0, 0, 640, 360);
            g.setColorAt(0, variant == u"dark"_s ? colour.darker(220) : colour.lighter(230));
            g.setColorAt(1, variant == u"dark"_s ? colour : colour.lighter(150));
            p.fillRect(img.rect(), g);
            p.end();
            img.save(dir + u'/' + id + u'/' + variant + u"-3840x2160.jpg"_s, "JPEG");
        }
        const QString title = id.left(1).toUpper() + id.mid(1);
        entries << u"{\"id\":\"%1\",\"title\":\"%2\",\"default\":%3,\"variants\":[\"dark\",\"light\"],\"files\":{"
                   "\"dark\":{\"3840x2160\":\"%1/dark-3840x2160.jpg\"},\"light\":{\"3840x2160\":\"%1/light-3840x2160.jpg\"}}}"_s
                       .arg(id, title, id == u"neural"_s ? u"true"_s : u"false"_s);
    }
    QFile f(dir + u"/index.json"_s);
    if (f.open(QIODevice::WriteOnly))
        f.write(u"{\"default\":\"neural\",\"wallpapers\":[%1]}"_s.arg(entries.join(u',')).toUtf8());
}

int main(int argc, char *argv[])
{
    // TAOS_SHOTS_RHI=1 draws with the graphics renderer on your own X or Wayland test server, never a live session
    if (!qEnvironmentVariableIsSet("TAOS_SHOTS_RHI")) {
        qputenv("QT_QPA_PLATFORM", "offscreen");
        qputenv("QT_QUICK_BACKEND", "software");
    }
    QGuiApplication app(argc, argv);
    QFontDatabase::families();   // read the fonts now: the rig moves HOME, and a person's Inter goes with it
    if (!QFontDatabase::hasFamily(QStringLiteral("Inter"))) qWarning("Inter is not installed: these pictures are not the app's face");
    const QString out = argc > 1 ? QString::fromLocal8Bit(argv[1]) : QDir::currentPath();
    QDir().mkpath(out);
    QTemporaryDir paper;
    wallpapers(paper.path());
    qputenv("TAOS_WALLPAPER_DIR", paper.path().toUtf8());

    PrivateBus bus;
    if (!bus.start()) { qWarning("no dbus-daemon"); return 1; }
    QDBusConnection bzConn = bus.connect(u"fakebz"_s);
    FakeBluez bz(bzConn);
    bz.addDevice("05", "AirPods Pro", true, true, -40);
    bz.setKind("05", "audio-headset", {UUID_A2DP_SINK, UUID_HFP});
    bz.addDevice("01", "Keyboard K380", true, true, -50, 90);
    bzConn.registerService(BZ);
    QDBusConnection nmConn = bus.connect(u"fakenm"_s);
    FakeNm nm(nmConn);
    nm.addEthernet(100, true, 1000);
    nm.addWifi(30);
    nm.addAp(u"Harbour Lights"_s, 88, true);
    nm.addAp(u"Neighbour"_s, 55, true);
    nm.addAp(u"Cafe guest"_s, 22, false);
    nmConn.registerService(NM);
    FakeHost fake;
    if (!fake.ok()) { qWarning("no fake controller"); return 1; }
    Rig rig(u"two.json"_s, true, bus.address());
    {
        QFile n(rig.path(u"config/taos/notifications.json"_s));
        QDir().mkpath(rig.path(u"config/taos"_s));
        if (n.open(QIODevice::WriteOnly))
            n.write("{\"timeout\":8,\"muted\":[\"mail\"],\"apps\":{\"mail\":\"Mail\",\"decisions\":\"Decisions\"}}");
    }
    QTest::qWait(400);
    Taos::Client client(hostOptions(fake.url()));
    client.setBearerToken(u"shots"_s);
    const QString only = argc > 2 ? QString::fromLocal8Bit(argv[2]) : QString();
    QTcpServer silent;   // accepts and never answers
    silent.listen(QHostAddress::LocalHost);
    const int port = only == u"loading"_s ? silent.serverPort() : 9;
    Taos::Client away(hostOptions(QUrl(u"http://127.0.0.1:%1"_s.arg(port))));
    away.setBearerToken(u"shots"_s);
    rig.ctx->gpu()->setClient(only.isEmpty() || only == u"tall"_s ? &client : &away);
    rig.ctx->gpu()->setAppGroupsProgram(QStringLiteral(FAKE_APPGROUPS));
    fake.config({{u"fixture"_s, u"two_mixed"_s}});

    Taos::Session session{Taos::ClientOptions()};
    Taos::registerQmlTypes();
    Taos::Store::registerStoreQmlTypes();
    Taos::AppContext context(&session, u"my.taos.settings"_s);
    context.setStyle(rig.ctx->style());
    QQmlApplicationEngine engine;
    context.setEngine(&engine);
    qmlRegisterSingletonInstance("Taos", 1, 0, "Taos", &context);
    qmlRegisterSingletonInstance("Taos.Settings", 1, 0, "Settings", rig.ctx);
    engine.addImportPath(u"qrc:/taos/qml"_s);
    engine.load(QUrl(u"qrc:/my.taos.settings/Main.qml"_s));
    if (engine.rootObjects().isEmpty()) return 1;
    auto *w = qobject_cast<QQuickWindow *>(engine.rootObjects().first());
    w->resize(1240, 800);
    w->show();
    QTest::qWait(500);

    int failures = 0;
    QString suffix;
    auto shot = [&](const QString &name) {
        QTest::mouseMove(w, QPoint(w->width() - 2, w->height() - 2));
        QTest::qWait(500);
        const QImage img = w->grabWindow();
        if (img.isNull() || !img.save(out + u'/' + name + suffix + u".png"_s)) { qWarning("cannot save %s", qPrintable(name)); ++failures; }
    };
    const QString powerFile = rig.path(u"config/taos/power.json"_s);
    if (only == u"tall"_s) {
        for (const QString &mode : {u"dark"_s, u"light"_s}) {
            rig.ctx->themes()->choose(u"graphite"_s, mode);
            suffix = u"-%1-tall"_s.arg(mode);
            w->resize(1240, 2200);
            for (const QString &page : {u"sound"_s, u"lock"_s, u"desktop"_s, u"apps"_s, u"network"_s}) {
                rig.ctx->nav()->navigate(page);
                shot(page);
            }
        }
        return failures ? 2 : 0;
    }
    if (!only.isEmpty()) {
        for (const QSize size : {QSize(1240, 800), QSize(390, 844)}) {
            for (const QString &mode : {u"dark"_s, u"light"_s}) {
                rig.ctx->themes()->choose(u"graphite"_s, mode);
                suffix = u"-%1-%2x%3"_s.arg(mode).arg(size.width()).arg(size.height());
                w->resize(size);
                rig.ctx->nav()->navigate(u"gpu"_s);
                w->setProperty("inDetail", true);
                if (only == u"offline"_s)
                    QTest::qWait(1500);
                shot(only);
            }
        }
        return failures ? 2 : 0;
    }
    for (const QSize size : {QSize(1240, 800), QSize(390, 844)}) {
        const bool phone = size.width() < 600;
        for (const QString &mode : {u"dark"_s, u"light"_s}) {
            rig.ctx->themes()->choose(u"graphite"_s, mode);
            suffix = u"-%1-%2x%3"_s.arg(mode).arg(size.width()).arg(size.height());
            w->resize(size);
            rig.ctx->nav()->setQuery(QString());
            if (phone) {
                rig.ctx->nav()->navigate(u"appearance"_s);
                w->setProperty("inDetail", false);
                shot(u"sections"_s);
            }
            for (const QVariant &s : rig.ctx->property("catalog").value<QObject *>()->property("sections").toList()) {
                const QString id = s.toMap().value(u"id"_s).toString();
                rig.ctx->nav()->navigate(u"about"_s);
                rig.ctx->nav()->navigate(id);
                w->setProperty("inDetail", true);
                shot(id);
            }
            w->setProperty("inDetail", false);
            rig.ctx->nav()->setQuery(u"zoom"_s);
            shot(u"search"_s);
            rig.ctx->nav()->setQuery(u"qqq"_s);
            shot(u"search-nothing"_s);
            rig.ctx->nav()->setQuery(QString());
            // refused: a save while another program holds the file's lock
            rig.ctx->nav()->navigate(u"lock"_s);
            w->setProperty("inDetail", true);
            const int fd = ::open(QFile::encodeName(powerFile + u".lock"_s).constData(), O_RDWR | O_CREAT, 0600);
            if (fd >= 0 && ::flock(fd, LOCK_EX) == 0) {
                rig.ctx->power()->set(u"display_off"_s, 30);
                shot(u"refused"_s);
                ::close(fd);
                rig.ctx->power()->set(u"display_off"_s, 10);
            } else {
                qWarning("no lock");
                ++failures;
            }
            // offline: no sound server, and a graphics page the controller does not answer
            rig.audio.st.connected = false;
            emit rig.audio.stateChanged();
            rig.ctx->nav()->navigate(u"sound"_s);
            shot(u"offline-sound"_s);
            rig.audio.st.connected = true;
            emit rig.audio.stateChanged();
        }
    }
    // two cable ports, one without a cable, and the question before the only working one is turned off
    const QString second = nm.addEthernet(30, false, 0, u"eno2"_s);
    nm.emitSignal(ROOT, NM, "DeviceAdded", {opath(second)});
    for (const QSize size : {QSize(1240, 800), QSize(390, 844)}) {
        for (const QString &mode : {u"dark"_s, u"light"_s}) {
            rig.ctx->themes()->choose(u"graphite"_s, mode);
            suffix = u"-%1-%2x%3"_s.arg(mode).arg(size.width()).arg(size.height());
            w->resize(size);
            rig.ctx->nav()->navigate(u"about"_s);
            rig.ctx->nav()->navigate(u"network"_s);
            w->setProperty("inDetail", true);
            QObject *wifi = rig.ctx->property("wifi").value<QObject *>();
            QTest::qWait(500);
            shot(u"network-ports"_s);
            QMetaObject::invokeMethod(wifi, "setPortEnabled", Q_ARG(QString, u"enp3s0"_s), Q_ARG(bool, false));
            QTest::qWait(300);
            if (!wifi->property("ethernetConfirmPending").toBool()) { qWarning("no question"); ++failures; }
            shot(u"network-question"_s);
            QMetaObject::invokeMethod(wifi, "cancelEthernetOff");
        }
    }
    return failures ? 2 : 0;
}
