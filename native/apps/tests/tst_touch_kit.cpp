// SPDX-License-Identifier: AGPL-3.0-or-later
// The touch walk's own checks: its two controls, a real finger just outside the drawn box for each kind of
// pressable, the clipped and covered cases, and the list of apps it covers.
#include <QQmlComponent>
#include <QQmlContext>
#include <QDirIterator>
#include <QAccessible>
#include <QPointingDevice>
#include <QRegularExpression>

#include <taosqt/qmlregister.h>
#include "kitprobe.h"
#include "touchwalk.h"

using namespace Qt::StringLiterals;

#ifndef SURVIVAL_BUILT
#define SURVIVAL_BUILT 0
#endif

namespace {
// Every folder under native/apps that holds QML, and the test that walks it (empty: not walked, with the reason).
struct App {
    const char *folder, *test, *note;
};
const App kApps[] = {
    {"activity", "activity/tests/tst_activity_touch.cpp", ""},
    {"agents", "agents/tests/tst_agents_touch.cpp", ""},
    {"calculator", "calculator/tests/tst_calculator_touch.cpp", ""},
    {"calendar", "calendar/tests/tst_calendar_touch.cpp", ""},
    {"channels", "channels/tests/tst_channels_touch.cpp", ""},
    {"memory", "memory/tests/tst_memory_touch.cpp", ""},
    {"cluster", "cluster/tests/tst_cluster_touch.cpp", ""},
    {"common", "", "the shared kit, not an app: walked inside the apps that use it"},
    {"decisions", "tests/tst_touch_apps.cpp", ""},
    {"messages", "messages/tests/tst_messages_touch.cpp", ""},
    {"notifications", "tests/tst_touch_apps.cpp", ""},
    {"models", "models/tests/tst_providers_touch.cpp", ""},
    {"projects", "projects/tests/tst_projects_touch.cpp", ""},
    {"routines", "routines/tests/tst_routines_touch.cpp", ""},
    {"settings", "settings/tests/tst_settings_touch.cpp", ""},
    {"setup", "setup/tests/tst_setup_touch.cpp", ""},
    {"store", "store/tests/tst_store_touch.cpp", ""},
    {"survival", "", "no walk written yet: it needs libzim and zlib to build"},
    {"taostask", "taostask/tests/tst_taostask_touch.cpp", ""},
    {"weather", "weather/tests/tst_weather_touch.cpp", ""},
};

const char *kScene = "Item { anchors.fill: parent\n"
    "MouseArea { objectName: \"area\"; x: 100; y: 100; width: 30; height: 30; property int n: 0; onClicked: n++; TouchTarget {} }\n"
    "MouseArea { objectName: \"bare-area\"; x: 300; y: 100; width: 30; height: 30; property int n: 0; onClicked: n++ }\n"
    "Item { objectName: \"tap\"; x: 100; y: 300; width: 30; height: 30; property int n: 0\n"
    "  TapHandler { onTapped: parent.n++ } TouchTarget {} }\n"
    "Item { objectName: \"bare-tap\"; x: 300; y: 300; width: 30; height: 30; property int n: 0\n"
    "  TapHandler { onTapped: parent.n++ } }\n"
    "TaosButton { objectName: \"button\"; x: 100; y: 500; text: \"New\"; compact: true; property int n: 0; onClicked: n++ }\n"
    "C.AbstractButton { objectName: \"bare-button\"; x: 300; y: 500; width: 60; height: 26; property int n: 0; onClicked: n++ }\n"
    "}";
} // namespace

class TstTouchKit : public QObject
{
    Q_OBJECT
    std::unique_ptr<QPointingDevice> m_finger;

    void finger(QQuickWindow *w, const QPoint &at)
    {
        QTest::touchEvent(w, m_finger.get()).press(1, at, w);
        QTest::touchEvent(w, m_finger.get()).release(1, at, w);
        QTest::qWait(30);
    }
    static const touch::Row *rowFor(const QList<touch::Row> &rows, const QString &name)
    {
        for (const touch::Row &r : rows)
            if (r.label.startsWith(u'#' + name + u' ') || r.label == u'#' + name)
                return &r;
        return nullptr;
    }

private Q_SLOTS:
    void initTestCase()
    {
        m_finger.reset(QTest::createTouchDevice());
        KitProbe k;
        const QString error = touch::controls(&k.engine);
        QVERIFY2(error.isEmpty(), qPrintable(error));
    }

    void aDisabledControlIsSaidByName()
    {
        KitProbe k;
        auto win = k.window(540, 1200, u"TaosButton { x: 100; y: 100; text: \"Off\"; objectName: \"off\"; enabled: false }\n"
                                       "TaosButton { x: 100; y: 300; text: \"On\" }"_s);
        QVERIFY(win);
        const touch::Result r = touch::walk(win.get(), u"(kit)"_s, u"disabled"_s);
        QVERIFY2(r.error.isEmpty(), qPrintable(r.error));
        QCOMPARE(r.phone.pressables, 1);
        QCOMPARE(r.phone.disabled.size(), 1);
        QVERIFY2(r.phone.disabled.first().contains(u"#off Off"_s), qPrintable(r.phone.disabled.first()));
    }

    // a list taller than its cap stays in the window and opens at the current choice, with rows of minHit on a phone
    void aLongComboListFitsAndShowsTheChoice_data()
    {
        QTest::addColumn<int>("y");
        QTest::newRow("near the top") << 100;
        QTest::newRow("near the bottom") << 1130;
    }
    void aLongComboListFitsAndShowsTheChoice()
    {
        QFETCH(int, y);
        Taos::registerQmlTypes();   // PhoneChrome: without it the style takes this for a desktop
        KitProbe k;
        auto win = k.window(540, 1200, u"TaosCombo { x: 100; y: %1; width: 250; currentIndex: 25\n"
                                       "model: Array.from({length: 30}, (v, i) => \"choice \" + i) }"_s.arg(y));
        QVERIFY(win);
        QQuickItem *combo = win->contentItem()->childItems().constFirst();
        QVERIFY(combo->inherits("QQuickComboBox"));
        auto *popup = combo->property("popup").value<QObject *>();
        QMetaObject::invokeMethod(popup, "open");
        QTest::qWait(400);
        auto *list = popup->property("contentItem").value<QQuickItem *>();
        QQuickItem *row = nullptr;
        QMetaObject::invokeMethod(list, "itemAtIndex", Q_RETURN_ARG(QQuickItem *, row), Q_ARG(int, 25));
        QVERIFY2(row, "the current choice has no row: the list did not scroll to it");
        const QRectF shown = touch::sceneRect(list), current = touch::sceneRect(row);
        QVERIFY2(QRectF(0, 0, 540, 1200).contains(shown), qPrintable(u"the list leaves the window: y %1 h %2"_s.arg(shown.y()).arg(shown.height())));
        QVERIFY2(shown.adjusted(-0.5, -0.5, 0.5, 0.5).contains(current), "the current choice is not in view");
        QVERIFY2(row->height() >= 44, qPrintable(u"a row is %1 high"_s.arg(row->height())));
        QMetaObject::invokeMethod(popup, "close");
    }

    // every row of an open drop down says what it stands for, whatever the model is made of
    void aComboRowShowsItsText_data()
    {
        QTest::addColumn<QString>("model");
        QTest::newRow("objects with a text role") << u"textRole: \"name\"; model: [{id: 1, name: \"Alpha\"}, {id: 2, name: \"Beta\"}]"_s;
        QTest::newRow("strings") << u"model: [\"Alpha\", \"Beta\"]"_s;
        QTest::newRow("list model with roles") << u"textRole: \"title\"; model: ListModel {\n"
                                                  "ListElement { title: \"Alpha\"; size: 1 }\nListElement { title: \"Beta\"; size: 2 } }"_s;
    }
    void aComboRowShowsItsText()
    {
        QFETCH(QString, model);
        QTest::failOnWarning(QRegularExpression(u"Unable to assign"_s));
        Taos::registerQmlTypes();
        KitProbe k;
        auto win = k.window(540, 1200, u"TaosCombo { x: 100; y: 100; width: 250; %1 }"_s.arg(model));
        QVERIFY(win);
        QQuickItem *combo = win->contentItem()->childItems().constFirst();
        auto *popup = combo->property("popup").value<QObject *>();
        QMetaObject::invokeMethod(popup, "open");
        QTest::qWait(400);
        auto *list = popup->property("contentItem").value<QQuickItem *>();
        const QStringList want{u"Alpha"_s, u"Beta"_s};
        for (int i = 0; i < want.size(); ++i) {
            QQuickItem *row = nullptr;
            QMetaObject::invokeMethod(list, "itemAtIndex", Q_RETURN_ARG(QQuickItem *, row), Q_ARG(int, i));
            QVERIFY(row);
            auto *content = row->property("contentItem").value<QQuickItem *>();
            QCOMPARE(content->property("text").toString(), want.at(i));
            QVERIFY(content->isVisible() && content->property("paintedWidth").toReal() > 0);
            QAccessibleInterface *spoken = QAccessible::queryAccessibleInterface(row);
            QVERIFY(spoken);
            QCOMPARE(spoken->text(QAccessible::Name), want.at(i));
        }
        QMetaObject::invokeMethod(popup, "close");
    }

    void everyFolderWithQmlIsOnTheList()
    {
        const QDir apps(QStringLiteral(APPS_SRC_DIR));
        QStringList withQml, listed;
        for (const QString &folder : apps.entryList(QDir::Dirs | QDir::NoDotAndDotDot)) {
            QDirIterator it(apps.filePath(folder), {u"*.qml"_s}, QDir::Files, QDirIterator::Subdirectories);
            if (it.hasNext())
                withQml << folder;
        }
        for (const App &a : kApps) {
            listed << QString::fromLatin1(a.folder);
            const QString test = QString::fromLatin1(a.test);
            if (test.isEmpty()) {
                QString note = QString::fromLatin1(a.note);
                if (qstrcmp(a.folder, "survival") == 0)
                    note += SURVIVAL_BUILT ? u" (they are present here)"_s : u" (not found here)"_s;
                touch::notWalked(QString::fromLatin1(a.folder), note);
            } else {
                QVERIFY2(apps.exists(test), qPrintable(u"no touch test: "_s + test));
            }
        }
        // states native/ci/shots.sh reaches that no walk sets up yet
        const char *const states[][2] = {
            {"notifications", "empty"},
            {"activity", "unavailable, restart done, restart error"},
            {"messages", "channel list failed to load"},
            {"projects", "lanes view, board with filters set, controller unreachable"},
            {"settings", "GPU model confirm, app group, no GPU cards, Bluetooth plugin panel, plugins list"},
        };
        for (const auto &s : states)
            touch::notWalked(QString::fromLatin1(s[0]) + u" states: "_s + QString::fromLatin1(s[1]),
                             u"reached by native/ci/shots.sh, no walk written yet"_s);
        withQml.sort();
        listed.sort();
        QCOMPARE(withQml, listed);
    }

    // The walk's verdict and a finger have to agree, just outside each drawn box.
    void aFingerJustOutsideTheDrawnBox_data()
    {
        QTest::addColumn<QString>("name");
        QTest::addColumn<bool>("reaches");
        QTest::newRow("MouseArea") << u"area"_s << true;
        QTest::newRow("bare MouseArea") << u"bare-area"_s << false;
        QTest::newRow("TapHandler") << u"tap"_s << true;
        QTest::newRow("bare TapHandler") << u"bare-tap"_s << false;
        QTest::newRow("button") << u"button"_s << true;
        QTest::newRow("bare button") << u"bare-button"_s << false;
    }
    void aFingerJustOutsideTheDrawnBox()
    {
        QFETCH(QString, name);
        QFETCH(bool, reaches);
        KitProbe k;
        // made through make(), so that the scene can bring its own import
        const QString qml = u"import QtQuick.Controls.Basic as C\nimport Taos.Style 1.0\nWindow { width: 540; height: 1200; color: \"white\"\n%1\n}"_s
                                .arg(QString::fromLatin1(kScene));
        std::unique_ptr<QObject> root = k.make(qml);
        auto *w = qobject_cast<QQuickWindow *>(root.get());
        QVERIFY(w);
        w->show();
        QVERIFY(QTest::qWaitForWindowExposed(w));
        QTest::qWait(100);
        auto *t = itemNamed(w->contentItem(), name);
        QVERIFY(t);
        const QPointF mid = t->mapToScene(QPointF(t->width() / 2, t->height() / 2));
        finger(w, mid.toPoint());
        QCOMPARE(t->property("n").toInt(), 1);   // the finger arrives at all
        QTest::qWait(500);                       // not a double tap
        finger(w, QPoint(int(mid.x()), int(t->y()) - 4));
        QCOMPARE(t->property("n").toInt(), reaches ? 2 : 1);
        const touch::Result r = touch::walk(w, u"(kit)"_s, u"kinds"_s);
        QVERIFY2(r.error.isEmpty(), qPrintable(r.error));
        const touch::Row *row = rowFor(r.phone.rows, name);
        QCOMPARE(row == nullptr, reaches);
        if (row)
            QCOMPARE(row->group, u"small"_s);
    }

    void stackedNeighboursAreListedAsCovered()
    {
        KitProbe k;
        auto w = k.window(540, 1200,
                          u"TaosButton { objectName: \"above\"; x: 100; y: 100; text: \"New\"; compact: true; property int n: 0; onClicked: n++ }\n"
                          "TaosButton { objectName: \"below\"; x: 100; y: 128; text: \"New\"; compact: true; property int n: 0; onClicked: n++ }"_s);
        QVERIFY(w);
        const touch::Result r = touch::walk(w.get(), u"(kit)"_s, u"covered"_s);
        const touch::Row *row = rowFor(r.phone.rows, u"above"_s);
        QVERIFY(row);
        QCOMPARE(row->group, u"covered"_s);
        QVERIFY(!rowFor(r.phone.rows, u"below"_s));
        auto *above = itemNamed(w->contentItem(), u"above"_s), *below = itemNamed(w->contentItem(), u"below"_s);
        finger(w.get(), QPoint(120, 130));   // 4 px under the upper one, inside its 44 px box
        QCOMPARE(above->property("n").toInt(), 0);
        QCOMPARE(below->property("n").toInt(), 1);
    }

    // Whatever lies over part of a button's reach, the walk and the finger have to agree on who gets the press.
    void whatLiesInFront_data()
    {
        QTest::addColumn<QString>("front");
        QTest::newRow("Rectangle") << u"Rectangle { x: 100; y: 128; width: 60; height: 20 }"_s;
        QTest::newRow("Text") << u"Text { x: 100; y: 128; width: 60; height: 20; text: \"words\" }"_s;
        QTest::newRow("Control") << u"C.Control { x: 100; y: 128; width: 60; height: 20 }"_s;
        QTest::newRow("Pane") << u"C.Pane { x: 100; y: 128; width: 60; height: 20 }"_s;
        QTest::newRow("Flickable") << u"Flickable { x: 100; y: 128; width: 60; height: 20; contentHeight: 100; contentWidth: 60 }"_s;
        QTest::newRow("still Flickable") << u"Flickable { x: 100; y: 128; width: 60; height: 20; interactive: false }"_s;
        QTest::newRow("TextInput") << u"TextInput { x: 100; y: 128; width: 60; height: 20 }"_s;
        QTest::newRow("disabled MouseArea") << u"MouseArea { x: 100; y: 128; width: 60; height: 20; enabled: false }"_s;
    }
    void whatLiesInFront()
    {
        QFETCH(QString, front);
        KitProbe k;
        const QString qml = u"import QtQuick.Controls.Basic as C\nimport Taos.Style 1.0\nWindow { width: 540; height: 1200; color: \"white\"\n"
                            "TaosButton { objectName: \"under\"; x: 100; y: 100; text: \"New\"; compact: true; property int n: 0; onClicked: n++ }\n"
                            "%1\n}"_s.arg(front);
        std::unique_ptr<QObject> root = k.make(qml);
        auto *w = qobject_cast<QQuickWindow *>(root.get());
        QVERIFY(w);
        w->show();
        QVERIFY(QTest::qWaitForWindowExposed(w));
        QTest::qWait(100);
        auto *under = itemNamed(w->contentItem(), u"under"_s);
        finger(w, QPoint(120, 130));
        const bool fingerReaches = under->property("n").toInt() == 1;
        const touch::Result r = touch::walk(w, u"(kit)"_s, u"front"_s);
        const touch::Row *row = rowFor(r.phone.rows, u"under"_s);
        QCOMPARE(row == nullptr, fingerReaches);
    }

    // A full-window sheet, even one whose own small control takes the middle: what is under it is not this page.
    void whatIsUnderASheetIsNotCounted()
    {
        KitProbe k;
        auto w = k.window(540, 1200,
                          u"TaosButton { objectName: \"under\"; x: 100; y: 100; text: \"New\"; compact: true }\n"
                          "Item { anchors.fill: parent; MouseArea { x: 90; y: 90; width: 80; height: 50 } }"_s);
        QVERIFY(w);
        const touch::Result r = touch::walk(w.get(), u"(kit)"_s, u"sheet"_s);
        QVERIFY(!rowFor(r.phone.rows, u"under"_s));
        QCOMPARE(r.phone.behind.size(), 1);
        QCOMPARE(r.phone.pressables, 1);
        // the same window passes only when the page says it has a sheet
        QVERIFY(touch::check(w.get(), u"(kit)"_s, u"sheet"_s, true).isEmpty());
        QVERIFY(touch::check(w.get(), u"(kit)"_s, u"no-sheet"_s).contains(u"no declared sheet"_s));
    }

    // The same where the sheet's own button lies wholly within a covered card: that is not a button of the card.
    void aSheetsButtonOverACardIsNotTheCardsOwn()
    {
        KitProbe k;
        auto w = k.window(540, 1200,
                          u"MouseArea { objectName: \"card\"; x: 100; y: 300; width: 300; height: 200 }\n"
                          "MouseArea { anchors.fill: parent; MouseArea { x: 200; y: 378; width: 100; height: 44 } }"_s);
        QVERIFY(w);
        const touch::Result r = touch::walk(w.get(), u"(kit)"_s, u"sheet"_s);
        QVERIFY2(!rowFor(r.phone.rows, u"card"_s), "listed");
        QCOMPARE(r.phone.behind.size(), 1);
    }

    // The desktop walk can fail: in a compact window a TouchTarget does reach past its box, and it must say so.
    void theDesktopWalkSeesAReachPastTheBox()
    {
        KitProbe k;
        const QString body = u"TaosButton { x: 100; y: 100; text: \"New\"; compact: true }"_s;
        auto narrow = k.window(540, 1200, body);
        QVERIFY(narrow);
        int checked = 0;
        QStringList bad;
        touch::desktopWalk(narrow->contentItem(), checked, bad);
        QCOMPARE(checked, 1);
        QCOMPARE(bad.size(), 1);
    }

    // The walk dresses the window as the phone does; without the phone's variable the same window has its title bar.
    void theTitleBarIsGoneAsOnThePhone()
    {
        KitProbe k;
        Taos::registerQmlTypes();   // the title bar needs the window controls
        auto o = k.make(u"import Taos.Style 1.0\nTaosWindow { width: 540; height: 1200; visible: true }"_s);
        auto *w = qobject_cast<QQuickWindow *>(o.get());
        QVERIFY(w);
        QVERIFY(touch::showsTitleBar(w->contentItem()));
        qunsetenv("TAOS_PHONE_CHROME");
        touch::toPhone(w);
        const bool withoutTheVariable = touch::showsTitleBar(w->contentItem());
        qputenv("TAOS_PHONE_CHROME", "1");
        QVERIFY(withoutTheVariable);
        touch::toPhone(w);
        QVERIFY(!touch::showsTitleBar(w->contentItem()));
    }

    // A list keeps the delegates it has put away, where they were and still "visible". No finger reaches one, so the
    // walk neither lists them nor lets them take a press. A real touch holds that, so the walk's model is Qt's and not
    // ours; an item written into the list by hand, in the same place, is pressed and does count as covering.
    void rowsAListHasPutAwayAreNotThere_data()
    {
        QTest::addColumn<bool>("putAway");
        QTest::newRow("a put-away delegate over a live row") << true;
        QTest::newRow("control: an ordinary item over a live row") << false;
    }
    void rowsAListHasPutAwayAreNotThere()
    {
        QFETCH(bool, putAway);
        KitProbe k;
        auto w = k.window(540, 1200,
                          u"ListView { id: list; objectName: \"list\"; width: 540; height: 420; clip: true; reuseItems: true; cacheBuffer: 0\n"
                          "  boundsBehavior: Flickable.StopAtBounds; model: 200\n"
                          "  delegate: MouseArea { required property int index; property int n: 0; width: 540; height: 60; onClicked: n++ } }"_s);
        QVERIFY(w);
        QQuickItem *list = itemNamed(w->contentItem(), u"list"_s);
        QVERIFY(list);
        QTest::qWait(200);
        for (int y = 300; y <= 3000; y += 300) {
            list->setProperty("contentY", y);
            QTest::qWait(20);
        }
        list->setProperty("contentY", 6000);
        QTest::qWait(200);
        QQuickItem *content = list->property("contentItem").value<QQuickItem *>();
        QQuickItem *live = nullptr, *away = nullptr;
        QMetaObject::invokeMethod(list, "itemAtIndex", Q_RETURN_ARG(QQuickItem *, live), Q_ARG(int, 101));
        for (QQuickItem *c : content->childItems())
            if (touch::isPooled(c))
                away = c;
        QVERIFY2(live, "row 101 is not there: the case is not set up");
        QVERIFY2(away, "the list put nothing away: the case is not set up");
        QVERIFY(away->isVisible() && away->isEnabled());

        std::unique_ptr<QObject> ordinary;
        QQuickItem *over = away;
        if (!putAway) {
            QQmlComponent made(qmlEngine(list));
            // it asks for the attached object too, so only the view's own mark can tell it from a delegate
            made.setData("import QtQuick\nMouseArea { property int n: 0; property var v: ListView.view; width: 540; height: 60; onClicked: n++ }", QUrl());
            ordinary.reset(made.create(qmlContext(list)));
            over = qobject_cast<QQuickItem *>(ordinary.get());
            QVERIFY2(over, qPrintable(made.errorString()));
            over->setParentItem(content);
            QVERIFY(!touch::isPooled(over));
        }
        over->setY(live->y());
        over->setZ(1);
        QTest::qWait(50);

        const QPoint at = live->mapToScene(QPointF(270, 30)).toPoint();
        finger(w.get(), at);
        QCOMPARE(live->property("n").toInt(), putAway ? 1 : 0);
        QCOMPARE(over->property("n").toInt(), putAway ? 0 : 1);
        QCOMPARE(touch::topAt(w->contentItem(), at), putAway ? live : over);

        const touch::Result r = touch::walk(w.get(), u"(kit)"_s, u"pooled"_s);
        const bool covered = std::any_of(r.phone.rows.cbegin(), r.phone.rows.cend(), [](const touch::Row &row) { return row.group == u"covered"_s; });
        QCOMPARE(covered, !putAway);
        if (putAway)
            QVERIFY2(r.phone.rows.isEmpty(), qPrintable(QString::number(r.phone.rows.size())));
    }

    // The room a phone gets is for a phone: narrow AND told it is one. Every other value of the signal is "no".
    void phoneRoomIsForAPhoneOnly_data()
    {
        QTest::addColumn<QByteArray>("signal");
        QTest::addColumn<int>("width");
        QTest::addColumn<bool>("yes");
        QTest::newRow("on and narrow") << QByteArray("1") << 540 << true;
        QTest::newRow("on and wide") << QByteArray("1") << 720 << false;
        QTest::newRow("off and narrow") << QByteArray() << 540 << false;
        QTest::newRow("0") << QByteArray("0") << 540 << false;
        QTest::newRow("true") << QByteArray("true") << 540 << false;
    }
    void phoneRoomIsForAPhoneOnly()
    {
        QFETCH(QByteArray, signal);
        QFETCH(int, width);
        QFETCH(bool, yes);
        const auto restore = qScopeGuard([] { qputenv("TAOS_PHONE_CHROME", "1"); });
        if (signal.isNull())
            qunsetenv("TAOS_PHONE_CHROME");
        else
            qputenv("TAOS_PHONE_CHROME", signal);
        Taos::registerQmlTypes();
        KitProbe k;   // a new engine: the style asks again
        auto o = k.make(u"import Taos.Style 1.0\nQtObject { property bool has: typeof TaosStyle.phoneRoom === \"function\"\n"
                        "  property bool style: has && TaosStyle.phoneRoom(%1)\n  property bool look: has && Look.phoneRoom(%1) }"_s.arg(width));
        QVERIFY(o);
        QVERIFY2(o->property("has").toBool(), "there is no TaosStyle.phoneRoom");
        QCOMPARE(o->property("style").toBool(), yes);
        QCOMPARE(o->property("look").toBool(), yes);
    }

    // The whole target is tried, not the square in its middle: a loss at one end, along one side or at one corner
    // of a big control is a loss, and the row names the side.
    void aLossAwayFromTheMiddleIsListed_data()
    {
        QTest::addColumn<QString>("body");
        QTest::addColumn<QString>("side");
        const auto with = [](const char *control, const char *neighbour) {
            return u"MouseArea { objectName: \"mine\"; %1 }\nMouseArea { %2 }"_s.arg(QString::fromLatin1(control), QString::fromLatin1(neighbour));
        };
        const char *wide = "x: 100; y: 300; width: 300; height: 44", *tall = "x: 100; y: 300; width: 60; height: 300";
        QTest::newRow("right end") << with(wide, "x: 390; y: 300; width: 60; height: 44") << u"right end 10 px"_s;
        QTest::newRow("left end") << with(wide, "x: 50; y: 300; width: 60; height: 44") << u"left end 10 px"_s;
        QTest::newRow("bottom") << with(tall, "x: 100; y: 590; width: 60; height: 60") << u"bottom 10 px"_s;
        QTest::newRow("one corner") << with("x: 100; y: 300; width: 300; height: 100", "x: 390; y: 250; width: 60; height: 60")
                                    << u"top-right corner 10x10 px"_s;
    }
    void aLossAwayFromTheMiddleIsListed()
    {
        QFETCH(QString, body);
        QFETCH(QString, side);
        KitProbe k;
        auto w = k.window(540, 1200, body);
        QVERIFY(w);
        const touch::Result r = touch::walk(w.get(), u"(kit)"_s, u"edges"_s);
        QVERIFY2(r.error.isEmpty(), qPrintable(r.error));
        const touch::Row *row = rowFor(r.phone.rows, u"mine"_s);
        QVERIFY2(row, "not listed");
        QCOMPARE(row->group, u"covered"_s);
        QVERIFY2(row->by.contains(side), qPrintable(row->by));
        QCOMPARE(r.phone.rows.size(), 1);
    }

    // "Inside" excuses the 44 px of the inner control and no more: a reach that takes its whole parent is a loss.
    void aReachThatSwallowsItsParentIsListed_data()
    {
        QTest::addColumn<QString>("body");
        QTest::newRow("a mask far past 44 px")
            << u"MouseArea { objectName: \"mine\"; x: 100; y: 300; width: 300; height: 100\n"
               "MouseArea { x: 135; y: 35; width: 30; height: 30\n"
               "containmentMask: QtObject { function contains(p: point) : bool { return p.x > -200 && p.x < 230 && p.y > -100 && p.y < 130 } } } }"_s;
        QTest::newRow("44 px that is the whole parent")
            << u"MouseArea { objectName: \"mine\"; x: 100; y: 300; width: 44; height: 44\n"
               "MouseArea { x: 14; y: 14; width: 16; height: 16; TouchTarget {} } }"_s;
    }
    void aReachThatSwallowsItsParentIsListed()
    {
        QFETCH(QString, body);
        KitProbe k;
        std::unique_ptr<QObject> root = k.make(u"import Taos.Style 1.0\nWindow { width: 540; height: 1200; color: \"white\"\n%1\n}"_s.arg(body));
        auto *w = qobject_cast<QQuickWindow *>(root.get());
        QVERIFY(w);
        w->show();
        QVERIFY(QTest::qWaitForWindowExposed(w));
        const touch::Result r = touch::walk(w, u"(kit)"_s, u"swallowed"_s);
        QVERIFY2(r.error.isEmpty(), qPrintable(r.error));
        QCOMPARE(r.phone.pressables, 2);
        const touch::Row *row = rowFor(r.phone.rows, u"mine"_s);
        QVERIFY2(row, "not listed");
        QCOMPARE(row->group, u"covered"_s);
    }

    // A scroll bar takes a touch at the end of a row also while it is not drawn, on a list that fits as well. The
    // finger and the walk have to agree. A bar that is not interactive takes nothing (QQuickScrollBar clears the
    // accepted buttons and touch events), and there is no bar in the last row.
    void aFingerAtTheEdgeUnderAScrollBarThatIsNotShown_data()
    {
        QTest::addColumn<QString>("list");
        QTest::addColumn<bool>("reaches");
        QTest::newRow("a list that scrolls") << u"contentHeight: 4000; C.ScrollBar.vertical: C.ScrollBar { objectName: \"bar\" }"_s << false;
        QTest::newRow("a list that fits") << u"contentHeight: 800; C.ScrollBar.vertical: C.ScrollBar { objectName: \"bar\"; policy: C.ScrollBar.AsNeeded }"_s << false;
        QTest::newRow("a bar that is not interactive") << u"contentHeight: 4000; C.ScrollBar.vertical: C.ScrollBar { objectName: \"bar\"; interactive: false }"_s << true;
        QTest::newRow("no bar") << u"contentHeight: 4000"_s << true;
    }
    void aFingerAtTheEdgeUnderAScrollBarThatIsNotShown()
    {
        QFETCH(QString, list);
        QFETCH(bool, reaches);
        KitProbe k;
        std::unique_ptr<QObject> root = k.make(u"import QtQuick.Controls.Basic as C\nWindow { width: 540; height: 1200; color: \"white\"\n"
                                               "Flickable { width: 540; height: 1200; boundsBehavior: Flickable.StopAtBounds; %1\n"
                                               "MouseArea { objectName: \"row\"; y: 100; width: 540; height: 60; property int n: 0; onClicked: n++ } } }"_s.arg(list));
        auto *w = qobject_cast<QQuickWindow *>(root.get());
        QVERIFY(w);
        w->show();
        QVERIFY(QTest::qWaitForWindowExposed(w));
        QTest::qWait(100);
        auto *row = itemNamed(w->contentItem(), u"row"_s);
        QVERIFY(row);
        if (QQuickItem *bar = itemNamed(w->contentItem(), u"bar"_s)) {
            QVERIFY2(!bar->property("active").toBool(), "the bar is shown");
            auto *handle = bar->property("contentItem").value<QQuickItem *>();
            QVERIFY(handle);
            QCOMPARE(handle->opacity(), 0.0);
        }
        finger(w, QPoint(270, 130));
        QCOMPARE(row->property("n").toInt(), 1);   // the finger arrives at all
        QTest::qWait(500);                         // not a double tap
        finger(w, QPoint(537, 130));
        QCOMPARE(row->property("n").toInt(), reaches ? 2 : 1);
        const touch::Result r = touch::walk(w, u"(kit)"_s, u"scroll-bar"_s);
        QVERIFY2(r.error.isEmpty(), qPrintable(r.error));
        QCOMPARE(rowFor(r.phone.rows, u"row"_s) == nullptr, reaches);
    }

    // The bars as the pages bind them. On a phone a bar takes no finger and a finger still flicks the list, also one
    // that starts where the bar is drawn. A narrow desktop window keeps the style's bar: interactive, 6 px wide.
    void aScrollBarTakesNoFingerOnAPhoneOnly_data()
    {
        QTest::addColumn<QString>("view");
        QTest::addColumn<bool>("phone");
        const QString attached = u"Flickable { objectName: \"view\"; anchors.fill: parent; contentHeight: 4000\n"
                                 "C.ScrollBar.vertical: C.ScrollBar { interactive: Look.phoneRoom(Window.width) ? false : undefined } }"_s;
        const QString scrollView = u"C.ScrollView { objectName: \"view\"; anchors.fill: parent\n"
                                   "C.ScrollBar.vertical.interactive: TaosStyle.phoneRoom(Window.width) ? false : undefined\n"
                                   "Item { implicitWidth: 100; implicitHeight: 4000 } }"_s;
        QTest::newRow("an attached bar, phone") << attached << true;
        QTest::newRow("an attached bar, narrow desktop") << attached << false;
        QTest::newRow("a ScrollView, phone") << scrollView << true;
        QTest::newRow("a ScrollView, narrow desktop") << scrollView << false;
    }
    void aScrollBarTakesNoFingerOnAPhoneOnly()
    {
        QFETCH(QString, view);
        QFETCH(bool, phone);
        const auto restore = qScopeGuard([] { qputenv("TAOS_PHONE_CHROME", "1"); });
        if (!phone)
            qunsetenv("TAOS_PHONE_CHROME");
        Taos::registerQmlTypes();
        KitProbe k;   // a new engine: the style asks again
        std::unique_ptr<QObject> root = k.make(u"import QtQuick.Controls.Basic as C\nimport Taos.Style 1.0\n"
                                               "Window { width: 540; height: 1200; color: \"white\"\n%1 }"_s.arg(view));
        auto *w = qobject_cast<QQuickWindow *>(root.get());
        QVERIFY(w);
        w->show();
        QVERIFY(QTest::qWaitForWindowExposed(w));
        QTest::qWait(100);
        QQuickItem *item = itemNamed(w->contentItem(), u"view"_s);
        QVERIFY(item);
        QQuickItem *flick = item->inherits("QQuickFlickable") ? item : item->property("contentItem").value<QQuickItem *>();
        QVERIFY(flick);
        QQuickItem *bar = nullptr;
        QList<QQuickItem *> below{item};
        while (!bar && !below.isEmpty()) {
            QQuickItem *i = below.takeFirst();
            below += i->childItems();
            if (i->inherits("QQuickScrollBar") && i->property("orientation").toInt() == Qt::Vertical)
                bar = i;
        }
        QVERIFY(bar);
        auto *handle = bar->property("contentItem").value<QQuickItem *>();
        QVERIFY(handle);
        QCOMPARE(bar->property("interactive").toBool(), !phone);
        QCOMPARE(handle->implicitWidth(), phone ? 2.0 : 6.0);
        if (!phone)
            return;
        QTest::touchEvent(w, m_finger.get()).press(1, QPoint(537, 900), w);
        for (int y = 860; y >= 300; y -= 40) {
            QTest::qWait(16);
            QTest::touchEvent(w, m_finger.get()).move(1, QPoint(537, y), w);
        }
        QTest::touchEvent(w, m_finger.get()).release(1, QPoint(537, 300), w);
        QTRY_VERIFY2(flick->property("contentY").toReal() > 200, qPrintable(QString::number(flick->property("contentY").toReal())));
        w->resize(1440, 900);
        QTRY_COMPARE(bar->property("interactive").toBool(), true);
    }

    // A bar's `interactive` follows the phone, not the width: keyed on the width it would take a narrow desktop
    // window's mouse drag away.
    void noInteractiveBindingFollowsTheWidth()
    {
        static const QRegularExpression byWidth(u"\\binteractive\\s*:[^;}\\n]*isCompact"_s);
        static const QRegularExpression byPhone(u"\\binteractive\\s*:[^;}\\n]*phoneRoom"_s);
        QStringList bad;
        int good = 0;
        QDirIterator it(QStringLiteral(APPS_SRC_DIR), {u"*.qml"_s}, QDir::Files, QDirIterator::Subdirectories);
        while (it.hasNext()) {
            QFile f(it.next());
            QVERIFY2(f.open(QIODevice::ReadOnly), qPrintable(f.fileName()));
            const QString text = QString::fromUtf8(f.readAll());
            if (byWidth.match(text).hasMatch())
                bad << f.fileName();
            good += byPhone.match(text).hasMatch();
        }
        QVERIFY2(good > 0, "no binding found: nothing was looked at");
        QVERIFY2(bad.isEmpty(), qPrintable(bad.join(u", "_s)));
    }

    // Two strips lost to the same neighbour are two losses: one box round both would name neither.
    void twoStripsLostToOneNeighbourAreNamedApart()
    {
        KitProbe k;
        auto w = k.window(540, 1200,
                          u"MouseArea { x: 50; y: 250; width: 400; height: 130 }\n"
                          "MouseArea { objectName: \"mine\"; x: 100; y: 300; width: 300; height: 30 }"_s);
        QVERIFY(w);
        const touch::Result r = touch::walk(w.get(), u"(kit)"_s, u"two-strips"_s);
        const touch::Row *row = rowFor(r.phone.rows, u"mine"_s);
        QVERIFY2(row, "not listed");
        QVERIFY2(row->by.contains(u"top 7 px"_s) && row->by.contains(u"bottom 7 px"_s), qPrintable(row->by));
    }

    // What is not a loss: a small control inside a big one, with its own reach; and targets that only touch.
    void whatIsNotALoss_data()
    {
        QTest::addColumn<QString>("body");
        QTest::newRow("a button inside a row")
            << u"MouseArea { x: 100; y: 300; width: 300; height: 44\n"
               "MouseArea { x: 270; y: 7; width: 30; height: 30; TouchTarget {} } }"_s;
        QTest::newRow("a button over a row")
            << u"MouseArea { x: 100; y: 300; width: 300; height: 44 }\n"
               "MouseArea { x: 370; y: 307; width: 30; height: 30; TouchTarget {} }"_s;
        // only what is in view counts: a clip that leaves 44 px or more takes nothing a finger needs
        QTest::newRow("a big control half cut by a clip")
            << u"Item { x: 100; y: 300; width: 300; height: 60; clip: true\n"
               "MouseArea { width: 300; height: 120 } }\n"
               "MouseArea { x: 100; y: 600; width: 100; height: 44 }"_s;
        QTest::newRow("two targets that touch")
            << u"MouseArea { x: 100; y: 300; width: 100; height: 26; TouchTarget {} }\n"
               "MouseArea { x: 100; y: 344; width: 100; height: 26; TouchTarget {} }"_s;
    }
    void whatIsNotALoss()
    {
        QFETCH(QString, body);
        KitProbe k;
        // made through make(), so that TouchTarget can be imported
        std::unique_ptr<QObject> root = k.make(u"import Taos.Style 1.0\nWindow { width: 540; height: 1200; color: \"white\"\n%1\n}"_s.arg(body));
        auto *w = qobject_cast<QQuickWindow *>(root.get());
        QVERIFY(w);
        w->show();
        QVERIFY(QTest::qWaitForWindowExposed(w));
        const touch::Result r = touch::walk(w, u"(kit)"_s, u"no-loss"_s);
        QVERIFY2(r.error.isEmpty(), qPrintable(r.error));
        QCOMPARE(r.phone.pressables, 2);
        QVERIFY2(r.phone.rows.isEmpty(), r.phone.rows.isEmpty() ? "" : qPrintable(r.phone.rows.first().by));
    }

    // A disabled control takes no press, so it is no loss now; the walk still names it.
    void aDisabledNeighbourIsNamedNotFailed()
    {
        KitProbe k;
        auto w = k.window(540, 1200,
                          u"MouseArea { x: 100; y: 300; width: 300; height: 44 }\n"
                          "MouseArea { x: 390; y: 300; width: 60; height: 44; enabled: false }"_s);
        QVERIFY(w);
        const touch::Result r = touch::walk(w.get(), u"(kit)"_s, u"latent"_s);
        QVERIFY(r.phone.rows.isEmpty());
        QCOMPARE(r.phone.latent.size(), 1);
    }

    // Content below the fold of a list can be scrolled to: that is no loss, whatever its size.
    void whatCanBeScrolledToIsNotALoss()
    {
        KitProbe k;
        auto w = k.window(540, 1200,
                          u"Flickable { x: 0; y: 0; width: 540; height: 400; clip: true; contentWidth: 540; contentHeight: 1400\n"
                          "MouseArea { objectName: \"mine\"; x: 100; y: 100; width: 300; height: 900 } }"_s);
        QVERIFY(w);
        const touch::Result r = touch::walk(w.get(), u"(kit)"_s, u"scrolled"_s);
        QVERIFY2(r.phone.rows.isEmpty(), r.phone.rows.isEmpty() ? "" : qPrintable(r.phone.rows.first().by));
        QCOMPARE(r.phone.pressables, 1);
    }

    void aClipAncestorIsListedAsClipped()
    {
        KitProbe k;
        auto w = k.window(540, 1200,
                          u"Item { x: 100; y: 100; width: 200; height: 26; clip: true\n"
                          "TaosButton { objectName: \"cut\"; text: \"New\"; compact: true; property int n: 0; onClicked: n++ } }"_s);
        QVERIFY(w);
        const touch::Result r = touch::walk(w.get(), u"(kit)"_s, u"clipped"_s);
        const touch::Row *row = rowFor(r.phone.rows, u"cut"_s);
        QVERIFY(row);
        QCOMPARE(row->group, u"clipped"_s);
        finger(w.get(), QPoint(120, 95));
        QCOMPARE(itemNamed(w->contentItem(), u"cut"_s)->property("n").toInt(), 0);
    }

    void aPassiveHandlerOverlayDoesNotHideAButton()
    {
        KitProbe k;
        auto w = k.window(540, 1200,
                          u"Item { anchors.fill: parent\n"
                          "TaosButton { objectName: \"btn\"; x: 100; y: 100; text: \"Open\" }\n"
                          "Item { anchors.fill: parent; z: 20; PointHandler { target: null } HoverHandler {} } }"_s);
        QVERIFY(w);
        const touch::Result r = touch::walk(w.get(), u"(kit)"_s, u"passive-overlay"_s);
        QVERIFY2(r.error.isEmpty(), qPrintable(r.error));
        QVERIFY2(r.phone.behind.isEmpty(), qPrintable(r.phone.behind.join(u"; "_s)));
        QCOMPARE(r.phone.pressables, 1);
    }

    void aPassiveHandlerOverlayWithTapHandlerIsReported()
    {
        KitProbe k;
        auto w = k.window(540, 1200,
                          u"Item { anchors.fill: parent\n"
                          "TaosButton { objectName: \"btn\"; x: 100; y: 100; text: \"Open\" }\n"
                          "Item { anchors.fill: parent; z: 20; PointHandler { target: null } TapHandler {} } }"_s);
        QVERIFY(w);
        const touch::Result r = touch::walk(w.get(), u"(kit)"_s, u"passive-plus-tap"_s);
        QVERIFY2(r.error.isEmpty(), qPrintable(r.error));
        QVERIFY2(!r.phone.behind.isEmpty(), "expected TapHandler overlay to hide the button");
    }

    void anOpaqueMouseAreaOverlayIsReported()
    {
        KitProbe k;
        auto w = k.window(540, 1200,
                          u"Item { anchors.fill: parent\n"
                          "TaosButton { objectName: \"btn\"; x: 100; y: 100; text: \"Open\" }\n"
                          "MouseArea { anchors.fill: parent; z: 20 } }"_s);
        QVERIFY(w);
        const touch::Result r = touch::walk(w.get(), u"(kit)"_s, u"mousearea-overlay"_s);
        QVERIFY2(r.error.isEmpty(), qPrintable(r.error));
        QVERIFY2(!r.phone.behind.isEmpty(), "expected MouseArea overlay to hide the button");
    }
};

TOUCH_MAIN(TstTouchKit)
#include "tst_touch_kit.moc"
