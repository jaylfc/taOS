// SPDX-License-Identifier: AGPL-3.0-or-later
// The real QML (ToastStack.qml from the source tree) over a real model, offscreen: buttons press through to the
// model, the reply field sends, Escape dismisses, the pointer stops the clock, and every toast has an accessible
// name a screen reader can say.
#include <QQmlEngine>
#include <QAccessible>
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

class TestToastQml : public QObject
{
    Q_OBJECT
    QTemporaryDir m_tmp;
    Theme *m_theme = nullptr;
    ThemeManager *m_themes = nullptr;
    ToastSettings *m_settings = nullptr;
    ToastModel *m_model = nullptr;
    ToastController *m_ctl = nullptr;
    QQuickView *m_view = nullptr;
    qint64 m_now = 1000;
    QStringList m_launched;

    QList<QQuickItem *> find(const QString &name)
    {
        QCoreApplication::sendPostedEvents(nullptr, QEvent::DeferredDelete);
        QList<QQuickItem *> out;
        std::function<void(QQuickItem *)> walk = [&](QQuickItem *i) {
            if (i->objectName() == name && i->isVisible())
                out << i;
            for (QQuickItem *c : i->childItems())
                walk(c);
        };
        walk(m_view->rootObject());
        return out;
    }
    void click(QQuickItem *i)
    {
        const QPointF p = i->mapToScene(QPointF(i->width() / 2, i->height() / 2));
        QTest::mouseClick(m_view, Qt::LeftButton, {}, p.toPoint());
    }
    static Toast mk(const QString &key, const QString &app, const QString &summary)
    {
        Toast t;
        t.key = key; t.source = u"fd"_s; t.app = app; t.appKey = app.toLower(); t.summary = summary;
        t.body = u"Body of "_s + summary; t.location = u"This computer"_s;
        return t;
    }

private Q_SLOTS:
    void initTestCase()
    {
        QAccessible::setActive(true);
        m_theme = new Theme;
        ThemeManager::Options to;
        to.watch = false; to.transitionMs = 0; to.appearancePath = m_tmp.path() + u"/appearance.json"_s;
        m_themes = new ThemeManager(m_theme, to);
        QVERIFY(m_themes->start());
        m_settings = new ToastSettings(m_tmp.path() + u"/notifications.json"_s, false);
        m_model = new ToastModel(m_settings);
        m_model->setClock([this] { return m_now; });
        m_ctl = new ToastController(m_model, m_settings);
        m_ctl->setLauncher([this](const QString &p) { m_launched << p; return true; });
        qmlRegisterSingletonInstance("Taos.Toasts", 1, 0, "Theme", m_theme);
        qmlRegisterSingletonInstance("Taos.Toasts", 1, 0, "Toasts", m_ctl);
        auto *engine = new QQmlEngine;
        engine->addImageProvider(u"toasticon"_s, new ToastIconProvider);
        m_view = new QQuickView(engine, nullptr);
        m_view->setSource(QUrl::fromLocalFile(QStringLiteral(TAOS_TOASTS_QML_DIR "/ToastStack.qml")));
        QVERIFY2(m_view->status() == QQuickView::Ready, qPrintable(m_view->errors().value(0).toString()));
        m_view->setResizeMode(QQuickView::SizeRootObjectToView);
        m_view->resize(420, 900);
        m_view->show();
        QVERIFY(QTest::qWaitForWindowExposed(m_view));
    }
    void cleanup()
    {
        for (const QString &k : m_model->keys())
            m_model->remove(k);
        m_ctl->requestKeyboard(false);
        QTRY_COMPARE(find(u"toast"_s).size(), 0); // the leaving cards finish their animation first
    }

    void buttons_press_through_to_the_model()
    {
        Toast t = mk(u"fd:1"_s, u"Mail"_s, u"New mail"_s);
        t.actions = {{u"open"_s, u"Open"_s, QString()}, {u"later"_s, u"Later"_s, QString()}};
        m_model->add(t);
        QTRY_COMPARE(find(u"toast"_s).size(), 1);
        const auto buttons = find(u"toastButton"_s);
        QCOMPARE(buttons.size(), 2);
        QSignalSpy act(m_model, &ToastModel::actionRequested);
        click(buttons[1]);
        QTRY_COMPARE(act.size(), 1);
        QCOMPARE(act[0][0].toString(), u"fd:1"_s);
        QCOMPARE(act[0][1].toString(), u"later"_s);
    }

    void every_toast_has_a_name_for_a_screen_reader()
    {
        m_model->add(mk(u"fd:2"_s, u"Mail"_s, u"Quarterly report"_s));
        QTRY_COMPARE(find(u"toast"_s).size(), 1);
        QQuickItem *t = find(u"toast"_s).first();
        QVERIFY(t->property("accessibleName").toString().contains(u"Mail"_s));
        QVERIFY(t->property("accessibleName").toString().contains(u"Quarterly report"_s));
    }

    void the_reply_field_sends_and_takes_the_keyboard_only_while_open()
    {
        Toast t = mk(u"fd:3"_s, u"Chat"_s, u"Ana: lunch?"_s);
        t.inlineReply = true;
        t.replyPlaceholder = u"Reply to Ana"_s;
        m_model->add(t);
        QTRY_COMPARE(find(u"toast"_s).size(), 1);
        QVERIFY(find(u"replyField"_s).isEmpty()); // closed until asked for
        QVERIFY(!m_ctl->keyboard());
        const auto open = find(u"replyOpen"_s);
        QCOMPARE(open.size(), 1);
        click(open.first());
        QTRY_COMPARE(find(u"replyField"_s).size(), 1);
        QVERIFY(m_ctl->keyboard());
        QSignalSpy rep(m_model, &ToastModel::replyRequested);
        QTest::sendKeyEvent(QTest::Click, m_view, Qt::Key_unknown, u"1pm works"_s, Qt::NoModifier);
        QTest::keyClick(m_view, Qt::Key_Return);
        QTRY_COMPARE(rep.size(), 1);
        QCOMPARE(rep[0][1].toString(), u"1pm works"_s);
        QTRY_VERIFY(!m_ctl->keyboard());
    }

    void the_pointer_over_a_toast_stops_its_clock()
    {
        QVERIFY(m_settings->set(u"timeout"_s, 2));
        m_model->add(mk(u"fd:4"_s, u"A"_s, u"hover me"_s));
        QTRY_COMPARE(find(u"toast"_s).size(), 1);
        QQuickItem *t = find(u"toast"_s).first();
        const QPointF c = t->mapToScene(QPointF(t->width() / 2, t->height() / 2));
        QTest::mouseMove(m_view, c.toPoint());
        QTRY_VERIFY(t->property("hovered").toBool());
        m_now += 60000;
        m_model->tick(m_now);
        QCOMPARE(m_model->rowCount(), 1);
        QTest::mouseMove(m_view, QPoint(2, 890));
        QVERIFY(m_settings->set(u"timeout"_s, 6));
    }

    void escape_dismisses_and_a_close_button_is_there()
    {
        Toast t = mk(u"fd:5"_s, u"Power"_s, u"Battery 3%"_s);
        t.urgency = u"critical"_s;
        m_model->add(t);
        QTRY_COMPARE(find(u"toast"_s).size(), 1);
        QQuickItem *toast = find(u"toast"_s).first();
        QCOMPARE(find(u"toastClose"_s).size(), 1); // a critical toast always shows how to close it
        QSignalSpy gone(m_model, &ToastModel::dismissRequested);
        toast->forceActiveFocus();
        QTest::keyClick(m_view, Qt::Key_Escape);
        QTRY_COMPARE(gone.size(), 1);
        QCOMPARE(gone[0][1].toInt(), 2);
    }

    void stacked_toasts_say_how_many_and_the_overflow_opens_the_history()
    {
        QVERIFY(m_settings->set(u"maxVisible"_s, 1));
        m_model->add(mk(u"fd:6"_s, u"Chat"_s, u"one"_s));
        m_model->add(mk(u"fd:7"_s, u"Chat"_s, u"two"_s));
        m_model->add(mk(u"fd:8"_s, u"Mail"_s, u"three"_s));
        QTRY_COMPARE(find(u"toast"_s).size(), 1);
        QCOMPARE(find(u"overflow"_s).size(), 1);
        click(find(u"overflow"_s).first());
        QTRY_COMPARE(m_launched, QStringList{u"taos-notifications"_s});
        m_model->dismiss(u"fd:8"_s);
        QTRY_COMPARE(find(u"stackBadge"_s).size(), 1); // the Chat row stands for two
        QVERIFY(m_settings->set(u"maxVisible"_s, 4));
    }

    // A new toast from the same app must not replace the one a person is typing a reply in and lose the text: the
    // open state lives on the model (not only the typed text), and the grouping keeps that card on screen with its
    // field and its text.
    void a_new_toast_of_the_same_app_keeps_the_open_reply_and_its_text()
    {
        Toast a = mk(u"fd:9"_s, u"Chat"_s, u"Ana: lunch?"_s);
        a.inlineReply = true;
        m_model->add(a);
        QTRY_COMPARE(find(u"toast"_s).size(), 1);
        click(find(u"replyOpen"_s).first());
        QTRY_COMPARE(find(u"replyField"_s).size(), 1);
        QTest::sendKeyEvent(QTest::Click, m_view, Qt::Key_unknown, u"1pm works"_s, Qt::NoModifier);
        Toast b = mk(u"fd:10"_s, u"Chat"_s, u"Ana: later?"_s);
        b.inlineReply = true;
        m_model->add(b);
        QTRY_COMPARE(find(u"toast"_s).size(), 1);          // still one row for the app
        const auto fields = find(u"replyField"_s);
        QCOMPARE(fields.size(), 1);                        // the open field is still there ...
        QQuickItem *input = nullptr;                      // ... still holding the typed text
        std::function<void(QQuickItem *)> walk = [&](QQuickItem *i) {
            if (i->objectName() == u"replyText"_s)
                input = i;
            for (QQuickItem *c : i->childItems())
                walk(c);
        };
        walk(fields.first());
        QVERIFY2(input, "the reply field has a text input");
        QCOMPARE(input->property("text").toString(), u"1pm works"_s);
        m_model->dismiss(u"fd:9"_s);
        m_model->dismiss(u"fd:10"_s);
    }

    // Dismiss and Send work through accessibility tools: both buttons expose the standard press action, which an
    // assistive technology can trigger.
    void dismiss_and_send_work_through_accessibility_tools()
    {
        Toast t = mk(u"fd:11"_s, u"Chat"_s, u"Ana: lunch?"_s);
        t.inlineReply = true;
        m_model->add(t);
        QTRY_COMPARE(find(u"toast"_s).size(), 1);
        click(find(u"replyOpen"_s).first());
        QTRY_COMPARE(find(u"replyField"_s).size(), 1);
        QTest::sendKeyEvent(QTest::Click, m_view, Qt::Key_unknown, u"1pm works"_s, Qt::NoModifier);

        QSignalSpy rep(m_model, &ToastModel::replyRequested);
        QSignalSpy gone(m_model, &ToastModel::dismissRequested);
        // Send, through the accessibility action interface
        QQuickItem *send = nullptr;
        {
            std::function<void(QQuickItem *)> walk = [&](QQuickItem *i) {
                if (i->objectName() == u"replySend"_s)
                    send = i;
                for (QQuickItem *c : i->childItems())
                    walk(c);
            };
            walk(m_view->rootObject());
        }
        QVERIFY2(send, "the send button is there");
        auto *iface = QAccessible::queryAccessibleInterface(send);
        QVERIFY2(iface && iface->isValid(), "the send button has an accessible interface");
        auto *act = iface->actionInterface();
        QVERIFY2(act, "the send button offers an accessibility action");
        QVERIFY(act->actionNames().contains(u"Press"_s));
        act->doAction(u"Press"_s);
        QTRY_COMPARE(rep.size(), 1);
        QCOMPARE(rep[0][1].toString(), u"1pm works"_s);

        // Dismiss, through the accessibility action interface
        QQuickItem *close = nullptr;
        {
            std::function<void(QQuickItem *)> walk = [&](QQuickItem *i) {
                if (i->objectName() == u"toastClose"_s)
                    close = i;
                for (QQuickItem *c : i->childItems())
                    walk(c);
            };
            walk(m_view->rootObject());
        }
        QVERIFY2(close, "the dismiss button is there");
        auto *ciface = QAccessible::queryAccessibleInterface(close);
        QVERIFY2(ciface && ciface->isValid(), "the dismiss button has an accessible interface");
        auto *cact = ciface->actionInterface();
        QVERIFY2(cact, "the dismiss button offers an accessibility action");
        QVERIFY(cact->actionNames().contains(u"Press"_s));
        cact->doAction(u"Press"_s);
        QTRY_COMPARE(gone.size(), 1);
        QCOMPARE(gone[0][1].toInt(), 2);
    }

    // The keyboard way (`taos-toasts focus`): the surface takes the keyboard and the newest card gets it, so Tab,
    // Enter and Escape work from there. With no toast there is nothing to focus and the keyboard is not taken.
    void the_focus_way_takes_the_keyboard_and_the_newest_card()
    {
        m_ctl->requestFocus(); // nothing to focus yet
        QVERIFY(!m_ctl->keyboard());
        m_model->add(mk(u"fd:12"_s, u"Mail"_s, u"first"_s));
        m_model->add(mk(u"fd:13"_s, u"Chat"_s, u"second"_s)); // the newest
        QTRY_COMPARE(find(u"toast"_s).size(), 2);
        m_ctl->requestFocus();
        QVERIFY(m_ctl->keyboard()); // the surface asked for the keyboard
        QQuickItem *focused = nullptr;
        {
            std::function<void(QQuickItem *)> walk = [&](QQuickItem *i) {
                if (i->property("activeFocus").toBool())
                    focused = i;
                for (QQuickItem *c : i->childItems())
                    walk(c);
            };
            walk(m_view->rootObject());
        }
        QVERIFY2(focused, "a card holds the focus");
        QCOMPARE(focused->property("key").toString(), u"fd:13"_s); // the newest card
        m_model->dismiss(u"fd:12"_s);
        m_model->dismiss(u"fd:13"_s);
    }
};

QTEST_MAIN(TestToastQml)
#include "test_toastqml.moc"
