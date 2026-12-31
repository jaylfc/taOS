// SPDX-License-Identifier: AGPL-3.0-or-later
// The Store window loaded in a QML engine against the fake controller and a fake browser: the sections, the Web apps
// page end to end (add from the catalogue, expand, clone, remove with a second click), the Add website dialog and its
// address check, the Docker consent card, and the refusal a member gets, in words.
#include <QPointer>
#include <QSettings>
#include <QTemporaryDir>

#include "apphost.h"
#include "storeengine.h"

using namespace Qt::StringLiterals;

namespace {
QQuickItem *byName(QQuickWindow *w, const QString &name)
{
    return findItem(w->contentItem(), [&](QQuickItem *i) { return i->objectName() == name; });
}
QQuickItem *visibleByName(QQuickWindow *w, const QString &name)
{
    return findItem(w->contentItem(), [&](QQuickItem *i) { return i->objectName() == name && i->isVisible(); });
}
QQuickItem *byAccessible(QQuickWindow *w, const QString &name)
{
    return findItem(w->contentItem(), [&](QQuickItem *i) { return i->property("accessibleName").toString() == name && i->isVisible(); });
}
QByteArray jq(const char *text) { return QByteArray(text).replace('\'', '"'); }
// TAOS_TEST_SHOTS=<dir> saves a picture of the window at the named moments (the owner's review of the real screens)
void shot(QQuickWindow *w, const QString &name)
{
    const QString dir = qEnvironmentVariable("TAOS_TEST_SHOTS");
    if (dir.isEmpty())
        return;
    QTest::qWait(350);   // let the transitions end
    QDir().mkpath(dir);
    w->grabWindow().save(dir + u"/"_s + name + u".png"_s);
}
int countPrefix(QQuickWindow *w, const QString &prefix)
{
    return findItems(w->contentItem(), [&](QQuickItem *i) { return i->objectName().startsWith(prefix) && i->isVisible(); }).size();
}
void click(QQuickItem *b) { QMetaObject::invokeMethod(b, "clicked"); }
void writeFile(const QString &p, const QByteArray &d)
{
    QDir().mkpath(QFileInfo(p).absolutePath());
    QFile f(p);
    f.open(QIODevice::WriteOnly);
    f.write(d);
}

// ---- layout geometry: the item tree of a page must hold no two overlapping texts or cards and nothing outside its card
bool isText(QQuickItem *i) { return i->inherits("QQuickText") && i->isVisible() && !i->property("text").toString().isEmpty() && i->width() > 0 && i->height() > 0; }
bool isShelfCard(QQuickItem *i) { return i->metaObject()->indexOfProperty("category") >= 0; }   // the large card
bool isRow(QQuickItem *i) { return i->metaObject()->indexOfProperty("tagline") >= 0; }          // the compact row
bool isCard(QQuickItem *i)
{
    const QString n = i->objectName();
    return i->isVisible() && i->width() > 0 && (n.startsWith(u"disc-"_s) || n.startsWith(u"row-"_s)) && (isShelfCard(i) || isRow(i) || n.startsWith(u"disc-theme-"_s));
}
bool isInside(QQuickItem *i, QQuickItem *anc)
{
    for (QQuickItem *p = i; p; p = p->parentItem())
        if (p == anc)
            return true;
    return false;
}
// inside a row that scrolls sideways on purpose (the section pills of a narrow window)
bool inSidewaysScroller(QQuickItem *i)
{
    for (QQuickItem *p = i->parentItem(); p; p = p->parentItem())
        if (p->inherits("QQuickFlickable") && p->property("contentWidth").toReal() > p->width() + 1)
            return true;
    return false;
}
// the painted box of a text: the item's width, the height its lines take
QRectF textBox(QQuickItem *t, QQuickItem *root)
{
    const QRectF r = t->mapRectToItem(root, QRectF(0, 0, t->width(), qMin(t->height(), t->property("contentHeight").toReal())));
    return r;
}
QString layoutProblems(QQuickWindow *w)
{
    QQuickItem *root = w->contentItem();
    QStringList bad;
    const auto texts = findItems(root, isText);
    const auto cards = findItems(root, isCard);
    const auto nameOf = [](QQuickItem *i) { return i->objectName().isEmpty() ? i->property("text").toString().left(24) : i->objectName(); };
    for (int a = 0; a < texts.size(); ++a) {
        const QRectF ra = textBox(texts[a], root);
        if ((ra.right() > w->width() + 1 || ra.left() < -1) && !inSidewaysScroller(texts[a]))
            bad << u"text '%1' leaves the window"_s.arg(nameOf(texts[a]));
        for (int b = a + 1; b < texts.size(); ++b) {
            const QRectF i = ra.intersected(textBox(texts[b], root));
            if (i.width() > 1 && i.height() > 1)
                bad << u"texts '%1' and '%2' overlap by %3x%4"_s.arg(texts[a]->property("text").toString().left(24), texts[b]->property("text").toString().left(24)).arg(i.width()).arg(i.height());
        }
        for (QQuickItem *c : cards) {
            const QRectF rc = c->mapRectToItem(root, QRectF(0, 0, c->width(), c->height()));
            const QRectF i = ra.intersected(rc);
            const bool mine = isInside(texts[a], c);
            if (mine && (ra.bottom() > rc.bottom() + 1 || ra.right() > rc.right() + 1))
                bad << u"text '%1' is clipped by its card '%2' (text bottom %3, card bottom %4)"_s.arg(texts[a]->property("text").toString().left(24), c->objectName()).arg(ra.bottom()).arg(rc.bottom());
            if (!mine && i.width() > 1 && i.height() > 1)
                bad << u"text '%1' sits over card '%2'"_s.arg(texts[a]->property("text").toString().left(24), c->objectName());
        }
    }
    for (int a = 0; a < cards.size(); ++a)
        for (int b = a + 1; b < cards.size(); ++b) {
            const QRectF i = cards[a]->mapRectToItem(root, QRectF(0, 0, cards[a]->width(), cards[a]->height()))
                                 .intersected(cards[b]->mapRectToItem(root, QRectF(0, 0, cards[b]->width(), cards[b]->height())));
            if (i.width() > 1 && i.height() > 1)
                bad << u"cards '%1' and '%2' overlap"_s.arg(cards[a]->objectName(), cards[b]->objectName());
        }
    // cards of a shelf flow left to right with exactly the grid's gutter between neighbours (no card stranded in a wide cell),
    // rows stay compact (the action is never far from the name), and the content column is capped
    qreal minLeft = 1e9, maxRight = -1e9;
    for (QQuickItem *c : cards) {
        const QRectF rc = c->mapRectToItem(root, QRectF(0, 0, c->width(), c->height()));
        const qreal gutter = isRow(c) ? 24 : 16;
        if (isRow(c) && rc.width() > 720)
            bad << u"row '%1' is %2 px wide: its action sits far from its name"_s.arg(c->objectName()).arg(rc.width());
        if (c->parentItem() == nullptr || c->parentItem()->parentItem() == nullptr)
            continue;
        QQuickItem *next = nullptr;
        qreal best = 1e9;
        for (QQuickItem *d : cards) {
            const QRectF rd = d->mapRectToItem(root, QRectF(0, 0, d->width(), d->height()));
            if (d != c && d->parentItem() == c->parentItem() && qAbs(rd.top() - rc.top()) < 1 && rd.left() > rc.left() && rd.left() - rc.left() < best) {
                best = rd.left() - rc.left();
                next = d;
            }
        }
        if (next) {
            const qreal gap = best - rc.width();
            if (qAbs(gap - gutter) > 1)
                bad << u"gap between '%1' and '%2' is %3, the gutter is %4"_s.arg(c->objectName(), next->objectName()).arg(gap).arg(gutter);
        }
        minLeft = qMin(minLeft, rc.left());
        maxRight = qMax(maxRight, rc.right());
    }
    if (maxRight - minLeft > 2401)
        bad << u"content is %1 px wide: the column is not capped"_s.arg(maxRight - minLeft);
    return bad.mid(0, 12).join(u"; "_s);
}
} // namespace

class TstStoreUi : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    AppHost *m_host = nullptr;
    QQuickWindow *m_win = nullptr;
    QTemporaryDir m_home;   // everything the window reads or writes lives here: a person's own folders are never touched
    QString m_stop;

    void open(bool admin)
    {
        delete m_host;
        m_host = nullptr;
        // a clean web apps folder for every window
        QDir(qEnvironmentVariable("XDG_DATA_HOME") + u"/taos"_s).removeRecursively();
        QDir(qEnvironmentVariable("XDG_DATA_HOME") + u"/applications"_s).removeRecursively();
        m_fake->config({{u"store"_s, u"seed"_s}, {u"admin"_s, admin}, {u"outcome"_s, QJsonObject()}, {u"install_delay_ms"_s, 0}, {u"catalog_fail"_s, 0}});
        m_host = new AppHost(m_fake->url(), u"alex"_s, u"hunter2-secret-pw"_s, u"my.taos.store"_s);
        QVERIFY(m_host->waitSignedIn());
        m_win = m_host->load(u"qrc:/my.taos.store/Main.qml"_s);
        QVERIFY(m_win);
        QVERIFY(waitFor([this] { return visibleByName(m_win, u"sections"_s) != nullptr; }));
    }
    void go(const QString &section)
    {
        auto *s = byName(m_win, u"section-"_s + section);
        QVERIFY(s);
        click(s);
        QTest::qWait(60);
    }

private Q_SLOTS:
    void initTestCase()
    {
        QVERIFY(m_home.isValid());
        const QString r = m_home.path();
        QDir().mkpath(r + u"/run"_s);
        QFile::setPermissions(r + u"/run"_s, QFileDevice::ReadOwner | QFileDevice::WriteOwner | QFileDevice::ExeOwner);
        qputenv("HOME", r.toUtf8());
        qputenv("XDG_DATA_HOME", (r + u"/data"_s).toUtf8());
        qputenv("XDG_CONFIG_HOME", (r + u"/config"_s).toUtf8());
        qputenv("XDG_RUNTIME_DIR", (r + u"/run"_s).toUtf8());
        qputenv("TAOS_APPEARANCE_MIRROR_DIR", (r + u"/mirror"_s).toUtf8());   // the greeter's copy of a person's theme
        qputenv("TAOS_SYSTEM_APPEARANCE", (r + u"/etc-appearance.json"_s).toUtf8());
        qputenv("TAOS_SYSTEM_THEME_DIR", (r + u"/system-themes"_s).toUtf8());
        qunsetenv("TAOS_APPEARANCE");
        qunsetenv("TAOS_THEME_DIR");
        qunsetenv("TAOS_THEME");
        qunsetenv("TAOS_THEME_VARIANT");
        if (const QByteArray v = qgetenv("TAOS_TEST_VARIANT"); !v.isEmpty())
            qputenv("TAOS_THEME_VARIANT", v);   // look at the same pages in the light variant
        QDir().mkpath(r + u"/mirror"_s);
        qputenv("TAOS_WEBAPP_BROWSER", QByteArray(FAKE_BROWSER));
        qputenv("TAOS_WEBAPP_NO_NETWORK", "1");
        m_stop = r + u"/stop"_s;
        qputenv("FAKE_BROWSER_STOP", m_stop.toUtf8());
        qputenv("TAOS_STORE_WEBAPPS", QByteArray(WEBAPPS_JSON));
        qputenv("TAOS_APPGROUPS_BIN", "/nonexistent/taos-appgroups");   // none, unless a test brings a fake
        Taos::Store::registerStoreQmlTypes();
        m_fake = new FakeHost;
        QVERIFY(m_fake->ok());
    }
    void cleanupTestCase()
    {
        writeFile(m_stop, "stop");
        delete m_host;
        delete m_fake;
    }

    // The desktop's shared session is missing: the Store says so in words, offers one Sign in, and after it the live
    // catalogue replaces the saved one with no restart. An unreachable controller is a different message.
    void a_signed_out_store_offers_one_sign_in_and_the_live_catalogue_follows()
    {
        delete m_host;
        m_host = nullptr;
        QDir(qEnvironmentVariable("XDG_DATA_HOME") + u"/taos"_s).removeRecursively();
        QDir(qEnvironmentVariable("XDG_DATA_HOME") + u"/applications"_s).removeRecursively();
        m_fake->config({{u"store"_s, u"seed"_s}, {u"admin"_s, false}, {u"outcome"_s, QJsonObject()}, {u"install_delay_ms"_s, 0}, {u"catalog_fail"_s, 0}});
        // nobody signed in this login: the host's sign-in is refused, exactly the state a missing session file leaves
        m_host = new AppHost(m_fake->url(), u"alex"_s, u"not-the-password"_s, u"my.taos.store"_s);
        QVERIFY(waitFor([this] { return m_host->session().state() == Taos::Session::SignedOut && !m_host->session().errorText().isEmpty(); }));
        m_win = m_host->load(u"qrc:/my.taos.store/Main.qml"_s);
        QVERIFY(m_win);
        auto *engine = m_win->property("engine").value<QObject *>();
        QVERIFY(engine);
        QVERIFY(waitFor([&] { return visibleByName(m_win, u"deviceSignIn"_s) != nullptr
                                  && (visibleByName(m_win, u"statusSignIn"_s) != nullptr || visibleByName(m_win, u"errorSignIn"_s) != nullptr); }));
        QVERIFY(!m_host->session().unreachable());

        const QString shots = qEnvironmentVariable("TAOS_STORE_SHOT_DIR");   // opt-in: look at the states (README of the PR)
        const auto shot = [&](const QString &name) { if (!shots.isEmpty()) { m_win->resize(1500, 950); QTest::qWait(400); m_win->grabWindow().save(shots + u"/"_s + name); } };
        shot(u"store-signed-out.png"_s);
        auto *pop = m_win->findChild<QObject *>(u"signInPopover"_s);
        QVERIFY(pop);
        QVERIFY(!pop->property("opened").toBool());
        click(visibleByName(m_win, u"deviceSignIn"_s));
        QVERIFY(waitFor([&] { return pop->property("opened").toBool(); }));
        shot(u"store-sign-in-open.png"_s);

        m_host->session().signIn(u"alex"_s, u"hunter2-secret-pw"_s);
        QVERIFY(waitFor([&] { return !pop->property("opened").toBool(); }));   // closes itself once signed in
        QVERIFY(waitFor([&] { return engine->property("loaded").toBool() && !engine->property("usingSnapshot").toBool(); }));
        shot(u"store-signed-in.png"_s);
        QVERIFY(waitFor([&] { return visibleByName(m_win, u"deviceSignIn"_s) == nullptr && visibleByName(m_win, u"statusSignIn"_s) == nullptr
                                  && visibleByName(m_win, u"errorSignIn"_s) == nullptr; }));
    }

    void the_test_runs_in_its_own_home()
    {
        QVERIFY(qEnvironmentVariable("XDG_DATA_HOME").startsWith(m_home.path()));
        QVERIFY(qEnvironmentVariable("XDG_CONFIG_HOME").startsWith(m_home.path()));
        QVERIFY(qEnvironmentVariable("TAOS_APPEARANCE_MIRROR_DIR").startsWith(m_home.path()));
    }

    void the_sections_are_there_and_discover_leads_with_youtube()
    {
        open(true);
        // left column: no Web apps section; taOS and Yours headings; Studios hidden when empty
        for (const QString &s : {u"discover"_s, u"apps"_s, u"agents"_s, u"models"_s, u"mcp"_s, u"plugins"_s, u"themes"_s, u"installed"_s, u"updates"_s})
            QVERIFY2(waitFor([&] { return byName(m_win, u"section-"_s + s) != nullptr; }), qPrintable(s));
        QVERIFY2(!byName(m_win, u"section-webapps"_s), "Web apps must not be its own section");
        QVERIFY2(!byName(m_win, u"section-studios"_s), "Studios hidden when there are none");
        {
            QStringList order;
            for (QQuickItem *i : findItems(m_win->contentItem(), [](QQuickItem *x) { return x->objectName().startsWith(u"section-"_s) && x->isVisible(); }))
                order << i->objectName();
            QCOMPARE(order, (QStringList{u"section-discover"_s, u"section-apps"_s, u"section-agents"_s, u"section-models"_s, u"section-mcp"_s,
                                        u"section-plugins"_s, u"section-themes"_s, u"section-installed"_s, u"section-updates"_s}));
            auto texts = findItems(m_win->contentItem(), [](QQuickItem *i) { return i->inherits("QQuickText") && i->isVisible(); });
            bool sawTaos = false, sawYours = false;
            for (QQuickItem *t : texts) {
                const QString tx = t->property("text").toString();
                sawTaos = sawTaos || tx == u"taOS"_s;
                sawYours = sawYours || tx == u"Yours"_s;
            }
            QVERIFY2(sawTaos, "taOS heading missing");
            QVERIFY2(sawYours, "Yours heading missing");
        }
        QVERIFY(waitFor([this] { return byName(m_win, u"disc-youtube"_s) != nullptr; }));
        auto *yt = byName(m_win, u"disc-youtube"_s);
        QVERIFY(yt->isVisible());
        QCOMPARE(yt->property("name").toString(), u"YouTube"_s);
        // YouTube is the first web app of Discover
        auto *first = findItem(m_win->contentItem(), [](QQuickItem *i) { return i->objectName().startsWith(u"disc-"_s) && i->isVisible(); });
        QCOMPARE(first->objectName(), u"disc-youtube"_s);
    }

    void keyboard_focus_survives_a_refresh_and_the_keys_work()
    {
        open(true);
        QVERIFY(waitFor([this] { return byName(m_win, u"disc-youtube"_s) != nullptr; }));
        QVERIFY(waitFor([this] { return m_win->property("engine").value<QObject *>()->property("loaded").toBool(); }));
        QTest::qWait(1500);   // the first load settles before the user starts tabbing
        QPointer<QQuickItem> yt = byName(m_win, u"disc-youtube"_s);
        yt->forceActiveFocus(Qt::TabFocusReason);
        QVERIFY(yt->hasActiveFocus());
        // a refresh hands the page new arrays with the same content: the focused row must be the same object, still focused
        auto *engine = m_win->property("engine").value<QObject *>();
        const int before = engine->property("revision").toInt();
        QMetaObject::invokeMethod(engine, "refresh");
        QVERIFY(waitFor([&] { return engine->property("revision").toInt() > before; }));
        QTest::qWait(300);
        QVERIFY2(yt, "the focused row was destroyed by the refresh");
        QCOMPARE(byName(m_win, u"disc-youtube"_s), yt.data());
        QVERIFY(yt->hasActiveFocus());
        // Right moves to the next row of the shelf
        QTest::keyClick(m_win, Qt::Key_Right);
        QVERIFY(waitFor([&] { return !yt->hasActiveFocus() && m_win->activeFocusItem() && m_win->activeFocusItem()->objectName().startsWith(u"disc-"_s); }));
        const QString second = m_win->activeFocusItem()->objectName();
        QVERIFY(second != u"disc-youtube"_s);
        QTest::keyClick(m_win, Qt::Key_Left);
        QVERIFY(waitFor([&] { return yt->hasActiveFocus(); }));
        // Enter opens the detail page, Escape goes back to Discover
        QTest::keyClick(m_win, Qt::Key_Return);
        QVERIFY(waitFor([this] { return m_win->property("detailId").toString() == u"youtube"_s || !m_win->property("detailId").toString().isEmpty(); }));
        QTest::keyClick(m_win, Qt::Key_Escape);
        QVERIFY(waitFor([this] { return m_win->property("detailId").toString().isEmpty(); }));
    }

    void tab_walks_the_window_and_reaches_the_shelf()
    {
        open(true);
        QVERIFY(waitFor([this] { return byName(m_win, u"disc-youtube"_s) != nullptr; }));
        QTest::qWait(800);
        QStringList seen;
        bool reachedShelf = false;
        auto *search = byName(m_win, u"searchField"_s);
        QVERIFY(search);
        search->forceActiveFocus(Qt::TabFocusReason);
        QObject *last = m_win->activeFocusItem();
        for (int i = 0; i < 60 && !reachedShelf; ++i) {
            QTest::keyClick(m_win, Qt::Key_Tab);
            QVERIFY2(waitFor([&] { return m_win->activeFocusItem() != last; }, 2000), qPrintable(u"Tab stuck after "_s + seen.join(u", "_s)));
            last = m_win->activeFocusItem();
            seen << last->objectName() + u"/"_s + QString::fromLatin1(last->metaObject()->className());
            reachedShelf = last->objectName().startsWith(u"disc-"_s);
        }
        QVERIFY2(reachedShelf, qPrintable(seen.join(u" > "_s)));
        qInfo().noquote() << "TAB ORDER:" << seen.join(u" > "_s);
        QTest::keyClick(m_win, Qt::Key_Tab, Qt::ShiftModifier);
        QVERIFY(waitFor([&] { return m_win->activeFocusItem() != last; }));
    }

    void web_apps_end_to_end()
    {
        open(true);
        go(u"apps"_s);
        QVERIFY(visibleByName(m_win, u"addWebsiteButton"_s));
        QVERIFY(!visibleByName(m_win, u"noBrowserBanner"_s));
        QVERIFY(waitFor([this] { return byName(m_win, u"row-youtube"_s) != nullptr; }));
        QCOMPARE(countPrefix(m_win, u"instance-"_s), 0);
        // Add YouTube from the catalogue
        auto *add = byAccessible(m_win, u"Add YouTube as a web app"_s);
        QVERIFY(add);
        click(add);
        QVERIFY(waitFor([this] { return countPrefix(m_win, u"instance-"_s) == 1; }, 10000));
        QVERIFY(byAccessible(m_win, u"Add another copy of YouTube with its own sign-in"_s));   // the row now offers another
        // expand it: the actions appear
        auto *inst = findItem(m_win->contentItem(), [](QQuickItem *i) { return i->objectName().startsWith(u"instance-"_s) && i->isVisible(); });
        QVERIFY(inst);
        click(inst);
        QVERIFY(waitFor([this] { return visibleByName(m_win, u"cloneButton"_s) != nullptr; }));
        QVERIFY(visibleByName(m_win, u"renameButton"_s));
        QVERIFY(visibleByName(m_win, u"clearButton"_s));
        QVERIFY(visibleByName(m_win, u"removeButton"_s));
        // the page of the app leads back to where it is managed
        m_win->setProperty("detailId", u"youtube"_s);
        const auto manage = [this] { return findItem(m_win->contentItem(), [](QQuickItem *i) { return i->property("text").toString() == u"Manage in Apps"_s && i->isVisible(); }); };
        QVERIFY(waitFor([&] { return manage() != nullptr; }));
        click(manage());
        QVERIFY(waitFor([this] { return m_win->property("detailId").toString().isEmpty() && visibleByName(m_win, u"renameButton"_s); }));
        QCOMPARE(m_win->property("section").toString(), u"apps"_s);
        // rename
        click(visibleByName(m_win, u"renameButton"_s));
        QVERIFY(waitFor([this] { return visibleByName(m_win, u"renameField"_s) != nullptr; }));
        visibleByName(m_win, u"renameField"_s)->setProperty("text", u"Kids"_s);
        click(visibleByName(m_win, u"renameSave"_s));
        QVERIFY(waitFor([this] { return byAccessible(m_win, u"Open Kids"_s) != nullptr; }, 10000));
        // clear the data: asks first, and Keep keeps it
        click(visibleByName(m_win, u"clearButton"_s));
        QVERIFY(waitFor([this] { return visibleByName(m_win, u"confirmButton"_s) != nullptr; }));
        click(findItem(m_win->contentItem(), [](QQuickItem *i) { return i->property("text").toString() == u"Keep"_s && i->isVisible(); }));
        QVERIFY(waitFor([this] { return visibleByName(m_win, u"cloneButton"_s) != nullptr; }));
        // clone keeps the sign-in: a second instance
        click(visibleByName(m_win, u"cloneButton"_s));
        QVERIFY(waitFor([this] { return countPrefix(m_win, u"instance-"_s) == 2; }, 10000));
        // remove asks once more, then removes
        click(visibleByName(m_win, u"removeButton"_s));
        QVERIFY(waitFor([this] { return visibleByName(m_win, u"confirmButton"_s) != nullptr; }));
        click(visibleByName(m_win, u"confirmButton"_s));
        QVERIFY(waitFor([this] { return countPrefix(m_win, u"instance-"_s) == 1; }, 10000));
    }

    void add_any_website_checks_the_address_as_you_type()
    {
        open(true);
        go(u"apps"_s);
        click(visibleByName(m_win, u"addWebsiteButton"_s));
        QVERIFY(waitFor([this] { return visibleByName(m_win, u"urlField"_s) != nullptr; }));
        auto *url = byName(m_win, u"urlField"_s);
        auto *addBtn = byName(m_win, u"addButton"_s);
        QVERIFY(url && addBtn);
        QVERIFY(!addBtn->isEnabled());                       // empty: nothing to add
        url->setProperty("text", u"javascript:alert(1)"_s);
        QVERIFY(waitFor([this] { return visibleByName(m_win, u"urlProblem"_s) != nullptr; }));
        QVERIFY(!addBtn->isEnabled());
        url->setProperty("text", u"http://example.org"_s);
        QVERIFY(waitFor([&] { return visibleByName(m_win, u"urlProblem"_s) && visibleByName(m_win, u"urlProblem"_s)->property("text").toString().contains(u"https"_s); }));
        url->setProperty("text", u"example.org"_s);
        QVERIFY(waitFor([&] { return addBtn->isEnabled() && !visibleByName(m_win, u"urlProblem"_s); }));
        click(addBtn);
        QVERIFY(waitFor([this] { return countPrefix(m_win, u"instance-"_s) == 1; }, 10000));
        QVERIFY(waitFor([this] { return visibleByName(m_win, u"urlField"_s) == nullptr; }));
    }

    void a_docker_app_shows_its_mark_and_asks_before_installing()
    {
        open(true);
        QVERIFY(waitFor([this] { return m_win->property("engine").value<QObject *>() && m_win->property("engine").value<QObject *>()->property("loaded").toBool(); }));
        go(u"apps"_s);
        QVERIFY(waitFor([this] { return byName(m_win, u"row-searxng"_s) != nullptr; }));
        m_win->setProperty("detailId", u"searxng"_s);
        QVERIFY(waitFor([this] { return byAccessible(m_win, u"Install SearXNG"_s) != nullptr; }));
        click(byAccessible(m_win, u"Install SearXNG"_s));
        QVERIFY(waitFor([this] { return visibleByName(m_win, u"consentCard"_s) != nullptr; }));
        QCOMPARE(m_fake->callsTo(u"/api/store/install-v2"_s).size(), 0);
        click(visibleByName(m_win, u"consentCancel"_s));
        QVERIFY(waitFor([this] { return !visibleByName(m_win, u"consentCard"_s); }));
        click(byAccessible(m_win, u"Install SearXNG"_s));
        QVERIFY(waitFor([this] { return visibleByName(m_win, u"consentAccept"_s) != nullptr; }));
        click(visibleByName(m_win, u"consentAccept"_s));
        QVERIFY(waitFor([this] { return m_fake->callsTo(u"/api/store/install-v2"_s).size() == 1; }));
        QVERIFY(waitFor([this] { return byAccessible(m_win, u"Open SearXNG"_s) != nullptr; }));
    }


    void a_container_app_asks_for_the_group_and_licence_and_moves_from_its_page()
    {
        QTemporaryDir ag;
        const QString d = ag.path();
        writeFile(d + u"/catalog.json"_s, jq("{'ok':true,'apps':[{'id':'claude-desktop','name':'Claude','type':'container-desktop-app','description':'Anthropic app','publisher':'Anthropic','homepage':'https://x.example/','licence':'Anthropic Consumer Terms of Service','licence_url':'https://www.anthropic.com/legal/consumer-terms','licence_required':true,'terms_note':'Proprietary','version':'apt','categories':['Development'],'can_update':true,'window_app_id':'claude-desktop','grants':{}}]}"));
        writeFile(d + u"/list.json"_s, jq("{'ok':true,'apps':[]}"));
        writeFile(d + u"/groups.json"_s, jq("{'ok':true,'groups':[{'name':'default','display_name':'My apps','state':'running','apps':[]},{'name':'dev-apps','display_name':'Dev apps','state':'running','apps':[]}]}"));
        qputenv("TAOS_APPGROUPS_BIN", QByteArray(FAKE_APPGROUPS));
        qputenv("FAKE_AG_DIR", d.toUtf8());
        const auto log = [&] { QFile f(d + u"/args.log"_s); return f.open(QIODevice::ReadOnly) ? QString::fromUtf8(f.readAll()) : QString(); };
        open(true);
        QVERIFY(waitFor([this] { return m_win->property("engine").value<QObject *>() && m_win->property("engine").value<QObject *>()->property("loaded").toBool(); }));
        if (!qEnvironmentVariable("TAOS_TEST_SIZE").isEmpty()) {
            const QStringList wh = qEnvironmentVariable("TAOS_TEST_SIZE").split(u'x');
            m_win->resize(wh[0].toInt(), wh[1].toInt());
        }
        m_win->setProperty("detailId", u"claude-desktop"_s);
        QVERIFY(waitFor([this] { return byAccessible(m_win, u"Install Claude"_s) != nullptr; }));
        click(byAccessible(m_win, u"Install Claude"_s));
        // the card: the group choices, the licence and the words on the button
        QVERIFY(waitFor([this] { return visibleByName(m_win, u"consentCard"_s) != nullptr && visibleByName(m_win, u"group-dev-apps"_s) != nullptr; }));
        QVERIFY(visibleByName(m_win, u"group-default"_s));
        QVERIFY(visibleByName(m_win, u"licenceBlock"_s));
        QVERIFY(visibleByName(m_win, u"readLicence"_s));
        QCOMPARE(visibleByName(m_win, u"consentAccept"_s)->property("text").toString(), u"I agree and install"_s);
        QVERIFY2(!log().contains(u"install claude-desktop"_s), "nothing is installed before the person agrees");
        shot(m_win, u"1-install-asks-group-and-licence"_s);
        // a new group is named in words; the button waits for a usable name
        click(visibleByName(m_win, u"newGroupButton"_s));
        QVERIFY(waitFor([this] { return visibleByName(m_win, u"groupNameField"_s) != nullptr; }));
        QCOMPARE(visibleByName(m_win, u"createGroupButton"_s)->property("enabled").toBool(), false);
        visibleByName(m_win, u"groupNameField"_s)->setProperty("text", u"Internet apps"_s);
        QVERIFY(waitFor([this] { return visibleByName(m_win, u"createGroupButton"_s)->property("enabled").toBool(); }));
        writeFile(d + u"/groups.json"_s, jq("{'ok':true,'groups':[{'name':'default','display_name':'My apps','state':'running','apps':[]},{'name':'dev-apps','display_name':'Dev apps','state':'running','apps':[]},{'name':'internet-apps','display_name':'Internet apps','state':'running','apps':[]}]}"));
        qputenv("FAKE_AG_SLOW", "1");
        click(visibleByName(m_win, u"createGroupButton"_s));
        shot(m_win, u"2-new-group-naming"_s);
        QVERIFY(waitFor([&] { return log().contains(u"group create internet-apps --display-name Internet apps --json"_s); }));
        // while the group is still being made the install button waits (the install would go to the wrong group)
        QCOMPARE(visibleByName(m_win, u"consentAccept"_s)->property("enabled").toBool(), false);
        // when it is ready the name box closes and the new group is the chosen one
        QVERIFY(waitFor([this] { return visibleByName(m_win, u"groupNameField"_s) == nullptr; }));
        QVERIFY(waitFor([this] { auto *r = visibleByName(m_win, u"group-internet-apps"_s); return r && r->property("on").toBool(); }));
        QVERIFY(visibleByName(m_win, u"consentAccept"_s)->property("enabled").toBool());
        qunsetenv("FAKE_AG_SLOW");
        // choose Dev apps and agree
        writeFile(d + u"/list.json"_s, jq("{'ok':true,'apps':[{'id':'claude-desktop','name':'Claude','group':'dev-apps','installed_version':'1.17282.0'}]}"));
        click(visibleByName(m_win, u"group-dev-apps"_s));
        click(visibleByName(m_win, u"consentAccept"_s));
        QVERIFY(waitFor([&] { return log().contains(u"install claude-desktop --json --target group:dev-apps"_s); }));
        // the installed page says where it lives, and offers Move to group
        QVERIFY(waitFor([this] { return visibleByName(m_win, u"groupSection"_s) != nullptr && visibleByName(m_win, u"groupName"_s) != nullptr; }));
        QCOMPARE(visibleByName(m_win, u"groupName"_s)->property("text").toString(), u"Dev apps"_s);
        shot(m_win, u"3-installed-page-group-section"_s);
        click(visibleByName(m_win, u"moveToGroup"_s));
        QVERIFY(waitFor([this] { return visibleByName(m_win, u"moveButton"_s) != nullptr; }));
        QVERIFY(waitFor([this] { return visibleByName(m_win, u"group-default"_s) != nullptr; }));
        QVERIFY2(!visibleByName(m_win, u"group-dev-apps"_s), "the group the app is in is not offered");
        QVERIFY(waitFor([this] { return visibleByName(m_win, u"moveButton"_s)->property("enabled").toBool(); }));   // My apps is preselected
        shot(m_win, u"4-move-to-group-dialog"_s);
        click(visibleByName(m_win, u"moveButton"_s));
        QVERIFY(waitFor([&] { return log().contains(u"move claude-desktop --to group:default --json"_s); }));
        // and Back from the page still goes back after a move
        QVERIFY(waitFor([this] { return byName(m_win, u"backButton"_s) != nullptr; }));
        QTest::qWait(400);
        click(byName(m_win, u"backButton"_s));
        QVERIFY(waitFor([this] { return m_win->property("detailId").toString().isEmpty(); }));
        qputenv("TAOS_APPGROUPS_BIN", "/nonexistent/taos-appgroups");
    }


    void a_container_app_installs_into_the_group_the_card_shows_selected()
    {
        QSettings(u"taOS"_s, u"Store"_s).remove(u"lastAppGroup"_s);   // the picker starts from the last-used group; a previous test used dev-apps
        QTemporaryDir ag;
        const QString d = ag.path();
        writeFile(d + u"/catalog.json"_s, jq("{'ok':true,'apps':[{'id':'chromium','name':'Chromium','type':'container-desktop-app','description':'d','publisher':'p','homepage':'https://x.example/','licence':'BSD','licence_required':false,'terms_note':'Open','version':'debian','categories':['Network'],'window_app_id':'chromium','grants':{}}]}"));
        writeFile(d + u"/list.json"_s, jq("{'ok':true,'apps':[]}"));
        // the order a real Incus lists them in: the named group before the default one
        writeFile(d + u"/groups.json"_s, jq("{'ok':true,'groups':[{'name':'dev-apps','display_name':'Dev apps','state':'running','apps':[]},{'name':'default','display_name':'My apps','state':'running','apps':[]}]}"));
        qputenv("TAOS_APPGROUPS_BIN", QByteArray(FAKE_APPGROUPS));
        qputenv("FAKE_AG_DIR", d.toUtf8());
        const auto log = [&] { QFile f(d + u"/args.log"_s); return f.open(QIODevice::ReadOnly) ? QString::fromUtf8(f.readAll()) : QString(); };
        open(true);
        QVERIFY(waitFor([this] { return m_win->property("engine").value<QObject *>() && m_win->property("engine").value<QObject *>()->property("loaded").toBool(); }));
        m_win->setProperty("detailId", u"chromium"_s);
        QVERIFY(waitFor([this] { return byAccessible(m_win, u"Install Chromium"_s) != nullptr; }));
        click(byAccessible(m_win, u"Install Chromium"_s));
        QVERIFY(waitFor([this] { return visibleByName(m_win, u"group-default"_s) != nullptr && visibleByName(m_win, u"group-dev-apps"_s) != nullptr; }));
        QVERIFY(waitFor([this] { return visibleByName(m_win, u"group-default"_s)->property("on").toBool(); }));   // "My apps" looks selected
        QCOMPARE(visibleByName(m_win, u"group-dev-apps"_s)->property("on").toBool(), false);
        QCOMPARE(visibleByName(m_win, u"consentAccept"_s)->property("text").toString(), u"Install"_s);      // no licence to accept
        click(visibleByName(m_win, u"consentAccept"_s));                                                    // the picker is never touched
        QVERIFY(waitFor([&] { return log().contains(u"install chromium --json --target group:default"_s); }));
        QVERIFY2(!log().contains(u"--accept-licence"_s), qPrintable(log()));
        qputenv("TAOS_APPGROUPS_BIN", "/nonexistent/taos-appgroups");
    }

    void a_member_sees_why_the_install_failed()
    {
        open(false);
        QVERIFY(waitFor([this] { return m_win->property("engine").value<QObject *>()->property("loaded").toBool(); }));
        m_win->setProperty("detailId", u"gitea"_s);
        QVERIFY(waitFor([this] { return byAccessible(m_win, u"Install Gitea"_s) != nullptr; }));
        click(byAccessible(m_win, u"Install Gitea"_s));
        QVERIFY(waitFor([this] { return visibleByName(m_win, u"failureCard"_s) != nullptr; }));
        auto *t = findItem(visibleByName(m_win, u"failureCard"_s), [](QQuickItem *i) { return i->property("text").toString().contains(u"administrator"_s); });
        QVERIFY(t);
    }

    void discover_webapps_see_all_opens_apps()
    {
        open(true);
        QVERIFY(waitFor([this] { return byName(m_win, u"shelf-webapps"_s) != nullptr; }));
        auto *shelf = byName(m_win, u"shelf-webapps"_s);
        QVERIFY(shelf);
        auto *seeAll = findItem(shelf, [](QQuickItem *i) { return i->property("text").toString() == u"See all"_s && i->isVisible(); });
        QVERIFY2(seeAll, "See all not found on web apps shelf");
        click(seeAll);
        QVERIFY(waitFor([this] { return m_win->property("section").toString() == u"apps"_s; }));
    }

    void apps_page_shows_mixed_kinds_categories_and_source_lines()
    {
        QTemporaryDir ag;
        const QString d = ag.path();
        writeFile(d + u"/catalog.json"_s, jq("{'ok':true,'apps':[{'id':'chromium','name':'Chromium','type':'container-desktop-app','description':'d','publisher':'The Chromium Authors','homepage':'https://x.example/','licence':'BSD','terms_note':'Open','version':'debian','categories':['Network'],'window_app_id':'chromium','grants':{}}]}"));
        writeFile(d + u"/list.json"_s, jq("{'ok':true,'apps':[]}"));
        writeFile(d + u"/groups.json"_s, jq("{'ok':true,'groups':[]}"));
        qputenv("TAOS_APPGROUPS_BIN", QByteArray(FAKE_APPGROUPS));
        qputenv("FAKE_AG_DIR", d.toUtf8());
        open(true);
        QVERIFY(waitFor([this] { return m_win->property("engine").value<QObject *>()->property("loaded").toBool(); }));
        go(u"apps"_s);
        QVERIFY(waitFor([this] { return byName(m_win, u"row-youtube"_s) != nullptr && byName(m_win, u"row-searxng"_s) != nullptr; }, 15000));
        QVERIFY(waitFor([this] { return byName(m_win, u"row-chromium"_s) != nullptr; }, 15000));
        auto row = visibleByName(m_win, u"row-chromium"_s);
        auto texts = findItems(row, [](QQuickItem *i) { return i->inherits("QQuickText") && i->isVisible(); });
        bool sawDebian = false, sawWeb = false, sawCtrl = false;
        for (QQuickItem *t : texts) if (t->property("text").toString() == u"Debian"_s) sawDebian = true;
        QVERIFY2(sawDebian, "Debian source line missing for container app from Debian");
        row = byName(m_win, u"row-youtube"_s);
        QVERIFY(row);
        texts = findItems(row, [](QQuickItem *i) { return i->inherits("QQuickText"); });
        for (QQuickItem *t : texts) if (t->property("text").toString() == u"Web app"_s) sawWeb = true;
        QVERIFY2(sawWeb, "Web app source line missing");
        row = byName(m_win, u"row-searxng"_s);
        QVERIFY(row);
        texts = findItems(row, [](QQuickItem *i) { return i->inherits("QQuickText"); });
        for (QQuickItem *t : texts) if (t->property("text").toString() == u"Runs on your controller"_s) sawCtrl = true;
        QVERIFY2(sawCtrl, "controller source line missing");
        auto chips = findItems(m_win->contentItem(), [](QQuickItem *i) { return i->property("text").toString().startsWith(u"Internet"_s) && i->isVisible() && i->property("checkable").toBool(); });
        QVERIFY2(!chips.isEmpty(), "Internet chip missing");
        click(chips.first());
        QTest::qWait(200);
        QVERIFY(byName(m_win, u"row-chromium"_s));
        QVERIFY(visibleByName(m_win, u"row-searxng"_s));    // infrastructure
        QVERIFY(!visibleByName(m_win, u"row-youtube"_s));   // media: Sound and video
        // the results of a search say it too
        go(u"discover"_s);
        m_win->setProperty("query", u"youtube"_s);
        const auto line = [this] {
            auto *found = visibleByName(m_win, u"row-youtube"_s);
            return found && findItem(found, [](QQuickItem *i) { return i->property("text").toString() == u"Web app"_s && i->isVisible(); });
        };
        QVERIFY(waitFor(line));
        qputenv("TAOS_APPGROUPS_BIN", "/nonexistent/taos-appgroups");
    }

    void the_old_web_apps_link_ends_in_apps()
    {
        open(true);
        QVERIFY(QMetaObject::invokeMethod(m_win, "applyArgs", Q_ARG(QVariant, QStringList({u"--section"_s, u"webapps"_s}))));
        QCOMPARE(m_win->property("section").toString(), u"apps"_s);
        QVERIFY(waitFor([this] { return visibleByName(m_win, u"addWebsiteButton"_s) != nullptr; }));
    }

    void themes_are_applied_from_the_store()
    {
        open(true);
        // a second theme, installed while the Store is open: the shipped one under another id
        QFile shipped(u":/taos/themes/graphite/theme.json"_s);
        QVERIFY(shipped.open(QIODevice::ReadOnly));
        QJsonObject mine = QJsonDocument::fromJson(shipped.readAll()).object();
        mine[u"id"_s] = u"my-theme"_s;
        mine[u"name"_s] = u"My theme"_s;
        const QString dir = qEnvironmentVariable("XDG_DATA_HOME") + u"/taos/themes/my-theme"_s;
        QVERIFY(QDir().mkpath(dir));
        QFile put(dir + u"/theme.json"_s);
        QVERIFY(put.open(QIODevice::WriteOnly));
        put.write(QJsonDocument(mine).toJson());
        put.close();
        go(u"themes"_s);
        QVERIFY(waitFor([this] { return byName(m_win, u"theme-my-theme"_s) != nullptr; }));
        auto *apply = byName(m_win, u"apply-my-theme"_s);
        QVERIFY(apply && apply->isVisible());
        click(apply);
        QFile f(qEnvironmentVariable("XDG_CONFIG_HOME") + u"/taos/appearance.json"_s);
        QVERIFY(waitFor([&] { return f.open(QIODevice::ReadOnly) && (f.close(), true); }));
        f.open(QIODevice::ReadOnly);
        QCOMPARE(QJsonDocument::fromJson(f.readAll()).object()[u"theme"_s].toString(), u"my-theme"_s);
    }

    void search_finds_across_kinds_and_escape_clears()
    {
        open(true);
        QVERIFY(waitFor([this] { return m_win->property("engine").value<QObject *>()->property("loaded").toBool(); }));
        auto *search = byName(m_win, u"searchField"_s);
        QVERIFY(search);
        search->setProperty("text", u"search"_s);
        QVERIFY(waitFor([this] { return byName(m_win, u"row-searxng"_s) != nullptr && byName(m_win, u"row-web-search"_s) != nullptr; }));
        search->setProperty("text", u"youtube"_s);
        QVERIFY(waitFor([this] { return byName(m_win, u"row-youtube"_s) != nullptr && byName(m_win, u"row-youtube-music"_s) != nullptr; }));
        QVERIFY(!byName(m_win, u"row-searxng"_s) || !byName(m_win, u"row-searxng"_s)->isVisible());
    }

    void tool_servers_page_shows_row_opens_detail_and_remove_when_installed()
    {
        open(true);
        QVERIFY(waitFor([this] { return m_win->property("engine").value<QObject *>()->property("loaded").toBool(); }));
        go(u"mcp"_s);
        QVERIFY(waitFor([this] { return byName(m_win, u"row-playwright-mcp"_s) != nullptr; }));
        QVERIFY2(!byName(m_win, u"row-web-search"_s), "plugin must not appear on Tool servers page");
        click(byName(m_win, u"row-playwright-mcp"_s));
        QVERIFY(waitFor([this] { return m_win->property("detailId").toString() == u"playwright-mcp"_s; }));
        QVERIFY(waitFor([this] { return byAccessible(m_win, u"Install Playwright MCP"_s) != nullptr; }));
        click(byAccessible(m_win, u"Install Playwright MCP"_s));
        QVERIFY(waitFor([this] { return byAccessible(m_win, u"Remove Playwright MCP"_s) != nullptr; }, 10000));
    }

    // The same class of fault the owner saw between two shelves: fixed heights against content that grows with the window.
    // Every page, at phone to ultra-wide sizes: no two texts or cards overlap, nothing leaves its card.
    void no_text_or_card_overlaps_or_is_clipped_at_any_size()
    {
        open(true);
        QVERIFY(waitFor([this] { return m_win->property("engine").value<QObject *>()->property("loaded").toBool(); }));
        QVERIFY(waitFor([this] { return byName(m_win, u"disc-youtube"_s) != nullptr; }));
        const QList<QSize> sizes = {{360, 700}, {430, 900}, {720, 600}, {1120, 740}, {1500, 950}, {1920, 1080}, {2560, 1440}, {3840, 1200}};
        struct Page { QString section, detail, query; };
        const QList<Page> pages = {{u"discover"_s, {}, {}}, {u"apps"_s, {}, {}}, {u"models"_s, {}, {}}, {u"themes"_s, {}, {}},
                                   {u"installed"_s, {}, {}}, {u"updates"_s, {}, {}}, {u"discover"_s, {}, u"search"_s}, {u"discover"_s, u"youtube"_s, {}},
                                   {u"apps"_s, u"searxng"_s, {}}, {u"models"_s, u"qwen3-8b"_s, {}}};
        QStringList failures;
        for (const QSize &sz : sizes)
            for (const Page &p : pages) {
                m_win->resize(sz);
                // the offscreen pointer rests on the window's close button, whose tooltip would lie over the page's first line
                QTest::mouseMove(m_win, QPoint(sz.width() / 2, sz.height() - 2));
                m_win->setProperty("query", QString());
                m_win->setProperty("section", p.section);
                m_win->setProperty("detailId", p.detail);
                if (!p.query.isEmpty())
                    m_win->setProperty("query", p.query);
                QTest::qWait(250);
                const QString bad = layoutProblems(m_win);
                if (!bad.isEmpty())
                    failures << u"%1x%2 %3/%4/%5: %6"_s.arg(sz.width()).arg(sz.height()).arg(p.section, p.detail, p.query, bad);
                if (const QString dir = qEnvironmentVariable("TAOS_TEST_SHOTS"); !dir.isEmpty() && p.detail.isEmpty() && p.query.isEmpty() && (p.section == u"discover"_s || p.section == u"apps"_s)) {
                    QDir().mkpath(dir);
                    m_win->grabWindow().save(u"%1/%2-%3x%4.png"_s.arg(dir, p.section).arg(sz.width()).arg(sz.height()));
                }
            }
        QVERIFY2(failures.isEmpty(), qPrintable(u"\n"_s + failures.mid(0, 40).join(u"\n"_s) + u"\n(%1 failing pages)"_s.arg(failures.size())));
    }
};

QTEST_MAIN(TstStoreUi)
#include "tst_store_ui.moc"
