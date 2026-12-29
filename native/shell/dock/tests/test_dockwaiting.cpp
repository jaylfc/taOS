// SPDX-License-Identifier: AGPL-3.0-or-later
// The pill tells the truth, through the real chain: the fake controller, taos-notifyd's feed and presenter hub,
// taos-pilld on a private bus, the pill's face drawn from Dock.qml, and the pop-up model with a clock of its own.
// The login codes here are made up, and no check prints one.
#include <QDBusConnection>
#include <QGuiApplication>
#include <QClipboard>
#include <QMimeData>
#include <QQmlEngine>
#include <QQuickItem>
#include <QQuickView>
#include <QtQml>

// Before the rig: it opens namespaces that have a Verdict of their own.
#include "toast.h"
#include "toastmodel.h"
#include "toastsettings.h"

#include "../../notifyd/tests/controllerfeed_rig.h"
#include "dockcontroller.h"
#include "fakebus.h"
#include "iconprovider.h"
#include "notification.h"
#include "pillclient.h"
#include "pillservice.h"
#include "pillstore.h"
#include "theme.h"
#include "thememanager.h"

using Taos::Pilld::PillService;
using Taos::Pilld::PillStore;

namespace {
const QString kCode = u"640275"_s;

class Stub : public QObject {
    Q_OBJECT
    Q_PROPERTY(QString kind READ kind CONSTANT)
    Q_PROPERTY(int strength READ value CONSTANT)
    Q_PROPERTY(bool hasOutput READ yes CONSTANT)
    Q_PROPERTY(bool muted READ no CONSTANT)
    Q_PROPERTY(int percent READ value CONSTANT)
    Q_PROPERTY(qreal level READ level CONSTANT)
    Q_PROPERTY(bool available READ yes CONSTANT)
    Q_PROPERTY(bool powered READ yes CONSTANT)
public:
    QString kind() const { return u"wired"_s; }
    int value() const { return 60; }
    qreal level() const { return 0.6; }
    bool yes() const { return true; }
    bool no() const { return false; }
};

QQuickItem *findVisual(QQuickItem *root, const QString &name) {
    if (!root) return nullptr;
    if (root->objectName() == name && root->isVisible()) return root;
    for (QQuickItem *c : root->childItems())
        if (QQuickItem *found = findVisual(c, name)) return found;
    return nullptr;
}

/// The whole desktop side of one test.
struct Desk {
    Rig r;
    PrivateBus bus;
    QTemporaryDir tmp;
    PillStore store;
    std::unique_ptr<PillService> service;
    std::unique_ptr<PillClient> pill;
    Theme theme;
    std::unique_ptr<ThemeManager> themes;
    std::unique_ptr<DockController> dock;
    Stub stub;
    std::unique_ptr<QQmlEngine> engine;
    std::unique_ptr<QQuickView> view;
    std::unique_ptr<ToastSettings> settings;
    std::unique_ptr<ToastModel> popups;
    qint64 clock = 1000000;

    static inline int seats = 0;
    const int seat = ++seats; // bus connection names must not be reused across private buses
    bool up() {
        if (!tmp.isValid() || !bus.start() || !r.fake.start()) return false;
        store.setLocked(false);
        service = std::make_unique<PillService>(&store);
        service->setTrustedDirs({QCoreApplication::applicationDirPath()});
        if (!service->attach(bus.connect(u"srv%1"_s.arg(seat)))) return false;
        QDBusConnection n = bus.connect(u"notifyd%1"_s.arg(seat));
        r.hub.setTrustedDirs({QCoreApplication::applicationDirPath()});
        if (!r.hub.attach(n) || !n.registerService(u"org.freedesktop.Notifications"_s)) return false;

        // The pop-up model as taos-toasts feeds it, on the test's clock.
        settings = std::make_unique<ToastSettings>(tmp.path() + u"/toasts.json"_s);
        popups = std::make_unique<ToastModel>(settings.get());
        popups->setClock([this] { return clock; });
        QObject::connect(&r.hub, &PresenterHub::shown, popups.get(),
                         [this](const QJsonObject &j) { popups->add(toastFromPresenter(j)); });
        QObject::connect(&r.hub, &PresenterHub::hidden, popups.get(),
                         [this](quint32 id, quint32) { popups->remove(u"fd:%1"_s.arg(id)); });
        QObject::connect(popups.get(), &ToastModel::dismissRequested, &r.hub, [this](const QString &key, int why) {
            r.hub.dismiss(key.mid(3).toUInt(), quint32(why));
        });

        ThemeManager::Options to;
        to.watch = false;
        to.transitionMs = 0;
        to.reduceMotion = true;
        to.appearancePath = tmp.path() + u"/appearance.json"_s;
        themes = std::make_unique<ThemeManager>(&theme, to);
        if (!themes->start()) return false;
        DockController::Options o;
        o.configPath = tmp.path() + u"/dock.json"_s;
        o.modePath = tmp.path() + u"/desktop.json"_s;
        o.appDirs = {QStringLiteral(TAOS_DOCK_FIXTURES "/applications")};
        o.watch = false;
        o.engine = u"sway"_s;
        o.swaySocket = tmp.path() + u"/none"_s;
        dock = std::make_unique<DockController>(o);
        dock->setOutputSize(QSize(1280, 720));
        dock->setThemeStyle(u"pills"_s, false);
        pill = std::make_unique<PillClient>(bus.connect(u"cli%1"_s.arg(seat)));
        pill->setAnswerGuardMs(400);
        dock->attachPill(pill.get());
        pill->start();

        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Theme", &theme);
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Dock", dock.get());
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "DockSettings", dock->settings());
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Pill", pill.get());
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Network", &stub);
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Audio", &stub);
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Bluetooth", &stub);
        engine = std::make_unique<QQmlEngine>();
        engine->addImageProvider(u"dockicon"_s, new DockIconProvider(&theme));
        view = std::make_unique<QQuickView>(engine.get(), nullptr);
        view->setResizeMode(QQuickView::SizeRootObjectToView);
        view->resize(dock->layout().surface);
        view->setSource(QUrl::fromLocalFile(QStringLiteral(TAOS_DOCK_QML_DIR "/Dock.qml")));
        if (!view->errors().isEmpty()) return false;
        QObject::connect(dock.get(), &DockController::layoutChanged, view.get(),
                         [this] { view->resize(dock->layout().surface); });
        view->show();
        return true;
    }
    QQuickItem *item(const QString &name) { return findVisual(view->rootObject(), name); }
    /// Draw, wait until the item rests, then click it (and after the pill's swap guard).
    void click(const QString &name) {
        QTest::qWait(450);
        QPointF at, was(-1, -1);
        for (int i = 0; i < 40; ++i) {
            view->resize(dock->layout().surface);
            view->grabWindow();
            QQuickItem *it = item(name);
            QVERIFY2(it, qPrintable(name));
            at = it->mapToScene(QPointF(it->width() / 2, it->height() / 2));
            if (at == was) break;
            was = at;
            QTest::qWait(60);
        }
        QTest::mouseClick(view.get(), Qt::LeftButton, Qt::NoModifier, at.toPoint());
    }
    quint32 ask(int rowId, const QString &id) {
        r.fake.control(u"/__fake/config"_s, {{u"add_decision"_s, QJsonObject{{u"id"_s, id}, {u"type"_s, u"approve_deny"_s},
            {u"question"_s, u"Q %1?"_s.arg(id)}}}});
        QJsonObject row = decisionRow(rowId, id);
        row[u"message"_s] = u"Q %1?"_s.arg(id);
        r.fake.push(notificationFrame(u"tr-%1"_s.arg(rowId), row));
        [&] { QTRY_VERIFY_WITH_TIMEOUT(!r.find(u"Q %1?"_s.arg(id)).isEmpty(), 5000); }();
        return r.idOf(u"Q %1?"_s.arg(id));
    }
    void expire() {
        clock += 60000;
        popups->tick(clock);
        QTest::qWait(300);
    }
    /// An app on this computer raises a notification.
    void appNotifies(quint32 id, const QString &summary, const QString &body) {
        const Notification n = fromNotify(u"Messages"_s, id, u"c-%1"_s.arg(id), {}, {}, summary, body, {}, {}, -1,
                                          QDateTime::currentSecsSinceEpoch());
        r.hub.show({}, n, {});
    }
};
}  // namespace

#define UP(d)                                                \
    QVERIFY(d.up());                                         \
    QTRY_VERIFY_WITH_TIMEOUT(d.pill->connected(), 5000);     \
    QVERIFY(d.r.watch());                                    \
    QTRY_VERIFY_WITH_TIMEOUT(d.r.feed->streaming(), 5000)

class DockWaitingTest : public QObject {
    Q_OBJECT
private slots:
    void a_question_stays_in_the_pill_and_a_message_still_leaves() {
        Desk d;
        UP(d);
        d.r.fake.push(notificationFrame(u"tr-plain"_s, {{u"id"_s, 903}, {u"title"_s, u"Backup"_s},
            {u"message"_s, u"Backup finished"_s}, {u"source"_s, u"backup"_s}}));
        QTRY_COMPARE_WITH_TIMEOUT(d.pill->kind(), u"notification"_s, 5000);
        d.expire();
        QTRY_COMPARE_WITH_TIMEOUT(d.pill->kind(), u"rest"_s, 3000);
        const quint32 id = d.ask(901, u"a"_s);
        QTRY_COMPARE_WITH_TIMEOUT(d.pill->kind(), u"question"_s, 3000);
        d.expire();
        QCOMPARE(d.pill->kind(), u"question"_s);
        QVERIFY(d.r.hub.isLive(id));
    }

    void the_first_of_two_is_answered_elsewhere_and_the_second_is_answered_here() {
        Desk d;
        UP(d);
        const quint32 a = d.ask(901, u"a"_s);
        const quint32 b = d.ask(902, u"b"_s);
        QTRY_COMPARE_WITH_TIMEOUT(d.pill->notifyId(), b, 3000);
        d.r.fake.push({{u"type"_s, u"decision.answered"_s}, {u"id"_s, u"ev-b"_s},
                       {u"payload"_s, QJsonObject{{u"decision_id"_s, u"b"_s}, {u"status"_s, u"answered"_s}}}});
        QTRY_COMPARE_WITH_TIMEOUT(d.pill->notifyId(), a, 5000);
        QVERIFY(!d.popups->contains(u"fd:%1"_s.arg(b)));
        d.click(u"pillAction:approve"_s);
        QTRY_COMPARE_WITH_TIMEOUT(d.r.fake.get(u"/api/decisions/a"_s)[u"status"_s].toString(), u"answered"_s, 5000);
        QTRY_COMPARE_WITH_TIMEOUT(d.pill->kind(), u"rest"_s, 5000);
    }

    void the_older_one_behind_is_answered_elsewhere_and_the_shown_one_stays() {
        Desk d;
        UP(d);
        const quint32 a = d.ask(901, u"a"_s);
        QTRY_VERIFY_WITH_TIMEOUT(d.item(u"pillAction:approve"_s), 3000); // the first one's buttons are drawn
        d.view->grabWindow();
        const quint32 b = d.ask(902, u"b"_s);
        QTRY_COMPARE_WITH_TIMEOUT(d.pill->notifyId(), b, 3000);
        d.r.fake.push({{u"type"_s, u"decision.withdrawn"_s}, {u"id"_s, u"ev-a"_s},
                       {u"payload"_s, QJsonObject{{u"decision_id"_s, u"a"_s}, {u"status"_s, u"withdrawn"_s}}}});
        QTRY_VERIFY_WITH_TIMEOUT(!d.r.hub.isLive(a), 5000);
        QCOMPARE(d.pill->notifyId(), b);
        d.click(u"pillAction:approve"_s);
        QTRY_COMPARE_WITH_TIMEOUT(d.r.fake.get(u"/api/decisions/b"_s)[u"status"_s].toString(), u"answered"_s, 5000);
        QTRY_COMPARE_WITH_TIMEOUT(d.pill->kind(), u"rest"_s, 5000);
    }

    void a_code_outlives_its_popup_and_copy_puts_it_on_the_clipboard() {
        Desk d;
        UP(d);
        QGuiApplication::clipboard()->clear();
        // Offscreen never reports that the selection is held: the real clipboard is written and read back instead.
        // The pill's own clipboard write; offscreen never reports the selection as held, so only that answer is made here.
        d.pill->setClipboard({}, [] { return QGuiApplication::clipboard()->text() == kCode; });
        d.appNotifies(7, u"Sign in"_s, u"Your login code is "_s + kCode);
        QTRY_COMPARE_WITH_TIMEOUT(d.pill->kind(), u"code"_s, 3000);
        d.expire();
        QVERIFY2(d.pill->kind() == u"code"_s, qPrintable(d.pill->kind()));
        d.click(u"pillCodeCopy"_s);
        QTRY_VERIFY_WITH_TIMEOUT(QGuiApplication::clipboard()->text() == kCode, 3000);
        // Marked so that clipboard histories leave it out.
        QCOMPARE(QGuiApplication::clipboard()->mimeData()->data(u"x-kde-passwordManagerHint"_s), QByteArray("secret"));
        QTRY_COMPARE_WITH_TIMEOUT(d.pill->kind(), u"rest"_s, 3000);
    }

    void a_code_is_shown_over_a_waiting_question_and_the_question_comes_back() {
        Desk d;
        UP(d);
        d.pill->setClipboard([](const QString &) {}, [] { return true; });
        d.ask(901, u"a"_s);
        QTRY_COMPARE_WITH_TIMEOUT(d.pill->kind(), u"question"_s, 3000);
        d.appNotifies(7, u"Sign in"_s, u"Your login code is "_s + kCode);
        QTRY_COMPARE_WITH_TIMEOUT(d.pill->kind(), u"code"_s, 3000);
        d.click(u"pillCodeCopy"_s);
        QTRY_COMPARE_WITH_TIMEOUT(d.pill->kind(), u"question"_s, 3000);
    }

    void a_message_is_seen_while_a_question_waits_and_the_question_comes_back() {
        Desk d;
        UP(d);
        const quint32 id = d.ask(901, u"a"_s);
        QTRY_COMPARE_WITH_TIMEOUT(d.pill->notifyId(), id, 3000);
        d.appNotifies(7, u"Anna"_s, u"Lunch at one?"_s);
        QTRY_COMPARE_WITH_TIMEOUT(d.pill->kind(), u"notification"_s, 3000);
        d.expire();
        QTRY_COMPARE_WITH_TIMEOUT(d.pill->notifyId(), id, 3000);
        d.click(u"pillAction:approve"_s);
        QTRY_COMPARE_WITH_TIMEOUT(d.r.fake.get(u"/api/decisions/a"_s)[u"status"_s].toString(), u"answered"_s, 5000);
    }

    void an_app_that_takes_its_notification_back_takes_the_code_too() {
        Desk d;
        UP(d);
        d.appNotifies(7, u"Sign in"_s, u"Your login code is "_s + kCode);
        QTRY_COMPARE_WITH_TIMEOUT(d.pill->kind(), u"code"_s, 3000);
        d.expire();
        d.r.hub.appClosed({}, 7);
        QTRY_COMPARE_WITH_TIMEOUT(d.pill->kind(), u"rest"_s, 3000);
    }
};

QTEST_MAIN(DockWaitingTest)
#include "test_dockwaiting.moc"
