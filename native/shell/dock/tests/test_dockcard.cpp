// SPDX-License-Identifier: AGPL-3.0-or-later
// The open pill card inside the real dock surfaces (DockManager + Dock.qml): the keyboard, closing on a click
// elsewhere without eating it, and Copy of a login code.
#include <QGuiApplication>
#include <QQmlEngine>
#include <QQuickItem>
#include <QQuickView>
#include <QTemporaryDir>
#include <QtQml>
#include <QtTest>

#include <LayerShellQt/Window>

#include <memory>

#include "dockcontroller.h"
#include "dockmanager.h"
#include "fakebus.h"
#include "fakeplayer.h"
#include "iconprovider.h"
#include "mprissource.h"
#include "pillclient.h"
#include "pillservice.h"
#include "pillstore.h"
#include "pilltimer.h"
#include "theme.h"
#include "thememanager.h"

using namespace Qt::StringLiterals;
using namespace Taos::Pilld;
using Keys = LayerShellQt::Window::KeyboardInteractivity;

namespace {
class StubNet : public QObject {
    Q_OBJECT
    Q_PROPERTY(QString kind READ kind CONSTANT)
    Q_PROPERTY(int strength READ strength CONSTANT)
public:
    QString kind() const { return u"wired"_s; }
    int strength() const { return 100; }
};
class StubAudio : public QObject {
    Q_OBJECT
    Q_PROPERTY(bool hasOutput READ hasOutput CONSTANT)
    Q_PROPERTY(bool muted READ muted CONSTANT)
    Q_PROPERTY(int percent READ percent CONSTANT)
    Q_PROPERTY(qreal level READ level CONSTANT)
public:
    bool hasOutput() const { return true; }
    bool muted() const { return false; }
    int percent() const { return 63; }
    qreal level() const { return 0.63; }
};
class StubBt : public QObject {
    Q_OBJECT
    Q_PROPERTY(bool available READ available CONSTANT)
    Q_PROPERTY(bool powered READ powered CONSTANT)
public:
    bool available() const { return true; }
    bool powered() const { return true; }
};
QQuickItem *find(QQuickItem *root, const QString &name) {
    if (!root) return nullptr;
    if (root->objectName() == name && root->isVisible()) return root;
    for (QQuickItem *c : root->childItems())
        if (QQuickItem *f = find(c, name)) return f;
    return nullptr;
}
QString focusedKey(QQuickItem *root) {
    if (!root || !root->isVisible()) return {};
    if (root->property("focusedByKeys").toBool()) return root->objectName();
    for (QQuickItem *c : root->childItems())
        if (const QString f = focusedKey(c); !f.isEmpty()) return f;
    return {};
}
// Everything a person or a screen reader could read off the surface.
QStringList words(QQuickItem *root) {
    QStringList out{root->property("text").toString()};
    out << QQmlProperty::read(root, u"Accessible.name"_s, qmlContext(root)).toString()
        << QQmlProperty::read(root, u"Accessible.description"_s, qmlContext(root)).toString();
    for (QQuickItem *c : root->childItems()) out << words(c);
    return out;
}
}  // namespace

class DockCardTest : public QObject {
    Q_OBJECT
    QTemporaryDir m_tmp;
    PrivateBus m_bus;
    Theme m_theme;
    std::unique_ptr<ThemeManager> m_themes;
    std::unique_ptr<DockController> m_dock;
    std::unique_ptr<PillClient> m_pill;
    std::unique_ptr<QQmlEngine> m_engine;
    std::unique_ptr<DockManager> m_mgr;
    std::unique_ptr<PillStore> m_store;
    std::unique_ptr<MprisSource> m_mpris;
    std::unique_ptr<PillTimer> m_timer;
    std::unique_ptr<PillService> m_service;
    StubNet m_net;
    StubAudio m_audio;
    StubBt m_bt;
    QQuickView *m_view = nullptr;
    QWindow m_other;  // another application's window, or the desktop

    QString log() const {
        QFile f(m_tmp.path() + u"/engine.log"_s);
        return f.open(QIODevice::ReadOnly) ? QString::fromUtf8(f.readAll()) : QString();
    }
    int interactivity() const { return int(LayerShellQt::Window::get(m_view)->keyboardInteractivity()); }
    QQuickItem *item(const QString &name) const { return find(m_view->rootObject(), name); }
    QPoint centre(QQuickItem *i) const { return i->mapToScene(QPointF(i->width() / 2, i->height() / 2)).toPoint(); }
    void click(const QString &name) {
        QQuickItem *i = item(name);
        QVERIFY2(i, qPrintable(name));
        QTest::mouseClick(m_view, Qt::LeftButton, {}, centre(i));
    }
    void key(int k) {
        QKeyEvent press(QEvent::KeyPress, k, Qt::NoModifier);
        QCoreApplication::sendEvent(m_view, &press);
        QTest::qWait(30);
    }
    // What KWin does when a layer surface starts to accept the keyboard, and when a person clicks elsewhere.
    void focusDock() {
        m_view->requestActivate();
        QTRY_VERIFY(QGuiApplication::focusWindow() == m_view);
        // Once the dock has the keyboard the engine lists no window as focused.
        QFile away(m_tmp.path() + u"/away"_s);
        QVERIFY(away.open(QIODevice::WriteOnly));
        m_dock->engine()->refresh();
        QTRY_VERIFY(!m_dock->model()->windows().value(0).focused);
    }
    void focusElsewhere() {
        m_other.requestActivate();
        QTRY_VERIFY(QGuiApplication::focusWindow() == &m_other);
    }
    void openCard() {
        focusElsewhere();
        QFile::remove(m_tmp.path() + u"/away"_s);
        m_dock->engine()->refresh();
        QTRY_VERIFY(m_dock->model()->windows().value(0).focused);
        m_pill->setOpen(true);
        QTRY_VERIFY(item(u"pillTimerRow"_s));
        QTest::qWait(30);
    }

private slots:
    void initTestCase() {
        QVERIFY(m_tmp.isValid());
        QVERIFY2(m_bus.start(), "dbus-daemon");
        QFile script(m_tmp.path() + u"/window"_s);
        QVERIFY(script.open(QIODevice::WriteOnly));
        script.write(QStringLiteral(
            "#!/bin/sh\ncase \"$1\" in\n"
            "list) f=true; [ -e '%1/away' ] && f=false; echo '[{\"id\":7,\"app_id\":\"foot\",\"title\":\"notes\",\"focused\":'$f'}]' ;;\n"
            "spaces) echo '[]' ;;\nsubscribe) exec sleep 60 ;;\n*) echo \"$@\" >> '%1/engine.log' ;;\nesac\n")
                         .arg(m_tmp.path()).toUtf8());
        script.setPermissions(QFile::ReadOwner | QFile::WriteOwner | QFile::ExeOwner);
        script.close();

        ThemeManager::Options to;
        to.watch = false;
        to.transitionMs = 0;
        to.reduceMotion = true;
        to.appearancePath = m_tmp.path() + u"/appearance.json"_s;
        m_themes = std::make_unique<ThemeManager>(&m_theme, to);
        QVERIFY(m_themes->start());

        DockController::Options o;
        o.configPath = m_tmp.path() + u"/dock.json"_s;
        o.modePath = m_tmp.path() + u"/desktop.json"_s;
        o.appDirs = {QStringLiteral(TAOS_DOCK_FIXTURES "/applications")};
        o.watch = false;
        o.engine = u"cli"_s;
        o.cliProgram = script.fileName();
        m_dock = std::make_unique<DockController>(o);
        m_dock->setOutputSize(QSize(1920, 1080));
        m_dock->setThemeStyle(u"pills"_s, false);
        m_dock->start();
        QTRY_VERIFY(!m_dock->model()->windows().isEmpty());

        m_store = std::make_unique<PillStore>();
        m_store->setLocked(false);
        m_mpris = std::make_unique<MprisSource>(m_store.get());
        m_mpris->start(m_bus.connect(u"src"_s));
        m_timer = std::make_unique<PillTimer>(m_store.get(), QString());
        m_service = std::make_unique<PillService>(m_store.get());
        m_service->setSources(m_mpris.get(), m_timer.get());
        m_service->setTrustedDirs({QCoreApplication::applicationDirPath()});
        QVERIFY(m_service->attach(m_bus.connect(u"srv"_s)));
        m_pill = std::make_unique<PillClient>(m_bus.connect(u"cli"_s));
        m_pill->start();
        QTRY_VERIFY(m_pill->connected() && !m_pill->locked());
        m_dock->attachPill(m_pill.get());

        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Theme", &m_theme);
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Dock", m_dock.get());
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "DockSettings", m_dock->settings());
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Pill", m_pill.get());
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Network", &m_net);
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Audio", &m_audio);
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Bluetooth", &m_bt);
        m_engine = std::make_unique<QQmlEngine>();
        m_engine->addImageProvider(u"dockicon"_s, new DockIconProvider(&m_theme));
        m_mgr = std::make_unique<DockManager>(m_dock.get(), m_engine.get(), &m_theme, m_pill.get());
        m_mgr->setPresenceBus(m_bus.connect(u"presence"_s));
        m_mgr->start();
        QTRY_VERIFY([this] {
            for (QWindow *w : QGuiApplication::topLevelWindows())
                if (auto *v = qobject_cast<QQuickView *>(w); v && v->source().fileName() == u"Dock.qml"_s) m_view = v;
            return m_view != nullptr;
        }());
        m_other.setGeometry(0, 0, 100, 100);
        m_other.show();
        QTest::qWait(50);
    }

    void the_seek_bar_is_a_keyboard_stop() {
        std::unique_ptr<FakePlayer> p(FakePlayer::full(m_bus.address(), u"keys"_s));
        p->status = u"Paused"_s;  // the position stands still
        QVERIFY(p->appear());
        QTRY_COMPARE(m_pill->media().value(u"title"_s).toString(), u"Low Tide"_s);
        QTRY_VERIFY(item(u"dock-item:system:pill"_s));
        m_dock->grabKeyboard();
        focusDock();
        m_view->rootObject()->setProperty("focusIndex", m_dock->model()->rowForKey(u"system:pill"_s));
        key(Qt::Key_Return);
        QTRY_COMPARE(focusedKey(m_view->rootObject()), u"pillMediaPrevious"_s);  // opens where it did before
        key(Qt::Key_Right);
        QCOMPARE(focusedKey(m_view->rootObject()), u"pillMediaPlayPause"_s);
        key(Qt::Key_Right);
        QCOMPARE(focusedKey(m_view->rootObject()), u"pillMediaNext"_s);
        p->title = u"Low Tide (live)"_s;  // news from the player leaves the keyboard where it is
        p->changed();
        QTRY_COMPARE(m_pill->media().value(u"title"_s).toString(), u"Low Tide (live)"_s);
        QTest::qWait(30);
        QCOMPARE(focusedKey(m_view->rootObject()), u"pillMediaNext"_s);
        key(Qt::Key_Left);
        key(Qt::Key_Left);
        QCOMPARE(focusedKey(m_view->rootObject()), u"pillMediaPrevious"_s);
        key(Qt::Key_Left);
        QCOMPARE(focusedKey(m_view->rootObject()), u"pillMediaSeek"_s);
        key(Qt::Key_Return);
        QTest::qWait(60);
        QVERIFY(p->calls.isEmpty());  // Enter does nothing on the bar
        key(Qt::Key_Right);
        QTRY_COMPARE(p->calls, QStringList{u"SetPosition 88000000"_s});
        QTRY_COMPARE(m_pill->media().value(u"positionMs"_s).toInt(), 88000);
        key(Qt::Key_Left);
        QTRY_COMPARE(p->calls.value(1), u"SetPosition 78000000"_s);
        QTRY_COMPARE(m_pill->media().value(u"positionMs"_s).toInt(), 78000);
        key(Qt::Key_Right);
        QTRY_COMPARE(m_pill->media().value(u"positionMs"_s).toInt(), 88000);
        key(Qt::Key_Home);
        QTRY_COMPARE(p->calls.value(3), u"SetPosition 0"_s);
        QTRY_COMPARE(m_pill->media().value(u"positionMs"_s).toInt(), 0);
        QCOMPARE(focusedKey(m_view->rootObject()), u"pillMediaSeek"_s);
        key(Qt::Key_Tab);  // and on to the next control
        QCOMPARE(focusedKey(m_view->rootObject()), u"pillMediaPrevious"_s);
        key(Qt::Key_Left);
        QCOMPARE(focusedKey(m_view->rootObject()), u"pillMediaSeek"_s);
        key(Qt::Key_Down);
        QCOMPARE(focusedKey(m_view->rootObject()), u"pillMediaPrevious"_s);
        key(Qt::Key_Left);
        key(Qt::Key_Backtab);  // out of the card, to the island before
        QVERIFY(m_view->rootObject()->property("focusIndex").toInt() != m_dock->model()->rowForKey(u"system:pill"_s));
        key(Qt::Key_Tab);
        // A player that cannot seek has no such stop.
        p->canSeek = false;
        p->changed();
        QTRY_VERIFY(!item(u"pillMediaSeek"_s));
        QTest::qWait(60);
        key(Qt::Key_Left);
        key(Qt::Key_Left);
        key(Qt::Key_Left);
        QVERIFY(focusedKey(m_view->rootObject()) != u"pillMediaSeek"_s);
        m_pill->setOpen(false);
        m_dock->releaseKeyboard();
    }

    void a_click_elsewhere_closes_the_card_and_is_not_eaten() {
        QCOMPARE(interactivity(), int(LayerShellQt::Window::KeyboardInteractivityNone));
        const int windows = QGuiApplication::topLevelWindows().size();
        openCard();
        // No catcher surface over the screen: the card only asks to be able to hold the keyboard.
        QCOMPARE(QGuiApplication::topLevelWindows().size(), windows);
        QCOMPARE(interactivity(), int(LayerShellQt::Window::KeyboardInteractivityOnDemand));
        const Layout &l = m_dock->layout();
        QVERIFY(!l.inputRegion().contains(QPoint(l.strip.center().x(), 2)));  // above the other islands: the window's
        focusDock();

        // A click inside keeps it.
        QQuickItem *inside = item(u"pillCardTitle"_s) ? item(u"pillCardTitle"_s) : item(u"pillTimerRow"_s);
        QVERIFY(inside);
        QTest::mouseClick(m_view, Qt::LeftButton, {}, centre(inside));
        QTest::qWait(60);
        QVERIFY(m_pill->cardShown());

        // A window or the desktop takes the keyboard when clicked: the card closes, nothing is taken back.
        QFile::remove(m_tmp.path() + u"/engine.log"_s);
        focusElsewhere();
        QTRY_VERIFY(!m_pill->cardShown());
        QCOMPARE(interactivity(), int(LayerShellQt::Window::KeyboardInteractivityNone));
        QTest::qWait(150);
        QVERIFY2(!log().contains(u"focus"_s), qPrintable(log()));

        // Another island: the card closes and the click still reaches the island.
        openCard();
        focusDock();
        QSignalSpy quick(m_dock.get(), &DockController::quickSettingsRequested);
        QQuickItem *status = item(u"dock-item:system:status"_s);
        QVERIFY(status);
        QTest::mouseClick(m_view, Qt::LeftButton, {}, centre(status));
        QTRY_VERIFY(!m_pill->cardShown());
        QTRY_COMPARE(quick.size(), 1);
        m_dock->closeMenu();

        // Closed by its own arrow: the window that had the keyboard gets it back.
        openCard();
        focusDock();
        QFile::remove(m_tmp.path() + u"/engine.log"_s);
        click(u"pillCardClose"_s);
        QTRY_VERIFY(!m_pill->cardShown());
        QTRY_VERIFY2(log().contains(u"focus 7"_s), qPrintable(log()));
        QCOMPARE(interactivity(), int(LayerShellQt::Window::KeyboardInteractivityNone));
    }

    // Opened with the mouse, the dock holds the keyboard though nobody asked it to drive the dock with it.
    void keys_on_a_mouse_opened_card_only_close_it() {
        openCard();
        focusDock();
        QFile::remove(m_tmp.path() + u"/engine.log"_s);
        QSignalSpy quick(m_dock.get(), &DockController::quickSettingsRequested);
        QSignalSpy menu(m_dock.get(), &DockController::menuRequested);
        for (const int k : {Qt::Key_Right, Qt::Key_Right, Qt::Key_Return, Qt::Key_End, Qt::Key_Space, Qt::Key_Menu, Qt::Key_A})
            key(k);
        QTest::qWait(150);
        QCOMPARE(m_view->rootObject()->property("focusIndex").toInt(), -1);
        QVERIFY(m_pill->cardShown());
        QCOMPARE(quick.size() + menu.size(), 0);
        QVERIFY2(log().isEmpty(), qPrintable(log()));
        key(Qt::Key_Escape);
        QTRY_VERIFY(!m_pill->cardShown());
        QTRY_VERIFY(log().contains(u"focus 7"_s));
    }

    // "Could not copy" belongs to the code it happened to.
    void a_failed_copy_does_not_label_the_next_code() {
        focusElsewhere();
        auto label = [this] {
            QQuickItem *l = item(u"pillCodeLabel"_s);
            return l ? l->property("text").toString() : QString();
        };
        m_store->ingestNotification(5, u"Messages"_s, u"Sign in"_s, u"Your login code is 135790"_s, {}, false);
        QTRY_VERIFY(item(u"pillCodeCopy"_s));
        QTest::qWait(30);
        const QString first = m_pill->itemId();
        click(u"pillCodeCopy"_s);
        QTRY_COMPARE_WITH_TIMEOUT(label(), u"Could not copy"_s, 3000);
        m_store->closeNotification(5);
        m_store->ingestNotification(6, u"Bank"_s, u"Sign in"_s, u"Your login code is 246801"_s, {}, false);
        QTRY_VERIFY(!m_pill->itemId().isEmpty() && m_pill->itemId() != first && item(u"pillCodeCopy"_s));
        QCOMPARE(label(), u"Code from Bank"_s);
        click(u"pillCodeCopy"_s);
        QTRY_COMPARE_WITH_TIMEOUT(label(), u"Could not copy"_s, 3000);
        m_store->setLocked(true);
        QTRY_VERIFY(m_pill->locked() && !m_pill->copyFailed());
        m_store->setLocked(false);
        QTRY_VERIFY(!m_pill->locked());
    }

    void copy_puts_the_code_on_the_clipboard_once_and_then_consumes_it() {
        const QString code = u"482913"_s;
        focusElsewhere();
        m_store->ingestNotification(1, u"Messages"_s, u"Sign in"_s, u"Your login code is "_s + code, {}, false);
        QTRY_VERIFY(item(u"pillCodeCopy"_s));
        QTest::qWait(30);
        const QString codeId = m_pill->itemId();
        auto shown = [this] { return words(m_view->rootObject()).join(u'|'); };
        QVERIFY2(shown().contains(u"Copy login code"_s), qPrintable(shown()));  // words() does read accessible names
        QVERIFY(!shown().contains(code));
        QVERIFY2(!m_store->toJson().contains(code), qPrintable(m_store->toJson()));

        // The real clipboard here never reports ownership (offscreen): nothing is consumed and the pill says so.
        click(u"pillCodeCopy"_s);
        QTRY_VERIFY_WITH_TIMEOUT(shown().contains(u"Could not copy"_s), 3000);
        QCOMPARE(m_store->item(codeId).code, code);
        QVERIFY(!shown().contains(code));

        int copies = 0;
        bool accept = false;
        QString clip;
        m_pill->setClipboard([&](const QString &text) { ++copies; if (accept) clip = text; },
                             [&] { return accept; });
        click(u"pillCodeCopy"_s);
        QTRY_COMPARE(copies, 1);
        QTRY_VERIFY_WITH_TIMEOUT(shown().contains(u"Could not copy"_s), 3000);
        QVERIFY(clip.isEmpty());
        QCOMPARE(m_store->item(codeId).code, code);

        copies = 0;
        accept = true;
        click(u"pillCodeCopy"_s);
        click(u"pillCodeCopy"_s);  // an impatient second press
        QTRY_VERIFY_WITH_TIMEOUT(m_store->item(codeId).id.isEmpty(), 3000);
        QCOMPARE(copies, 1);
        QCOMPARE(clip, code);
        QVERIFY(!shown().contains(code));
        // The keyboard stays with the window the code is going to be pasted into.
        QCOMPARE(interactivity(), int(LayerShellQt::Window::KeyboardInteractivityNone));
        m_pill->setClipboard({}, {});
    }

    void cleanupTestCase() {
        m_view->hide();  // destroying a surface that is still shown crashes here, offscreen
        QTest::qWait(100);
        m_mgr.reset();
        m_engine.reset();
    }
};

// A desktop-sized screen: the offscreen default (800 px) has no room for the open card.
int main(int argc, char **argv) {
    QTemporaryDir dir;
    QFile f(dir.filePath(u"screen.json"_s));
    if (!f.open(QIODevice::WriteOnly)) return 1;
    f.write(R"({"screens":[{"name":"test","x":0,"y":0,"width":1920,"height":1080,"logicalDpi":96,"dpr":1}]})");
    f.close();
    qputenv("QT_QPA_PLATFORM", "offscreen:configfile=" + f.fileName().toLocal8Bit());
    QGuiApplication app(argc, argv);
    DockCardTest test;
    return QTest::qExec(&test, argc, argv);
}
#include "test_dockcard.moc"
