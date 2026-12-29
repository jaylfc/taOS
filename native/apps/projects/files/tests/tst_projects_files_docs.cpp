// SPDX-License-Identifier: AGPL-3.0-or-later
// Reading documents in the Files tab, against the fake controller: tables and task lists, raw HTML as text,
// no request for any picture a document names, the outline, links only on a click and only to the web, and a
// file too large to read offered as a download that stays in its folder. The document checked is the one the
// view really shows. With TAOS_FILES_SHOTS=<dir> some steps are also saved as pictures.
#include <QDir>
#include <QQuickTextDocument>
#include <QTcpServer>
#include <QTemporaryDir>
#include <QTextDocument>
#include <QTextList>
#include <QTextTable>

#include <QClipboard>
#include "../../tests/shellhelpers.h"
#include "../src/docengine.h"

class Launcher : public QObject
{
    Q_OBJECT
public:
    QStringList opened;
    Q_INVOKABLE void open(const QString &url) { opened << url; }
};

class TstProjectsFilesDocs : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    quint16 m_port = 0;
    AppHost *m_host = nullptr;
    QTemporaryDir m_cache;
    Launcher m_launcher;

    void add(const QString &path, const QString &text)
    {
        const QJsonObject files{{u"add"_s, QJsonObject{{path, text}}}};
        httpRaw(m_port, "POST", "/__fake/projects", QJsonDocument(QJsonObject{{u"files"_s, files}}).toJson(QJsonDocument::Compact));
    }
    QStringList fileRequests()
    {
        QStringList out;
        for (const QJsonValue &v : jsonOf(httpRaw(m_port, "GET", "/__fake/projects", {})).value(u"files_reqs"_s).toArray())
            out << v.toObject().value(u"path"_s).toString();
        return out;
    }
    static QQuickItem *tab(QQuickWindow *w) { return byName(w, u"filesTab"_s); }
    static QObject *doc(QQuickWindow *w) { return tab(w) ? tab(w)->findChild<QObject *>(u"docEngine"_s) : nullptr; }
    static QString str(QObject *o, const char *p) { return o ? o->property(p).toString() : QString(); }
    static QString state(QQuickWindow *w) { return str(doc(w), "state"); }
    static QTextDocument *shownDocument(QQuickWindow *w)
    {
        QQuickItem *edit = byName(w, u"docText"_s);
        if (!edit)
            return nullptr;
        auto *qd = qobject_cast<QQuickTextDocument *>(edit->property("textDocument").value<QObject *>());
        return qd ? qd->textDocument() : nullptr;
    }
    static QString text(QQuickWindow *w) { return shownDocument(w) ? shownDocument(w)->toPlainText() : QString(); }

    QQuickWindow *openDocument(const QString &file, int width = 1280, int height = 820)
    {
        QQuickWindow *w = m_host->load(u"qrc:/my.taos.projects/Main.qml"_s);
        if (!w)
            return nullptr;
        w->resize(width, height);
        w->requestActivate();
        QObject *e = w->findChild<QObject *>(u"engine"_s);
        if (!e || !waitFor([&] { return e->property("state").toString() == u"ready"_s; }, 15000))
            return nullptr;
        // the project by name: an earlier test may have left another one selected
        g_currentContext->announceActivation({u"taos-projects"_s, u"--project"_s, u"prj-taos"_s, u"--file"_s, file});
        if (!waitFor([&] { return doc(w) != nullptr; }))
            return nullptr;
        doc(w)->setProperty("launcher", QVariant::fromValue<QObject *>(&m_launcher));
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
        m_launcher.opened.clear();
        for (const QString &f : QDir(m_cache.path()).entryList(QDir::Files))
            QFile::remove(m_cache.path() + u'/' + f);
    }
    void cleanup() { m_host->unload(); }
    void cleanupTestCase()
    {
        delete m_host;
        delete m_fake;
    }

    void tables_and_task_lists_render()
    {
        QQuickWindow *w = openDocument(u"reports/weekly.md"_s);
        QVERIFY(w);
        QVERIFY(waitFor([&] { return state(w) == u"ready"_s && text(w).contains(u"Weekly report"_s); }));
        QTextDocument *d = shownDocument(w);
        QTextTable *table = nullptr;
        for (QTextFrame *f : d->rootFrame()->childFrames())
            if (auto *t = qobject_cast<QTextTable *>(f))
                table = t;
        QVERIFY(table);
        QCOMPARE(table->rows(), 4);
        QCOMPARE(table->columns(), 4);
        QCOMPARE(table->cellAt(1, 0).firstCursorPosition().block().text(), u"Desktop"_s);
        int checked = 0, unchecked = 0, listItems = 0, h1 = 0;
        for (QTextBlock b = d->begin(); b.isValid(); b = b.next()) {
            checked += b.text().startsWith(QChar(0x2611));
            unchecked += b.text().startsWith(QChar(0x2610));
            listItems += b.textList() != nullptr;
            h1 += b.blockFormat().headingLevel() == 1;
        }
        QCOMPARE(checked, 2);
        QCOMPARE(unchecked, 1);
        QVERIFY(listItems >= 4);
        // headings are larger than the text under them
        const auto size = [d](const QString &line) {
            for (QTextBlock b = d->begin(); b.isValid(); b = b.next())
                if (b.text() == line)
                    return b.begin().fragment().charFormat().font().pixelSize();
            return 0;
        };
        QCOMPARE(size(u"Weekly report"_s), 24);
        QCOMPARE(size(u"Highlights"_s), 20);
        QCOMPARE(h1, 1);
        QVERIFY(text(w).contains(u"cmake --build build"_s));
        QVERIFY(text(w).contains(u"Diagram source"_s));
        QVERIFY(text(w).contains(u"graph TD"_s));
        shot(w, u"doc-weekly"_s);
        // select and copy: the whole document is selectable
        QQuickItem *edit = byName(w, u"docText"_s);
        QMetaObject::invokeMethod(edit, "selectAll");
        QVERIFY(edit->property("selectedText").toString().contains(u"End of report"_s));
        // Esc goes back to the folder, with the file still selected
        edit->forceActiveFocus();
        QTest::keyClick(w, Qt::Key_Escape);
        QVERIFY(waitFor([&] { return shown(w, u"fileRow-weekly.md"_s) != nullptr; }));
        QCOMPARE(tab(w)->findChild<QObject *>(u"filesEngine"_s)->property("selectedName").toString(), u"weekly.md"_s);
        // and a click opens it again; a name with every awkward character opens too
        clickItem(w, steady(w, {u"fileRow-Q4 plan #2 100% caf\u00e9.md"_s}));
        QVERIFY(waitFor([&] { return text(w).contains(u"It opened."_s); }));
    }

    void raw_html_is_text()
    {
        add(u"reports/raw.md"_s, u"Before <b>bold</b> and <span style=\"color:red\">red</span>.\n\n"
                                  "<script>alert(1)</script>\n\n<h1>not a heading</h1>\n\nafter\n"_s);
        QQuickWindow *w = openDocument(u"reports/raw.md"_s);
        QVERIFY(w);
        QVERIFY(waitFor([&] { return state(w) == u"ready"_s && text(w).contains(u"after"_s); }));
        QVERIFY(text(w).contains(u"<b>bold</b>"_s));
        QVERIFY(text(w).contains(u"<script>alert(1)</script>"_s));
        QVERIFY(text(w).contains(u"<h1>not a heading</h1>"_s));
        for (QTextBlock b = shownDocument(w)->begin(); b.isValid(); b = b.next())
            QCOMPARE(b.blockFormat().headingLevel(), 0);
        // a plain text file is shown as it is written
        g_currentContext->announceActivation({u"taos-projects"_s, u"--file"_s, u"notes.txt"_s});
        QVERIFY(waitFor([&] { return text(w).contains(u"# not a heading"_s); }));
        QVERIFY(text(w).contains(u"<b>no</b>"_s));
        shot(w, u"doc-text"_s);
    }

    void no_request_to_a_remote_picture()
    {
        QTcpServer trap;
        QVERIFY(trap.listen(QHostAddress::LocalHost));
        int hits = 0;
        connect(&trap, &QTcpServer::newConnection, this, [&] { ++hits; });
        const QString at = u"http://127.0.0.1:%1"_s.arg(trap.serverPort());
        add(u"reports/pictures.md"_s,
            u"![one](%1/a.png)\n\n<img src=\"%1/b.png\">\n\n![two][ref]\n\n[ref]: %1/c.png\n\n"
            "![local](file:///etc/hostname) ![up](../logo.png) ![here](logo.png)\n\n"
            "[![badge](%1/d.png)](https://example.com)\n\n| t |\n|---|\n| ![cell](%1/e.png) |\n\n"
            "[quote](<%1/\"><img src=%1/f.png>>)\n\n```\"><img src=%1/g.png>\ncode\n```\n\n"
            "> ![quoted](%1/h.png)\n\n- ![item](%1/i.png)\n\n# ![head](%1/j.png)\n\nafter\n"_s.arg(at));
        QQuickWindow *w = openDocument(u"reports/pictures.md"_s);
        QVERIFY(w);
        QVERIFY(waitFor([&] { return state(w) == u"ready"_s && text(w).contains(u"after"_s); }));
        QTest::qWait(1000);
        w->grabWindow();   // force a paint of everything on screen
        QTest::qWait(300);
        QCOMPARE(hits, 0);
        for (QTextBlock b = shownDocument(w)->begin(); b.isValid(); b = b.next())
            for (auto it = b.begin(); !it.atEnd(); ++it)
                QVERIFY2(!it.fragment().charFormat().isImageFormat(), qPrintable(b.text()));
        QVERIFY(text(w).contains(u"one"_s));   // the words that stood for the picture are kept
        QVERIFY(m_launcher.opened.isEmpty());
    }

    void outline_jumps_to_a_heading()
    {
        for (const auto &size : {QSize(1280, 820), QSize(800, 900), QSize(390, 844)}) {
            QQuickWindow *w = openDocument(u"reports/weekly.md"_s, size.width(), size.height());
            QVERIFY(w);
            QVERIFY(waitFor([&] { return state(w) == u"ready"_s; }));
            const QVariantList headings = doc(w)->property("headings").toList();
            QVERIFY(headings.size() > 30);
            QCOMPARE(headings.at(1).toMap().value(u"text"_s).toString(), u"Highlights"_s);
            QQuickItem *flick = byName(w, u"docFlick"_s);
            QVERIFY(flick);
            if (size.width() < 1280) {
                clickItem(w, steady(w, {u"docOutlineButton"_s}));
                shot(w, u"doc-outline-%1"_s.arg(size.width()));
            }
            QQuickItem *row = steady(w, {u"outline-3"_s});
            QVERIFY(row);
            // on screen, not only there: a sheet with no height still has items a click can be aimed at
            const QRectF at = row->mapRectToScene(row->boundingRect());
            QVERIFY2(row->width() > 100 && row->parentItem()->parentItem()->height() > 100,
                     qPrintable(u"%1x%2"_s.arg(row->width()).arg(row->parentItem()->parentItem()->height())));
            QVERIFY(QRectF(0, 0, w->width(), w->height()).contains(at));
            const qreal before = flick->property("contentY").toReal();
            clickItem(w, row);
            QVERIFY(waitFor([&] { return flick->property("contentY").toReal() > before + 100; }));
            QObject *view = tab(w)->findChild<QObject *>(u"docView"_s);
            QCOMPARE(view->property("currentHeading").toInt(), 3);
            if (size.width() < 1280)
                QVERIFY(waitFor([&] { return shown(w, u"outline-3"_s) == nullptr; }));   // the sheet closes
            // scrolling marks the heading being read
            flick->setProperty("contentY", 0);
            QVERIFY(waitFor([&] { return view->property("currentHeading").toInt() == 0; }));
        }
    }

    void only_safe_links_reach_the_launcher()
    {
        add(u"reports/links.md"_s, u"[good](https://example.com/page)\n\ntext\n"_s);
        QQuickWindow *w = openDocument(u"reports/links.md"_s);
        QVERIFY(w);
        QVERIFY(waitFor([&] { return state(w) == u"ready"_s; }));
        QTest::qWait(300);
        QVERIFY(m_launcher.opened.isEmpty());   // nothing opens by itself
        QQuickItem *edit = byName(w, u"docText"_s);
        QRectF at;
        QMetaObject::invokeMethod(edit, "positionToRectangle", Q_RETURN_ARG(QRectF, at), Q_ARG(int, 2));
        QTest::mouseClick(w, Qt::LeftButton, {}, edit->mapToScene(at.center()).toPoint());
        QVERIFY(waitFor([&] { return m_launcher.opened.size() == 1; }));
        for (const char *bad : {"file:///etc/passwd", "javascript:alert(1)", "data:text/html,x", "mailto:a@example.com",
                                "weekly.md", "//example.com/x", "smb://host/share", "http:", "  ", "vbscript:x"})
            QMetaObject::invokeMethod(doc(w), "openLink", Q_ARG(QString, QString::fromLatin1(bad)));
        QMetaObject::invokeMethod(doc(w), "openLink", Q_ARG(QString, u"HTTP://example.com/two"_s));
        QCOMPARE(m_launcher.opened.size(), 2);
        QCOMPARE(m_launcher.opened.at(0), u"https://example.com/page"_s);
        QVERIFY(str(tab(w)->findChild<QObject *>(u"filesEngine"_s), "notice").isEmpty()
                || str(doc(w), "message").contains(u"web"_s));
    }

    void another_project_or_sign_out_closes_the_document()
    {
        QQuickWindow *w = openDocument(u"reports/weekly.md"_s);
        QVERIFY(w);
        QVERIFY(waitFor([&] { return state(w) == u"ready"_s; }));
        QPointer<QObject> view = tab(w)->findChild<QObject *>(u"docView"_s);
        QPointer<QObject> engine = doc(w);
        g_currentContext->announceActivation({u"taos-projects"_s, u"--project"_s, u"prj-site"_s, u"--tab"_s, u"files"_s});
        QVERIFY(waitFor([&] { return view && !view->property("shown").toBool(); }));
        QCOMPARE(engine->property("state").toString(), u"idle"_s);
        QVERIFY(engine->property("markdown").isValid());
        QVERIFY(text(w).isEmpty());
        QVERIFY(engine->property("name").toString().isEmpty());
        // and leaving drops the page with the document in it
        m_host->session().signOut();
        QVERIFY(waitFor([&] { return engine.isNull() || engine->property("state").toString() == u"idle"_s; }));
        QVERIFY(waitFor([&] { return text(w).isEmpty(); }));
        m_host->session().signIn(u"alex"_s, u"hunter2-secret-pw"_s);
        QVERIFY(m_host->waitSignedIn());
    }

    void a_hostile_name_is_only_ever_a_leaf()
    {
        using Taos::ProjectsApp::DocEngine;
        const QList<QPair<QString, QString>> names{
            {u".."_s, u"file"_s}, {u"."_s, u"file"_s}, {u""_s, u"file"_s}, {u"../../.escape"_s, u"escape"_s},
            {u"/etc/passwd"_s, u"passwd"_s}, {u"a/b/c.txt"_s, u"c.txt"_s}, {u"..\\..\\win.txt"_s, u"win.txt"_s},
            {u"a\nb\tc.md"_s, u"abc.md"_s}, {u"gpj\u202Eexe.md"_s, u"gpjexe.md"_s}, {u"  .bashrc"_s, u"bashrc"_s}};
        for (const auto &[from, to] : names) {
            const QString got = DocEngine::safeName(from);
            QVERIFY2(!got.contains(u'/') && !got.startsWith(u'.') && !got.isEmpty(), qPrintable(from));
            if (from.contains(u"win.txt"_s))
                QVERIFY(got.endsWith(u"win.txt"_s));
            else
                QCOMPARE(got, to);
        }
        QVERIFY(DocEngine::safeName(QString(400, u'x') + u".md"_s).toUtf8().size() <= 200);
        QVERIFY(DocEngine::safeName(QString(400, u'x') + u".md"_s).endsWith(u".md"_s));
        // an ending longer than the limit, also in signs of four bytes, is cut like the rest and never in half
        const QString face = u"\U0001F600"_s;
        for (const QString &longEnding : {u"a."_s + QString(400, u'x'), u"a."_s + face.repeated(300), face.repeated(300)}) {
            const QString cut = DocEngine::safeName(longEnding);
            QVERIFY(!cut.isEmpty() && cut.toUtf8().size() <= 200 && !cut.back().isHighSurrogate());
        }
    }

    void dragging_selects_across_paragraphs_and_copies()
    {
        QQuickWindow *w = openDocument(u"reports/weekly.md"_s);
        QVERIFY(w);
        QVERIFY(waitFor([&] { return state(w) == u"ready"_s; }));
        QTest::qWait(300);
        QQuickItem *edit = byName(w, u"docText"_s);
        QQuickItem *flick = byName(w, u"docFlick"_s);
        const auto at = [&](const QString &word) {
            QRectF r;
            QMetaObject::invokeMethod(edit, "positionToRectangle", Q_RETURN_ARG(QRectF, r),
                                      Q_ARG(int, int(text(w).indexOf(word))));
            return edit->mapToScene(r.center()).toPoint();
        };
        const QPoint from = at(u"The native"_s), to = at(u"Folder changes"_s);
        QTest::mousePress(w, Qt::LeftButton, {}, from);
        for (int i = 1; i <= 8; ++i)
            QTest::mouseMove(w, from + (to - from) * i / 8, 20);
        QTest::mouseRelease(w, Qt::LeftButton, {}, to);
        const QString picked = edit->property("selectedText").toString();
        QVERIFY2(picked.contains(u"Highlights"_s) && picked.contains(u"Files can be browsed"_s), qPrintable(picked));
        QCOMPARE(flick->property("contentY").toReal(), 0.0);
        QGuiApplication::clipboard()->clear();
        QTest::keyClick(w, Qt::Key_C, Qt::ControlModifier);
        QVERIFY(QGuiApplication::clipboard()->text().contains(u"Highlights"_s));
    }

    void a_large_file_offers_download()
    {
        QTemporaryDir target;
        QQuickWindow *w = openDocument(u"big/huge.md"_s);
        QVERIFY(w);
        QVERIFY(waitFor([&] { return state(w) == u"toobig"_s; }));
        QVERIFY(!fileRequests().contains(u"/api/projects/taos/files/big/huge.md"_s));   // not fetched to find out
        doc(w)->setProperty("downloadDir", target.path());
        shot(w, u"doc-toobig"_s);
        clickItem(w, steady(w, {u"docDownload"_s}));
        QVERIFY(waitFor([&] { return QFileInfo(target.filePath(u"huge.md"_s)).size() > 2000000; }));
        QVERIFY(waitFor([&] { return str(doc(w), "message").contains(u"huge.md"_s); }));
        clickItem(w, steady(w, {u"docDownload"_s}));   // never over an existing file
        QVERIFY(waitFor([&] { return QFileInfo::exists(target.filePath(u"huge (2).md"_s)); }));
        // a name that climbs is saved inside the folder all the same
        add(u"small.txt"_s, u"x"_s);
        QMetaObject::invokeMethod(doc(w), "load", Q_ARG(QString, u"small.txt"_s), Q_ARG(QString, u"../../.escape"_s),
                                  Q_ARG(double, 3e6));
        QMetaObject::invokeMethod(doc(w), "download");
        QVERIFY(waitFor([&] { return QFileInfo::exists(target.filePath(u"escape"_s)); }));
        QCOMPARE(QDir(target.path()).entryList(QDir::Files | QDir::Hidden).size(), 3);
    }
};

QTEST_MAIN(TstProjectsFilesDocs)
#include "tst_projects_files_docs.moc"
