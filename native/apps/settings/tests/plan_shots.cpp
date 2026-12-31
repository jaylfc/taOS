// SPDX-License-Identifier: AGPL-3.0-or-later
// Pictures of the card "Update for all machines" on Settings > Software update, desktop and phone, dark and light,
// against the stand-in controller: plan_shots <outdir>
#include <QDir>
#include <QGuiApplication>
#include <QQmlApplicationEngine>
#include <QQuickItem>
#include <QQuickWindow>
#include <QtQml/qqml.h>

#include "apphost.h"
#include "fakeupdate.h"
#include "storeengine.h"
#include "taosqt/qmlregister.h"
#include "updateplan.h"

int main(int argc, char *argv[])
{
    QGuiApplication app(argc, argv);
    const QString out = argc > 1 ? QString::fromLocal8Bit(argv[1]) : QDir::currentPath();
    QDir().mkpath(out);
    FakeHost fake;
    if (!fake.ok()) return 1;
    Rig rig;
    FakeUpdate::install(rig);
    FakeUpdate::status(rig, FakeUpdate::installed("89abcde", true, {}));
    FakeUpdate::check(rig, {{"state", "up-to-date"}, {"message", ""}});
    Taos::Client client(hostOptions(fake.url()));
    client.setBearerToken(QStringLiteral("test-token"));
    TaosSettings::UpdatePlan *plan = rig.ctx->updatePlan();
    plan->setClient(&client);

    Taos::Session session{hostOptions(fake.url())};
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
    w->show();

    const auto machine = [](const char *id, const char *name, const char *state, const char *date, const char *reason = "",
                            const QJsonValue &back = QJsonValue()) {
        return QJsonObject{{"device", id}, {"name", name}, {"kind", qstrcmp(id, "c1") ? "worker" : "controller"}, {"running", "1a2b3c4d5e"},
                           {"running_date", date}, {"needed", true}, {"state", state}, {"reason", reason}, {"went_back", back}};
    };
    const char *before = "2026-12-22T12:00:00Z", *now = "2026-12-30T12:00:00Z";
    const QJsonObject target{{"commit", "9f8e7d6c5b"}, {"date", now}};
    const auto going = [&](const char *status, const QJsonArray &devices) {
        return QJsonObject{{"plan", QJsonObject{{"id", "p1"}, {"status", status}, {"stopping", false}, {"target", target}, {"devices", devices}}}};
    };
    const QList<std::pair<QString, QJsonObject>> states{
        {"before", {{"plan", QJsonValue()}, {"preview", QJsonObject{{"target", target}, {"not_paired", QJsonArray{"attic"}},
            {"devices", QJsonArray{machine("c1", "home", "", before), machine("w1", "office", "", before), machine("w2", "studio", "", before)}}}}}},
        {"going", going("running", {machine("c1", "home", "done", now), machine("w1", "office", "updating", before),
                                    machine("w2", "studio", "waits until it is on", before)})},
        {"paused", going("paused", {machine("c1", "home", "done", now), machine("w1", "office", "failed", before, "The new version did not start.", true),
                                    machine("w2", "studio", "waiting", before)})}};
    int failures = 0;
    for (const char *mode : {"dark", "light"}) {
        rig.ctx->themes()->choose(QStringLiteral("graphite"), QString::fromLatin1(mode));
        for (const auto &[name, state] : states) {
            fake.config(state);
            for (const QSize &size : {QSize(1100, 900), QSize(390, 1000)}) {
                w->resize(size);
                rig.ctx->nav()->navigate(QStringLiteral("appearance"));
                rig.ctx->nav()->navigate(QStringLiteral("updates"));
                w->setProperty("inDetail", true);
                QTest::qWait(300);
                if (QQuickItem *card = findItem(w->contentItem(), [](QQuickItem *i) { return i->objectName() == QStringLiteral("everythingCard"); })) {
                    card->setProperty("signedIn", true);
                    card->setProperty("admin", true);
                }
                plan->check();
                QTest::mouseMove(w, QPoint(w->width() - 4, w->height() - 4));
                QTest::qWait(700);
                const QString file = QStringLiteral("%1/%2-%3-%4.png").arg(out, name).arg(size.width()).arg(QLatin1String(mode));
                if (!w->grabWindow().save(file)) ++failures;
            }
        }
    }
    return failures ? 2 : 0;
}
