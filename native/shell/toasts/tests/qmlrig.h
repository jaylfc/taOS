// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// The offscreen rig of the toast QML tests: the real ToastStack.qml from the source tree over a real model, controller
// and theme.
#include <QAccessible>
#include <QQmlEngine>
#include <QQuickItem>
#include <QQuickView>
#include <QSignalSpy>
#include <QTemporaryDir>
#include <QtQml>
#include <QtTest>

#include "theme.h"
#include "thememanager.h"
#include "toastcontroller.h"
#include "toastmodel.h"
#include "toastsettings.h"

using namespace Qt::StringLiterals;

struct QmlRig
{
    QTemporaryDir tmp;
    Theme *theme = nullptr;
    ThemeManager *themes = nullptr;
    ToastSettings *settings = nullptr;
    ToastModel *model = nullptr;
    ToastController *ctl = nullptr;
    QQuickView *view = nullptr;
    qint64 now = 1000000;
    QStringList launched;

    bool start()
    {
        QAccessible::setActive(true);
        theme = new Theme;
        ThemeManager::Options to;
        to.watch = false;
        to.transitionMs = 0;
        to.reduceMotion = true; // nothing animates; the motion itself is not under test here
        to.appearancePath = tmp.path() + u"/appearance.json"_s;
        themes = new ThemeManager(theme, to);
        if (!themes->start())
            return false;
        settings = new ToastSettings(tmp.path() + u"/notifications.json"_s, false);
        model = new ToastModel(settings);
        model->setClock([this] { return now; });
        ctl = new ToastController(model, settings);
        ctl->setLauncher([this](const QString &p) { launched << p; return true; });
        qmlRegisterSingletonInstance("Taos.Toasts", 1, 0, "Theme", theme);
        qmlRegisterSingletonInstance("Taos.Toasts", 1, 0, "Toasts", ctl);
        auto *engine = new QQmlEngine;
        engine->addImageProvider(u"toasticon"_s, new ToastIconProvider);
        view = new QQuickView(engine, nullptr);
        view->setSource(QUrl::fromLocalFile(QStringLiteral(TAOS_TOASTS_QML_DIR "/ToastStack.qml")));
        if (view->status() != QQuickView::Ready) {
            fprintf(stderr, "qml: %s\n", qPrintable(view->errors().value(0).toString()));
            return false;
        }
        view->setResizeMode(QQuickView::SizeRootObjectToView);
        view->resize(480, 900);
        view->show();
        return QTest::qWaitForWindowExposed(view);
    }

    QList<QQuickItem *> find(const QString &name, bool visibleOnly = true, QQuickItem *from = nullptr)
    {
        QCoreApplication::sendPostedEvents(nullptr, QEvent::DeferredDelete);
        QList<QQuickItem *> out;
        std::function<void(QQuickItem *)> walk = [&](QQuickItem *i) {
            if (i->objectName() == name && (!visibleOnly || i->isVisible()))
                out << i;
            for (QQuickItem *c : i->childItems())
                walk(c);
        };
        walk(from ? from : view->rootObject());
        return out;
    }
    /// The first visible item of that name, or null (a test verifies it, so a missing one is a failure, not a crash).
    QQuickItem *one(const QString &name) { return find(name).value(0); }
    static QRectF rectOf(QQuickItem *i) { return i->mapRectToScene(QRectF(0, 0, i->width(), i->height())); }
    void click(QQuickItem *i) { QTest::mouseClick(view, Qt::LeftButton, {}, rectOf(i).center().toPoint()); }
    void hover(QQuickItem *i) { QTest::mouseMove(view, rectOf(i).center().toPoint()); }
    static QString a11yName(QQuickItem *i)
    {
        auto *f = QAccessible::queryAccessibleInterface(i);
        return f ? f->text(QAccessible::Name) : QString();
    }
    void clear()
    {
        for (const QString &k : model->keys())
            model->remove(k);
        ctl->requestKeyboard(false);
        QTest::mouseMove(view, QPoint(2, 890));
    }

    static Toast mk(const QString &key, const QString &app, const QString &summary, const QString &body = QString())
    {
        Toast t;
        t.key = key;
        t.source = u"fd"_s;
        t.app = app;
        t.appKey = app.toLower();
        t.summary = summary;
        t.body = body.isNull() ? u"Body of "_s + summary : body;
        t.location = u"This computer"_s;
        t.expireMs = 0;
        return t;
    }
    /// A controller decision exactly as taos-notifyd's feed sends it, parsed by the same code taos-toasts runs.
    static Toast decision(int id, const QString &body, const QList<std::pair<QString, QString>> &actions, bool reply = false,
                          bool controller = true)
    {
        QJsonArray acts;
        for (const auto &a : actions)
            acts.append(QJsonObject{{u"key"_s, a.first}, {u"label"_s, a.second}});
        QJsonObject j{{u"id"_s, id}, {u"app"_s, u"Decisions"_s}, {u"app_key"_s, u"decisions%1"_s.arg(id)},
                      {u"summary"_s, u"Decision needed"_s}, {u"body"_s, body}, {u"actions"_s, acts},
                      {u"has_default"_s, true}, {u"expire_ms"_s, 0}, {u"inline_reply"_s, reply},
                      {u"location"_s, u"taOS controller"_s}};
        if (controller)
            j.insert(u"awaits_answer"_s, true);
        return toastFromPresenter(j);
    }
    static QList<std::pair<QString, QString>> pair()
    {
        return {{u"approve"_s, u"Approve"_s}, {u"deny"_s, u"Deny"_s}};
    }
};
