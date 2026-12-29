// SPDX-License-Identifier: AGPL-3.0-or-later
// An ordinary Qt program with a menu bar, for test_bar_menus_kwin.py. It says on stdout where its menu bar is
// and which action ran. "New Window" opens a second window with a menu of its own.
#include <QApplication>
#include <QMainWindow>
#include <QMenuBar>
#include <QTimer>
#include <cstdio>

static void say(const QByteArray &line) {
    puts(line.constData());
    fflush(stdout);
}

static QMainWindow *window(const char *title, const char *menu) {
    auto *w = new QMainWindow;
    w->setWindowTitle(title);
    w->menuBar()->addMenu(menu);
    w->resize(500, 350);
    return w;
}

int main(int argc, char **argv) {
    QApplication app(argc, argv);
    QMainWindow *first = window("first", "File");
    QMenu *file = first->menuBar()->actions().first()->menu();
    QObject::connect(file->addAction("Open"), &QAction::triggered, [] { say("ran open"); });
    QObject::connect(file->addAction("New Window"), &QAction::triggered, [] {
        QMainWindow *second = window("second", "Tools");
        QObject::connect(second->menuBar()->actions().first()->menu()->addAction("Ping"), &QAction::triggered,
                         [] { say("ran ping"); });
        second->show();
        say("opened second");
    });
    first->show();
    QTimer::singleShot(1500, &app, [first] {
        say(QByteArray("menubar native=") + (first->menuBar()->isNativeMenuBar() ? "1" : "0") +
            " inwindow=" + (first->menuBar()->isVisible() ? "1" : "0"));
    });
    return app.exec();
}
