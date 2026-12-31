// SPDX-License-Identifier: AGPL-3.0-or-later
// Flathub and Debian in the Store's window: 6,000 made-up programs, the real build program, real keys and clicks.
#include <QPointer>

#include "apphost.h"
#include "index_test_util.h"
#include "storeengine.h"

using namespace IndexTest;

namespace {
constexpr int kApps = 6000;

QByteArray manyApps()
{
    static const char *const kinds[] = {"Graphics", "Office", "Game", "Network", "AudioVideo", "Education"};
    QByteArray all;
    for (int n = 0; n < kApps; ++n) {
        const QByteArray number = QByteArray::number(n).rightJustified(4, '0');
        all += component("org.example.App" + number, "Sample " + number,
                         "<summary>The program with the number " + number + "</summary><categories><category>" + kinds[n % 6] + "</category></categories>");
    }
    return catalogue(all);
}
} // namespace

class TstStoreSysApps : public QObject {
    Q_OBJECT

    Computer m_pc;
    QTemporaryDir m_home;
    FakeHost *m_fake = nullptr;
    AppHost *m_host = nullptr;
    QQuickWindow *m_win = nullptr;

    QQuickItem *seen(const QString &name) const
    {
        return findItem(m_win->contentItem(), [&](QQuickItem *i) { return i->objectName() == name && i->isVisible(); });
    }
    QList<QQuickItem *> rows() const
    {
        return findItems(m_win->contentItem(), [](QQuickItem *i) { return i->objectName().startsWith(u"sysrow-"_s) && i->isVisible(); });
    }
    QObject *engine() const { return m_win->property("engine").value<QObject *>(); }
    QObject *sys() const { return engine()->property("systemApps").value<QObject *>(); }
    int count() const { return sys()->property("count").toInt(); }
    bool settled() const { return waitFor([this] { return !sys()->property("busy").toBool() && !sys()->property("preparing").toBool(); }, 30000); }
    QQuickItem *flick(const QString &section) const
    {
        for (QQuickItem *i = seen(u"system-apps-"_s + section); i; i = i->parentItem())
            if (i->inherits("QQuickFlickable")) return i;
        return nullptr;
    }
    QRectF place(QQuickItem *i) const { return i->mapRectToScene(QRectF(0, 0, i->width(), i->height())); }
    void press(QQuickItem *i) const { QTest::mouseClick(m_win, Qt::LeftButton, {}, place(i).center().toPoint() - QPoint(int(i->width() / 4), 0)); }
    void type(const QString &text) const
    {
        QTest::keyClick(m_win, Qt::Key_F, Qt::ControlModifier);
        for (const QChar c : text) QTest::keyClick(m_win, c.toLatin1());
    }
    // the rows of the window fill it without a gap, wherever the page stands
    bool covered(QQuickItem *f) const
    {
        const QRectF view = place(f);
        qreal bottom = 0;
        for (QQuickItem *r : rows()) bottom = qMax(bottom, place(r).bottom());
        return bottom >= view.bottom() - 1;
    }

    void open(const QSize &size = {1100, 760})
    {
        delete m_host;
        QDir(m_home.path() + u"/data/taos"_s).removeRecursively();
        m_fake->config({{u"store"_s, u"seed"_s}, {u"admin"_s, true}, {u"outcome"_s, QJsonObject()}, {u"install_delay_ms"_s, 0}, {u"catalog_fail"_s, 0}});
        m_host = new AppHost(m_fake->url(), u"alex"_s, u"hunter2-secret-pw"_s, u"my.taos.store"_s);
        QVERIFY(m_host->waitSignedIn());
        m_win = m_host->load(u"qrc:/my.taos.store/Main.qml"_s);
        QVERIFY(m_win);
        m_win->resize(size);
        m_win->requestActivate();
        QVERIFY(QTest::qWaitForWindowActive(m_win));
        QVERIFY(waitFor([this] { return engine()->property("loaded").toBool(); }));
        m_win->setProperty("section", u"apps"_s);
    }
    void use(const QString &flatpak)
    {
        Taos::Store::SystemAppsModel::Places p;
        p.given = true;
        p.index = m_pc.index();
        p.stamp = m_pc.dir.filePath(u"cache/store/refreshed"_s);
        p.indexer = QStringLiteral(TAOS_STORE_INDEXER);
        p.flatpakRoots = QStringList{flatpak};
        Taos::Store::StoreEngine::useSystemApps(p);
    }

private Q_SLOTS:
    void initTestCase()
    {
        const QString r = m_home.path();
        qputenv("HOME", r.toUtf8());
        qputenv("XDG_DATA_HOME", (r + u"/data"_s).toUtf8());
        qputenv("XDG_CONFIG_HOME", (r + u"/config"_s).toUtf8());
        qputenv("XDG_CACHE_HOME", (r + u"/cache"_s).toUtf8());
        qputenv("TAOS_STORE_WEBAPPS", QByteArray(WEBAPPS_JSON));
        qputenv("TAOS_APPGROUPS_BIN", "/nonexistent/taos-appgroups");
        // a flatpak that notes each call and brings nothing
        script(m_pc.dir.filePath(u"bin/flatpak"_s), "echo \"$*\" >> '" + QFile::encodeName(m_pc.dir.filePath(u"calls"_s)) + "'\nexit 1\n");
        qputenv("PATH", QFile::encodeName(m_pc.dir.filePath(u"bin"_s)) + ":" + qgetenv("PATH"));
        write(m_pc.flathubFile(), manyApps());
        Taos::Store::registerStoreQmlTypes();
        m_fake = new FakeHost;
        QVERIFY(m_fake->ok());
    }
    void cleanupTestCase()
    {
        delete m_host;
        delete m_fake;
    }

    void a_program_that_did_not_ask_gets_none() // first: nothing has switched them on yet
    {
        open();
        QVERIFY(!sys());
        QVERIFY(seen(u"section-apps"_s));
        QTest::qWait(300);
        QVERIFY(rows().isEmpty());
        QVERIFY2(read(m_pc.dir.filePath(u"calls"_s)).isEmpty(), "a catalogue was fetched");
    }

    void the_apps_page_goes_on_with_them_and_only_the_near_rows_exist()
    {
        use(m_pc.flatpak());
        open();
        QVERIFY(sys());
        QVERIFY(settled());
        QVERIFY(waitFor([this] { return count() > 0 && flick(u"apps"_s); }));
        QQuickItem *f = flick(u"apps"_s);
        QVERIFY(waitFor([&] { return covered(f) || f->property("contentHeight").toReal() <= f->height(); }));
        // on to the end of what is loaded, again and again: it never runs out, and few rows are alive
        qint64 slowest = 0;
        qreal last = 0;
        for (int n = 0; n < 160; ++n) {
            const qreal y = qMin(last + 500, f->property("contentHeight").toReal() - f->height());
            QElapsedTimer t;
            t.start();
            f->setProperty("contentY", y);
            QCoreApplication::processEvents();
            slowest = qMax(slowest, t.elapsed());
            if (y <= last) QVERIFY2(waitFor([&] { return f->property("contentHeight").toReal() - f->height() > y; }), qPrintable(u"stopped at %1 programs"_s.arg(count())));
            last = y;
            if (n % 20 == 19) QVERIFY(waitFor([&] { return covered(f); }));
        }
        qInfo() << "programs" << count() << "rows alive" << rows().size() << "slowest step ms" << slowest;
        QVERIFY(count() > 500);
        QVERIFY2(rows().size() < 80, qPrintable(QString::number(rows().size())));
        QVERIFY2(slowest < 250, qPrintable(QString::number(slowest)));
        // no program twice, none left out
        QSet<QString> ids;
        const auto *m = qobject_cast<QAbstractItemModel *>(sys());
        for (int n = 0; n < m->rowCount(); ++n) ids << m->index(n, 0).data(Qt::UserRole + 1).toMap().value(u"id"_s).toString();
        QCOMPARE(int(ids.size()), count());
    }

    void a_word_finds_one_and_its_page_leads_back_to_the_same_place()
    {
        open();
        QVERIFY(settled());
        type(u"sample 01"_s);
        QVERIFY2(waitFor([this] { return sys()->property("query").toString() == u"sample 01"_s && !sys()->property("busy").toBool() && !rows().isEmpty(); }),
                 qPrintable(u"query '%1' (window '%2'), %3 programs, %4 rows"_s.arg(sys()->property("query").toString(), m_win->property("query").toString()).arg(count()).arg(rows().size())));
        for (QQuickItem *r : rows()) QVERIFY2(r->property("name").toString().startsWith(u"Sample 01"_s), qPrintable(r->property("name").toString()));
        QQuickItem *f = flick(u"apps"_s);
        QVERIFY(f);
        f->setProperty("contentY", 300);
        QTest::qWait(100);
        const QRectF view = place(f);
        QQuickItem *row = nullptr;
        for (QQuickItem *r : rows()) if (place(r).top() > view.top() + 100 && place(r).bottom() < view.bottom()) { row = r; break; }
        QVERIFY(row);
        const QString name = row->property("name").toString(), id = row->objectName().mid(7);
        press(row);
        QVERIFY(waitFor([&] { return m_win->property("detailId").toString() == id; }));
        const auto text = [this](const QString &t) { return findItem(m_win->contentItem(), [&](QQuickItem *i) { return i->isVisible() && i->inherits("QQuickText") && i->property("text").toString() == t; }); };
        QVERIFY(waitFor([&] { return text(name) != nullptr; }));
        QVERIFY(seen(u"installLater"_s));
        QVERIFY2(!text(u"Get"_s), "a Get button that does nothing");
        QVERIFY2(!seen(u"fact-runs"_s), "it does not run on the controller");
        QTest::keyClick(m_win, Qt::Key_Escape);
        QVERIFY(waitFor([&] { return m_win->property("detailId").toString().isEmpty() && seen(u"sysrow-"_s + id); }));
        QCOMPARE(f->property("contentY").toReal(), 300.0);
        type(QString());
    }

    void the_page_of_a_program_that_is_not_in_the_list_opens()
    {
        open();
        QVERIFY(settled());
        const QString id = u"flathub:org.example.App5999"_s;
        const SysApp found = [&] { SysIndex idx; m_pc.setUp(idx); idx.setRoots({m_pc.flatpak()}, {}); if (!refreshed(idx)) return SysApp(); const auto l = search(idx, u"sample 5999"_s); return l.isEmpty() ? SysApp() : l.first(); }();
        QVERIFY2(!found.id.isEmpty(), qPrintable(id));
        m_win->setProperty("detailId", found.id);
        QVERIFY(waitFor([&] { return findItem(m_win->contentItem(), [&](QQuickItem *i) { return i->isVisible() && i->inherits("QQuickText") && i->property("text").toString() == found.name; }) != nullptr; }));
    }

    void a_chip_filters_both()
    {
        open();
        QVERIFY(settled());
        QQuickItem *chip = nullptr;
        QVERIFY(waitFor([&] { chip = findItem(m_win->contentItem(), [](QQuickItem *i) { return i->isVisible() && i->property("checkable").toBool() && i->property("text").toString() == u"Education"_s; }); return chip != nullptr; }));
        press(chip);
        QVERIFY(waitFor([this] { return sys()->property("category").toString() == u"education"_s && !sys()->property("busy").toBool() && !rows().isEmpty(); }));
        for (QQuickItem *r : rows()) QCOMPARE(r->property("name").toString().right(4).toInt() % 6, 5);
    }

    void the_arrow_keys_walk_out_of_the_window()
    {
        open({412, 915});
        QVERIFY(settled());
        QVERIFY(waitFor([this] { return !rows().isEmpty(); }));
        QQuickItem *f = flick(u"apps"_s), *firstRow = rows().first();
        firstRow->forceActiveFocus(Qt::TabFocusReason);
        const QString begin = firstRow->objectName();
        for (int n = 0; n < 40; ++n) QTest::keyClick(m_win, Qt::Key_Down);
        QQuickItem *now = m_win->activeFocusItem();
        QVERIFY(now && now->objectName().startsWith(u"sysrow-"_s) && now->objectName() != begin);
        const QRectF view = place(f), at = place(now);
        QVERIFY2(at.top() >= view.top() - 1 && at.bottom() <= view.bottom() + 1, "the row with the focus is outside the window");
        for (int n = 0; n < 40; ++n) QTest::keyClick(m_win, Qt::Key_Up);
        QCOMPARE(m_win->activeFocusItem()->objectName(), begin);
    }

    void a_catalogue_that_is_not_here_is_said_in_words()
    {
        const QString none = m_pc.dir.filePath(u"none"_s);
        QFile::remove(m_pc.index());
        use(none);
        open();
        QVERIFY(waitFor([this] { return seen(u"systemAppsNotice"_s) && !sys()->property("notice").toString().isEmpty(); }, 20000));
        QQuickItem *again = seen(u"systemAppsRetry"_s);
        QVERIFY(again);
        const auto calls = [this] { return read(m_pc.dir.filePath(u"calls"_s)).count('\n'); };
        const auto before = calls();
        QVERIFY(before > 0);
        QMetaObject::invokeMethod(again, "clicked");
        QVERIFY(waitFor([&] { return calls() > before; }));
    }
};

QTEST_MAIN(TstStoreSysApps)
#include "tst_store_sysapps.moc"
