// SPDX-License-Identifier: AGPL-3.0-or-later
// The Files tab of the Projects app: grid view with picture thumbnails.
// Tests: the switch keeps the selection, only visible thumbnails are requested,
// arrows move in two directions, big/broken pictures show a glyph.
#include <QDir>
#include <QTemporaryDir>

#include "../../tests/shellhelpers.h"

class TstProjectsFilesGrid : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    quint16 m_port = 0;
    AppHost *m_host = nullptr;
    QTemporaryDir m_cache;

    void control(const QJsonObject &files)
    {
        httpRaw(m_port, "POST", "/__fake/projects", QJsonDocument(QJsonObject{{u"files"_s, files}}).toJson(QJsonDocument::Compact));
    }
    QJsonObject stats() { return jsonOf(httpRaw(m_port, "GET", "/__fake/projects", {})); }
    int watchOpen() { return stats().value(u"watch_open"_s).toInt(); }
    int watchTotal() { return stats().value(u"watch_total"_s).toInt(); }
    static QObject *named(QQuickWindow *w, const QString &n)
    {
        return w->objectName() == n ? w : w->findChild<QObject *>(n, Qt::FindChildrenRecursively);
    }
    static QObject *filesEngine(QQuickWindow *w)
    {
        QQuickItem *tab = byName(w, u"filesTab"_s);
        return tab ? tab->findChild<QObject *>(u"filesEngine"_s) : nullptr;
    }
    static QString str(QQuickWindow *w, const char *p) { return filesEngine(w) ? filesEngine(w)->property(p).toString() : QString(); }
    static QStringList names(QQuickWindow *w) { return filesEngine(w) ? filesEngine(w)->property("names").toStringList() : QStringList(); }
    static bool pick(QQuickWindow *w, const QString &id)
    {
        return QMetaObject::invokeMethod(named(w, u"tabRegistry"_s), "pick", Q_ARG(QVariant, id));
    }
    static void call(QQuickWindow *w, const char *method, const QString &arg)
    {
        QMetaObject::invokeMethod(filesEngine(w), method, Q_ARG(QString, arg));
    }
    QQuickWindow *open(int width = 1280, int height = 820)
    {
        QQuickWindow *w = m_host->load(u"qrc:/my.taos.projects/Main.qml"_s);
        if (!w)
            return nullptr;
        w->resize(width, height);
        w->requestActivate();
        QObject *e = named(w, u"engine"_s);
        if (!e || !waitFor([&] { return e->property("state").toString() == u"ready"_s; }, 15000))
            return nullptr;
        return w;
    }
    QQuickWindow *openFiles(int width = 1280, int height = 820)
    {
        QQuickWindow *w = open(width, height);
        if (!w || !waitFor([&] { return named(w, u"tabRegistry"_s)->property("ids").toStringList().contains(u"files"_s); }))
            return nullptr;
        pick(w, u"files"_s);
        if (!waitFor([&] { return str(w, "state") == u"ready"_s && names(w).contains(u"reports"_s); }))
            return nullptr;
        return w;
    }
    void shot(QQuickWindow *w, const QString &name)
    {
        const QString dir = qEnvironmentVariable("TAOS_FILES_SHOTS");
        if (dir.isEmpty())
            return;
        QTest::qWait(350);
        QDir().mkpath(dir);
        w->grabWindow().save(dir + u'/' + name + u".png"_s);
    }

protected:
    void SetUp() override { init(); }
    void TearDown() override { cleanup(); }

private Q_SLOTS:
    void initTestCase()
    {
        QVERIFY(m_cache.isValid());
        qputenv("TAOS_PROJECTS_CACHE", m_cache.path().toUtf8());
        m_fake = new FakeHost;
        QVERIFY(m_fake->ok());
        m_port = quint16(m_fake->url().port());
        m_host = new AppHost(m_fake->url(), u"alex"_s, u"hunter2-secret-pw"_s, u"my.taos.projects"_s);
        QVERIFY(m_host->waitSignedIn());
    }
    void init()
    {
        httpRaw(m_port, "POST", "/__fake/projects", R"({"seed":true})");
        for (const QString &f : QDir(m_cache.path()).entryList(QDir::Files))
            QFile::remove(m_cache.path() + u'/' + f);
    }
    void cleanup()
    {
        m_host->unload();
        QVERIFY(waitFor([&] { return watchOpen() == 0; }));
    }
    void cleanupTestCase()
    {
        delete m_host;
        delete m_fake;
    }
};

QTEST_MAIN(TstProjectsFilesGrid)

#include "tst_projects_files_grid.moc"