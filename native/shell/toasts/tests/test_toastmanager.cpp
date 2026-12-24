// SPDX-License-Identifier: AGPL-3.0-or-later
// The surface manager over the real QML and a real model, offscreen: the surface is unmapped while nothing shows,
// appears for the first toast, goes when the last one does and comes back for the next. Its size comes from the
// stack, which only lays itself out in a window that is shown, so a manager that waits for a size before it shows
// the window never shows it (found under a headless sway: toasts stayed invisible until a setting changed).
#include <QQmlEngine>
#include <QQuickView>
#include <QTemporaryDir>
#include <QtQml>
#include <QtTest>

#include <LayerShellQt/Window>

#include "theme.h"
#include "thememanager.h"
#include "toastcontroller.h"
#include "toastmanager.h"
#include "toastmodel.h"
#include "toastsettings.h"

using namespace Qt::StringLiterals;

class TestToastManager : public QObject
{
    Q_OBJECT
    QTemporaryDir m_tmp;
    Theme *m_theme = nullptr;
    ThemeManager *m_themes = nullptr;
    ToastSettings *m_settings = nullptr;
    ToastModel *m_model = nullptr;
    ToastController *m_ctl = nullptr;
    ToastManager *m_mgr = nullptr;

    static Toast mk(const QString &key, const QString &app, const QString &summary)
    {
        Toast t;
        t.key = key; t.source = u"fd"_s; t.app = app; t.appKey = app.toLower(); t.summary = summary;
        t.body = u"Body of "_s + summary; t.location = u"This computer"_s;
        return t;
    }
    QQuickView *view() { return m_mgr->views().value(0); }

private Q_SLOTS:
    void initTestCase()
    {
        m_theme = new Theme;
        ThemeManager::Options to;
        to.watch = false; to.transitionMs = 0; to.appearancePath = m_tmp.path() + u"/appearance.json"_s;
        m_themes = new ThemeManager(m_theme, to);
        QVERIFY(m_themes->start());
        m_settings = new ToastSettings(m_tmp.path() + u"/notifications.json"_s, false);
        m_model = new ToastModel(m_settings);
        m_ctl = new ToastController(m_model, m_settings);
        qmlRegisterSingletonInstance("Taos.Toasts", 1, 0, "Theme", m_theme);
        qmlRegisterSingletonInstance("Taos.Toasts", 1, 0, "Toasts", m_ctl);
        auto *engine = new QQmlEngine;
        engine->addImageProvider(u"toasticon"_s, new ToastIconProvider);
        m_mgr = new ToastManager(m_ctl, m_settings, engine);
        m_mgr->start();
    }

    void unmapped_while_nothing_shows()
    {
        QCOMPARE(m_mgr->views().size(), 1);
        QTest::qWait(200);
        QVERIFY(!view()->isVisible());
    }

    void the_first_toast_maps_the_surface_at_the_size_of_the_stack()
    {
        m_model->add(mk(u"fd:1"_s, u"Terminal"_s, u"Build finished"_s));
        QTRY_VERIFY_WITH_TIMEOUT(view()->isVisible(), 3000);
        QTRY_VERIFY_WITH_TIMEOUT(view()->height() > 80, 3000);   // a card and its padding, not a placeholder
        QCOMPARE(view()->width(), 472); // a 440 card and its padding
    }

    void the_last_toast_going_unmaps_it_and_the_next_maps_it_again()
    {
        m_model->remove(u"fd:1"_s);
        QTRY_VERIFY_WITH_TIMEOUT(!view()->isVisible(), 3000);
        m_model->add(mk(u"fd:2"_s, u"Mail"_s, u"Invoice"_s));
        QTRY_VERIFY_WITH_TIMEOUT(view()->isVisible(), 3000);
        QTRY_VERIFY_WITH_TIMEOUT(view()->height() > 80, 3000);
    }

    void a_second_app_grows_the_surface()
    {
        const int one = view()->height();
        m_model->add(mk(u"fd:3"_s, u"Slack"_s, u"Standup"_s));
        QTRY_VERIFY_WITH_TIMEOUT(view()->height() > one + 50, 3000);
    }

    // The surface asks the compositor for the keyboard only when it holds it: a reply field is open, or the keyboard
    // way (`taos-toasts focus`) was asked for. A mapped surface with neither asks for nothing, so it never competes
    // with what the person is typing into. Pinned here through the seam the layer-shell wiring reads, because the
    // offscreen platform has no layer surface to query.
    void the_surface_asks_for_the_keyboard_only_while_it_holds_it()
    {
        QCOMPARE(m_mgr->keyboardInteractivity(), LayerShellQt::Window::KeyboardInteractivityNone);
        m_model->add(mk(u"fd:9"_s, u"Mail"_s, u"Invoice"_s));
        QTRY_VERIFY_WITH_TIMEOUT(view()->isVisible(), 3000);
        QCOMPARE(m_mgr->keyboardInteractivity(), LayerShellQt::Window::KeyboardInteractivityNone); // mapped, but no reply open
        m_ctl->requestKeyboard(true); // a reply opened, or the keyboard way asked for it
        QCOMPARE(m_mgr->keyboardInteractivity(), LayerShellQt::Window::KeyboardInteractivityOnDemand);
        m_ctl->requestKeyboard(false);
        QCOMPARE(m_mgr->keyboardInteractivity(), LayerShellQt::Window::KeyboardInteractivityNone);
    }
};

QTEST_MAIN(TestToastManager)
#include "test_toastmanager.moc"
