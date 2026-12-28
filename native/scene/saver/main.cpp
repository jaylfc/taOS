// SPDX-License-Identifier: AGPL-3.0-or-later
// taos-saver-host --open | --locked: the screensaver picture on every monitor. Only taos-power starts it.
//
// Exit code 0 means one thing: the person ended the open picture (key, click, tap, close button). Every
// fault is another code, so that taos-power can lock the PC:
//   2 wrong arguments   3 --locked without the lock screen permission   4 the graphics chip is another one
//   5 cannot draw       6 no Wayland display or no layer shell
// It holds no password code. Its only way out to a network is the activity feed of the person's own hub
// (saveraccess.h). The person's own account can ask it for a picture of itself (still.h).
#include "chipcheck.h"
#include "scenedriver.h"
#include "host.h"
#include "live.h"
#include "lockpermit.h"
#include "poweroled.h"
#include "readings.h"
#include "still.h"
#include <QFile>
#include <QGuiApplication>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QQuickWindow>
#include <csignal>
#include <sys/prctl.h>
#include <sys/resource.h>
#include <unistd.h>

namespace {

int fail(int code, const char *why) {
    fprintf(stderr, "taos-saver-host: %s\n", why);
    return code;
}

#ifdef TAOS_SAVER_TEST_OPTIONS
// An invented feed for tests and pictures. Its times count from now.
QByteArray testFeed(const QString &path) {
    QFile file(path);
    if (!file.open(QIODevice::ReadOnly)) return {};
    QJsonObject feed = QJsonDocument::fromJson(file.readAll()).object();
    QJsonArray pulses = feed.value("pulses").toArray();
    const double now = QDateTime::currentMSecsSinceEpoch() / 1000.0;
    for (auto entry : pulses) {
        QJsonObject pulse = entry.toObject();
        pulse["at"] = pulse.value("at").toDouble() + now;
        entry = pulse;
    }
    feed["pulses"] = pulses;
    return QJsonDocument(feed).toJson(QJsonDocument::Compact);
}
#endif

}

int main(int argc, char **argv) {
    // It dies with its parent. The parent may have gone before this was set: check once.
    const pid_t parent = getppid();
    prctl(PR_SET_PDEATHSIG, SIGKILL);
    if (getppid() != parent) return fail(2, "its parent is gone");
    // Lowest priority, before any thread exists (each thread inherits it). Other work goes first.
    setpriority(PRIO_PROCESS, 0, 19);

    QByteArray mode = argc > 1 ? QByteArray(argv[1]) : QByteArray();
    QString feedPath, displayLink = QStringLiteral("/dev/dri/taos-display");
    int used = 2;
    // Nothing says yet what may be read: nothing of anybody. The screen is read from the power settings below;
    // an OLED screen is the safe side while that is not there.
    Scene::Show show;
    bool oledFromSettings = true;
#ifdef TAOS_SAVER_TEST_OPTIONS
    for (; used + 1 < argc; used += 2) {
        const QByteArray option(argv[used]);
        if (option == "--test-feed") feedPath = QString::fromLocal8Bit(argv[used + 1]);
        else if (option == "--test-readable") show.readable = QString::fromLatin1(argv[used + 1]);
        else if (option == "--test-while-locked") show.whileLocked = QString::fromLatin1(argv[used + 1]);
        else if (option == "--test-oled") { show.oled = QByteArray(argv[used + 1]) != "off"; oledFromSettings = false; }
        else if (option == "--test-display-link") displayLink = QString::fromLocal8Bit(argv[used + 1]);
        else break;
    }
#endif
    if ((mode != "--open" && mode != "--locked") || argc != used)
        return fail(2, "usage: taos-saver-host --open | --locked");

    // Wayland, OpenGL, never Vulkan: chosen here, the environment taos-power gives carries no QT_ names.
    qputenv("QT_QPA_PLATFORM", "wayland");
    if (!qEnvironmentVariableIsSet("WAYLAND_DISPLAY")) return fail(6, "no Wayland display");
    QQuickWindow::setGraphicsApi(QSGRendererInterface::OpenGL);

    QGuiApplication app(argc, argv);
    QGuiApplication::setDesktopFileName(QStringLiteral("my.taos.saver"));
    QGuiApplication::setQuitOnLastWindowClosed(false);
    if (!ChipCheck::openGlIsOn(displayLink)) return fail(4, "OpenGL is not on the display's graphics chip");
    if (!compositorHas("zwlr_layer_shell_v1")) return fail(6, "the compositor has no layer shell");

    LockPermit permit;
    const bool locked = mode == "--locked";
    if (locked && !permit.bind()) return fail(3, "no permission to show above the lock screen");

    // The screen type is read from the power settings: an OLED screen draws the clock, date, counts and
    // the words at the beams only for a moment after movement. A missing or unreadable file reads as on. A --test-oled keeps its own
    // answer.
    saver::PowerOled powerOled;
    if (oledFromSettings) {
        powerOled.start();
        show.oled = powerOled.oled();
        show.beams = powerOled.beams();
    }

    QByteArray feed;
#ifdef TAOS_SAVER_TEST_OPTIONS
    if (!feedPath.isEmpty()) feed = testFeed(feedPath);
#endif
    show.locked = locked;
    Host host(locked ? &permit : nullptr, feed, show);
    host.start();
    // A change of the screen type counts in the very next frame.
    QObject::connect(&powerOled, &saver::PowerOled::oledChanged, &host, [&host](bool oled) {
        Scene::Show show = host.show();
        show.oled = oled;
        host.setShow(show);
    });
    QObject::connect(&powerOled, &saver::PowerOled::beamsChanged, &host, [&host](const QVariantMap &beams) {
        Scene::Show show = host.show();
        show.beams = beams;
        host.setShow(show);
    });
    // Also above the lock screen: how busy the PC is says nothing about anybody.
    saver::Readings readings;
    QObject::connect(&readings, &saver::Readings::measured, &host, &Host::setReadings);
    readings.start();
    Live live(&host, locked);
    if (feedPath.isEmpty()) live.start();   // an invented feed stays alone on the picture
    saver::Still still([&host] { return host.still(); });
    if (!still.listen(saver::Still::socketPath())) fputs("taos-saver-host: no pictures of it can be asked for\n", stderr);
    app.exec();
    // Nothing but the person ends it with 0, and that leaves through _exit above.
    return fail(5, "the picture stopped");
}
