// SPDX-License-Identifier: AGPL-3.0-or-later
// toastshot: renders toasts offscreen over the wallpaper, for screenshots and design review.
//   toastshot <out.png> [--scene default|reply|critical|grouped|decision|decision-reply|decision-sent|dm-reply|board|board-reply|long|focus|refused] [--size WxH] [--theme id] [--light]
//             [--position top-right|top-left|bottom-right|bottom-left] [--wallpaper file|none]
// board is every card of the design board (newest first, so added in reverse); long is a decision too long to
// approve; focus puts the keyboard on a tick, which shows Hide and a tooltip.
// Nothing here reaches a bus or the person's settings: the settings file is a temporary one.
#include <QGuiApplication>
#include <QIcon>
#include <QImage>
#include <QJsonArray>
#include <QJsonObject>
#include <QQmlEngine>
#include <QQuickItem>
#include <QQuickView>
#include <QTemporaryDir>
#include <QTimer>
#include <QtQml>
#include <cstdio>

#include "theme.h"
#include "thememanager.h"
#include "toastcontroller.h"
#include "toastmodel.h"
#include "toastsettings.h"

using namespace Qt::StringLiterals;

static Toast mk(const QString &key, const QString &app, const QString &icon, const QString &summary, const QString &body,
                const QString &location = u"This computer"_s)
{
    Toast t;
    t.key = key; t.source = u"fd"_s; t.app = app; t.appKey = app.toLower(); t.icon = icon;
    t.summary = summary; t.body = body; t.location = location; t.expireMs = 0;
    return t;
}

static QQuickItem *findItem(QQuickItem *i, const QString &name, const QString &key = QString())
{
    if (i->objectName() == name && (key.isEmpty() || i->property("key").toString() == key))
        return i;
    for (QQuickItem *c : i->childItems())
        if (QQuickItem *f = findItem(c, name, key))
            return f;
    return nullptr;
}

int main(int argc, char **argv)
{
    qputenv("QT_QPA_PLATFORM", "offscreen");
    QGuiApplication app(argc, argv);
    const QStringList a = app.arguments();
    if (a.size() < 2) {
        fprintf(stderr, "usage: toastshot <out.png> [--scene default|reply|critical|grouped|decision|decision-sent|dm-reply|board|board-reply|long|focus] [--size WxH] [--theme id] [--light] [--position p]\n");
        return 2;
    }
    auto opt = [&](const QString &name, const QString &def) {
        const int i = int(a.indexOf(name));
        return i > 0 && i + 1 < a.size() ? a.at(i + 1) : def;
    };
    const QString scene = opt(u"--scene"_s, u"default"_s);
    const QStringList wh = opt(u"--size"_s, u"1920x1080"_s).split(u'x');
    const QSize size(wh.value(0).toInt(), wh.value(1).toInt());
    QIcon::setThemeSearchPaths({QStringLiteral(TAOS_TOASTS_ICONS), u"/usr/share/icons"_s});
    QIcon::setThemeName(u"hicolor"_s);

    QTemporaryDir tmp;
    Theme theme;
    ThemeManager::Options to;
    to.pinnedTheme = opt(u"--theme"_s, u"graphite"_s);
    // the themes of this tree, so a shot does not depend on what is installed
    to.themeDirs = {QStringLiteral(TAOS_TOASTS_TESTS_DIR "/../../themes"), QStringLiteral(TAOS_TOASTS_TESTS_DIR "/../../common/resources/themes")};
    to.pinnedVariant = a.contains(u"--light"_s) ? u"light"_s : u"dark"_s;
    to.watch = false;
    to.transitionMs = 0;
    to.reduceMotion = true; // a still picture: no entry animation half way
    to.appearancePath = tmp.path() + u"/appearance.json"_s;
    ThemeManager themes(&theme, to);
    QString err;
    if (!themes.start(&err)) { fprintf(stderr, "theme: %s\n", qPrintable(err)); return 1; }

    ToastSettings settings(tmp.path() + u"/notifications.json"_s, false);
    settings.set(u"position"_s, opt(u"--position"_s, u"top-right"_s));
    if (scene == u"grouped"_s)
        settings.set(u"maxVisible"_s, 2);
    ToastModel model(&settings);
    ToastController ctl(&model, &settings);
    ctl.setLauncher([](const QString &) { return true; });

    Toast mail = mk(u"fd:1"_s, u"Thunderbird"_s, u"mail-unread"_s, u"Invoice for November"_s,
                    u"Hi Jay, the invoice for November is attached. Payment is due on the 30th."_s);
    mail.actions = {{u"open"_s, u"Open"_s, QString()}, {u"archive"_s, u"Archive"_s, QString()}};
    mail.hasDefault = true;
    Toast chat = mk(u"fd:2"_s, u"Messages"_s, u"my.taos.messages"_s, u"Research agent"_s,
                    u"I finished the summary of the three papers. Want me to post it to the project?"_s, u"taOS controller"_s);
    chat.inlineReply = true;
    chat.replyPlaceholder = u"Reply to Research agent"_s;
    Toast battery = mk(u"fd:3"_s, u"Power"_s, u"battery-caution"_s, u"Battery at 4%"_s,
                       u"Plug in now. The computer will sleep at 2%."_s);
    battery.urgency = u"critical"_s;
    Toast build = mk(u"fd:4"_s, u"Terminal"_s, QString(), u"Build finished"_s, u"native/shell: 0 errors, 214 tests passed"_s);

    // The controller's items, from the JSON taos-notifyd's feed sends (the same parse taos-toasts runs).
    const QJsonObject decisionJson{
        {u"id"_s, 1073741824}, {u"app"_s, u"Decisions"_s}, {u"app_key"_s, u"decisions"_s},
        {u"desktop_entry"_s, u"my.taos.decisions"_s}, {u"summary"_s, u"Decision needed"_s},
        {u"body"_s, u"research needs a decision: Publish the summary of the three papers to the shared project?"_s},
        {u"urgency"_s, u"normal"_s}, {u"has_default"_s, true}, {u"location"_s, u"taOS controller"_s}, {u"expire_ms"_s, 0}, {u"awaits_answer"_s, true},
        {u"actions"_s, QJsonArray{QJsonObject{{u"key"_s, u"approve"_s}, {u"label"_s, u"Approve"_s}, {u"style"_s, u"primary"_s}},
                                  QJsonObject{{u"key"_s, u"deny"_s}, {u"label"_s, u"Deny"_s}, {u"style"_s, u"danger"_s}}}}};
    const QJsonObject dmJson{
        {u"id"_s, 1073741825}, {u"app"_s, u"taOStalk"_s}, {u"app_key"_s, u"taostalk"_s},
        {u"desktop_entry"_s, u"my.taos.messages"_s}, {u"summary"_s, u"Research agent"_s},
        {u"body"_s, u"The build is green and the release notes are drafted. Merge it?"_s}, {u"urgency"_s, u"normal"_s},
        {u"has_default"_s, true}, {u"inline_reply"_s, true}, {u"reply_placeholder"_s, u"Reply to Research agent"_s},
        {u"location"_s, u"taOS controller"_s}, {u"expire_ms"_s, 0}, {u"awaits_answer"_s, true}, {u"actions"_s, QJsonArray()}};

    if (scene == u"decision-reply"_s) {
        model.add(build);
        model.add(toastFromPresenter(dmJson));
        model.add(toastFromPresenter(decisionJson));
        // the decision's field is open with the note the person typed, as it is after a refused answer
        model.setDraft(u"fd:1073741824"_s, QString(u"the summary of the three papers"));
        model.setReplyOpen(u"fd:1073741824"_s, true);
    } else if (scene == u"decision"_s || scene == u"decision-sent"_s) {
        model.add(build);
        model.add(toastFromPresenter(dmJson));
        model.add(toastFromPresenter(decisionJson));
        if (scene == u"decision-sent"_s) // Approve pressed: quiet until the controller has taken it
            model.invoke(u"fd:1073741824"_s, u"approve"_s);
    } else if (scene == u"dm-reply"_s) {
        model.add(toastFromPresenter(dmJson));
    } else if (scene == u"critical"_s) {
        model.add(battery);
    } else if (scene == u"grouped"_s) {
        model.add(mk(u"fd:5"_s, u"Messages"_s, u"my.taos.messages"_s, u"Ops agent"_s, u"Nightly backup finished."_s, u"taOS controller"_s));
        model.add(build);
        model.add(mk(u"fd:6"_s, u"Thunderbird"_s, u"mail-unread"_s, u"Two new messages"_s, u"From Ana and the build bot"_s));
        model.add(chat);
    } else if (scene.startsWith(u"board"_s)) {
        settings.set(u"maxVisible"_s, 8);
        // A picture that fills its square, to show the round cut.
        QImage square(80, 80, QImage::Format_ARGB32_Premultiplied);
        square.fill(theme.live().rgb());
        const QString photo = tmp.path() + u"/photo.png"_s;
        square.save(photo);
        for (int i = 0; i < 4; ++i)
            model.add(mk(u"fd:2%1"_s.arg(i), u"Grok Build 1"_s, u"my.taos.agents"_s, u"Grok Build 1"_s,
                         u"Which folder for the pictures?"_s));
        Toast lost = mk(u"fd:30"_s, u"Controller"_s, QString(), u"Can't reach the controller"_s, u"Trying again. Local files work."_s);
        lost.urgency = u"critical"_s;
        lost.actions = {{u"details"_s, u"Details"_s, QString()}};
        model.add(lost);
        QJsonObject slate = decisionJson;
        slate.insert(u"id"_s, 40);
        slate.insert(u"app_key"_s, u"slate"_s);
        slate.insert(u"summary"_s, u"Slate wants to connect"_s);
        slate.insert(u"body"_s, u"Code on its screen: 482 913"_s);
        model.add(toastFromPresenter(slate));
        QJsonObject both = slate;
        both.insert(u"id"_s, 50);
        both.insert(u"app_key"_s, u"kilo"_s);
        both.insert(u"summary"_s, u"Kilo Build 2"_s);
        both.insert(u"body"_s, u"Can I merge the menu fix?"_s);
        both.insert(u"inline_reply"_s, true);
        model.add(toastFromPresenter(both));
        Toast msg = mk(u"fd:60"_s, u"Messages"_s, u"my.taos.messages"_s, u"taOS-Slate-dev"_s,
                       u"Your Slate has the new version. Restart it now?"_s);
        msg.inlineReply = true;
        model.add(msg);
        model.add(mk(u"fd:70"_s, u"Photos"_s, photo, u"Kilo Build 2"_s, u"Tests finished, ready to look at"_s));
    } else if (scene == u"long"_s) {
        QJsonObject q = decisionJson;
        q.insert(u"body"_s, u"research needs a decision: Publish the summary of the three papers to the shared project, "
                            "replace the old draft, mail it to every member of the project and then delete the working "
                            "files, the notes and the source PDFs from the shared folder?"_s);
        model.add(toastFromPresenter(q));
    } else if (scene == u"refused"_s) {
        QJsonObject q = decisionJson;
        const QString why = u"Could not send your answer (the controller did not answer). Try again, or open Decisions."_s;
        q.insert(u"body"_s, q.value(u"body"_s).toString() + u"\n\n"_s + why);
        q.insert(u"error"_s, why);
        model.add(toastFromPresenter(q));
    } else if (scene == u"focus"_s) {
        model.add(toastFromPresenter(decisionJson));
    } else {
        model.add(build);
        model.add(mail);
        model.add(chat);
    }

    qmlRegisterSingletonInstance("Taos.Toasts", 1, 0, "Theme", &theme);
    qmlRegisterSingletonInstance("Taos.Toasts", 1, 0, "Toasts", &ctl);
    QQmlEngine engine;
    engine.addImageProvider(u"toasticon"_s, new ToastIconProvider);
    QQuickView v(&engine, nullptr);
    v.setResizeMode(QQuickView::SizeRootObjectToView);
    v.resize(size);
    const QString wall = opt(u"--wallpaper"_s, QString());
    if (!wall.isEmpty())
        v.setInitialProperties({{u"wallpaper"_s, wall == u"none"_s ? QString() : wall}});
    v.setSource(QUrl::fromLocalFile(QStringLiteral(TAOS_TOASTS_TESTS_DIR "/ShotScene.qml")));
    if (v.status() != QQuickView::Ready) {
        for (const auto &e : v.errors()) fprintf(stderr, "qml: %s\n", qPrintable(e.toString()));
        return 1;
    }
    v.show();
    // The reply scenes open the field the way a press on Reply does: on the model, with a draft in it.
    QTimer::singleShot(300, &app, [&] {
        const std::pair<QString, std::pair<QString, QString>> replies[] = {
            {u"reply"_s, {u"fd:2"_s, u"Yes, post it to Research"_s}},
            {u"dm-reply"_s, {u"fd:1073741825"_s, u"Yes, merge it"_s}},
            {u"board-reply"_s, {u"fd:50"_s, u"Yes, but wait for the last test"_s}}};
        for (const auto &[name, what] : replies)
            if (scene == name) {
                model.setDraft(what.first, what.second); // this moves the card to the top
                const QString key = what.first;
                QTimer::singleShot(200, &app, [&v, key] { // then, laid out, Reply is pressed
                    if (QQuickItem *t = findItem(v.rootObject(), u"toast"_s, key))
                        QMetaObject::invokeMethod(t, "openReplyField");
                });
            }
        if (scene == u"focus"_s)
            if (QQuickItem *yes = findItem(v.rootObject(), u"toastApprove"_s))
                yes->forceActiveFocus(Qt::TabFocusReason);
    });
    QTimer::singleShot(900, &app, [&] {
        QTimer::singleShot(300, &app, [&] {
            const QImage img = v.grabWindow();
            if (!img.save(a.at(1))) { fprintf(stderr, "cannot save %s\n", qPrintable(a.at(1))); app.exit(1); return; }
            printf("saved %s (%dx%d)\n", qPrintable(a.at(1)), img.width(), img.height());
            app.exit(0);
        });
    });
    return app.exec();
}
