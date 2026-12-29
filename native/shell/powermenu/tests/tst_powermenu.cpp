// SPDX-License-Identifier: AGPL-3.0-or-later
// The power menu against a private bus with a stand-in lock, and a script in the place of systemctl. initTestCase sets
// all of that before any test runs: a tap here must never restart the machine the test runs on.
#include <QElapsedTimer>
#include <QFile>
#include <QJsonDocument>
#include <QJsonObject>
#include <QQuickItem>
#include <QQuickView>
#include <QSignalSpy>
#include <QTest>
#include <QKeyEvent>
#include <QtQml>
#include <memory>

#include "fakebus.h"
#include "glass.h"
#include "menu.h"
#include "theme.h"
#include "thememanager.h"

using namespace taos::powermenu;
using Mode = FakeSaver::Mode;

static constexpr int kWait = 2500;   // Qt waits three times this long before it calls a check failed
static Menu *g_menu = nullptr;
static Style *g_style = nullptr;

// The real QML in a window, on the real Menu; only the layer-shell part of the host is missing.
struct Ui {
    Ui(Menu *m, const QString &themeId = QStringLiteral("graphite"), QSize size = { 540, 1200 }) {
        ThemeManager::Options o;
        o.pinnedTheme = themeId;
        o.pinnedVariant = QStringLiteral("dark");
        o.themeDirs = { QStringLiteral(TAOS_SHELL_THEMES) };
        o.watch = false;
        themes = std::make_unique<ThemeManager>(&theme, o);
        QString err;
        loaded = themes->start(&err) && theme.id() == themeId;
        style = std::make_unique<Style>(&theme);
        g_menu = m;
        g_style = style.get();
        view = std::make_unique<QQuickView>(&qml, nullptr);
        view->setResizeMode(QQuickView::SizeRootObjectToView);
        view->resize(size);
        view->setSource(QUrl(QStringLiteral("qrc:/taos/powermenu/qml/PowerMenu.qml")));
        loaded = loaded && view->status() == QQuickView::Ready;
        QObject::connect(m, &Menu::showWindow, view.get(), [this, m] { view->show(); m->surfaceUp(); });
        QObject::connect(m, &Menu::hideWindow, view.get(), &QWindow::hide);
    }
    QRectF box(const char *name) const {
        auto *i = view->rootObject()->findChild<QQuickItem *>(QString::fromLatin1(name));
        return i ? i->mapRectToScene(i->boundingRect()) : QRectF();
    }
    void tap(const char *name) { QTest::mouseClick(view.get(), Qt::LeftButton, {}, box(name).center().toPoint()); }
    Theme theme;
    std::unique_ptr<ThemeManager> themes;
    std::unique_ptr<Style> style;
    QQmlEngine qml;
    std::unique_ptr<QQuickView> view;
    bool loaded = false;
};

class TestPowerMenu : public QObject {
    Q_OBJECT
    PrivateBus m_bus;
    QTemporaryDir m_dir;
    std::unique_ptr<FakeSaver> m_saver;
    std::unique_ptr<Menu> m_menu;
    std::unique_ptr<QSignalSpy> m_shown, m_ended;
    std::vector<std::unique_ptr<QProcess>> m_procs;

    QString log() const { return m_dir.filePath(QStringLiteral("ran.log")); }
    QStringList ran() const {
        QFile f(log());
        return f.open(QIODevice::ReadOnly) ? QString::fromUtf8(f.readAll()).split(QLatin1Char('\n'), Qt::SkipEmptyParts) : QStringList();
    }
    void lockIs(Mode m) {
        m_saver = std::make_unique<FakeSaver>(m_bus.address, m);
        QVERIFY(m_saver->ok);
    }
    void make(int askMs = 3000, int confirmMs = 5000, const QString &command = {}) {
        Menu::Options o;
        o.askMs = askMs;
        o.confirmMs = confirmMs;
        o.command = command.isEmpty() ? qEnvironmentVariable("TAOS_POWER_MENU_CMD") : command;
        m_menu = std::make_unique<Menu>(QDBusConnection::sessionBus(), o);
        m_shown = std::make_unique<QSignalSpy>(m_menu.get(), &Menu::showWindow);
        m_ended = std::make_unique<QSignalSpy>(m_menu.get(), &Menu::ended);
    }
    int endedWith() const { return m_ended->isEmpty() ? -1 : m_ended->first().first().toInt(); }
    QProcess *start(const QString &word) {
        m_procs.push_back(std::make_unique<QProcess>());
        m_procs.back()->start(QStringLiteral(TAOS_POWER_MENU_BIN), { word });
        return m_procs.back().get();
    }
    // Runs the program to its end; the stand-in lock lives in this thread, so the event loop goes on. -1: still running.
    int run(const QString &word, QByteArray *out = nullptr, int limitMs = 8000) {
        QProcess *p = start(word);
        if (!QTest::qWaitFor([p] { return p->state() == QProcess::NotRunning; }, limitMs)) return -1;
        if (out) *out = p->readAllStandardOutput();
        return p->exitCode();
    }
    // "true", "false", or what was wrong with the answer
    QString openSays() {
        QByteArray out;
        const int rc = run(QStringLiteral("status"), &out);
        const QJsonObject o = QJsonDocument::fromJson(out).object();
        if (rc != 0 || o.size() != 1 || !o.value(QStringLiteral("open")).isBool()) return QStringLiteral("exit %1: %2").arg(rc).arg(QString::fromUtf8(out));
        return o.value(QStringLiteral("open")).toBool() ? QStringLiteral("true") : QStringLiteral("false");
    }

private slots:
    void initTestCase() {
        QVERIFY(m_dir.isValid());
        const QString stub = m_dir.filePath(QStringLiteral("stub.sh"));
        QFile f(stub);
        QVERIFY(f.open(QIODevice::WriteOnly));
        f.write("#!/bin/sh\necho \"$*\" >>'" + log().toUtf8() + "'\n");
        f.close();
        QVERIFY(f.setPermissions(QFile::ReadOwner | QFile::WriteOwner | QFile::ExeOwner));
        qputenv("TAOS_POWER_MENU_CMD", stub.toUtf8());
        QVERIFY2(m_bus.start(), "dbus-daemon is needed for this test");
        qputenv("DBUS_SESSION_BUS_ADDRESS", m_bus.address.toUtf8());
        qputenv("XDG_RUNTIME_DIR", m_dir.path().toUtf8());
        qputenv("XDG_CONFIG_HOME", m_dir.path().toUtf8());
        QCOMPARE(QProcess::execute(stub, { QStringLiteral("stub works") }), 0);
        QCOMPARE(ran(), QStringList{ QStringLiteral("stub works") });
        qmlRegisterSingletonType<Style>("Taos.PowerMenu", 1, 0, "Style", [](QQmlEngine *, QJSEngine *) -> QObject * {
            QJSEngine::setObjectOwnership(g_style, QJSEngine::CppOwnership);
            return g_style;
        });
        qmlRegisterSingletonType<Menu>("Taos.PowerMenu", 1, 0, "Power", [](QQmlEngine *, QJSEngine *) -> QObject * {
            QJSEngine::setObjectOwnership(g_menu, QJSEngine::CppOwnership);
            return g_menu;
        });
    }
    void init() { QFile::remove(log()); }
    void cleanup() {
        for (auto &p : m_procs) { p->kill(); p->waitForFinished(2000); }
        m_procs.clear();
        m_ended.reset(); m_shown.reset(); m_menu.reset(); m_saver.reset();
    }

    // ---- the lock
    void opensWhenUnlocked() {
        lockIs(Mode::Unlocked);
        make();
        m_menu->show();
        QTRY_COMPARE_WITH_TIMEOUT(m_shown->size(), 1, kWait);
        QVERIFY2(m_saver->asked > 0, "the lock was never asked");
        QVERIFY2(!m_menu->isOpen(), "open before the surface is up");
        m_menu->surfaceUp();
        QVERIFY(m_menu->isOpen());
    }
    void refusesWhenLocked() {
        lockIs(Mode::Locked);
        make();
        m_menu->show();
        QTRY_COMPARE_WITH_TIMEOUT(endedWith(), 3, kWait);
        QCOMPARE(m_shown->size(), 0);
    }
    void refusesWithoutALockService() {
        make();
        m_menu->show();
        QTRY_COMPARE_WITH_TIMEOUT(endedWith(), 3, kWait);
        QCOMPARE(m_shown->size(), 0);
    }
    void refusesASilentLock() {
        lockIs(Mode::Silent);
        make(300);
        m_menu->show();
        QTRY_COMPARE_WITH_TIMEOUT(endedWith(), 3, 2500);
        QCOMPARE(m_shown->size(), 0);
    }
    void closesWhenTheLockComes() {
        lockIs(Mode::Unlocked);
        make();
        Ui ui(m_menu.get());
        QVERIFY(ui.loaded);
        m_menu->show();
        QTRY_VERIFY_WITH_TIMEOUT(m_menu->isOpen(), kWait);
        m_saver->lock();
        QTRY_VERIFY_WITH_TIMEOUT(!m_menu->isOpen(), kWait);
        QVERIFY(!ui.view->isVisible());
        QCOMPARE(endedWith(), 0);
    }
    void closesWhenTheLockServiceGoes() {
        lockIs(Mode::Unlocked);
        make();
        m_menu->show();
        QTRY_COMPARE_WITH_TIMEOUT(m_shown->size(), 1, kWait);
        m_menu->surfaceUp();
        m_saver.reset();
        QTRY_VERIFY_WITH_TIMEOUT(!m_menu->isOpen(), kWait);
    }
    void lockBeforeTheSurfaceIsUp() {
        lockIs(Mode::Unlocked);
        make();
        m_menu->show();
        QTRY_COMPARE_WITH_TIMEOUT(m_shown->size(), 1, kWait);
        m_saver->lock();
        QTRY_COMPARE_WITH_TIMEOUT(endedWith(), 3, kWait);
        m_menu->surfaceUp();   // the window that was on its way
        QVERIFY(!m_menu->isOpen());
    }
    void hideBeforeTheLockAnswers() {
        lockIs(Mode::Unlocked);
        make();
        m_menu->show();
        m_menu->close();
        QTest::qWait(300);
        QCOMPARE(m_shown->size(), 0);
        QCOMPARE(endedWith(), 0);
    }
    void hideBeforeTheSurfaceIsUp() {
        lockIs(Mode::Unlocked);
        make();
        m_menu->show();
        QTRY_COMPARE_WITH_TIMEOUT(m_shown->size(), 1, kWait);
        m_menu->close();
        m_menu->surfaceUp();
        QVERIFY(!m_menu->isOpen());
    }

    // ---- the taps
    void twoTapsRunOneCommand_data() {
        QTest::addColumn<QString>("action");
        QTest::newRow("restart") << QStringLiteral("reboot");
        QTest::newRow("power off") << QStringLiteral("poweroff");
    }
    void twoTapsRunOneCommand() {
        QFETCH(QString, action);
        const QByteArray name = action.toLatin1();
        lockIs(Mode::Unlocked);
        make();
        Ui ui(m_menu.get());
        QVERIFY(ui.loaded);
        m_menu->show();
        QTRY_VERIFY_WITH_TIMEOUT(m_menu->isOpen(), kWait);
        ui.tap(name.constData());
        QTest::qWait(200);
        QCOMPARE(ran(), QStringList());
        QCOMPARE(m_menu->armed(), action);
        ui.tap(name.constData());
        ui.tap(name.constData());   // a third and a fourth change nothing
        ui.tap(name.constData());
        QTRY_COMPARE_WITH_TIMEOUT(endedWith(), 0, kWait);
        QTest::qWait(200);
        QCOMPARE(ran(), QStringList{ action });
    }
    void theOtherButtonIsNoSecondTap() {
        lockIs(Mode::Unlocked);
        make();
        Ui ui(m_menu.get());
        m_menu->show();
        QTRY_VERIFY_WITH_TIMEOUT(m_menu->isOpen(), kWait);
        ui.tap("reboot");
        ui.tap("poweroff");
        QTest::qWait(200);
        QCOMPARE(ran(), QStringList());
        QCOMPARE(m_menu->armed(), QStringLiteral("poweroff"));
    }
    void aLateSecondTapIsAFirstOne() {
        lockIs(Mode::Unlocked);
        make(3000, 150);
        Ui ui(m_menu.get());
        m_menu->show();
        QTRY_VERIFY_WITH_TIMEOUT(m_menu->isOpen(), kWait);
        ui.tap("reboot");
        QTRY_COMPARE_WITH_TIMEOUT(m_menu->armed(), QString(), kWait);
        ui.tap("reboot");
        QTest::qWait(100);
        QCOMPARE(ran(), QStringList());
    }
    void aHeldKeyIsOneTap() {
        lockIs(Mode::Unlocked);
        make();
        Ui ui(m_menu.get());
        m_menu->show();
        QTRY_VERIFY_WITH_TIMEOUT(m_menu->isOpen(), kWait);
        ui.view->requestActivate();
        QVERIFY(QTest::qWaitForWindowActive(ui.view.get()));
        QTest::keyClick(ui.view.get(), Qt::Key_Tab);
        for (bool repeat : { false, true, true }) {
            QKeyEvent e(QEvent::KeyPress, Qt::Key_Return, Qt::NoModifier, QStringLiteral("\r"), repeat);
            QCoreApplication::sendEvent(ui.view.get(), &e);
        }
        QTest::qWait(200);
        QCOMPARE(m_menu->armed(), QStringLiteral("reboot"));
        QCOMPARE(ran(), QStringList());
    }
    void closingRunsNothing_data() {
        QTest::addColumn<QString>("how");
        for (const char *h : { "cancel", "outside", "escape" }) QTest::newRow(h) << QString::fromLatin1(h);
    }
    void closingRunsNothing() {
        QFETCH(QString, how);
        lockIs(Mode::Unlocked);
        make();
        Ui ui(m_menu.get());
        m_menu->show();
        QTRY_VERIFY_WITH_TIMEOUT(m_menu->isOpen(), kWait);
        ui.tap("reboot");   // armed, so a wrong second tap would show
        if (how == QLatin1String("escape")) {
            ui.view->requestActivate();
            QVERIFY(QTest::qWaitForWindowActive(ui.view.get()));
            QTest::keyClick(ui.view.get(), Qt::Key_Escape);
        } else if (how == QLatin1String("outside")) {
            QTest::mouseClick(ui.view.get(), Qt::LeftButton, {}, QPoint(270, 60));
        } else {
            ui.tap("cancel");
        }
        QTRY_COMPARE_WITH_TIMEOUT(endedWith(), 0, kWait);
        QVERIFY(!ui.view->isVisible());
        QTest::qWait(200);
        QCOMPARE(ran(), QStringList());
    }
    void aFailedCommandIsShown() {
        lockIs(Mode::Unlocked);
        make(3000, 5000, QStringLiteral("/bin/false"));
        Ui ui(m_menu.get());
        m_menu->show();
        QTRY_VERIFY_WITH_TIMEOUT(m_menu->isOpen(), kWait);
        ui.tap("reboot");
        ui.tap("reboot");
        QTRY_COMPARE_WITH_TIMEOUT(m_menu->failed(), QStringLiteral("reboot"), kWait);
        QVERIFY(m_menu->isOpen());
        QTRY_VERIFY_WITH_TIMEOUT(ui.box("failed").height() > 0, kWait);
    }
    void everyTargetIsBigEnough_data() {
        QTest::addColumn<QString>("theme");
        QTest::addColumn<QSize>("size");
        QTest::newRow("graphite 540x1200") << QStringLiteral("graphite") << QSize(540, 1200);
        QTest::newRow("compact theme 540x1200") << QStringLiteral("workbench") << QSize(540, 1200);
        QTest::newRow("compact theme 360x800") << QStringLiteral("workbench") << QSize(360, 800);
    }
    void everyTargetIsBigEnough() {
        QFETCH(QString, theme);
        QFETCH(QSize, size);
        lockIs(Mode::Unlocked);
        make();
        Ui ui(m_menu.get(), theme, size);
        QVERIFY(ui.loaded);
        m_menu->show();
        QTRY_VERIFY_WITH_TIMEOUT(m_menu->isOpen(), kWait);
        const QRectF screen(QPointF(0, 0), QSizeF(size));
        QRectF last;
        for (const char *n : { "reboot", "poweroff", "cancel" }) {
            const QRectF b = ui.box(n);
            QVERIFY2(b.width() >= 44 && b.height() >= 44, qPrintable(QStringLiteral("%1 is %2x%3").arg(QLatin1String(n)).arg(b.width()).arg(b.height())));
            QVERIFY(screen.contains(b));
            QVERIFY(!b.intersects(last));
            last = b;
        }
    }

    // ---- the program, as the power key calls it
    void noMenuIsNotOpen() {
        QCOMPARE(openSays(), QStringLiteral("false"));
        QCOMPARE(run(QStringLiteral("hide")), 0);
    }
    void programShowStatusHide() {
        lockIs(Mode::Unlocked);
        QProcess *show = start(QStringLiteral("show"));
        QTRY_COMPARE_WITH_TIMEOUT(openSays(), QStringLiteral("true"), 10000);
        QCOMPARE(run(QStringLiteral("show")), 0);   // a second one finds the first and leaves
        QCOMPARE(openSays(), QStringLiteral("true"));
        QCOMPARE(run(QStringLiteral("hide")), 0);
        QTRY_COMPARE_WITH_TIMEOUT(show->state(), QProcess::NotRunning, kWait);
        QCOMPARE(show->exitCode(), 0);
        QCOMPARE(openSays(), QStringLiteral("false"));
    }
    // hide as soon as the menu holds its lock file, long before its window
    void programHideWhileItStarts() {
        lockIs(Mode::Unlocked);
        QFile::remove(m_dir.filePath(QStringLiteral("taos/power-menu.lock")));
        QProcess *show = start(QStringLiteral("show"));
        QElapsedTimer t;
        t.start();
        while (!QFile::exists(m_dir.filePath(QStringLiteral("taos/power-menu.lock"))) && t.elapsed() < 5000) QThread::usleep(200);
        QThread::msleep(1);   // the file is there, the lock on it follows at once
        QCOMPARE(run(QStringLiteral("hide")), 0);
        QTRY_COMPARE_WITH_TIMEOUT(show->state(), QProcess::NotRunning, kWait);
        QCOMPARE(show->exitCode(), 0);
    }
    void programRefuses_data() {
        QTest::addColumn<int>("mode");
        QTest::newRow("locked") << int(Mode::Locked);
        QTest::newRow("silent for 3 s") << int(Mode::Silent);
        QTest::newRow("no service") << -1;
    }
    void programRefuses() {
        QFETCH(int, mode);
        if (mode >= 0) lockIs(Mode(mode));
        QElapsedTimer t;
        t.start();
        QCOMPARE(run(QStringLiteral("show")), 3);
        QVERIFY2(t.elapsed() < 6000, "took too long");
    }
    void programAfterAKilledOne() {
        lockIs(Mode::Unlocked);
        QProcess *first = start(QStringLiteral("show"));
        QTRY_COMPARE_WITH_TIMEOUT(openSays(), QStringLiteral("true"), 10000);
        first->kill();
        QTRY_COMPARE_WITH_TIMEOUT(first->state(), QProcess::NotRunning, kWait);
        QCOMPARE(openSays(), QStringLiteral("false"));
        start(QStringLiteral("show"));
        QTRY_COMPARE_WITH_TIMEOUT(openSays(), QStringLiteral("true"), 10000);
    }
};
QTEST_MAIN(TestPowerMenu)
#include "tst_powermenu.moc"
