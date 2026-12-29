// SPDX-License-Identifier: AGPL-3.0-or-later
// The Window menu as a screen reader hears it: the rows of windowmenu.cpp in the real AppMenuList.qml.
#include <QAccessible>
#include <QQuickItem>
#include <QQuickView>
#include <QtQml>
#include <QtTest>

#include "appmenu/windowmenu.h"
#include "theme.h"
#include "thememanager.h"

namespace {
QQuickItem *find(QQuickItem *at, const QString &name) {
    if (at->objectName() == name) return at;
    for (QQuickItem *c : at->childItems())
        if (QQuickItem *f = find(c, name)) return f;
    return nullptr;
}
}  // namespace

class TestWindowMenuQml : public QObject {
    Q_OBJECT
    std::unique_ptr<QQuickView> view;

    QAccessibleInterface *row(const QString &id) {
        QQuickItem *item = find(view->rootObject(), QStringLiteral("menuRow_") + id);
        return item ? QAccessible::queryAccessibleInterface(item) : nullptr;
    }

private slots:
    void rowsSayWhatTheyAreAndWhyNot() {
        static Theme theme;
        static ThemeManager::Options opts;
        static ThemeManager themes(&theme, opts);
        QString err;
        QVERIFY2(themes.start(&err), qPrintable(err));
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Theme", &theme);
        const WindowState w{true, true, false, true, true, true, {QStringLiteral("d1")}};
        const QVariantList rows = WindowMenu::rows(w, {{"d1", "Desktop 1"}, {"d2", "Desktop 2"}},
                                                   {{"DP-1", "Left"}}, QStringLiteral("DP-1"));
        view = std::make_unique<QQuickView>();
        view->setInitialProperties({{"rows", rows}});
        view->setSource(QUrl::fromLocalFile(QStringLiteral(TAOS_BAR_QML_DIR "/AppMenuList.qml")));
        QCOMPARE(view->status(), QQuickView::Ready);
        view->show();

        QAccessibleInterface *minimise = row(QStringLiteral("win.minimise"));
        QVERIFY(minimise);
        QCOMPARE(minimise->role(), QAccessible::MenuItem);
        QCOMPARE(minimise->text(QAccessible::Name), QStringLiteral("Minimise"));
        QCOMPARE(minimise->text(QAccessible::Description), QString());

        QAccessibleInterface *full = row(QStringLiteral("win.maximise"));
        QVERIFY(full);
        QCOMPARE(full->role(), QAccessible::CheckBox);
        QVERIFY(full->state().checked);
        QCOMPARE(full->text(QAccessible::Description), QStringLiteral("unavailable, Its size is fixed"));

        QAccessibleInterface *desktops = row(QStringLiteral("win.desktops"));
        QVERIFY(desktops);
        QCOMPARE(desktops->text(QAccessible::Description), QStringLiteral("submenu"));
        QAccessibleInterface *screens = row(QStringLiteral("win.screens"));
        QVERIFY(screens);
        QCOMPARE(screens->text(QAccessible::Description), QStringLiteral("unavailable, There is only one screen"));
        QCOMPARE(row(QStringLiteral("win.close"))->text(QAccessible::Name), QStringLiteral("Close Window"));
    }
};
QTEST_MAIN(TestWindowMenuQml)
#include "test_windowmenu_qml.moc"
