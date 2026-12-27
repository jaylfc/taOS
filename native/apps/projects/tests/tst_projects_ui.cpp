// SPDX-License-Identifier: AGPL-3.0-or-later
// The Projects app loaded in an offscreen engine against the fake controller: narrow and wide layouts, the
// keyboard path, the move menu on a long press, accessible names, the states, and the colour tokens.
#include <QAccessible>
#include <QDir>
#include <QFile>
#include <QRegularExpression>
#include <QTemporaryDir>

#include "apphost.h"

using namespace Qt::StringLiterals;

namespace {
QByteArray httpRaw(quint16 port, const char *method, const QByteArray &path, const QByteArray &body)
{
    QTcpSocket s;
    s.connectToHost(u"127.0.0.1"_s, port);
    if (!s.waitForConnected(3000))
        return {};
    s.write(QByteArray(method) + " " + path + " HTTP/1.1\r\nHost: x\r\nConnection: close\r\nContent-Length: "
            + QByteArray::number(body.size()) + "\r\n\r\n" + body);
    s.waitForBytesWritten(3000);
    QByteArray all;
    while (s.waitForReadyRead(3000))
        all += s.readAll();
    all += s.readAll();
    return all.mid(all.indexOf("\r\n\r\n") + 4);
}
QObject *objNamed(QQuickWindow *w, const QString &name)
{
    return w->findChild<QObject *>(name, Qt::FindChildrenRecursively);
}
QQuickItem *byName(QQuickWindow *w, const QString &name)
{
    return findItem(w->contentItem(), [&](QQuickItem *i) { return i->objectName() == name; });
}
QPoint centre(QQuickItem *i) { return i->mapToScene(QPointF(i->width() / 2, i->height() / 2)).toPoint(); }
void clickItem(QQuickWindow *w, QQuickItem *i) { QTest::mouseClick(w, Qt::LeftButton, {}, centre(i)); }
// The inspector slides in and a banner grows above its buttons: click only what has stopped moving.
void clickWhenStill(QQuickWindow *w, QQuickItem *i)
{
    QPoint last(-1, -1);
    waitFor([&] {
        const bool still = centre(i) == last;
        last = centre(i);
        if (!still)
            QTest::qWait(100);
        return still;
    });
    clickItem(w, i);
}
} // namespace

class TstProjectsUi : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    quint16 m_port = 0;
    AppHost *m_host = nullptr;
    QTemporaryDir m_cache;

    QJsonObject control(const QJsonObject &o)
    {
        return QJsonDocument::fromJson(httpRaw(m_port, "POST", "/__fake/projects", QJsonDocument(o).toJson(QJsonDocument::Compact))).object();
    }
    QQuickWindow *open(int w, int h)
    {
        QQuickWindow *win = m_host->load(u"qrc:/my.taos.projects/Main.qml"_s);
        if (!win)
            return nullptr;
        // these tests are about the board: no other tab, whichever are ready by now
        if (QObject *tabs = win->property("tabRegistry").value<QObject *>())
            tabs->setProperty("all", QVariantList());
        win->resize(w, h);
        win->requestActivate();
        return win;
    }
    QObject *engineOf(QQuickWindow *w) { return w->findChild<QObject *>(u"engine"_s); }
    bool ready(QQuickWindow *w)
    {
        QObject *e = engineOf(w);
        return e && waitFor([&] { return e->property("state").toString() == u"ready"_s && e->property("live").toBool() && e->property("readyCount").toInt() > 0; }, 15000);
    }
    QString firstReady(QQuickWindow *w)
    {
        QObject *e = engineOf(w);
        QObject *m = e->property("readyModel").value<QObject *>();
        QString id;
        QMetaObject::invokeMethod(m, "idAt", Q_RETURN_ARG(QString, id), Q_ARG(int, 0));
        return id;
    }

private Q_SLOTS:
    void initTestCase()
    {
        qputenv("TAOS_PROJECTS_CACHE", m_cache.path().toUtf8());
        m_fake = new FakeHost;
        QVERIFY2(m_fake->ok(), "fake projects controller did not start");
        m_port = m_fake->url().port();
        m_host = new AppHost(m_fake->url(), u"alex"_s, u"hunter2-secret-pw"_s, u"my.taos.projects"_s);
        QVERIFY(m_host->waitSignedIn());
    }
    void cleanupTestCase()
    {
        delete m_host;
        delete m_fake;
    }
    void init()
    {
        control({{u"seed"_s, true}, {u"unreachable"_s, false}, {u"forbid"_s, QJsonArray()}});
        for (const QString &f : QDir(m_cache.path()).entryList({u"*.json"_s}))
            QFile::remove(m_cache.path() + u'/' + f);
        QFile::remove(m_cache.path() + u"/hide-finished.ini"_s);   // each test starts with Hide finished off
    }

    void narrow_and_wide_layouts_load()
    {
        QQuickWindow *w = open(1280, 820);
        QVERIFY(w);
        QVERIFY(ready(w));
        QVERIFY(waitFor([&] { return byName(w, u"desktopLayout"_s) && byName(w, u"board"_s); }));
        QVERIFY(!byName(w, u"phoneLayout"_s));
        QVERIFY(byName(w, u"sidebar"_s));
        QVERIFY(byName(w, u"column-ready"_s));
        w->resize(390, 844);
        QVERIFY(waitFor([&] { return byName(w, u"phoneLayout"_s) != nullptr && byName(w, u"phoneTabs"_s) != nullptr; }));
        QVERIFY(waitFor([&] { return byName(w, u"desktopLayout"_s) == nullptr; }));
        w->resize(1280, 820);
        QVERIFY(waitFor([&] { return byName(w, u"desktopLayout"_s) != nullptr; }));
    }

    void keyboardPath_openClaimClose()
    {
        QQuickWindow *w = open(1280, 820);
        QVERIFY(w);
        QVERIFY(ready(w));
        QObject *e = engineOf(w);
        QVERIFY(waitFor([&] { return w->isActive() && byName(w, u"tile-"_s + firstReady(w)) != nullptr; }));
        const QString id = firstReady(w);
        QTest::keyClick(w, Qt::Key_Down); // the cursor lands on the first card
        QVERIFY(waitFor([&] { auto *t = byName(w, u"tile-"_s + id); return t && t->property("cursor").toBool(); }));
        QTest::keyClick(w, Qt::Key_Return); // Enter opens it beside the board
        QVERIFY(waitFor([&] { return e->property("selectedCardId").toString() == id; }));
        QVERIFY(waitFor([&] { auto *i = byName(w, u"cardInspector"_s); return i && i->isVisible(); }));
        QTest::keyClick(w, Qt::Key_C); // claim
        QVERIFY(waitFor([&] { return e->property("progressCount").toInt() == 6; }));
        QVERIFY(waitFor([&] {
            QVariantMap m;
            QMetaObject::invokeMethod(e, "cardInfo", Q_RETURN_ARG(QVariantMap, m), Q_ARG(QString, id));
            return m.value(u"status"_s).toString() == u"claimed"_s && !m.value(u"pending"_s).toBool();
        }));
        QTest::keyClick(w, Qt::Key_X); // close
        QVERIFY(waitFor([&] { return e->property("progressCount").toInt() == 5 && e->property("doneCount").toInt() == 2519; }));
        QTest::keyClick(w, Qt::Key_Escape); // closes the inspector
        QVERIFY(waitFor([&] { return e->property("selectedCardId").toString().isEmpty(); }));
        // N opens the new card dialog, / puts the cursor in the search field
        QTest::keyClick(w, Qt::Key_N);
        QVERIFY(waitFor([&] { auto *p = objNamed(w, u"newCardPopup"_s); return p && p->property("visible").toBool(); }));
        QTest::keyClick(w, Qt::Key_Escape);
        QVERIFY(waitFor([&] { auto *p = objNamed(w, u"newCardPopup"_s); return p && !p->property("visible").toBool(); }));
        QTest::keyClick(w, Qt::Key_Slash);
        QVERIFY(waitFor([&] { auto *s = byName(w, u"searchField"_s); return s && s->hasActiveFocus(); }));
    }

    void new_card_from_the_dialog()
    {
        QQuickWindow *w = open(1280, 820);
        QVERIFY(w);
        QVERIFY(ready(w));
        auto *btn = byName(w, u"newCardButton"_s);
        QVERIFY(btn);
        clickItem(w, btn);
        QVERIFY(waitFor([&] { auto *p = objNamed(w, u"newCardPopup"_s); return p && p->property("visible").toBool(); }));
        auto *title = byName(w, u"newTitle"_s);
        QVERIFY(title);
        title->forceActiveFocus();
        for (const QChar c : u"Ship the board"_s)
            QTest::keyClick(w, c.toLatin1());
        QTest::keyClick(w, Qt::Key_Return);
        QObject *e = engineOf(w);
        QVERIFY(waitFor([&] { return e->property("readyCount").toInt() == 258; }));
        QVERIFY(waitFor([&] { return !e->property("selectedCardId").toString().isEmpty(); })); // opened beside the board
    }

    void narrow_longPressOpensMoveMenu()
    {
        QQuickWindow *w = open(390, 844);
        QVERIFY(w);
        QVERIFY(ready(w));
        QVERIFY(waitFor([&] { return byName(w, u"phoneLayout"_s) != nullptr; }));
        const QString id = firstReady(w);
        QQuickItem *tile = nullptr;
        QVERIFY(waitFor([&] { tile = byName(w, u"tile-"_s + id); return tile && tile->isVisible() && tile->height() > 10; }));
        QTest::mousePress(w, Qt::LeftButton, {}, centre(tile) - QPoint(40, 0));
        QTest::qWait(900);
        QTest::mouseRelease(w, Qt::LeftButton, {}, centre(tile) - QPoint(40, 0));
        QQuickItem *list = nullptr;
        QVERIFY(waitFor([&] { list = byName(w, u"moveMenuList"_s); return list && list->isVisible(); }));
        // the menu offers Start and Mark done for a ready card, with 44 px or taller rows
        QCOMPARE(list->property("count").toInt(), 3);
        QVERIFY(list->property("contentHeight").toDouble() >= 3 * 44);
    }

    void phone_pager_counts_and_card_sheet()
    {
        QQuickWindow *w = open(390, 844);
        QVERIFY(w);
        QVERIFY(ready(w));
        QVERIFY(waitFor([&] { return byName(w, u"phoneLayout"_s) != nullptr; }));
        QObject *e = engineOf(w);
        QMetaObject::invokeMethod(e, "selectCard", Q_ARG(QString, firstReady(w)));
        QVERIFY(waitFor([&] { auto *s = byName(w, u"cardSheet"_s); return s && s->isVisible() && s->width() >= 380; }));
        QMetaObject::invokeMethod(e, "clearSelection");
        QVERIFY(waitFor([&] { auto *s = byName(w, u"cardSheet"_s); return s && !s->isVisible(); }));
    }

    void accessible_names_are_present()
    {
        QQuickWindow *w = open(1280, 820);
        QVERIFY(w);
        QVERIFY(ready(w));
        QQuickItem *tile = nullptr;
        QVERIFY(waitFor([&] { tile = byName(w, u"tile-"_s + firstReady(w)); return tile != nullptr; }));
        auto name = [](QQuickItem *i) {
            QAccessibleInterface *a = QAccessible::queryAccessibleInterface(i);
            return a ? a->text(QAccessible::Name) : QString();
        };
        QVERIFY2(name(tile).contains(u"ready"_s), qPrintable(name(tile)));
        QVERIFY(name(byName(w, u"column-ready"_s)).contains(u"Ready"_s));
        QVERIFY(name(byName(w, u"column-done"_s)).contains(u"2518"_s) || name(byName(w, u"column-done"_s)).contains(u"2,518"_s));
        QVERIFY(!name(byName(w, u"filterButton"_s)).isEmpty());
        QVERIFY(!name(byName(w, u"attentionStrip"_s)).isEmpty());
        QVERIFY(name(byName(w, u"liveDot"_s)).contains(u"Live"_s));
    }

    void editConflict_keepsMineShowsTheirs()
    {
        QQuickWindow *w = open(1280, 820);
        QVERIFY(w);
        QVERIFY(ready(w));
        QObject *e = engineOf(w);
        const QString id = firstReady(w);
        QMetaObject::invokeMethod(e, "selectCard", Q_ARG(QString, id));
        QQuickItem *edit = nullptr;
        QVERIFY(waitFor([&] { edit = byName(w, u"editButton"_s); return edit && edit->isVisible(); }));
        clickWhenStill(w, edit);
        auto *titleEdit = byName(w, u"titleEdit"_s);
        QVERIFY(waitFor([&] { return titleEdit->isVisible(); }));
        titleEdit->setProperty("text", u"My own title"_s);
        control({{u"act"_s, u"update"_s}, {u"task_id"_s, id}, {u"actor"_s, u"taos-dev"_s}, {u"patch"_s, QJsonObject{{u"title"_s, u"Their title"_s}}}});
        auto *banner = byName(w, u"conflictBanner"_s);
        QVERIFY(banner);
        QVERIFY(waitFor([&] { return banner->property("shown").toBool(); }));
        QCOMPARE(titleEdit->property("text").toString(), u"My own title"_s); // nothing is overwritten
        // keep mine: the notice goes, the text stays
        auto *keep = byName(w, u"keepMine"_s);
        QVERIFY(keep && keep->isVisible());
        clickWhenStill(w, keep);
        QVERIFY(waitFor([&] { return !banner->property("shown").toBool(); }));
        QCOMPARE(titleEdit->property("text").toString(), u"My own title"_s);
        // a second change shows the notice again; "Show theirs" takes their text
        control({{u"act"_s, u"update"_s}, {u"task_id"_s, id}, {u"actor"_s, u"taos-dev"_s}, {u"patch"_s, QJsonObject{{u"title"_s, u"Their second title"_s}}}});
        QVERIFY(waitFor([&] { return banner->property("shown").toBool() && banner->height() >= 34; }));
        auto *theirs = findItem(banner, [](QQuickItem *i) { return i->property("text").toString() == u"Show theirs"_s && i->isVisible(); });
        QVERIFY(theirs);
        clickWhenStill(w, theirs);
        QVERIFY(waitFor([&] { return titleEdit->property("text").toString() == u"Their second title"_s; }));
    }


    void switching_cards_while_editing_leaves_edit_mode()
    {
        QQuickWindow *w = open(1280, 820);
        QVERIFY(w);
        QVERIFY(ready(w));
        QObject *e = engineOf(w);
        QObject *m = e->property("readyModel").value<QObject *>();
        QString a, b;
        QMetaObject::invokeMethod(m, "idAt", Q_RETURN_ARG(QString, a), Q_ARG(int, 0));
        QMetaObject::invokeMethod(m, "idAt", Q_RETURN_ARG(QString, b), Q_ARG(int, 1));
        QMetaObject::invokeMethod(e, "selectCard", Q_ARG(QString, a));
        QQuickItem *edit = nullptr;
        QVERIFY(waitFor([&] { edit = byName(w, u"editButton"_s); return edit && edit->isVisible(); }));
        clickItem(w, edit);
        auto *titleEdit = byName(w, u"titleEdit"_s);
        QVERIFY(waitFor([&] { return titleEdit->isVisible(); }));
        QMetaObject::invokeMethod(e, "selectCard", Q_ARG(QString, b)); // another card, found stays true
        QVERIFY(waitFor([&] { return !titleEdit->isVisible(); }));
    }
    void states_unreachable_with_and_without_cache()
    {
        // without a cache: the state card with a way to try again, never a form
        control({{u"unreachable"_s, true}});
        QQuickWindow *w = open(1280, 820);
        QVERIFY(w);
        QVERIFY(waitFor([&] { auto *s = byName(w, u"stateCard"_s); return s && s->isVisible(); }, 20000));
        QVERIFY(!byName(w, u"board"_s) || !byName(w, u"board"_s)->isVisible());
        // with one: the board reads from the cache and says so
        control({{u"unreachable"_s, false}});
        QVERIFY(waitFor([&] { QObject *e = engineOf(w); return e->property("state").toString() == u"ready"_s; }, 40000));
        QTest::qWait(500);
        m_host->unload();
        control({{u"unreachable"_s, true}});
        w = open(1280, 820);
        QVERIFY(w);
        QVERIFY(waitFor([&] { auto *b = byName(w, u"staleBanner"_s); return b && b->property("shown").toBool(); }, 20000));
        auto *add = byName(w, u"newCardButton"_s);
        QVERIFY(add && !add->isEnabled());
        control({{u"unreachable"_s, false}});
    }

    void no_hard_coded_colours_in_the_app_or_its_shared_components()
    {
        QStringList dirs{QStringLiteral(PROJECTS_SRC_DIR), QStringLiteral(COMMON_QML_DIR)};
        // every QML file of every tab folder, whatever it is called
        QStringList tabDirs;
        for (const QString &d : QDir(QStringLiteral(PROJECTS_SRC_DIR)).entryList(QDir::Dirs | QDir::NoDotAndDotDot))
            if (QFile::exists(QStringLiteral(PROJECTS_SRC_DIR) + u'/' + d + u"/tab.cmake"_s))
                tabDirs << QStringLiteral(PROJECTS_SRC_DIR) + u'/' + d;
        QVERIFY(tabDirs.size() >= 12);
        dirs += tabDirs;
        const QStringList only{u"BoardTile"_s, u"Board"_s, u"Lanes"_s, u"Sidebar"_s, u"Toolbar"_s, u"FilterPanel"_s, u"AttentionStrip"_s,
                               u"StateCard"_s, u"CardInspector"_s, u"NewCard"_s, u"JumpPalette"_s, u"TrayPanel"_s, u"DesktopLayout"_s,
                               u"PhoneLayout"_s, u"Main"_s, u"Avatar"_s, u"StatusBanner"_s, u"CardTile"_s, u"BoardColumn"_s, u"MoveMenu"_s,
                               u"Inspector"_s, u"MembersPanel"_s, u"MembersList"_s, u"InviteForm"_s, u"InviteResult"_s, u"CopyField"_s,
                               u"TabStrip"_s, u"TabRegistry"_s};
        const QRegularExpression hex(u"[\"']#[0-9a-fA-F]{3,8}[\"']"_s);
        const QRegularExpression named(u"(color|border\\.color)\\s*:\\s*\"(white|black|red|green|blue|gray|grey|yellow|orange)\""_s);
        int files = 0;
        for (const QString &d : dirs)
            for (const QString &f : QDir(d).entryList({u"*.qml"_s}, QDir::Files)) {
                if (!tabDirs.contains(d) && !only.contains(f.chopped(4)))
                    continue;
                QFile file(d + u'/' + f);
                QVERIFY(file.open(QIODevice::ReadOnly));
                const QString src = QString::fromUtf8(file.readAll());
                QVERIFY2(!hex.match(src).hasMatch(), qPrintable(f + u" has a hex colour"_s));
                QVERIFY2(!named.match(src).hasMatch(), qPrintable(f + u" has a named colour"_s));
                ++files;
            }
        QVERIFY(files >= 25);
    }
    void hide_finished_removes_the_done_column_and_back()
    {
        QQuickWindow *w = open(1280, 820);
        QVERIFY(w);
        QVERIFY(ready(w));
        QObject *e = engineOf(w);
        // initially Done column exists and is visible
        auto *doneCol = byName(w, u"column-done"_s);
        QVERIFY(doneCol);
        QVERIFY(doneCol->property("visible").toBool());
        // open filter panel and toggle Hide finished
        auto *filterBtn = byName(w, u"filterButton"_s);
        QVERIFY(filterBtn);
        clickItem(w, filterBtn);
        // on desktop the filter panel is in a Popup (filterPop), not a Sheet
        QVERIFY(waitFor([&] { auto *p = w->findChild<QObject *>(u"filterPop"_s); return p && p->property("opened").toBool(); }));
        // the Pick has objectName "hideFinished"
        auto *hideFinishedPick = w->findChild<QObject *>(u"hideFinished"_s);
        QVERIFY(hideFinishedPick);
        QVERIFY(!hideFinishedPick->property("on").toBool());
        QMetaObject::invokeMethod(hideFinishedPick, "clicked");
        QVERIFY(waitFor([&] { return e->property("hideFinished").toBool(); }));
        QTest::qWait(500); // allow QML bindings to propagate
        QVERIFY(waitFor([&] { return !doneCol->property("visible").toBool(); }));
        QVERIFY(byName(w, u"column-ready"_s));
        QVERIFY(byName(w, u"column-inprogress"_s));
        // toggle back
        QMetaObject::invokeMethod(hideFinishedPick, "clicked");
        QVERIFY(waitFor([&] { return !e->property("hideFinished").toBool(); }));
        QTest::qWait(500); // allow QML bindings to propagate
        QVERIFY(waitFor([&] { return doneCol->property("visible").toBool(); }));
    }
    void clear_switches_it_off()
    {
        QQuickWindow *w = open(1280, 820);
        QVERIFY(w);
        QVERIFY(ready(w));
        QObject *e = engineOf(w);
        // open filter panel and toggle Hide finished
        auto *filterBtn = byName(w, u"filterButton"_s);
        QVERIFY(filterBtn);
        clickItem(w, filterBtn);
        QVERIFY(waitFor([&] { auto *p = w->findChild<QObject *>(u"filterPop"_s); return p && p->property("opened").toBool(); }));
        // the Pick has objectName "hideFinished"
        auto *hideFinishedPick = w->findChild<QObject *>(u"hideFinished"_s);
        QVERIFY(hideFinishedPick);
        QMetaObject::invokeMethod(hideFinishedPick, "clicked");
        QVERIFY(waitFor([&] { return e->property("hideFinished").toBool(); }));
        QVERIFY(e->property("activeFilterCount").toInt() > 0);
        // click Clear
        auto *clearBtn = w->findChild<QObject *>(u"clearFilters"_s);
        QVERIFY(clearBtn);
        QMetaObject::invokeMethod(clearBtn, "clicked");
        QVERIFY(waitFor([&] { return !e->property("hideFinished").toBool(); }));
        QCOMPARE(e->property("activeFilterCount").toInt(), 0);
    }
    void the_phone_drops_the_done_segment()
    {
        QQuickWindow *w = open(390, 844);
        QVERIFY(w);
        QVERIFY(ready(w));
        QObject *e = engineOf(w);
        QVERIFY(waitFor([&] { return byName(w, u"phoneLayout"_s) != nullptr; }));
        // initially three segments
        auto *seg = byName(w, u"seg"_s);
        QVERIFY(seg);
        QCOMPARE(seg->property("model").toList().size(), 3);
        // toggle Hide finished via filter sheet
        auto *filterBtn = byName(w, u"phoneFilterButton"_s);
        QVERIFY(filterBtn);
        clickItem(w, filterBtn);
        QVERIFY(waitFor([&] { auto *s = objNamed(w, u"filterSheet"_s); return s && s->property("visible").toBool(); }));
        // the Pick has objectName "hideFinished"
        auto *hideFinishedPick = w->findChild<QObject *>(u"hideFinished"_s);
        QVERIFY(hideFinishedPick);
        QMetaObject::invokeMethod(hideFinishedPick, "clicked");
        QVERIFY(waitFor([&] { return e->property("hideFinished").toBool(); }));
        // close filter sheet
        auto *doneBtn = w->findChild<QObject *>(u"filterDone"_s);
        QVERIFY(doneBtn);
        QMetaObject::invokeMethod(doneBtn, "clicked");
        QVERIFY(waitFor([&] { return !objNamed(w, u"filterSheet"_s)->property("visible").toBool(); }));
        // now only two segments
        QVERIFY(waitFor([&] { return seg->property("model").toList().size() == 2; }));
        QStringList segTexts;
        for (const QVariant &v : seg->property("model").toList()) {
            segTexts << v.toMap().value(u"text"_s).toString();
        }
        QVERIFY(segTexts[0].contains(u"Ready"_s));
        QVERIFY(segTexts[1].contains(u"In progress"_s));
        QVERIFY(!segTexts.join(u" "_s).contains(u"Done"_s));
    }
    void the_cursor_never_points_at_a_hidden_card()
    {
        QQuickWindow *w = open(1280, 820);
        QVERIFY(w);
        QVERIFY(ready(w));
        QObject *e = engineOf(w);
        QObject *desk = byName(w, u"desktopLayout"_s);
        QVERIFY(desk);
        QVERIFY(waitFor([&] { return w->isActive() && byName(w, u"tile-"_s + firstReady(w)) != nullptr; }));
        if (!e->property("hideFinished").toBool())
            QMetaObject::invokeMethod(e, "toggleHideFinished");
        QVERIFY(waitFor([&] { return e->property("hideFinished").toBool(); }));
        QTest::qWait(300);
        const QString id = firstReady(w);
        QTest::keyClick(w, Qt::Key_Down); // the cursor lands on the first card
        QVERIFY(waitFor([&] { auto *t = byName(w, u"tile-"_s + id); return t && t->property("cursor").toBool(); }));
        QTest::keyClick(w, Qt::Key_Return); // and it is selected
        QVERIFY(waitFor([&] { return e->property("selectedCardId").toString() == id; }));
        QTest::keyClick(w, Qt::Key_C); // claim: Ready to In progress
        QVERIFY(waitFor([&] {
            QVariantMap m;
            QMetaObject::invokeMethod(e, "cardInfo", Q_RETURN_ARG(QVariantMap, m), Q_ARG(QString, id));
            return m.value(u"status"_s).toString() == u"claimed"_s && !m.value(u"pending"_s).toBool();
        }));
        QTest::qWait(300);
        // keep the cursor on it after the move
        if (desk->property("cursorId").toString() != id)
            desk->setProperty("cursorId", id);
        QTest::keyClick(w, Qt::Key_X); // close: it goes to Done, which is hidden
        QVERIFY(waitFor([&] {
            QVariantMap m;
            QMetaObject::invokeMethod(e, "cardInfo", Q_RETURN_ARG(QVariantMap, m), Q_ARG(QString, id));
            return m.value(u"status"_s).toString() == u"closed"_s;
        }));
        QTest::qWait(600);
        const QString cursor = desk->property("cursorId").toString();
        const QString selected = e->property("selectedCardId").toString();
        QVERIFY2(cursor != id, "the keyboard cursor still points at the card that went to the hidden Done column");
        QVERIFY2(selected != id, "the selection still points at the card that went to the hidden Done column");
        auto shown = [&](const QString &c) {
            if (c.isEmpty())
                return true;
            auto *t = byName(w, u"tile-"_s + c);
            return t && t->isVisible();
        };
        QVERIFY2(shown(cursor), qPrintable(u"the cursor is on %1, which is not shown"_s.arg(cursor)));
        QVERIFY2(shown(selected), qPrintable(u"the selection is on %1, which is not shown"_s.arg(selected)));
        QVERIFY2(!cursor.isEmpty(), "the cursor went nowhere although cards are still shown");
    }

};

QTEST_MAIN(TstProjectsUi)
#include "tst_projects_ui.moc"
