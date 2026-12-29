// SPDX-License-Identifier: AGPL-3.0-or-later
// Renders Settings > Graphics cards & memory offscreen against the fake controller and fake taos-appgroups, on every
// GPU fixture, dark and light, desktop and phone width:   gpu_shots <outdir>
#include <QDir>
#include <QFontDatabase>
#include <QGuiApplication>
#include <QQmlApplicationEngine>
#include <QQuickItem>
#include <QQuickWindow>
#include <QtQml/qqml.h>
#include <QTest>

#include "apphost.h"
#include "rig.h"

using namespace Qt::StringLiterals;

static QQuickItem *findAny(QQuickItem *root, const QString &name)
{
    if (!root) return nullptr;
    if (root->objectName() == name) return root;
    for (QQuickItem *c : root->childItems())
        if (QQuickItem *f = findAny(c, name)) return f;
    return nullptr;
}

int main(int argc, char *argv[])
{
    qputenv("QT_QPA_PLATFORM", "offscreen");
    qputenv("QT_QUICK_BACKEND", "software");
    QGuiApplication app(argc, argv);
    QFontDatabase::families();   // read the fonts now: the rig moves HOME, and a person's Inter goes with it
    const QString out = argc > 1 ? QString::fromLocal8Bit(argv[1]) : QDir::currentPath();
    QDir().mkpath(out);

    FakeHost fake;
    if (!fake.ok()) { qWarning("the fake controller did not start"); return 1; }
    Rig rig;
    Taos::Client client(hostOptions(fake.url()));
    client.setBearerToken(u"shots"_s);
    TaosSettings::GpuPage *gpu = rig.ctx->gpu();
    gpu->setClient(&client);
    gpu->setAppGroupsProgram(QStringLiteral(FAKE_APPGROUPS));

    Taos::Session session{Taos::ClientOptions()};
    Taos::registerQmlTypes();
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
    w->show();

    int failures = 0;
    auto shot = [&](const QString &name) {
        QTest::mouseMove(w, QPoint(w->width() - 4, w->height() - 4));
        QTest::qWait(450);
        if (!w->grabWindow().save(out + u'/' + name + u".png"_s)) { qWarning("cannot save %s", qPrintable(name)); ++failures; }
    };
    auto load = [&](const QString &fixture, int width, int height) {
        fake.config({{u"fixture"_s, fixture}, {u"fail_put"_s, QJsonValue()}});
        w->resize(width, height);
        rig.ctx->nav()->navigate(u"appearance"_s);
        gpu->closeSubject();
        rig.ctx->nav()->navigate(u"gpu"_s);
        w->setProperty("inDetail", true);
        gpu->refresh();
        QTest::qWaitFor([&] { return gpu->phase() != u"loading"_s; }, 8000);
    };
    auto root = [&] { return w->contentItem(); };

    for (const QString &mode : {u"dark"_s, u"light"_s}) {
        rig.ctx->themes()->choose(u"graphite"_s, mode);
        for (const QString &fx : {u"none"_s, u"one_nvidia"_s, u"one_amd"_s, u"two_mixed"_s, u"probe_unavailable"_s}) {
            load(fx, 900, 640);
            shot(u"gpu-list-%1-desktop-%2"_s.arg(fx, mode));
        }
        // one engine pinned to a card, Advanced open
        for (const bool phone : {false, true}) {
            const QString size = phone ? u"phone"_s : u"desktop"_s;
            load(u"two_mixed"_s, phone ? 390 : 900, phone ? 844 : 640);
            if (phone) shot(u"gpu-list-two_mixed-phone-%1"_s.arg(mode));
            gpu->select(u"engine"_s, u"image-maker"_s);
            QTest::qWait(200);
            shot(u"gpu-engine-pinned-%1-%2"_s.arg(size, mode));
            if (QQuickItem *adv = findAny(root(), u"gpuAdvanced"_s)) QMetaObject::invokeMethod(adv, "toggle");
            QTest::qWait(200);
            // show the whole editor: a taller window instead of a scroll
            w->resize(w->width(), phone ? 1400 : 900);
            QTest::qWait(200);
            shot(u"gpu-engine-advanced-%1-%2"_s.arg(size, mode));
            w->resize(w->width(), phone ? 844 : 640);
            // a model with a memory limit, asking before it applies
            gpu->select(u"model"_s, u"notes-writer"_s, u"Notes writer"_s);
            QTest::qWait(200);
            if (QQuickItem *ed = findAny(root(), u"gpuEditor"_s)) {
                ed->setProperty("draftAny", false);
                ed->setProperty("draftGpus", QStringList{u"GPU-intel-arc-0c0d"_s, u"GPU-9f8e7d6c-0000-4000-8000-00000000b002"_s});
                QMetaObject::invokeMethod(ed, "requestApply");
            }
            shot(u"gpu-model-confirm-%1-%2"_s.arg(size, mode));
            if (QQuickItem *c = findAny(root(), u"gpuConfirm"_s)) QMetaObject::invokeMethod(c, "close");
            // an app in an app group, on this computer: its stored card, and a card this computer cannot hand it
            gpu->select(u"groupapp"_s, u"comfy"_s);
            QTest::qWait(200);
            shot(u"gpu-appgroup-%1-%2"_s.arg(size, mode));
            // the deep link to a group with several apps lists that group's apps
            gpu->closeSubject();
            gpu->selectToken(u"appgroup:user-apps"_s);
            QTest::qWait(200);
            shot(u"gpu-appgroup-list-%1-%2"_s.arg(size, mode));
            gpu->clearGroupFilter();
            // an app without the CUDA grant: its memory limit only
            gpu->select(u"groupapp"_s, u"firefox"_s);
            QTest::qWait(200);
            shot(u"gpu-appgroup-memoryonly-%1-%2"_s.arg(size, mode));
            // its group's default limit, shown as the limit that holds (Advanced is still open from the engine)
            w->resize(w->width(), phone ? 1400 : 900);
            QTest::qWait(200);
            shot(u"gpu-appgroup-defaultlimit-%1-%2"_s.arg(size, mode));
            w->resize(w->width(), phone ? 844 : 640);
            // this computer's driver names no card: not available, never a guess
            qputenv("FAKE_APPGROUPS_NO_CARDS", "1");
            load(u"two_mixed"_s, phone ? 390 : 900, phone ? 844 : 640);
            qunsetenv("FAKE_APPGROUPS_NO_CARDS");
            gpu->select(u"groupapp"_s, u"comfy"_s);
            QTest::qWait(200);
            shot(u"gpu-appgroup-nocards-%1-%2"_s.arg(size, mode));
        }
        // no card: the editor says the processor runs it
        load(u"none"_s, 390, 844);
        shot(u"gpu-list-none-phone-%1"_s.arg(mode));
        gpu->select(u"model"_s, u"family-photos-model"_s, u"Family photos"_s);
        QTest::qWait(200);
        shot(u"gpu-model-nocard-phone-%1"_s.arg(mode));
    }
    return failures ? 2 : 0;
}
