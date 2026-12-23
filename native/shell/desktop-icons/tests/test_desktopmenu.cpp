// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QtTest>

#include "desktopitems.h"
#include "desktopmenu.h"
#include "iconsenv.h"
#include "iconsettings.h"

// The menu rows are the agent's view of the desktop too: ids, reasons and danger flags are the contract.
class TestDesktopMenu : public QObject {
    Q_OBJECT
    static QJsonObject byId(const QJsonArray &rows, const QString &id) {
        for (const QJsonValue &v : rows) {
            const QJsonObject o = v.toObject();
            if (o.value("id").toString() == id) return o;
            const QJsonObject inner = byId(o.value("rows").toArray(), id);
            if (!inner.isEmpty()) return inner;
        }
        return {};
    }
private slots:
    void backgroundRows() {
        IconsHome h;
        const QVector<DesktopItem> all = DesktopItems::scan(IconSettings());
        const QJsonArray rows = DesktopMenu::rows(all, {}, IconSettings(), 0);
        for (const char *id : {"desktop.new-folder", "desktop.paste", "desktop.arrange", "desktop.arrange:kind", "desktop.icon-size:large",
                               "desktop.show-icons", "desktop.wallpaper", "desktop.display", "desktop.keep-arranged"})
            QVERIFY2(!byId(rows, id).isEmpty(), id);
        const QJsonObject paste = byId(rows, "desktop.paste");
        QCOMPARE(paste.value("enabled").toBool(), false);
        QVERIFY(!paste.value("reason").toString().isEmpty());   // a disabled row says why
        QCOMPARE(byId(rows, "desktop.arrange:name").value("checked").toBool(), true);
        QCOMPARE(byId(rows, "desktop.show-icons").value("style").toString(), QStringLiteral("switch"));
        QCOMPARE(byId(DesktopMenu::rows(all, {}, IconSettings(), 2), "desktop.paste").value("enabled").toBool(), true);
        QCOMPARE(rows.first().toObject().value("kind").toString(), QStringLiteral("action"));   // no forced header row
    }
    void fileRowsAndTrashRows() {
        IconsHome h;
        h.write("plan.txt");
        const QVector<DesktopItem> all = DesktopItems::scan(IconSettings());
        const QJsonArray file = DesktopMenu::rows(all, {"plan.txt"}, IconSettings(), 0);
        QVERIFY(!byId(file, "file.open").isEmpty());
        QVERIFY(!byId(file, "file.rename").isEmpty());
        QCOMPARE(byId(file, "file.trash").value("danger").toBool(), true);
        QCOMPARE(byId(file, "file.rename").value("shortcut").toString(), QStringLiteral("F2"));
        const QJsonArray home = DesktopMenu::rows(all, {"home"}, IconSettings(), 0);
        QVERIFY(byId(home, "file.trash").isEmpty());    // Home cannot be thrown away
        QVERIFY(byId(home, "file.rename").isEmpty());
        const QJsonArray trash = DesktopMenu::rows(all, {"trash"}, IconSettings(), 0);
        const QJsonObject empty = byId(trash, "trash.empty");
        QCOMPARE(empty.value("danger").toBool(), true);
        QCOMPARE(empty.value("enabled").toBool(), false);   // an empty trash: disabled, with the reason
        QVERIFY(!empty.value("reason").toString().isEmpty());
        QCOMPARE(file.last().toObject().value("kind").toString() == QStringLiteral("separator"), false);
    }
    void runArrangeClearsPositions() {
        IconsHome h;
        LiveIconSettings live(h.settings(), false);
        QVERIFY(live.update([](IconSettings *s) { s->positions["DP-1"]["home"] = QPoint(4, 4); }));
        const auto r = DesktopMenu::run("desktop.arrange:kind", {}, DesktopItems::scan(live.get()), &live);
        QVERIFY2(r.ok, qPrintable(r.error));
        IconSettings back;
        QVERIFY(IconSettingsFile::read(h.settings(), &back));
        QCOMPARE(back.sort, QStringLiteral("kind"));
        QVERIFY(back.positions.isEmpty());
    }
    void runRefusesAndHandsBackScreenSteps() {
        IconsHome h;
        h.write("plan.txt");
        LiveIconSettings live(h.settings(), false);
        const QVector<DesktopItem> all = DesktopItems::scan(live.get());
        QVERIFY(!DesktopMenu::run("desktop.explode", {}, all, &live).ok);
        QVERIFY(!DesktopMenu::run("file.open", {"missing.txt"}, all, &live).ok);
        QVERIFY(!DesktopMenu::run("file.trash", {"home"}, all, &live).ok);
        const auto rn = DesktopMenu::run("file.rename", {"plan.txt"}, all, &live);
        QVERIFY(rn.ok);
        QCOMPARE(rn.ui, QStringLiteral("rename:file:plan.txt"));
        const auto nf = DesktopMenu::run("desktop.new-folder", {}, all, &live);
        QVERIFY(nf.ok);
        QCOMPARE(nf.created, QStringLiteral("file:New folder"));
        QVERIFY(QFileInfo(h.desktop() + "/New folder").isDir());
    }
};

QTEST_GUILESS_MAIN(TestDesktopMenu)
#include "test_desktopmenu.moc"
