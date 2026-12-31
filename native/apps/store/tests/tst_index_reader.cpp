// SPDX-License-Identifier: AGPL-3.0-or-later
// What the build program takes from the catalogues of Flathub and Debian.
#include "index_test_util.h"

#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QProcess>

using namespace IndexTest;

class TstIndexReader : public QObject {
    Q_OBJECT

    static int run(const QStringList &args)
    {
        QProcess p;
        p.start(QStringLiteral(TAOS_STORE_INDEXER), args);
        return p.waitForFinished(20000) && p.exitStatus() == QProcess::NormalExit ? p.exitCode() : -1;
    }

private Q_SLOTS:
    void both_catalogues_become_one_list()
    {
        Computer pc;
        write(pc.flathubFile(), data(u"flathub.xml"_s));
        write(pc.debianFile(), data(u"debian.yml"_s));
        SysIndex idx;
        pc.setUp(idx);
        QVERIFY(refreshed(idx));
        QCOMPARE(idx.state(u"flathub"_s), SysIndex::Ready);
        QCOMPARE(idx.state(u"debian"_s), SysIndex::Ready);
        QCOMPARE(idx.broken(), 1);   // org.example.Broken has no name

        // five of Flathub and five of Debian, two of them in both; no command line programs
        QCOMPARE(names(search(idx, {})),
                 QStringList({u"BothApp"_s, u"Clashy"_s, u"Clashy"_s, u"DebOnly"_s, u"GIMP"_s, u"HtmlDesc"_s, u"Inkscape"_s, u"PayApp"_s}));

        const SysApp gimp = byId(idx, u"org.gimp.GIMP"_s);
        QCOMPARE(gimp.versions.size(), 2);
        QCOMPARE(gimp.versions.at(0).source, u"flathub"_s);
        QCOMPARE(gimp.versions.at(0).version, u"2.10.38"_s);
        QVERIFY(!gimp.versions.at(0).proprietary);
        QCOMPARE(gimp.versions.at(1).source, u"debian"_s);
        QCOMPARE(gimp.versions.at(1).package, u"gimp"_s);
        QCOMPARE(gimp.summary, u"Image editor for photos"_s);   // Flathub's words stay
        QCOMPARE(gimp.homepage, u"https://www.gimp.org/"_s);
        QCOMPARE(gimp.categoryKey, u"graphics"_s);
        QCOMPARE(gimp.ageRating, u"7"_s);

        QVERIFY(byId(idx, u"com.example.Proprietary"_s).versions.at(0).proprietary);
        QCOMPARE(byId(idx, u"org.example.HtmlDesc"_s).description, u"Hello world & friends . one"_s);
        const SysApp debOnly = byId(idx, u"org.example.DebOnly"_s);
        QCOMPARE(debOnly.iconPath, u"/var/lib/swcatalog/icons/debian/64x64/deblonly_deblonly.png"_s);
        QVERIFY(debOnly.ageRating.isEmpty());
        QVERIFY(byId(idx, u"org.example.ConsoleTool"_s).id.isEmpty());
        QVERIFY(byId(idx, u"org.example.ConsoleDeb"_s).id.isEmpty());
    }

    void words_without_a_language_win()
    {
        Computer pc;
        write(pc.flathubFile(), data(u"flathub_r2.xml"_s));
        const QString icons = QFileInfo(pc.flathubFile()).absolutePath() + u"/icons/128x128/"_s;
        write(icons + u"org.kde.krita.png"_s, "x");
        SysIndex idx;
        pc.setUp(idx);
        QVERIFY(refreshed(idx));

        const SysApp damask = byId(idx, u"app.drey.Damask"_s);
        QCOMPARE(damask.name, u"Damask"_s);
        QCOMPARE(damask.summary, u"Automatic wallpapers from the web"_s);
        QCOMPARE(damask.description, u"Find beautiful wallpapers. Many sources"_s);
        QVERIFY(damask.ageRating.isEmpty());
        QVERIFY(damask.iconPath.isEmpty());   // named in the catalogue, but there is no such file

        const SysApp krita = byId(idx, u"org.kde.krita"_s);
        QCOMPARE(krita.summary, u"Digital painting program"_s);
        QVERIFY(krita.versions.at(0).verified);
        QCOMPARE(krita.versions.at(0).package, u"app/org.kde.krita/x86_64/stable"_s);
        QCOMPARE(krita.ageRating, u"12"_s);
        QCOMPARE(krita.iconPath, icons + u"org.kde.krita.png"_s);

        QCOMPARE(byId(idx, u"org.example.Legacy"_s).name, u"Legacy App"_s);
        const SysApp mobile = byId(idx, u"org.example.Mobile"_s);
        QCOMPARE(mobile.categoryKey, u"office"_s);   // more telling than Utility
        QVERIFY(mobile.fitsPhone);
    }

    void debian_text_in_every_writing_style()
    {
        Computer pc;
        write(pc.debianFile(), data(u"debian_r2.yml"_s) + R"(---
Type: desktop-application
ID: org.example.Kw
Package: kw
Name:
  C: Kw
Keywords:
  en:
  - englishword
  C:
  - cword
)");
        SysIndex idx;
        pc.setUp(idx);
        QVERIFY(refreshed(idx));
        QCOMPARE(idx.state(u"flathub"_s), SysIndex::Missing);
        QCOMPARE(idx.state(u"debian"_s), SysIndex::Ready);

        const SysApp gitg = byId(idx, u"org.gnome.gitg"_s);
        QCOMPARE(gitg.summary, u"Graphical user interface for git"_s);
        QCOMPARE(gitg.categoryKey, u"tools"_s);
        QVERIFY(gitg.description.contains(u"visualize the history"_s));
        QCOMPARE(gitg.iconPath, u"/var/lib/swcatalog/icons/debian-tests/64x64/gitg_gitg.png"_s);
        QCOMPARE(names(search(idx, u"repository"_s)), QStringList{u"gitg"_s});

        const SysApp folded = byId(idx, u"org.example.Folded"_s);
        QCOMPARE(folded.name, u"Folded: App"_s);
        QCOMPARE(folded.summary, u"A long summary that is folded across lines and should not be cut."_s);
        QCOMPARE(folded.categoryKey, u"office"_s);
        QVERIFY(folded.versions.at(0).proprietary);

        QCOMPARE(names(search(idx, u"cword"_s)), QStringList{u"Kw"_s});
        QVERIFY(search(idx, u"englishword"_s).isEmpty());
    }

    void what_looks_like_a_tag_in_plain_text_stays()
    {
        Computer pc;
        write(pc.flathubFile(), catalogue(component("a.Tags", "Tags",
            "<summary>Edits &lt;map&gt; &amp; more</summary><description><p>See &lt;https://example.org/&gt;.</p><p>Bye</p></description>"
            "<url type=\"homepage\">https://example.org/Five%20or%20more</url>")));
        write(pc.debianFile(), R"(---
File: DEP-11
---
Type: desktop-application
ID: b.Tags
Package: tags
Name:
  C: Tags
Summary:
  C: Edits <map> & more
Description:
  C: >-
    <p>See &lt;https://example.org/&gt; and &amp;lt;.</p><ul><li>Bye</li></ul>
)");
        SysIndex idx;
        pc.setUp(idx);
        QVERIFY(refreshed(idx));
        const SysApp a = byId(idx, u"a.Tags"_s), b = byId(idx, u"b.Tags"_s);
        QCOMPARE(a.summary, u"Edits <map> & more"_s);
        QCOMPARE(a.description, u"See <https://example.org/>. Bye"_s);
        QCOMPARE(a.homepage, u"https://example.org/Five%20or%20more"_s);
        QCOMPARE(b.summary, u"Edits <map> & more"_s);
        QCOMPARE(b.description, u"See <https://example.org/> and &lt;. Bye"_s);
    }

    void fits_a_phone_only_with_touch_and_a_small_size()
    {
        Computer pc;
        const QByteArray touch = "<control>touch</control>", small = "<display_length compare=\"ge\">360</display_length>";
        write(pc.flathubFile(), catalogue(component("a.Touch", "Touch", "<recommends>" + touch + "</recommends>")
            + component("a.Small", "Small", "<requires>" + small + "</requires>")
            + component("a.Apart", "Apart", "<requires>" + small + "</requires><supports>" + touch + "</supports>")
            + component("a.Large", "Large", "<supports>" + touch + "<display_length compare=\"ge\">1024</display_length></supports>")));
        SysIndex idx;
        pc.setUp(idx);
        QVERIFY(refreshed(idx));
        QVERIFY(!byId(idx, u"a.Touch"_s).fitsPhone);
        QVERIFY(!byId(idx, u"a.Small"_s).fitsPhone);
        QVERIFY(byId(idx, u"a.Apart"_s).fitsPhone);
        QVERIFY(!byId(idx, u"a.Large"_s).fitsPhone);
    }

    void lengths_addresses_and_icons_are_kept_in_bounds()
    {
        Computer pc;
        write(pc.dir.filePath(u"secret.png"_s), "x");
        write(pc.flathubFile(), catalogue(component("a.Long", "Long",
            "<summary>" + QByteArray(320, 's') + "</summary><url type=\"homepage\">javascript:alert(1)</url>"
            "<icon type=\"cached\">../../../../../../../secret.png</icon>")));
        SysIndex idx;
        pc.setUp(idx);
        QVERIFY(refreshed(idx));
        const SysApp app = byId(idx, u"a.Long"_s);
        QCOMPARE(app.summary.size(), 300);
        QVERIFY(app.homepage.isEmpty());
        QVERIFY(app.iconPath.isEmpty());
    }

    void own_apps_are_left_out_and_pairs_are_joined()
    {
        Computer pc;
        write(pc.flathubFile(), catalogue(component("org.mozilla.firefox", "Firefox") + component("a.One", "One")));
        write(pc.debianFile(), "---\nType: desktop-application\nID: deb-one.desktop\nPackage: one\nName:\n  C: One\n");
        write(pc.dir.filePath(u"same.json"_s), R"([["a.One", "deb-one.desktop"]])");
        SysIndex idx;
        pc.setUp(idx);
        idx.setSameAppMap(pc.dir.filePath(u"same.json"_s));
        QVERIFY(refreshed(idx));   // the list of own apps is the one inside the program
        const QList<SysApp> all = search(idx, {});
        QCOMPARE(names(all), QStringList{u"One"_s});
        QCOMPARE(all.first().versions.size(), 2);
    }

    void every_own_app_is_in_the_list_of_own_ids()
    {
        const QString store = QStringLiteral(TAOS_STORE_DIR);
        const auto object = [](const QString &path) { return QJsonDocument::fromJson(read(path)).object(); };
        const QJsonObject own = object(store + u"/catalog/own-ids.json"_s);
        QStringList wanted;
        const QDir manifests(store + u"/../../shell/appgroups/catalog"_s);
        for (const QString &name : manifests.entryList({u"*.json"_s}, QDir::Files)) {
            const QJsonObject o = object(manifests.filePath(name));
            if (o["kind"_L1] == "container-desktop-app"_L1) wanted << o["id"_L1].toString();
        }
        QVERIFY(!wanted.isEmpty());
        const QJsonObject curated = object(store + u"/catalog/curated.json"_s);
        for (const QJsonValue &shelf : curated["shelves"_L1].toObject())
            for (const QJsonValue &id : shelf.toArray()) wanted << id.toString();
        wanted << curated["icons"_L1].toObject().keys() << curated["featured"_L1].toString();
        for (const QString &id : std::as_const(wanted)) QVERIFY2(own.contains(id), qPrintable(id));
        QVERIFY(QJsonDocument::fromJson(read(store + u"/catalog/same-app.json"_s)).isArray());
    }

    void a_run_that_fails_or_is_killed_leaves_the_old_index()
    {
        Computer pc;
        write(pc.flathubFile(), data(u"flathub.xml"_s));
        const QStringList args{u"--flatpak"_s, pc.flatpak(), u"--debian"_s, pc.lists(), u"--out"_s, pc.index()};
        QCOMPARE(run(args), 0);
        const QByteArray before = read(pc.index());
        QVERIFY(!before.isEmpty());

        write(pc.flathubFile(), data(u"flathub.xml"_s).left(1500));
        QCOMPARE(run(args), 3);
        QCOMPARE(read(pc.index()), before);
        write(pc.flathubFile(), catalogue({}));
        QCOMPARE(run(args), 3);   // a catalogue without a single program
        QCOMPARE(read(pc.index()), before);
        QCOMPARE(run({u"--flatpak"_s, pc.flatpak(), u"--out"_s, u"/proc/none/index"_s}), 3);

        QByteArray many;
        for (int i = 0; i < 3000; ++i) many += component("a.App" + QByteArray::number(i), "App");
        write(pc.flathubFile(), catalogue(many));
        for (int ms = 0; ms < 40; ms += 8) {
            QProcess p;
            p.start(QStringLiteral(TAOS_STORE_INDEXER), args);
            QVERIFY(p.waitForStarted());
            QTest::qSleep(ms);
            p.kill();
            p.waitForFinished();
            SysIndex idx;
            pc.setUp(idx, u"/bin/false"_s);
            QVERIFY(refreshed(idx));
            QVERIFY(idx.usable());
        }
        QCOMPARE(run(args), 0);
        QCOMPARE(QDir(QFileInfo(pc.index()).path()).entryList(QDir::Files), QStringList{u"index-v1.sqlite"_s});
    }

    void a_compressed_file_that_breaks_off_is_refused()
    {
        Computer pc;
        const auto pack = [&pc](const QByteArray &text) {
            const QString plain = pc.dir.filePath(u"plain"_s);
            write(plain, text);
            QProcess gzip;
            gzip.start(u"gzip"_s, {u"-c"_s, plain});
            return gzip.waitForFinished() ? gzip.readAllStandardOutput() : QByteArray();
        };
        const QByteArray packed = pack(data(u"flathub.xml"_s));
        const QStringList args{u"--flatpak"_s, pc.flatpak(), u"--out"_s, pc.index()};
        write(pc.flathubFile() + u".gz"_s, packed.left(packed.size() - 100));
        QCOMPARE(run(args), 3);
        write(pc.flathubFile() + u".gz"_s, packed);
        QCOMPARE(run(args), 0);

        // Debian's list, broken off exactly between two programs: what is there reads well, but it is not all
        const QByteArray list = pack(data(u"debian_r2.yml"_s));
        const QStringList debian{u"--debian"_s, pc.lists(), u"--out"_s, pc.index()};
        write(pc.debianFile() + u".gz"_s, list + list.left(12));
        QCOMPARE(run(debian), 3);
        write(pc.debianFile() + u".gz"_s, list);
        QCOMPARE(run(debian), 0);
    }
};

QTEST_GUILESS_MAIN(TstIndexReader)
#include "tst_index_reader.moc"
