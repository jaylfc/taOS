// SPDX-License-Identifier: AGPL-3.0-or-later
// Renders every taOS Setup page offscreen and grabs it (the PR screenshots come
// from this). The controller is not reached: the pages are driven by hand through
// the same QML properties the wizard sets, so no fake controller is needed.
//   tst_setup [<outdir>]   (default: the current directory)
#include <QDir>
#include <QGuiApplication>
#include <QQmlApplicationEngine>
#include <QQuickItem>
#include <QQuickWindow>
#include <QtQml/qqml.h>
#include <QTest>

#include "taosqt/appcontext.h"
#include "taosqt/qmlregister.h"
#include "taosqt/session.h"

int main(int argc, char *argv[])
{
    qputenv("QT_QPA_PLATFORM", "offscreen");
    qputenv("QT_QUICK_BACKEND", "software");
    QGuiApplication app(argc, argv);
    const QString out = argc > 1 ? QString::fromLocal8Bit(argv[1]) : QDir::currentPath();
    QDir().mkpath(out);

    Taos::Session session{Taos::ClientOptions()};
    Taos::registerQmlTypes();
    Taos::AppContext context(&session, QStringLiteral("my.taos.setup"));
    QQmlApplicationEngine engine;
    context.setEngine(&engine);
    qmlRegisterSingletonInstance("Taos", 1, 0, "Taos", &context);
    engine.addImportPath(QStringLiteral("qrc:/taos/qml"));
    engine.load(QUrl(QStringLiteral("qrc:/my.taos.setup/Main.qml")));
    if (engine.rootObjects().isEmpty()) return 1;
    auto *w = qobject_cast<QQuickWindow *>(engine.rootObjects().first());
    if (!w) return 1;

    int failures = 0;
    auto shot = [&](const QString &name, int width, int height) {
        w->resize(width, height);
        QTest::qWait(300);
        // Move the pointer off the close button so its "Close" tooltip is not in the picture.
        QTest::mouseMove(w, QPoint(width - 4, height - 4));
        QTest::qWait(250);
        const QImage img = w->grabWindow();
        if (img.isNull() || !img.save(out + QLatin1Char('/') + name + QStringLiteral(".png"))) {
            qWarning("cannot save %s", qPrintable(name));
            ++failures;
        }
    };

    // The pages, at desktop width and at phone width. The wizard starts on the
    // role page; drive it through the pages by setting the QML properties.
    auto setPage = [&](const QString &page) {
        w->setProperty("page", page);
        QTest::qWait(150);
    };

    // Desktop (wide) screenshots.
    w->resize(860, 600);
    QTest::qWait(200);
    setPage(QStringLiteral("role"));
    shot(QStringLiteral("role-desktop"), 860, 600);
    setPage(QStringLiteral("join"));
    shot(QStringLiteral("join-desktop"), 860, 600);
    setPage(QStringLiteral("account"));
    shot(QStringLiteral("account-desktop"), 860, 600);
    setPage(QStringLiteral("done"));
    shot(QStringLiteral("done-desktop"), 860, 600);

    // Phone (narrow) screenshots: the step rail becomes a step row.
    setPage(QStringLiteral("role"));
    shot(QStringLiteral("role-phone"), 480, 700);
    setPage(QStringLiteral("join"));
    shot(QStringLiteral("join-phone"), 480, 700);
    setPage(QStringLiteral("account"));
    shot(QStringLiteral("account-phone"), 480, 700);
    setPage(QStringLiteral("done"));
    shot(QStringLiteral("done-phone"), 480, 700);

    // 9. Fullscreen: the session launches taos-setup with --fullscreen at first
    //    graphical login (fix round item 3). The QML property `fullscreen` drives
    //    the window visibility; the test sets it and asserts the window state.
    w->setProperty("fullscreen", true);
    QTest::qWait(150);
    if (w->visibility() != QWindow::FullScreen) {
        qWarning("FAIL - fullscreen property does not set Window.FullScreen visibility");
        ++failures;
    }
    w->setProperty("fullscreen", false);
    QTest::qWait(150);
    if (w->visibility() == QWindow::FullScreen) {
        qWarning("FAIL - clearing fullscreen does not restore AutomaticVisibility");
        ++failures;
    }

    return failures ? 2 : 0;
}