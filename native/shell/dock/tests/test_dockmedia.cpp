// SPDX-License-Identifier: AGPL-3.0-or-later
// The pill's music and timer face against the real taos-pilld service, a scripted player and a private bus.
#include <QGuiApplication>
#include <QQmlEngine>
#include <QQuickItem>
#include <QQuickView>
#include <QSignalSpy>
#include <QTemporaryDir>
#include <QtQml>
#include <QtTest>

#include <memory>

#include "fakebus.h"
#include "dockcontroller.h"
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

namespace {
class StubDock : public QObject {
    Q_OBJECT
    Q_PROPERTY(int iconRevision READ iconRevision CONSTANT)
public:
    int iconRevision() const { return 0; }
};
QQuickItem *find(QQuickItem *root, const QString &name) {
    if (!root) return nullptr;
    if (root->objectName() == name) return root;
    for (QQuickItem *c : root->childItems())
        if (QQuickItem *f = find(c, name)) return f;
    return nullptr;
}
}  // namespace

class DockMediaTest : public QObject {
    Q_OBJECT
    QTemporaryDir m_tmp;
    PrivateBus m_bus;
    Theme m_theme;
    StubDock m_dock;
    int m_n = 0;
    // Registered singletons belong to one engine, so both tests share the engine and the face's client; each
    // brings its own taos-pilld, which the client finds by itself as it does after a restart.
    std::unique_ptr<PillClient> m_client;
    std::unique_ptr<QQmlEngine> m_engine;

    ThemeManager::Options themeOptions(bool reduce) {
        ThemeManager::Options o;
        o.watch = false;
        o.transitionMs = 0;
        o.reduceMotion = reduce;
        o.appearancePath = m_tmp.path() + u"/appearance.json"_s;
        return o;
    }

    // One pilld (store, sources, service) with a face showing its pill, sized like the dock's island.
    struct Rig {
        PillStore store;
        MprisSource mpris{&store};
        PillTimer timer{&store, QString()};
        PillService service{&store};
        PillClient *client = nullptr;
        std::unique_ptr<QQuickView> view;
        QQuickItem *item(const QString &name) const { return find(view->rootObject(), name); }
        QStringList buses;
        ~Rig() {  // the next rig takes the service name over
            view.reset();
            for (const QString &b : std::as_const(buses)) QDBusConnection::disconnectFromBus(b);
        }
        bool shows(const QString &name) const {
            QQuickItem *i = item(name);
            return i && i->isVisible();
        }
        void click(const QString &name) {
            QQuickItem *i = item(name);
            QVERIFY2(i, qPrintable(name));
            QTest::mouseClick(view.get(), Qt::LeftButton, {},
                              i->mapToScene(QPointF(i->width() / 2, i->height() / 2)).toPoint());
        }
    };

    std::unique_ptr<Rig> rig() {
        auto r = std::make_unique<Rig>();
        const QString n = QString::number(++m_n);
        r->store.setLocked(false);
        r->buses = {u"src"_s + n, u"srv"_s + n};
        r->mpris.start(m_bus.connect(u"src"_s + n));
        r->service.setSources(&r->mpris, &r->timer);
        r->service.setTrustedDirs({QCoreApplication::applicationDirPath()});
        r->service.attach(m_bus.connect(u"srv"_s + n));
        r->client = m_client.get();
        r->view = std::make_unique<QQuickView>(m_engine.get(), nullptr);
        r->view->setResizeMode(QQuickView::SizeRootObjectToView);
        r->view->resize(440, 200);
        r->view->setSource(QUrl::fromLocalFile(QStringLiteral(TAOS_DOCK_QML_DIR "/PillFace.qml")));
        r->view->show();
        return r;
    }

    static int frames(QQuickView *v, int ms) {
        QSignalSpy spy(v, &QQuickWindow::frameSwapped);
        QTest::qWait(ms);
        return spy.count();
    }

private slots:
    void initTestCase() {
        QVERIFY(m_tmp.isValid());
        QVERIFY2(m_bus.start(), "dbus-daemon");
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Theme", &m_theme);
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Dock", &m_dock);
        m_client = std::make_unique<PillClient>(m_bus.connect(u"cli"_s));
        m_client->start();
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Pill", m_client.get());
        m_engine = std::make_unique<QQmlEngine>();
        m_engine->addImageProvider(u"dockicon"_s, new DockIconProvider(&m_theme));
    }

    void a_control_the_player_lacks_is_hidden() {
        ThemeManager themes(&m_theme, themeOptions(true));
        QVERIFY(themes.start());
        auto r = rig();
        QTRY_VERIFY_WITH_TIMEOUT(r->client->connected(), 3000);
        std::unique_ptr<FakePlayer> p(FakePlayer::lacking(m_bus.address(), u"lack"_s));
        QVERIFY(p->appear());
        QTRY_VERIFY_WITH_TIMEOUT(r->shows(u"pillMediaRow"_s), 3000);
        QCOMPARE(r->item(u"pillMediaTitle"_s)->property("text").toString(), u"Night Radio"_s);
        QCOMPARE(r->item(u"pillMediaTitle"_s)->property("textFormat").toInt(), int(Qt::PlainText));
        r->click(u"pillMediaRow"_s);
        QTRY_VERIFY_WITH_TIMEOUT(r->shows(u"pillMediaCard"_s), 3000);
        QVERIFY(r->shows(u"pillMediaPlayPause"_s));
        QVERIFY(!r->shows(u"pillMediaNext"_s));
        QVERIFY(!r->shows(u"pillMediaPrevious"_s));
        QVERIFY(!r->shows(u"pillMediaSeek"_s));
        r->click(u"pillMediaPlayPause"_s);
        QTRY_COMPARE_WITH_TIMEOUT(p->calls, QStringList{u"PlayPause"_s}, 3000);

        // A player with everything, playing, takes the front and gets every control.
        std::unique_ptr<FakePlayer> f(FakePlayer::full(m_bus.address(), u"full"_s));
        QVERIFY(f->appear());
        QTRY_VERIFY_WITH_TIMEOUT(r->shows(u"pillMediaNext"_s), 3000);
        QVERIFY(r->shows(u"pillMediaPrevious"_s));
        QVERIFY(r->shows(u"pillMediaSeek"_s));
        r->click(u"pillMediaNext"_s);
        r->click(u"pillMediaPrevious"_s);
        r->click(u"pillMediaSeek"_s);  // the middle of the bar
        QTRY_COMPARE_WITH_TIMEOUT(f->calls.size(), 3, 3000);
        QCOMPARE(f->calls.mid(0, 2), (QStringList{u"Next"_s, u"Previous"_s}));
        QVERIFY2(f->calls.at(2).startsWith(u"SetPosition 1"_s), qPrintable(f->calls.at(2)));

        // Timer row: start from the picture's buttons, pause, cancel.
        r->click(u"pillTimer5"_s);
        QTRY_VERIFY_WITH_TIMEOUT(r->shows(u"pillTimerPause"_s), 3000);
        r->click(u"pillTimerCancel"_s);
        QTRY_VERIFY_WITH_TIMEOUT(r->shows(u"pillTimer5"_s), 3000);

        // Locked: no words about the player, the controls it offers stay.
        r->store.setLocked(true);
        QTRY_VERIFY_WITH_TIMEOUT(r->shows(u"pillLockedRow"_s), 3000);
        QVERIFY(!r->shows(u"pillMediaRow"_s));
        QVERIFY(!r->shows(u"pillMediaCard"_s));
        QVERIFY(r->client->title().isEmpty());
        QVERIFY(r->shows(u"pillMediaPlayPause"_s) && r->shows(u"pillMediaNext"_s));
        QTest::qWait(60);  // the row is laid out a frame after it appears (missed once with two jobs running)
        f->calls.clear();
        r->click(u"pillMediaPlayPause"_s);
        QTRY_COMPARE_WITH_TIMEOUT(f->calls, QStringList{u"PlayPause"_s}, 3000);
    }

    // An https cover is never fetched: the player's own icon stands in.
    void an_https_cover_shows_the_players_icon() {
        ThemeManager themes(&m_theme, themeOptions(true));
        QVERIFY(themes.start());
        auto r = rig();
        QTRY_VERIFY_WITH_TIMEOUT(r->client->connected() && !r->client->locked(), 3000);
        std::unique_ptr<FakePlayer> p(FakePlayer::full(m_bus.address(), u"web"_s));
        p->artUrl = u"https://example.invalid/cover.jpg"_s;
        p->desktopEntry = u"chromium"_s;
        QVERIFY(p->appear());
        QTRY_VERIFY_WITH_TIMEOUT(r->shows(u"pillCoverIcon"_s), 3000);
        QVERIFY(!r->shows(u"pillCoverImage"_s));
        QVERIFY(r->client->media().value(u"artUrl"_s).toString().isEmpty());
        QCOMPARE(r->client->media().value(u"icon"_s).toString(), u"chromium"_s);
    }

    // The clickable area of the dock reaches the top of the open card, with and without music.
    void the_open_card_is_clickable_to_its_top() {
        DockController::Options o;
        o.configPath = m_tmp.path() + u"/dock.json"_s;
        o.modePath = m_tmp.path() + u"/desktop.json"_s;
        o.watch = false;
        o.engine = u"sway"_s;
        o.swaySocket = m_tmp.path() + u"/none"_s;
        DockController dock(o);
        dock.setOutputSize(QSize(1920, 1080));
        dock.setThemeStyle(u"pills"_s, false);
        PillClient pill(QDBusConnection(u"none"_s));
        dock.attachPill(&pill);
        const QString media = u"[{\"id\":\"player:1\",\"kind\":\"media\",\"title\":\"T\"}]"_s;
        for (const auto &[json, height] : {std::pair{media, 188}, std::pair{u"[]"_s, 68}}) {
            pill.applyItemsJson(json);
            pill.setOpen(true);
            const Layout &l = dock.layout();
            QCOMPARE(l.pillRect.height(), height);
            const QPoint top(l.pillRect.center().x(), l.pillRect.top() + 1);
            QVERIFY(l.inputRegion().contains(top + l.strip.topLeft()));
            QVERIFY((top + l.strip.topLeft()).y() >= 0);  // inside the surface
            pill.setOpen(false);
            QVERIFY(dock.layout().pillRect.height() < 68);
        }
    }

    void paused_music_costs_no_frames() {
        auto themes = std::make_unique<ThemeManager>(&m_theme, themeOptions(false));
        QVERIFY(themes->start());
        auto r = rig();
        // A new taos-pilld, and the last one was left locked: the face asks and finds it unlocked.
        QTRY_VERIFY_WITH_TIMEOUT(r->client->connected() && !r->client->locked(), 3000);
        std::unique_ptr<FakePlayer> p(FakePlayer::full(m_bus.address(), u"frames"_s));
        QVERIFY(p->appear());
        QTRY_VERIFY_WITH_TIMEOUT(r->shows(u"pillMediaBars"_s), 3000);
        QQuickItem *bars = r->item(u"pillMediaBars"_s);
        QTest::qWait(300);
        QVERIFY2(frames(r->view.get(), 500) > 5, "playing must move the bars");

        p->setStatus(u"Paused"_s);
        QTRY_VERIFY_WITH_TIMEOUT(!bars->property("running").toBool(), 3000);
        QTest::qWait(300);
        QCOMPARE(frames(r->view.get(), 500), 0);
        // The open card while paused: no position ticking either.
        r->client->setOpen(true);
        QTest::qWait(400);
        QCOMPARE(frames(r->view.get(), 1300), 0);
        r->client->setOpen(false);

        p->setStatus(u"Playing"_s);
        QTRY_VERIFY_WITH_TIMEOUT(bars->property("running").toBool(), 3000);
        r->view->hide();
        QTRY_VERIFY_WITH_TIMEOUT(!bars->property("running").toBool(), 3000);
        r->view->show();
        QTRY_VERIFY_WITH_TIMEOUT(bars->property("running").toBool(), 3000);

        r->store.setLocked(true);
        QTRY_VERIFY_WITH_TIMEOUT(r->shows(u"pillLockedRow"_s), 3000);
        QTest::qWait(300);
        QCOMPARE(frames(r->view.get(), 500), 0);
        r->store.setLocked(false);
        QTRY_VERIFY_WITH_TIMEOUT(bars->property("running").toBool(), 3000);

        themes.reset();
        ThemeManager reduced(&m_theme, themeOptions(true));
        QVERIFY(reduced.start());
        QTRY_VERIFY_WITH_TIMEOUT(!bars->property("running").toBool(), 3000);
        QTest::qWait(300);
        QCOMPARE(frames(r->view.get(), 500), 0);
    }
};

QTEST_MAIN(DockMediaTest)
#include "test_dockmedia.moc"
