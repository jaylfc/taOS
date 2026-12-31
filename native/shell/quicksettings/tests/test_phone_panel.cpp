// SPDX-License-Identifier: AGPL-3.0-or-later
// The phone's pull-down panel: the real PhoneBar.qml with the real panel, driven by touch, over stand-ins for
// NetworkManager, BlueZ, sound and KWin.
#include <QGuiApplication>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QQmlEngine>
#include <QQuickItem>
#include <QQuickView>
#include <QSignalSpy>
#include <QTemporaryDir>
#include <QtQml>
#include <QtTest>

#include "audio.h"
#include "battery.h"
#include "bluezclient.h"
#include "brightness.h"
#include "displayconfig.h"
#include "displaycontroller.h"
#include "menuhost.h"
#include "network.h"
#include "nmclient.h"
#include "phoneshade.h"
#include "pluginfaces.h"
#include "pluginregistry.h"
#include "quickhost.h"
#include "quickswitch.h"
#include "quicktools.h"
#include "registerquicksettings.h"
#include "swayrunner.h"
#include "theme.h"
#include "thememanager.h"
#include "toastsettings.h"

#include "../../bar/tests/fakeaudio.h"
#include "../../bar/tests/fakebluez.h"
#include "../../bar/tests/fakebus.h"
#include "../../bar/tests/fakenm.h"
#include "../../bar/tests/barstandins.h"
#include "../../dock/tests/fakescreensaver.h"
#include "fakekwin.h"

using namespace Qt::StringLiterals;

namespace {
struct NoSway : SwayRunner {
    Result run(const QStringList &) override { Result r; r.ok = false; return r; }
};
QQuickItem *find(QQuickItem *i, const QString &name) {
    if (!i) return nullptr;
    if (i->objectName() == name) return i;
    for (QQuickItem *c : i->childItems())
        if (QQuickItem *hit = find(c, name)) return hit;
    return nullptr;
}
QList<QQuickItem *> findAll(QQuickItem *i, const QString &prefix) {
    QList<QQuickItem *> out;
    if (!i) return out;
    if (i->objectName().startsWith(prefix)) out << i;
    for (QQuickItem *c : i->childItems()) out += findAll(c, prefix);
    return out;
}
} // namespace

class TestPhonePanel : public QObject {
    Q_OBJECT
    QTemporaryDir tmp;
    Theme theme;
    std::unique_ptr<ThemeManager> themes;
    std::unique_ptr<PrivateBus> bus;
    std::unique_ptr<FakeNm> fakeNm;
    std::unique_ptr<FakeBluez> fakeBluez;
    std::unique_ptr<FakeAudioBackend> backend;
    std::unique_ptr<Network> network;
    std::unique_ptr<NmClient> nm;
    std::unique_ptr<BluezClient> bluez;
    std::unique_ptr<Audio> audio;
    std::unique_ptr<MenuHost> menuHost;
    std::unique_ptr<Battery> battery;
    std::unique_ptr<NoSway> sway;
    std::unique_ptr<DisplayController> display;
    std::unique_ptr<PluginFaces> plugins;
    std::unique_ptr<Brightness> brightness;
    std::unique_ptr<QuickTools> tools;
    std::unique_ptr<ToastSettings> notify;
    std::unique_ptr<QuickHost> host;
    FakeScreenSaver saver;
    FakeKwin kwin;
    std::unique_ptr<AutoRotation> rotation;
    std::unique_ptr<NightLight> night;
    std::unique_ptr<PhoneShade> shade;
    std::unique_ptr<QQmlEngine> engine;
    std::unique_ptr<QQuickView> view;
    QPointingDevice *finger = QTest::createTouchDevice(QPointingDevice::DeviceType::TouchScreen);
    bool m_down = false;
    QString m_ran;            // what was started, and whether the panel stood closed then
    bool m_ranClosed = false;
    int m_scans = 0;          // how often it looked for networks
    static constexpr int Bar = 64;
    QDBusConnection srv = QDBusConnection(QStringLiteral("nope"));
    QDBusConnection btSrv = QDBusConnection(QStringLiteral("nope"));
    QDBusConnection lockSrv = QDBusConnection(QStringLiteral("nope"));
    QDBusConnection cli = QDBusConnection(QStringLiteral("nope"));

    QQuickItem *item(const QString &name) { return find(view->rootObject(), name); }
    QQuickItem *panel() { return item(u"phonePanel"_s); }
    QString page() { return panel()->property("page").toString(); }
    QStringList seen() {   // the tiles in reading order
        QStringList out;
        for (QQuickItem *i : findAll(view->rootObject(), u"phone-tile-"_s))
            if (i->isVisible() && !i->objectName().endsWith(u"-page"_s)) out << i->objectName().mid(11);
        return out;
    }
    bool told(const QString &tile, const char *what = "on") { return item(u"phone-tile-"_s + tile)->property(what).toBool(); }
    QPoint center(QQuickItem *i) { return i->mapToScene(QPointF(i->width() / 2, i->height() / 2)).toPoint(); }
    void press(QPoint p) { m_down = true; QTest::touchEvent(view.get(), finger).press(0, p, view.get()); }
    void to(QPoint p) { QTest::touchEvent(view.get(), finger).move(0, p, view.get()); }
    void release(QPoint p) { m_down = false; QTest::touchEvent(view.get(), finger).release(0, p, view.get()); }
    void tap(QQuickItem *i) { press(center(i)); release(center(i)); }
    void hold(QQuickItem *i) { press(center(i)); QTest::qWait(700); release(center(i)); }
    void tapTile(const char *name) { tap(item(u"phone-tile-"_s + QLatin1String(name))); }
    // Slowly, and a rest before letting go: only the way counts.
    void pull(QPoint from, int down) {
        press(from);
        for (int i = 1; i <= 12; ++i) { QTest::qWait(16); to(from + QPoint(0, down * i / 12)); }
        QTest::qWait(120);
        release(from + QPoint(0, down));
    }
    qreal foot() { QQuickItem *p = item(u"shadePanel"_s); return p->y() + p->height(); }
    void openTo(int level) {
        shade->openTo(level);
        QTRY_COMPARE(foot(), Bar + (level == 1 ? shade->stepHeight() : shade->fullHeight()));
    }
    void openPage(const char *tile, const char *name) {
        hold(item(u"phone-tile-"_s + QLatin1String(tile)));
        QCOMPARE(page(), QLatin1String(name));
        QTRY_COMPARE(foot(), Bar + shade->fullHeight());
    }
    QQuickItem *passwordField() {
        for (QQuickItem *i : findAll(view->rootObject(), QString()))
            if (i->property("secret").isValid() && i->isVisible() && i->property("placeholder").toString().startsWith(u"Password for"_s)) return i;
        return nullptr;
    }
    // A window of that size, its panel closed.
    void show(QSize size) {
        view = std::make_unique<QQuickView>(engine.get(), nullptr);
        view->setResizeMode(QQuickView::SizeRootObjectToView);
        view->resize(size);
        shade->setMetrics(Bar, size.height());
        view->setInitialProperties({{u"shade"_s, QVariant::fromValue(shade.get())}, {u"barHeight"_s, Bar}, {u"outputName"_s, u"DSI-1"_s},
                                    {u"phoneProfile"_s, true}, {u"safeAreaLeft"_s, 0}, {u"safeAreaTop"_s, 0}, {u"safeAreaRight"_s, 0}});
        view->setSource(QUrl::fromLocalFile(QStringLiteral(TAOS_BAR_QML_DIR "/PhoneBar.qml")));
        QVERIFY2(view->status() == QQuickView::Ready, qPrintable(view->errors().isEmpty() ? QString() : view->errors().first().toString()));
        view->show();
        QVERIFY(QTest::qWaitForWindowExposed(view.get()));
        QTRY_VERIFY(panel());
        QTRY_VERIFY(rotation->available() && night->available());   // asked for by the panel itself
    }

    int m_run = 0;
private slots:
    void initTestCase() {
        QVERIFY(tmp.isValid());
    }

    void init() {
        bus = std::make_unique<PrivateBus>();
        QVERIFY(bus->start());
        const QString tag = QString::number(++m_run);
        srv = bus->connect(u"pp-nm-"_s + tag);
        btSrv = bus->connect(u"pp-bt-"_s + tag);
        lockSrv = bus->connect(u"pp-lock-"_s + tag);
        cli = bus->connect(u"pp-cli-"_s + tag);
        saver.active = false;
        QVERIFY(lockSrv.registerObject(u"/org/freedesktop/ScreenSaver"_s, &saver, QDBusConnection::ExportAllSlots | QDBusConnection::ExportAllSignals));
        QVERIFY(lockSrv.registerService(u"org.freedesktop.ScreenSaver"_s));
        ThemeManager::Options to;
        to.watch = false;
        to.transitionMs = 0;
        to.appearancePath = tmp.path() + u"/appearance.json"_s;
        themes = std::make_unique<ThemeManager>(&theme, to);
        QVERIFY(themes->start());
        fakeNm = std::make_unique<FakeNm>(srv);
        fakeNm->methods[WL + u".RequestScan"_s] = [this](const QDBusMessage &m) { ++m_scans; fakeNm->reply(m); };
        fakeNm->addWifi(30);
        fakeNm->addAp(u"Net"_s, 80, false);
        fakeNm->addAp(u"Neighbour"_s, 60, true);
        fakeNm->setProp(WIFIDEV, DEV, u"State"_s, 100u);
        QVERIFY(srv.registerService(NM));
        fakeBluez = std::make_unique<FakeBluez>(btSrv, true);
        QVERIFY(btSrv.registerService(u"org.bluez"_s));

        network = std::make_unique<Network>(tmp.path() + u"/netsys"_s);
        nm = std::make_unique<NmClient>(cli);
        network->attachNm(nm.get());
        nm->start();
        bluez = std::make_unique<BluezClient>(cli);
        bluez->start();
        backend = std::make_unique<FakeAudioBackend>();
        backend->st.connected = true;
        AudioDevice sink = Fx::sink(1, u"out"_s, u"Headphones"_s);
        sink.volume = 63;
        backend->st.sinks = {sink};
        backend->st.defaultSink = sink.name;
        audio = std::make_unique<Audio>(backend.get());
        menuHost = std::make_unique<MenuHost>(nm.get(), bluez.get(), audio.get());
        battery = std::make_unique<Battery>(tmp.path() + u"/nobattery"_s);
        sway = std::make_unique<NoSway>();
        display = std::make_unique<DisplayController>(sway.get(), DisplayConfigFile(tmp.path() + u"/display.json"_s));
        plugins = std::make_unique<PluginFaces>(PluginRegistry::Paths::defaults(), cli);
        brightness = std::make_unique<Brightness>([](const QString &, const QStringList &args, const Brightness::Done &done) {
            const QByteArray out = args.value(0) == u"-o"_s
                ? QByteArray("Output: 1 HDMI-A-1 uuid\n\tBrightness control: supported, set to 73% and dimming to 100%\n")
                : QByteArray();
            QTimer::singleShot(0, [done, out] { done(true, out); });
        }, tmp.path() + u"/nobacklight"_s);
        tools = std::make_unique<QuickTools>(cli, QuickTools::Person{u"ada"_s, u"Ada"_s, tmp.path(), tmp.path()},
                                             [](const QString &p) { return p == u"spectacle"_s || p == u"loginctl"_s; });
        QTRY_VERIFY(!tools->locked());
        notify = std::make_unique<ToastSettings>(tmp.path() + u"/notifications.json"_s);
        host = std::make_unique<QuickHost>();
        m_ran.clear();
        host->setRunCommand([this](const QString &program, const QStringList &args) {
            m_ran = (QStringList{program} + args).join(u' ');
            m_ranClosed = !shade->tall() && !item(u"phoneShade"_s)->isVisible();
        });

        kwin = FakeKwin();
        kwin.file = tmp.path() + u"/kwinoutputconfig.json"_s;
        kwin.setTurns("Never");
        const auto has = [](const QString &) { return true; };
        rotation = std::make_unique<AutoRotation>(kwin.file, kwin.runner(this), has);
        night = std::make_unique<NightLight>(kwin.runner(this), has);

        shade = std::make_unique<PhoneShade>();
        shade->setLocked(false);

        engine = std::make_unique<QQmlEngine>();
        registerBarStandIns(true);
        registerQuickSettings(engine.get(), &theme, themes.get(), network.get(), nm.get(), bluez.get(), audio.get(),
                              battery.get(), display.get(), plugins.get(), brightness.get(), tools.get(), notify.get(),
                              menuHost.get(), host.get(), rotation.get(), night.get());

        show({540, 1200});
    }
    void cleanup() {
        if (m_down && view) release({270, 40});
        view.reset();
        engine.reset();
        shade.reset();
    }

    void theFirstStepShowsFiveAndTheSecondAddsTheRest() {
        const QStringList five{u"wifi"_s, u"bt"_s, u"dnd"_s, u"rotation"_s, u"sound"_s};
        openTo(1);
        QCOMPARE(seen(), five);
        const QPointF before = item(u"phone-tile-dnd"_s)->mapToScene(QPointF());
        QVERIFY(!item(u"phoneBrightness"_s)->isVisible());
        openTo(2);
        QCOMPARE(seen(), five + QStringList({u"night"_s, u"dark"_s, u"screenshot"_s, u"lock"_s}));
        QCOMPARE(item(u"phone-tile-dnd"_s)->mapToScene(QPointF()), before);   // the first row stays where it is
        QVERIFY(item(u"phoneBrightness"_s)->isVisible() && item(u"phoneVolume"_s)->isVisible());
    }
    void everythingFitsAndIsBigEnough_data() {
        QTest::addColumn<QSize>("size");
        for (const QSize &z : {QSize(540, 1200), QSize(393, 873), QSize(360, 640)}) QTest::addRow("%dx%d", z.width(), z.height()) << z;
    }
    void everythingFitsAndIsBigEnough() {
        QFETCH(QSize, size);
        view.reset();
        show(size);
        openTo(2);
        for (const char *name : {"phone-tile-wifi", "phone-tile-sound", "phone-tile-night", "phone-tile-lock", "phoneBrightness", "phoneVolume"}) {
            QQuickItem *i = item(QLatin1String(name));
            const QRectF at(i->mapToScene(QPointF()), QSizeF(i->width(), i->height()));
            QVERIFY2(at.width() >= 48 && at.height() >= 48, name);
            QVERIFY2(at.left() >= 8 && at.right() <= size.width() - 8 && at.bottom() <= foot(), name);
        }
    }
    void whatTheComputerDoesNotHaveIsNotThere() {
        kwin.nightThere = false;
        QVERIFY(QFile::remove(kwin.file));
        backend->st.sinks.clear();
        backend->st.defaultSink.clear();
        emit backend->stateChanged();
        openTo(2);   // the panel asks again by itself
        QTRY_COMPARE(seen(), QStringList({u"wifi"_s, u"bt"_s, u"dnd"_s, u"dark"_s, u"screenshot"_s, u"lock"_s}));
        QCOMPARE(item(u"phone-tile-dark"_s)->mapToItem(item(u"phoneMore"_s), QPointF()).x(), 0.0);   // no gap
        QVERIFY(!item(u"phoneVolume"_s)->isVisible());
    }

    void aTapSwitches() {
        openTo(2);
        tapTile("dnd");
        QTRY_VERIFY(notify->dnd() && told(u"dnd"_s));
        tapTile("dnd");
        QTRY_VERIFY(!notify->dnd() && !told(u"dnd"_s));
        const bool dark = theme.variant() != u"light"_s;
        tapTile("dark");
        QTRY_COMPARE(theme.variant() != u"light"_s, !dark);
        tapTile("dark");
        QTRY_COMPARE(theme.variant() != u"light"_s, dark);
        const bool blue = bluez->powered();
        tapTile("bt");
        QTRY_COMPARE(bluez->powered(), !blue);
        QCOMPARE(page(), QString());
    }
    void theNightLightIsSwitchedInKwin() {
        openTo(2);
        tapTile("night");
        QVERIFY(told(u"night"_s));   // at once, not after KWin's answer
        QTRY_VERIFY(kwin.night);
        QVERIFY(kwin.warmAllDay);    // warm now, not from sunset on
        QTRY_VERIFY(!item(u"phoneError"_s)->isVisible());
        tapTile("night");
        QTRY_VERIFY(!kwin.night && !told(u"night"_s));
    }
    void theScreenIsLockedAndTurnsAgain() {
        openTo(1);
        QVERIFY(!told(u"rotation"_s));
        tapTile("rotation");
        QTRY_VERIFY(rotation->on() && QFile(kwin.file).exists());
        QFile f(kwin.file);
        QVERIFY(f.open(QIODevice::ReadOnly));
        QVERIFY(f.readAll().contains(R"("DSI-1","autoRotation":"Always")"));
        f.close();
        tapTile("rotation");
        QTRY_VERIFY(!told(u"rotation"_s));
    }
    void aSwitchThatDidNotTakeGoesBackAndSaysSo_data() {
        QTest::addColumn<QString>("tile");
        QTest::addColumn<QString>("how");
        QTest::newRow("KWin did not hear of the night light") << u"night"_s << u"unheard"_s;
        QTest::newRow("a kscreen-doctor that does not know the word") << u"rotation"_s << u"unknown"_s;
        QTest::newRow("a kscreen-doctor that says yes and does nothing") << u"rotation"_s << u"deaf"_s;
        QTest::newRow("no program answers") << u"rotation"_s << u"silent"_s;
    }
    void aSwitchThatDidNotTakeGoesBackAndSaysSo() {
        QFETCH(QString, tile);
        QFETCH(QString, how);
        openTo(2);
        kwin.notified = how != u"unheard"_s;
        kwin.knowsRotation = how != u"unknown"_s;
        kwin.deaf = how == u"deaf"_s;
        kwin.answers = how != u"silent"_s;
        tapTile(tile.toLatin1().constData());
        QTRY_VERIFY(item(u"phoneError"_s)->isVisible());
        QVERIFY(!told(tile));
        QCOMPARE(item(u"phoneError"_s)->property("text").toString(), tile == u"night"_s ? u"Night light could not be changed."_s : u"Rotation could not be changed."_s);
        QCOMPARE(item(u"phoneError"_s)->property("lineCount").toInt(), 1);
        QVERIFY(seen().contains(tile));
        kwin.notified = kwin.knowsRotation = kwin.answers = true;
        kwin.deaf = false;
        tapTile(tile.toLatin1().constData());
        QTRY_VERIFY(told(tile) && !item(u"phoneError"_s)->isVisible());
    }
    void aChangeFromOutsideShowsAtTheNextLook() {
        openTo(2);
        QVERIFY(!told(u"night"_s) && !told(u"rotation"_s));
        shade->close();
        QTRY_VERIFY(!shade->tall());
        const int looks = kwin.looks;
        kwin.night = true;
        kwin.setTurns("Always");
        QTest::qWait(150);
        QCOMPARE(kwin.looks, looks);   // nobody asks while it is closed
        openTo(1);
        QTRY_VERIFY(told(u"night"_s) && told(u"rotation"_s));
    }

    void holdingOpensThePageAndBackGoesWhereItCameFrom_data() {
        QTest::addColumn<QString>("tile");
        QTest::addColumn<QString>("name");
        QTest::addColumn<int>("level");
        for (int level : {1, 2})
            for (const auto &[tile, name] : {std::pair("wifi", "net"), std::pair("bt", "bt"), std::pair("sound", "audio")})
                QTest::addRow("%s from step %d", tile, level) << QString::fromLatin1(tile) << QString::fromLatin1(name) << level;
    }
    void holdingOpensThePageAndBackGoesWhereItCameFrom() {
        QFETCH(QString, tile);
        QFETCH(QString, name);
        QFETCH(int, level);
        const bool wifi = nm->wifiEnabled(), blue = bluez->powered(), muted = audio->muted();
        const int scans = m_scans;
        openTo(level);
        openPage(tile.toLatin1().constData(), name.toLatin1().constData());
        QCOMPARE(QVariantList({nm->wifiEnabled(), bluez->powered(), audio->muted()}), QVariantList({wifi, blue, muted}));   // held, not tapped
        QCOMPARE(menuHost->isOpen(), true);   // it looks for networks and devices only now
        if (name == u"audio"_s) QVERIFY(audio->menuOpen());
        else QTRY_VERIFY(m_scans > scans);
        if (name != u"audio"_s) QCOMPARE(find(panel(), u"netMenuBody"_s)->property("page").toString(), name);
        QQuickItem *back = item(u"phoneBack"_s);
        QVERIFY(back->isVisible() && back->height() >= 48 && back->width() >= 48);
        tap(back);
        QCOMPARE(page(), QString());
        QCOMPARE(shade->level(), level);
        QVERIFY(!menuHost->isOpen());
        QVERIFY(!audio->menuOpen());
    }
    void theKeyboardDoesBoth() {
        openTo(1);
        QTest::qWait(50);
        item(u"phone-tile-dnd"_s)->forceActiveFocus();
        QTest::keyClick(view.get(), Qt::Key_Return);
        QTRY_VERIFY(notify->dnd());
        QTest::keyClick(view.get(), Qt::Key_Return, Qt::ShiftModifier);   // it has no page
        QCOMPARE(page(), QString());
        const bool on = nm->wifiEnabled();
        item(u"phone-tile-wifi"_s)->forceActiveFocus();
        QTest::keyClick(view.get(), Qt::Key_Return, Qt::ShiftModifier);
        QCOMPARE(page(), u"net"_s);
        QTest::qWait(100);
        QCOMPARE(nm->wifiEnabled(), on);
    }
    void aLockTakesThePageAndATypedPasswordAway_data() {   // bar and panel each hear of the lock by themselves
        QTest::addColumn<bool>("barFirst");
        QTest::newRow("the bar hears first") << true;
        QTest::newRow("the panel hears first") << false;
    }
    void aLockTakesThePageAndATypedPasswordAway() {
        QFETCH(bool, barFirst);
        openTo(1);
        openPage("wifi", "net");
        nm->connectTo(u"Neighbour"_s);
        QTRY_VERIFY(passwordField());
        QPointer<QQuickItem> field = passwordField();
        field->setProperty("text", u"correct horse"_s);
        QSignalSpy emptied(field, SIGNAL(textChanged()));
        if (barFirst) shade->setLocked(true);
        saver.active = true;
        emit saver.ActiveChanged(true);
        QTRY_VERIFY(tools->locked());
        QCOMPARE(page(), QString());
        shade->setLocked(true);
        QVERIFY(emptied.count() > 0 && (!field || field->property("text").toString().isEmpty()));   // taken, not only out of sight
        QVERIFY(!shade->tall() && !menuHost->isOpen());
        saver.active = false;
        emit saver.ActiveChanged(false);
        QTRY_VERIFY(!tools->locked());
        shade->setLocked(false);
        openTo(1);
        QCOMPARE(page(), QString());
    }
    void thePageGoesWhenThePanelIsPulledUp() {
        openTo(2);
        openPage("bt", "bt");
        shade->openTo(1);
        QCOMPARE(page(), QString());
        QVERIFY(!menuHost->isOpen());
    }

    void aPullUpClosesTheFullPanel() {   // short enough to stand still: from anywhere
        openTo(2);
        QVERIFY(!panel()->property("scrolls").toBool());
        pull({270, 1000}, -500);
        QCOMPARE(shade->level(), 1);
        QTRY_COMPARE(foot(), Bar + shade->stepHeight());
        pull({270, 300}, -200);
        QCOMPARE(shade->level(), 0);
        QTRY_VERIFY(!shade->tall());
    }
    void aLongListScrollsAndItsEndCloses() {
        view.reset();
        show({360, 380});
        openTo(2);
        QVERIFY(panel()->property("scrolls").toBool());
        QQuickItem *list = item(u"phoneMore"_s);
        const qreal end = list->property("contentHeight").toReal() - list->height();
        QVERIFY(end > 20);
        pull(center(item(u"phone-tile-dark"_s)), -40);
        QTRY_VERIFY(!list->property("moving").toBool());
        QCOMPARE(shade->level(), 2);
        QVERIFY(list->property("contentY").toReal() > 0);
        list->setProperty("contentY", end);
        pull(list->mapToScene({180, list->height() - 60}).toPoint(), -170);
        QCOMPARE(shade->level(), 1);
    }
    void theHandlePullsAFullListUp() {
        view.reset();
        show({360, 380});
        openTo(2);
        pull({180, int(foot()) - 8}, -200);
        QVERIFY(shade->level() < 2);
    }
    void aPullThatReachesTheEndStaysUnderTheFinger() {
        view.reset();
        show({360, 380});
        press({180, 40});
        for (int y = 60; y <= 370; y += 20) { QTest::qWait(8); to({180, y}); }
        QTRY_COMPARE(shade->progress(), 2.0);
        QVERIFY(shade->following());
        for (int y = 360; y >= 220; y -= 20) { QTest::qWait(8); to({180, y}); }
        QVERIFY(shade->following() && shade->progress() < 2);
        release({180, 220});
    }

    void theSlidersFollowTheFingerAndHoldThePanel() {
        openTo(2);
        QQuickItem *s = item(u"phoneBrightness"_s);
        const auto at = [s](qreal share, qreal down = 0) { return s->mapToScene({s->width() * share, s->height() / 2 + down}).toPoint(); };
        press(at(0.9));
        QTRY_COMPARE(brightness->percent(), 90);
        for (int i = 1; i <= 10; ++i) { QTest::qWait(8); to(at(0.9 - 0.05 * i, -6 * i)); }   // a thumb runs in an arc
        QTRY_COMPARE(brightness->percent(), 40);
        release(at(0.4, -60));
        QCOMPARE(shade->level(), 2);
        QCOMPARE(shade->progress(), 2.0);
    }

    void aScreenshotWaitsUntilThePanelIsGone_data() {
        QTest::addColumn<bool>("still");
        QTest::newRow("with motion") << false;
        QTest::newRow("without") << true;
    }
    void aScreenshotWaitsUntilThePanelIsGone() {
        QFETCH(bool, still);
        ThemeManager::Options o;
        o.watch = false;
        o.reduceMotion = still;
        o.appearancePath = tmp.path() + u"/appearance.json"_s;
        ThemeManager other(&theme, o);
        QVERIFY(other.start());
        QCOMPARE(theme.reduceMotion(), still);
        shade->openTo(2);
        QTRY_COMPARE(foot(), Bar + shade->fullHeight());
        tapTile("screenshot");
        QTRY_COMPARE(m_ran, u"spectacle"_s);
        QVERIFY(m_ranClosed);
    }
    void aScreenshotIsForgottenWhenThePanelComesBack() {
        openTo(2);
        tapTile("screenshot");
        shade->openTo(1);
        QTRY_COMPARE(foot(), Bar + shade->stepHeight());
        shade->close();
        QTRY_VERIFY(!shade->tall());
        QTest::qWait(100);
        QCOMPARE(m_ran, QString());
    }
    void pictures() {   // TAOS_PHONE_PICTURES=<folder>: both steps and a page, dark and light, to look at
        const QString out = qEnvironmentVariable("TAOS_PHONE_PICTURES");
        if (out.isEmpty()) QSKIP("only on request");
        kwin.night = true;
        for (const char *variant : {"dark", "light"})
            for (const QSize &size : {QSize(393, 873), QSize(540, 1200), QSize(360, 640)}) {
                themes->setMode(QLatin1String(variant));
                view.reset();
                show(size);
                view->setColor(variant == "dark"_L1 ? QColor(u"#5c251d"_s) : QColor(u"#fbc4a4"_s));
                const auto save = [&](const char *what) {
                    QTest::qWait(500);
                    QVERIFY(view->grabWindow().save(u"%1/%2-%3-%4.png"_s.arg(out, QLatin1String(variant), QString::number(size.width()), QLatin1String(what))));
                };
                openTo(1);
                save("step1");
                openTo(2);
                save("step2");
                openPage("wifi", "net");
                save("wifi");
                shade->close();
                QTRY_VERIFY(!shade->tall());
            }
    }
    void lockLocks() {
        openTo(2);
        tapTile("lock");
        QCOMPARE(m_ran, u"loginctl lock-session"_s);
        QCOMPARE(shade->level(), 0);
    }
};

QTEST_MAIN(TestPhonePanel)
#include "test_phone_panel.moc"
