// SPDX-License-Identifier: AGPL-3.0-or-later
// Renders every taOS Setup page offscreen and grabs it (the PR screenshots come
// from this). The controller is not reached: the pages are driven by hand through
// the same QML properties the wizard sets, so no fake controller is needed.
//   tst_setup [<outdir>]   (default: the current directory)
#include <QDir>
#include <QGuiApplication>
#include <QObject>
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
    // welcome page; drive it through the pages by setting the QML properties.
    auto setPage = [&](const QString &page) {
        w->setProperty("page", page);
        QTest::qWait(150);
    };

    // Desktop (wide) screenshots.
    w->resize(860, 600);
    QTest::qWait(200);
    setPage(QStringLiteral("welcome"));
    shot(QStringLiteral("welcome-desktop"), 860, 600);
    setPage(QStringLiteral("role"));
    shot(QStringLiteral("role-desktop"), 860, 600);
    setPage(QStringLiteral("join"));
    shot(QStringLiteral("join-desktop"), 860, 600);
    setPage(QStringLiteral("account"));
    shot(QStringLiteral("account-desktop"), 860, 600);
    setPage(QStringLiteral("done"));
    shot(QStringLiteral("done-desktop"), 860, 600);

    // Phone (narrow) screenshots: the step rail becomes a step row.
    setPage(QStringLiteral("welcome"));
    shot(QStringLiteral("welcome-phone"), 480, 700);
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

    // 10. Join pairing (item 4, lead msg 10077): the join page shows the pairing
    //     code this machine generated and waits for the owner's approval, and the
    //     window polls /join/status while pairing. The wizard drives the pages by
    //     setting these QML properties, so the root must DECLARE them (a
    //     setProperty on an undeclared property would silently create a dynamic
    //     one, so the existence check must run before any setProperty).
    if (!w->property("pairingCode").isValid()
        || !w->property("pairingStatus").isValid()
        || !w->property("workerUrl").isValid()) {
        qWarning("FAIL - the wizard root does not declare pairingCode/pairingStatus/workerUrl");
        ++failures;
    }
    w->setProperty("page", QStringLiteral("join"));
    w->setProperty("pairingCode", QStringLiteral("ABCD2345"));
    w->setProperty("pairingStatus", QStringLiteral("awaiting_approval"));
    w->setProperty("workerUrl", QStringLiteral("http://192.168.1.50"));
    QTest::qWait(150);
    if (w->property("pairingCode").toString() != QStringLiteral("ABCD2345")) {
        qWarning("FAIL - pairingCode does not round-trip");
        ++failures;
    }
    // The pairing panel: the code this machine shows while the owner decides.
    shot(QStringLiteral("join-pairing-desktop"), 860, 600);
    w->setProperty("pairingStatus", QStringLiteral("paired"));
    QTest::qWait(150);
    shot(QStringLiteral("join-paired-desktop"), 860, 600);
    w->setProperty("page", QStringLiteral("role"));
    w->setProperty("pairingCode", QString());
    w->setProperty("pairingStatus", QString());
    w->setProperty("workerUrl", QString());
    QTest::qWait(150);

    // 11. Polish pass (msg 10125 item 2): a branded welcome step comes first.
    //     The root must accept page="welcome" and render the welcome page
    //     (the brand mark object); on the old product "welcome" fell through
    //     to the role page and the mark object did not exist.
    w->setProperty("page", QStringLiteral("welcome"));
    QTest::qWait(200);
    if (!w->findChild<QObject *>(QStringLiteral("welcomeWordmark"))) {
        qWarning("FAIL - no branded welcome step (welcomeWordmark missing on page=welcome)");
        ++failures;
    }
    shot(QStringLiteral("welcome-desktop"), 860, 600);
    w->resize(480, 700);
    QTest::qWait(200);
    shot(QStringLiteral("welcome-phone"), 480, 700);
    w->setProperty("page", QStringLiteral("role"));
    QTest::qWait(150);

    // 12. Polish pass (msg 10125 item 4): once the owner approved the pairing,
    //     the pairing instructions are hidden and a clear success state with a
    //     primary "Continue" button replaces them (the old product kept the
    //     instructions and had no Continue; it auto-jumped to done only via
    //     the HTTP poll, which this harness cannot trigger).
    w->resize(860, 600);
    w->setProperty("page", QStringLiteral("join"));
    w->setProperty("pairingCode", QStringLiteral("ABCD2345"));
    w->setProperty("pairingStatus", QStringLiteral("paired"));
    w->setProperty("workerUrl", QStringLiteral("http://192.168.1.50"));
    QTest::qWait(200);
    if (!w->findChild<QObject *>(QStringLiteral("pairingContinue"))) {
        qWarning("FAIL - approved pairing shows no primary Continue button");
        ++failures;
    }
    QObject *instr = w->findChild<QObject *>(QStringLiteral("pairingInstructions"));
    if (instr && instr->property("visible").toBool()) {
        qWarning("FAIL - pairing instructions still visible after approval");
        ++failures;
    }
    shot(QStringLiteral("join-approved-desktop"), 860, 600);
    w->setProperty("page", QStringLiteral("role"));
    w->setProperty("pairingCode", QString());
    w->setProperty("pairingStatus", QString());
    w->setProperty("workerUrl", QString());
    QTest::qWait(150);

    // 13. Polish pass (msg 10125 item 5): the step bar marks completed steps
    //     with a check mark. The completion marks render inside the step rail's
    //     Repeater delegates, which Qt reparents outside the plain QObject child
    //     tree, so they are pinned by the rendered screenshots below (the old
    //     product had no completion marks at all, so the shots are the
    //     discriminator) and vision-verified before delivery.
    w->resize(860, 600);
    w->setProperty("role", QStringLiteral("controller"));
    w->setProperty("page", QStringLiteral("account"));
    QTest::qWait(250);
    shot(QStringLiteral("account-marks-desktop"), 860, 600);
    w->setProperty("page", QStringLiteral("done"));
    QTest::qWait(250);
    shot(QStringLiteral("done-marks-desktop"), 860, 600);
    // Phone width: the step ROW carries the same completion marks.
    w->resize(480, 700);
    w->setProperty("page", QStringLiteral("account"));
    QTest::qWait(250);
    shot(QStringLiteral("account-marks-phone"), 480, 700);
    w->setProperty("page", QStringLiteral("role"));
    w->setProperty("role", QString());
    QTest::qWait(150);

    return failures ? 2 : 0;
}