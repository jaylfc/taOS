// SPDX-License-Identifier: AGPL-3.0-or-later
// A tiny Wayland window for the integration test: taos-window-dummy <app_id> <title> [width height [minimise-after-ms]]
// With the last argument the window asks to be minimised (xdg_toplevel.set_minimized, as a foreign app's own button does).
//
// Behaviours of real toolkits (Electron, Chromium, GTK, Qt) are switched on through the DUMMY environment variable, a
// comma separated list:
//   maxstart            ask to be maximised before the first map (xdg_toplevel.set_maximized, as an app that restores
//                       "I was maximised" does)
//   maxafter=MS         ask to be maximised MS after the window is shown (the title bar button of a client side frame)
//   unmaxafter=MS       ask to leave maximised MS after the window is shown (the same button, second press)
//   toggle=MS           ask to toggle maximised every MS (repeated presses); toggles=N stops after N presses
//   resize=MS:W:H       resize the window to W x H MS after it is shown (an app that restores its own size late)
//   twice=MS            hide the window and show it again MS after the first show (a window that maps twice)
//   fight=W:H           an app that insists: after every resize it asks for W x H again (a restored saved size)
//   log=FILE            append "state=<maximised|normal|...> size=WxH" whenever either changes (what the client knows)
#include <QFile>
#include <QGuiApplication>
#include <QPainter>
#include <QProcessEnvironment>
#include <QRasterWindow>
#include <QTextStream>
#include <QTimer>

namespace {
class W : public QRasterWindow {
public:
    QString logPath;
    void note() {
        if (logPath.isEmpty()) return;
        const QString line = QStringLiteral("state=%1 size=%2x%3\n")
                                 .arg(windowStates().testFlag(Qt::WindowMaximized) ? QStringLiteral("maximised")
                                      : windowStates().testFlag(Qt::WindowFullScreen) ? QStringLiteral("fullscreen") : QStringLiteral("normal"))
                                 .arg(width()).arg(height());
        if (line == last) return;
        last = line;
        QFile f(logPath);
        if (f.open(QIODevice::Append)) f.write(line.toUtf8());
    }
protected:
    void paintEvent(QPaintEvent *) override {
        QPainter p(this);
        p.fillRect(QRect(0, 0, width(), height()), windowStates().testFlag(Qt::WindowMaximized) ? QColor(90, 100, 60) : QColor(60, 90, 100));
        note();
    }
    void resizeEvent(QResizeEvent *e) override {
        QRasterWindow::resizeEvent(e);
        note();
        if (fight.isValid() && size() != fight && !again) {
            again = true;
            QTimer::singleShot(15, this, [this] { again = false; if (size() != fight) resize(fight); });
        }
    }
public:
    QSize fight;
private:
    bool again = false;
    QString last;
};
}  // namespace

int main(int argc, char *argv[]) {
    QGuiApplication app(argc, argv);
    const QStringList a = app.arguments();
    QGuiApplication::setDesktopFileName(a.value(1, QStringLiteral("taos.dummy")));
    W w;
    w.setTitle(a.value(2, QStringLiteral("dummy")));
    w.resize(a.value(3, QStringLiteral("300")).toInt(), a.value(4, QStringLiteral("200")).toInt());
    QHash<QString, QString> opt;
    for (const QString &o : qEnvironmentVariable("DUMMY").split(QLatin1Char(','), Qt::SkipEmptyParts)) {
        const int eq = o.indexOf(QLatin1Char('='));
        opt.insert(eq < 0 ? o : o.left(eq), eq < 0 ? QString() : o.mid(eq + 1));
    }
    w.logPath = opt.value(QStringLiteral("log"));
    QObject::connect(&w, &QWindow::windowStateChanged, &w, [&w] { w.note(); });
    if (opt.contains(QStringLiteral("maxstart"))) w.showMaximized(); else w.show();
    if (a.size() > 5)
        QTimer::singleShot(a.at(5).toInt(), &w, [&w] { w.showMinimized(); });
    if (opt.contains(QStringLiteral("maxafter")))
        QTimer::singleShot(opt.value(QStringLiteral("maxafter")).toInt(), &w, [&w] { w.showMaximized(); });
    if (opt.contains(QStringLiteral("unmaxafter")))
        QTimer::singleShot(opt.value(QStringLiteral("unmaxafter")).toInt(), &w, [&w] { w.showNormal(); });
    if (opt.contains(QStringLiteral("toggle"))) {
        auto *t = new QTimer(&w);
        const int limit = opt.value(QStringLiteral("toggles"), QStringLiteral("0")).toInt();
        int *done = new int(0);
        QObject::connect(t, &QTimer::timeout, &w, [&w, t, limit, done] {
            if (w.windowStates().testFlag(Qt::WindowMaximized)) w.showNormal(); else w.showMaximized();
            if (limit > 0 && ++*done >= limit) t->stop();
        });
        t->start(opt.value(QStringLiteral("toggle")).toInt());
    }
    if (opt.contains(QStringLiteral("resize"))) {
        const QStringList r = opt.value(QStringLiteral("resize")).split(QLatin1Char(':'));
        if (r.size() == 3) QTimer::singleShot(r.at(0).toInt(), &w, [&w, r] { w.resize(r.at(1).toInt(), r.at(2).toInt()); });
    }
    if (opt.contains(QStringLiteral("fight"))) {
        const QStringList f = opt.value(QStringLiteral("fight")).split(QLatin1Char(':'));
        if (f.size() == 2) w.fight = QSize(f.at(0).toInt(), f.at(1).toInt());
    }
    if (opt.contains(QStringLiteral("twice")))
        QTimer::singleShot(opt.value(QStringLiteral("twice")).toInt(), &w, [&w] { w.hide(); QTimer::singleShot(150, &w, [&w] { w.show(); }); });
    return app.exec();
}
