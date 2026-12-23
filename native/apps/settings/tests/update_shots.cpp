// SPDX-License-Identifier: AGPL-3.0-or-later
// Pictures of Settings > Software update in every state, desktop and phone, dark and light, drawn by the normal
// renderer (run under xvfb-run with Mesa's llvmpipe): update_shots <outdir>
#include <QDateTime>
#include <QDir>
#include <QGuiApplication>
#include <QQmlApplicationEngine>
#include <QQuickWindow>
#include <QtQml/qqml.h>
#include <QTest>

#include "taosqt/appcontext.h"
#include "taosqt/qmlregister.h"
#include "taosqt/session.h"

#include "fakeupdate.h"
#include "storeengine.h"

int main(int argc, char *argv[])
{
    QGuiApplication app(argc, argv);
    const QString out = argc > 1 ? QString::fromLocal8Bit(argv[1]) : QDir::currentPath();
    QDir().mkpath(out);
    Rig rig;
    FakeUpdate::install(rig);

    Taos::Session session{Taos::ClientOptions()};
    Taos::registerQmlTypes();
    Taos::Store::registerStoreQmlTypes();
    Taos::AppContext context(&session, QStringLiteral("my.taos.settings"));
    context.setStyle(rig.ctx->style());
    QQmlApplicationEngine engine;
    context.setEngine(&engine);
    qmlRegisterSingletonInstance("Taos", 1, 0, "Taos", &context);
    qmlRegisterSingletonInstance("Taos.Settings", 1, 0, "Settings", rig.ctx);
    engine.addImportPath(QStringLiteral("qrc:/taos/qml"));
    engine.load(QUrl(QStringLiteral("qrc:/my.taos.settings/Main.qml")));
    if (engine.rootObjects().isEmpty()) return 1;
    auto *w = qobject_cast<QQuickWindow *>(engine.rootObjects().first());
    w->resize(900, 640);
    w->show();
    QTest::qWait(500);

    int failures = 0;
    auto shot = [&](const QString &name) {
        QTest::mouseMove(w, QPoint(w->width() - 4, w->height() - 4));
        QTest::qWait(600);
        const QImage img = w->grabWindow();
        if (img.isNull() || !img.save(out + QLatin1Char('/') + name + QStringLiteral(".png"))) { qWarning("cannot save %s", qPrintable(name)); ++failures; }
    };
    const qint64 now = QDateTime::currentSecsSinceEpoch();
    const QJsonArray history{
        QJsonObject{{"time", now - 86400}, {"from", "1234567"}, {"to", "89abcde"}, {"result", "installed"}},
        QJsonObject{{"time", now - 900000}, {"from", QJsonValue()}, {"to", "1234567"}, {"result", "went back after failure"}}};
    auto *up = rig.ctx->updates();
    for (const QString &mode : {QStringLiteral("dark"), QStringLiteral("light")}) {
        rig.ctx->themes()->choose(QStringLiteral("graphite"), mode);
        auto show = [&](const QString &name, const QJsonObject &status, const QJsonObject &check, bool phone) {
            FakeUpdate::status(rig, status);
            FakeUpdate::check(rig, check);
            w->resize(phone ? 390 : 900, phone ? 780 : 640);
            rig.ctx->nav()->navigate(QStringLiteral("appearance"));
            rig.ctx->nav()->navigate(QStringLiteral("updates"));
            w->setProperty("inDetail", true);
            up->refresh();
            QTest::qWait(400);
            shot(name + (phone ? QStringLiteral("-phone-") : QStringLiteral("-")) + mode);
        };
        const QJsonObject have = FakeUpdate::installed("89abcde", true, history);
        for (bool phone : {false, true}) {
            show(QStringLiteral("available"), have, FakeUpdate::offer(), phone);
            show(QStringLiteral("uptodate"), have, {{"state", "up-to-date"}, {"message", ""}}, phone);
            show(QStringLiteral("offline"), have, {{"state", "offline"}, {"message", "There is no connection to the download server."}}, phone);
        }
        show(QStringLiteral("unverified"), FakeUpdate::installed(nullptr, false),
             {{"state", "unverified"}, {"message", "The newest version has no taOS signature, so it will not be installed."}}, false);
        // working, then both results
        show(QStringLiteral("ready"), have, FakeUpdate::offer(), false);
        QJsonObject busy = have;
        busy.insert(QStringLiteral("progress"), FakeUpdate::progress("working", "unpack", 40));
        up->install();
        FakeUpdate::status(rig, busy);
        QTest::qWait(400);
        shot(QStringLiteral("working-") + mode);
        QJsonObject failed = have;
        failed.insert(QStringLiteral("progress"), FakeUpdate::progress("failed", "", 0,
            "The new version did not work (taos-bar did not start), so the desktop went back to what you had."));
        FakeUpdate::status(rig, failed);
        QTest::qWait(600);
        shot(QStringLiteral("failed-") + mode);
    }
    return failures ? 2 : 0;
}
