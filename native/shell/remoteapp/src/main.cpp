// SPDX-License-Identifier: GPL-3.0-or-later
// taos-remote-app <machine> <app>: an app of another computer, in a window of its own here.
#include "delay.h"
#include "stream.h"
#include "theme.h"
#include "thememanager.h"
#include "videoitem.h"

#include <QCommandLineParser>
#include <QDir>
#include <QFile>
#include <QGuiApplication>
#include <QIcon>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QQmlApplicationEngine>
#include <QQmlContext>
#include <QQuickWindow>
#include <QSettings>
#include <QSocketNotifier>
#include <QStandardPaths>

#include <csignal>
#include <fcntl.h>
#include <unistd.h>

// The compositor stops asking for pictures when the display is off or another app is in front.
class Seen : public QObject {
public:
    Seen(QQuickWindow *w, std::function<void(bool)> tell) : m_w(w), m_tell(std::move(tell)) {
        w->installEventFilter(this);
        m_wait.setSingleShot(true);
        m_wait.setInterval(4000);
        connect(&m_wait, &QTimer::timeout, this, [this] { if (!m_w->isExposed()) m_tell(false); });
    }
    bool eventFilter(QObject *o, QEvent *e) override {
        if (e->type() == QEvent::Expose) {
            if (m_w->isExposed()) { m_wait.stop(); m_tell(true); }
            else if (!m_wait.isActive()) m_wait.start();
        }
        return QObject::eventFilter(o, e);
    }

private:
    QQuickWindow *m_w;
    std::function<void(bool)> m_tell;
    QTimer m_wait;
};

static int fail(const QString &s) { std::fprintf(stderr, "taos-remote-app: %s\n", qPrintable(s)); return 1; }

static int stopPipe[2];
static void onStop(int) { const char c = 1; (void)!write(stopPipe[1], &c, 1); }

int main(int argc, char **argv) {
    qputenv("QT_WAYLAND_DISABLE_WINDOWDECORATION", "1");
    QGuiApplication app(argc, argv);
    app.setOrganizationName("taos");
    app.setApplicationName("remote-app");
    QCommandLineParser p;
    p.addPositionalArgument("machine", "Name of the computer");
    p.addPositionalArgument("app", "Id of the app");
    const QCommandLineOption dir("config", "Folder with hosts.json, apps.json and the keys", "folder"), certOnly("make-key", "Make this device's key, print its certificate and stop"), h264("h264", "No HEVC"), software("software", "No video chip"), stats("stats", "Print the picture rate every second"),
        measure("measure-delay", "Point at x,y (pixels of the picture, something that lights up) 20 times and print how long the picture takes", "x,y");
    p.addOptions({dir, certOnly, h264, software, stats, measure});
    p.addHelpOption();
    p.process(app);
    const QString base = p.isSet(dir) ? p.value(dir) : QStandardPaths::writableLocation(QStandardPaths::GenericConfigLocation) + "/taos/remote-app";

    StreamConfig c;
    QString error;
    if (!Identity::loadOrCreate(base, &c.id, &error)) return fail(error);
    if (p.isSet(certOnly)) { std::fputs(c.id.cert.toPem().constData(), stdout); return 0; }
    const QStringList a = p.positionalArguments();
    if (a.size() != 2) return fail("usage: taos-remote-app <machine> <app>");
    // A name, never a path.
    for (const QString &s : a)
        for (QChar ch : s)
            if (!ch.isLetterOrNumber() && ch != u'-' && ch != u'_' && ch != u'.') return fail("that is not a name: " + s);

    auto read = [&](const char *n) { QFile f(base + "/" + n); return f.open(QIODevice::ReadOnly) ? QJsonDocument::fromJson(f.readAll()) : QJsonDocument(); };
    const QJsonObject host = read("hosts.json").object().value(a[0]).toObject();
    c.address = host.value("address").toString();
    c.port = host.value("port").toInt(30989);
    c.kbps = std::clamp(host.value("kbps").toInt(20000), 500, 100000);
    if (c.address.isEmpty()) return fail(a[0] + " is not known on this device");
    QFile pin(base + "/host-" + a[0] + ".pem");
    if (pin.open(QIODevice::ReadOnly)) c.pinned = QSslCertificate(pin.readAll());
    if (c.pinned.isNull()) return fail("no certificate of " + a[0] + " on this device");
    c.machine = a[0];
    c.title = a[1];
    bool trackpad = true, turned = false;
    const QJsonArray apps = read("apps.json").array();
    for (const auto &v : apps) {
        const QJsonObject o = v.toObject();
        if (o.value("id").toString() != a[1] || o.value("machine").toString(a[0]) != a[0]) continue;
        c.title = o.value("title").toString(a[1]);
        trackpad = o.value("pointer").toString() != "touch";
        turned = o.value("landscape").toBool();
    }
    c.hevc = !p.isSet(h264);
    c.hardware = !p.isSet(software);
    QSettings settings(base + "/state.ini", QSettings::IniFormat);
    const QString modeKey = "pointer/" + a[0] + "." + a[1], turnKey = "turned/" + a[0] + "." + a[1];
    turned = settings.value(turnKey, turned).toBool();
    trackpad = settings.value(modeKey, trackpad ? "trackpad" : "touch").toString() == "trackpad";
    app.setDesktopFileName("taos-remote-" + a[0] + "-" + a[1]);
    app.setApplicationDisplayName(c.title);

    Theme theme;
    ThemeManager::Options look;
    look.pinnedTheme = qEnvironmentVariable("TAOS_THEME");
    look.pinnedVariant = qEnvironmentVariable("TAOS_THEME_VARIANT");
    ThemeManager themes(&theme, look);
    QString wrong;
    if (!themes.start(&wrong)) return fail("theme: " + wrong);

    QQmlApplicationEngine engine;
    engine.rootContext()->setContextProperty("Theme", &theme);
    engine.rootContext()->setContextProperty("appTitle", c.title);
    engine.rootContext()->setContextProperty("machineName", c.machine);
    engine.rootContext()->setContextProperty("startTurned", turned);
    engine.loadFromModule("RemoteApp", "Main");
    if (engine.rootObjects().isEmpty()) return 1;
    auto *w = qobject_cast<QQuickWindow *>(engine.rootObjects().first());
    auto *video = w->findChild<VideoItem *>("video");
    video->setTrackpad(trackpad);
    QObject::connect(video, &VideoItem::trackpadChanged, [&] { settings.setValue(modeKey, video->trackpad() ? "trackpad" : "touch"); });

    // The picture has the size of the item in real pixels; even numbers for the encoder.
    auto wanted = [&] { const double s = w->effectiveDevicePixelRatio(); return QSize(int(video->width() * s) & ~1, int(video->height() * s) & ~1); };
    std::unique_ptr<Stream> stream;
    const std::shared_ptr<Delay> delay = p.isSet(measure) ? std::make_shared<Delay>(p.value(measure)) : nullptr;
    QTimer settle;
    settle.setSingleShot(true);
    settle.setInterval(300);
    QObject::connect(&settle, &QTimer::timeout, [&] {
        if (video->typing()) return;  // the keyboard covers a part, the picture keeps its size
        const QSize s = wanted();
        if (s.width() < 128 || s.height() < 128) return;
        if (stream) { stream->resize(s, w->effectiveDevicePixelRatio()); return; }
        c.size = s;
        c.scale = w->effectiveDevicePixelRatio();
        stream = std::make_unique<Stream>(c, [video, delay](FramePtr f) { if (delay) delay->look(*f); video->present(std::move(f)); });
        video->setStream(stream.get());
        QObject::connect(stream.get(), &Stream::stateChanged, w, [&, w](int st, const QString &m) {
            if (st != Stream::Running) video->releaseAll();
            w->setProperty("streamState", st);
            w->setProperty("message", m);
        });
        QObject::connect(w, SIGNAL(retry()), stream.get(), SLOT(retry()));
        stream->start();
    });
    QObject::connect(video, &QQuickItem::widthChanged, [&] { settle.start(); });
    QObject::connect(video, &QQuickItem::heightChanged, [&] { settle.start(); });
    settle.start();
    QObject::connect(video, &VideoItem::typingChanged, [&] { settle.start(); });
    QObject::connect(&app, &QCoreApplication::aboutToQuit, [&] { settings.setValue(turnKey, w->property("turned")); });
    Seen seen(w, [&](bool on) { if (stream) stream->setSeen(on); });
    QObject::connect(w, &QQuickWindow::visibleChanged, [&](bool v) { if (!v) app.quit(); });
    // Being stopped is the same as closing the window: the app over there closes too.
    if (pipe2(stopPipe, O_CLOEXEC | O_NONBLOCK) != 0) return fail("no pipe");
    QSocketNotifier stopped(stopPipe[0], QSocketNotifier::Read);
    QObject::connect(&stopped, &QSocketNotifier::activated, [&] { stopped.setEnabled(false); app.quit(); });
    std::signal(SIGTERM, onStop);
    std::signal(SIGINT, onStop);
    QTimer tick;
    int shown = 0, got = 0;
    if (p.isSet(stats)) {
        QObject::connect(&tick, &QTimer::timeout, [&] {
            if (!stream) return;
            const int s = video->shown(), g = stream->received();
            std::fprintf(stderr, "stats received %d shown %d decoder %s\n", g - got, s - shown, qPrintable(stream->decoderName()));
            shown = s; got = g;
        });
        tick.start(1000);
    }
    QTimer point;
    if (delay) {
        QObject::connect(&point, &QTimer::timeout, [&] { if (stream && stream->received() > 60 && delay->step(*stream, c.size)) app.quit(); });
        point.start(400);
    }
    const int r = app.exec();
    w->hide();
    video->setStream(nullptr);
    stream.reset();  // asks the app to close and waits for the answer, a few seconds at most
    return r;
}
