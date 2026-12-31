// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QAccessible>
#include <QGuiApplication>
#include <QQmlEngine>
#include <QQuickItem>
#include <QAbstractItemModel>
#include <QQuickView>
#include <QRegularExpression>
#include <QtTest>
#include <memory>

#include "actionmenu.h"
#include "appmenu.h"
#include "controller.h"
#include "glass.h"
#include "iconprovider.h"
#include "launcher_test_pointer_support.h"
#include "menucontroller.h"
#include "theme.h"
#include "thememanager.h"

using namespace taos;
using namespace taos::search;
using taos::launcher::Controller;

class TestPhoneWords : public QObject {
    Q_OBJECT
    QTemporaryDir m_tmp;
    Theme m_theme;
    std::unique_ptr<ThemeManager> m_themes;
    std::unique_ptr<Style> m_style;
    SearchEngine m_engine;
    std::shared_ptr<Frecency> m_frec;
    std::shared_ptr<AppsProvider> m_apps;
    std::shared_ptr<AppMenu> m_menu;
    std::unique_ptr<Controller> m_c;
    std::unique_ptr<QQmlEngine> m_qml;
    std::unique_ptr<QQuickView> m_view;
    QStringList m_said;

    void load(const QString &style) {
        m_view.reset();
        m_c->setStyleOverride(style);
        m_c->setQuery("");
        m_c->show();
        m_said.clear();
        m_view = std::make_unique<QQuickView>(m_qml.get(), nullptr);
        m_view->setResizeMode(QQuickView::SizeRootObjectToView);
        m_view->resize(style == "phone" ? QSize(390, 800) : QSize(1280, 800));
        m_view->setSource(QUrl("qrc:/taos/launcher/qml/Launcher.qml"));
        QCOMPARE(m_view->status(), QQuickView::Ready);
        m_view->show();
        QVERIFY(QTest::qWaitForWindowActive(m_view.get()));
        QTest::qWait(120);
    }

    auto *mc() { return m_c->menuController(); }

    // Everything a person can read or hear: the text on screen and what a screen reader says for each part.
    static void collect(QQuickItem *item, QStringList &out) {
        if (!item || !item->isVisible()) return;
        out << item->property("text").toString();
        if (QAccessibleInterface *a = QAccessible::queryAccessibleInterface(item))
            out << a->text(QAccessible::Name) << a->text(QAccessible::Description);
        const auto kids = item->childItems();
        for (QQuickItem *c : kids) collect(c, out);
    }
    QString words() {
        QStringList out;
        collect(m_view->contentItem(), out);
        out << m_said;
        m_said.clear();
        out.removeAll(QString());
        return out.join('\n');
    }
    static QString keyWord(const QString &text) {
        static const QRegularExpression re("\\b(enter|escape|esc|return|(right.)?click|ctrl|alt|shift|meta|tab|arrow keys?)\\b", QRegularExpression::CaseInsensitiveOption);
        const auto m = re.match(text);
        return m.hasMatch() ? text.mid(qMax(0, m.capturedStart() - 40), 80) : QString();
    }
    int restartRow() {
        auto *pm = qobject_cast<QAbstractItemModel *>(mc()->powerModel());
        for (int i = 0; i < pm->rowCount(); ++i)
            for (int r = Qt::UserRole; r < Qt::UserRole + 8; ++r)
                if (pm->data(pm->index(i, 0), r).toString() == "Restart") return i;
        return -1;
    }

private slots:
    void initTestCase() {
        ThemeManager::Options o;
        o.pinnedTheme = "graphite";
        o.pinnedVariant = "light";
        o.watch = false;
        o.reduceMotion = true;
        o.appearancePath = m_tmp.path() + "/appearance.json";
        m_themes = std::make_unique<ThemeManager>(&m_theme, o);
        QString err;
        QVERIFY2(m_themes->start(&err), qPrintable(err));
        m_style = std::make_unique<Style>(&m_theme);

        QDir().mkpath(m_tmp.path() + "/apps");
        QFile f(m_tmp.path() + "/apps/a.desktop");
        QVERIFY(f.open(QIODevice::WriteOnly));
        f.write("[Desktop Entry]\nType=Application\nName=Alpha\nExec=true\nCategories=Network;\n");
        f.close();
        m_frec = std::make_shared<Frecency>(m_tmp.path() + "/f.json");
        m_apps = std::make_shared<AppsProvider>(m_frec, QStringList{ m_tmp.path() + "/apps" }, "C", QStringList{});
        m_engine.addProvider(m_apps);
        m_engine.addProvider(std::make_shared<pointertest::ListProvider>());
        m_apps->prepare();
        m_menu = std::make_shared<AppMenu>(m_apps, m_frec, AppMenu::Paths{ m_tmp.path() + "/start.json", m_tmp.path() + "/dock.json" }, false);
        m_c = std::make_unique<Controller>(&m_engine, m_frec);
        m_c->setMenu(m_menu, std::make_shared<ActionMenu>([](const QString &) { return true; }));
        connect(m_c.get(), &Controller::noticeChanged, this, [this] { m_said << m_c->notice(); });
        m_c->show();
        QQmlEngine::setObjectOwnership(m_c.get(), QQmlEngine::CppOwnership);
        qmlRegisterSingletonInstance("Taos.Launcher", 1, 0, "Style", m_style.get());
        qmlRegisterSingletonInstance("Taos.Launcher", 1, 0, "Launcher", m_c.get());
        m_qml = std::make_unique<QQmlEngine>();
        m_qml->addImageProvider("icon", new taos::launcher::IconProvider());
    }

    void thePhoneNamesNoKey() {
        load("phone");
        QString w = words();
        QVERIFY2(w.contains("Press and hold an app to add it to the home screen"), qPrintable(w));
        QCOMPARE(keyWord(w), QString());

        m_view->rootObject()->setProperty("ctrlHeld", true);   // a keyboard may be paired, its names still stay away
        m_c->setQuery("q");
        QTRY_VERIFY(words().contains("q-0"));
        QCOMPARE(keyWord(words()), QString());
        m_view->rootObject()->setProperty("ctrlHeld", false);
        m_c->setQuery("");

        // only the first tap: a second one would really restart the computer that runs this test
        const int restart = restartRow();
        QVERIFY(restart >= 0);
        m_c->setQuery(">");
        QTRY_VERIFY(mc()->actionsMode());
        auto *list = qobject_cast<QAbstractItemModel *>(mc()->actionModel());
        for (int i = 0; i < list->rowCount() && mc()->actionPath().isEmpty(); ++i) {
            if (list->data(list->index(i, 0), list->roleNames().key("actionId")).toString() != "system") continue;
            mc()->setActionIndex(i);
            mc()->enter();
        }
        QCOMPARE(mc()->actionPath(), QStringList{ "system" });
        mc()->quickAction("system/restart");
        w = words();
        QVERIFY2(w.contains("Restart: tap again to confirm"), qPrintable(w));   // on screen
        QVERIFY2(w.contains("Restart, tap again to confirm"), qPrintable(w));   // for a screen reader
        QVERIFY2(w.contains("Tap again to confirm: Restart"), qPrintable(w));   // said
        QCOMPARE(keyWord(w), QString());
        m_c->setQuery("");
        QCOMPARE(mc()->confirmId(), QString());   // or the next one would be the second tap

        m_c->setQuery(">");
        QTRY_VERIFY(mc()->actionsMode());
        mc()->quickAction("system/restart");
        w = words();
        QVERIFY2(w.contains("Tap again to confirm: Restart"), qPrintable(w));
        QCOMPARE(keyWord(w), QString());
        // a list inside the list: "Back" is a button there, since there is no Escape
        auto *am = qobject_cast<QAbstractItemModel *>(mc()->actionModel());
        QVERIFY(am);
        for (int i = 0; i < am->rowCount() && mc()->actionPath().isEmpty(); ++i) {
            const auto names = am->roleNames();
            if (!am->data(am->index(i, 0), names.key("isGroup")).toBool()) continue;
            mc()->setActionIndex(i);
            mc()->enter();
        }
        QVERIFY(!mc()->actionPath().isEmpty());
        w = words();
        QVERIFY2(w.contains("Back"), qPrintable(w));
        QCOMPARE(keyWord(w), QString());
        auto *back = m_view->rootObject()->findChild<QQuickItem *>("actionsBack");
        QVERIFY(back && back->isVisible());
        QTest::mouseClick(m_view.get(), Qt::LeftButton, {}, back->mapToScene(QPointF(back->width() / 2, back->height() / 2)).toPoint());
        QVERIFY(mc()->actionPath().isEmpty());
        m_c->setQuery("");

        mc()->openContextFor("all", 0);
        QVERIFY(mc()->contextOpen());
        QCOMPARE(keyWord(words()), QString());
        mc()->closeContext();
    }

    void theDesktopKeepsItsWords() {
        load("centered");
        const QString grid = words();
        QVERIFY2(grid.contains("Nothing is pinned yet. Right click an app and choose Pin to menu."), qPrintable(grid));
        const int restart = restartRow();
        QVERIFY(restart >= 0);
        mc()->openPower();
        mc()->runPower(restart);
        const QString w = words();
        QVERIFY2(w.contains("Restart: confirm"), qPrintable(w));
        QVERIFY2(w.contains("Restart, press Enter again to confirm"), qPrintable(w));
        QVERIFY2(w.contains("Press Enter again to confirm: Restart"), qPrintable(w));
        mc()->closePower();
    }

    void cleanup() {
        m_c->hide();
        m_c->closeFinished();
        m_view.reset();
    }
    void cleanupTestCase() { m_qml.reset(); }
};

QTEST_MAIN(TestPhoneWords)
#include "launcher_test_phone_words.moc"
