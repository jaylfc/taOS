// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QtTest>

#include "providers_more.h"
#include "runner.h"
#include "location.h"
#include "engine.h"

using namespace taos::search;

static const CancelToken kNoCancel;

static QString fixtures() { return QStringLiteral(TAOS_LAUNCHER_FIXTURES); }
static QByteArray windowsJson() { QFile f(fixtures() + "/windows.json"); f.open(QIODevice::ReadOnly); return f.readAll(); }
static QStringList titles(const QList<Result> &r) { QStringList l; for (const Result &x : r) l << x.title; return l; }

class TestProviders : public QObject {
    Q_OBJECT
    QTemporaryDir m_tmp;
    int m_n = 0;
    std::shared_ptr<Frecency> frec() { return std::make_shared<Frecency>(m_tmp.path() + QString("/f%1.json").arg(m_n++)); }
    std::shared_ptr<AppsProvider> apps(std::shared_ptr<Frecency> f = {}) {
        return std::make_shared<AppsProvider>(f ? f : frec(), QStringList{ fixtures() + "/applications" }, "C", QStringList{});
    }
    std::shared_ptr<LauncherConfig> webConfig(const QByteArray &json = {}) {
        const QString path = m_tmp.path() + QString("/web%1.json").arg(m_n++);
        if (!json.isEmpty()) { QFile f(path); f.open(QIODevice::WriteOnly); f.write(json); f.close(); }
        return std::make_shared<LauncherConfig>(path);
    }
    // The real ranking: the default providers (fixture apps, files under a temporary home, calculator with units, Ask taOS).
    QList<Row> ranked(const QString &text, const std::shared_ptr<LauncherConfig> &cfg, const QString &appsDir = fixtures() + "/applications") {
        SearchEngine e;
        auto frec = this->frec();
        auto apps = std::make_shared<AppsProvider>(frec, QStringList{ appsDir }, "C", QStringList{});
        e.addProvider(apps);
        e.addProvider(std::make_shared<CommandsProvider>([](const QString &) { return false; }, frec));
        e.addProvider(std::make_shared<CalcProvider>());
        auto files = std::make_shared<FileIndex>(QStringList{ m_tmp.path() + "/home" }, m_tmp.path() + "/files-cache.txt");
        auto fp = std::make_shared<FilesProvider>(files);
        fp->m_forceAvailable = true;
        e.addProvider(fp);
        e.addProvider(std::make_shared<WebProvider>(cfg));
        e.addProvider(std::make_shared<AskProvider>(cfg, [] { return QList<DesktopEntry>(); }));
        QList<Result> all;
        for (const auto &p : e.providers()) all += p->query(text, kNoCancel);
        return arrange(all, text);
    }
    // the first result, with one (empty) action when there is none, so a missing row fails the checks instead of crashing
    static Result firstOf(const QList<Result> &r) {
        Result x = r.value(0);
        if (x.actions.isEmpty()) x.actions << Action{};
        return x;
    }
    static int rowOf(const QList<Row> &rows, const QString &id) {
        for (int i = 0; i < rows.size(); ++i) if (rows[i].r.id == id) return i;
        return -1;
    }
private slots:
    // ---- apps and ranking
    void appsFuzzyRanking() {
        auto a = apps();
        QCOMPARE(titles(a->query("fire", kNoCancel)).value(0), QString("Firefox"));
        QCOMPARE(titles(a->query("firefox", kNoCancel)).value(0), QString("Firefox"));
        QCOMPARE(titles(a->query("ffx", kNoCancel)).value(0), QString("Firefox"));
        QCOMPARE(titles(a->query("browser", kNoCancel)).value(0), QString("Firefox"));   // generic name / keyword
        QCOMPARE(titles(a->query("photos", kNoCancel)).value(0), QString("Image Viewer"));   // keyword
        QVERIFY(a->query("zzzzqq", kNoCancel).isEmpty());
        QVERIFY(!titles(a->query("hidden", kNoCancel)).contains("Hidden Thing"));   // NoDisplay never offered
    }
    void appsActionsIncludeDesktopActions() {
        auto a = apps();
        const Result r = a->query("firefox", kNoCancel).first();
        QStringList labels;
        for (const Action &x : r.actions) labels << x.label;
        QVERIFY(labels.contains("Open"));
        QVERIFY(labels.contains("New Window"));
        QVERIFY(labels.contains("New Private Window"));
        QCOMPARE(r.actions.first().verb, QString("launch"));
        QCOMPARE(r.actions.first().args, QStringList({ "firefox" }));
        const Result h = a->query("htop", kNoCancel).first();
        QCOMPARE(h.actions.first().data, QString("terminal"));
    }
    void frecencyLiftsUsedApps() {
        auto f = frec();
        auto a = apps(f);
        // "t" matches several apps; use the one with no frecency first, then make Music popular
        const QString before = a->query("m", kNoCancel).first().title;
        for (int i = 0; i < 6; ++i) f->record("app:taos-music.desktop");
        QCOMPARE(a->query("m", kNoCancel).first().title, QString("Music"));
        Q_UNUSED(before);
    }
    void emptyQuerySuggestsFrequent() {
        auto f = frec();
        auto a = apps(f);
        QVERIFY(a->query("", kNoCancel).isEmpty());   // nothing used yet
        f->record("app:foot.desktop"); f->record("app:foot.desktop"); f->record("app:firefox.desktop");
        QCOMPARE(titles(a->query("", kNoCancel)), QStringList({ "Terminal", "Firefox" }));
    }
    void cancelledAppsQueryReturnsNothing() {
        auto a = apps();
        CancelToken c; c.cancel();
        QVERIFY(a->query("fire", c).isEmpty());
    }
    // ---- windows
    void windowsParseAndFilter() {
        const auto icon = [](const QString &id) { return id == "firefox" ? QString("firefox") : QString(); };
        const QList<Result> all = WindowsProvider::parse(windowsJson(), "", icon);
        QStringList ids; for (const Result &r : all) ids << r.id;
        QVERIFY(!ids.contains("window:11"));   // the focused window is not a suggestion
        QCOMPARE(ids.value(0), QString("window:14"));
        const QList<Result> q = WindowsProvider::parse(windowsJson(), "notes", icon);
        QCOMPARE(q.size(), 1);
        QCOMPARE(q[0].actions[0].verb, QString("focus-window"));
        QCOMPARE(q[0].actions[0].data, QString("21"));
        QVERIFY(q[0].subtitle.contains("Minimised"));
        QCOMPARE(WindowsProvider::parse(windowsJson(), "firefox", icon).first().icon, QString("firefox"));   // by app id
    }
    void windowsBadJsonIsQuiet() {
        QVERIFY(WindowsProvider::parse("not json", "x", {}).isEmpty());
        QVERIFY(WindowsProvider::parse("{\"a\":1}", "x", {}).isEmpty());
        QVERIFY(WindowsProvider::parse("[1,2,null,{\"title\":\"no id\"}]", "no", {}).isEmpty());
    }
    void windowsDisabledWithoutCli() {
        WindowsProvider p;   // default fetch: needs taos-window on PATH
        const bool has = !QStandardPaths::findExecutable("taos-window").isEmpty();
        QCOMPARE(p.available(), has);
        WindowsProvider injected([](bool *ok) { *ok = true; return QByteArray("[]"); });
        QVERIFY(injected.available());
    }
    void windowsFetchFailureYieldsNothing() {
        WindowsProvider p([](bool *ok) { *ok = false; return QByteArray(); });
        QVERIFY(p.query("x", kNoCancel).isEmpty());
    }
    void windowsListIsCachedBriefly() {
        int calls = 0;
        WindowsProvider p([&](bool *ok) { ++calls; *ok = true; return windowsJson(); });
        p.query("a", kNoCancel); p.query("ab", kNoCancel); p.query("abc", kNoCancel);
        QCOMPARE(calls, 1);
        p.prepare();   // the launcher opens again: refetch
        p.query("a", kNoCancel);
        QCOMPARE(calls, 2);
    }
    // ---- commands: each only when its CLI exists
    void commandsOnlyWhenCliExists() {
        QSet<QString> have;
        CommandsProvider none([&](const QString &n) { return have.contains(n); });
        QVERIFY(none.offered().isEmpty());
        have = { "systemctl" };
        CommandsProvider sys([&](const QString &n) { return have.contains(n); });
        QStringList t = titles(sys.offered());
        QVERIFY(t.contains("Restart") && t.contains("Shut down") && t.contains("Sleep"));
        QVERIFY(!t.contains("Log out") && !t.contains("Dark mode") && !t.contains("Tiling"));
        have = { "taos-theme" };
        t = titles(CommandsProvider([&](const QString &n) { return have.contains(n); }).offered());
        QVERIFY(t.contains("Dark mode") && t.contains("Light mode") && t.contains("Palette: Graphite + Ice"));
        QVERIFY(!t.contains("Restart"));
        have = { "taos-dock" };
        t = titles(CommandsProvider([&](const QString &n) { return have.contains(n); }).offered());
        QVERIFY(t.contains("Dock: Left") && t.contains("Dock: Hide automatically"));
        have = { "taos-display" };
        t = titles(CommandsProvider([&](const QString &n) { return have.contains(n); }).offered());
        QVERIFY(t.contains("Display scale: 150%"));
        have = { "taos-window" };
        t = titles(CommandsProvider([&](const QString &n) { return have.contains(n); }).offered());
        QVERIFY(t.contains("Tiling") && t.contains("Desktop"));
    }
    void lockFallsBackToLoginctl() {
        const auto lock = [](QSet<QString> have) {
            CommandsProvider p([have](const QString &n) { return have.contains(n); });
            for (const Result &r : p.offered()) if (r.id == "cmd:lock") return r.actions[0].args;
            return QStringList();
        };
        QCOMPARE(lock({ "swaylock", "loginctl" }), QStringList({ "swaylock", "-f" }));
        QCOMPARE(lock({ "loginctl" }), QStringList({ "loginctl", "lock-session" }));
        QVERIFY(lock({}).isEmpty());
    }
    void powerActionsNeedConfirmation() {
        CommandsProvider p([](const QString &) { return true; });
        for (const Result &r : p.offered()) {
            const bool power = r.id == "cmd:logout" || r.id == "cmd:reboot" || r.id == "cmd:poweroff";
            QCOMPARE(r.actions[0].confirm, power);
        }
        QCOMPARE(p.query("shut", kNoCancel).first().id, QString("cmd:poweroff"));
        QCOMPARE(p.query("dark", kNoCancel).first().id, QString("cmd:theme-dark"));
        QCOMPARE(p.query("scale", kNoCancel).first().actions[0].verb, QString("display-scale"));
    }
    // ---- calculator provider
    void calcProvider() {
        CalcProvider p;
        const QList<Result> r = p.query("12*(3+4)", kNoCancel);
        QCOMPARE(r.size(), 1);
        QCOMPARE(r[0].title, QString("84"));
        QCOMPARE(r[0].actions[0].verb, QString("copy"));
        QCOMPARE(r[0].actions[0].data, QString("84"));
        QVERIFY(p.query("42", kNoCancel).isEmpty());
        QVERIFY(p.query("firefox", kNoCancel).isEmpty());
        QVERIFY(p.query("1/0", kNoCancel).isEmpty());
        QVERIFY(p.query("", kNoCancel).isEmpty());
    }
    void calcProviderConvertsUnits() {
        CalcProvider p;
        const QList<Result> r = p.query("5 ft 11 in cm", kNoCancel);
        QCOMPARE(r.size(), 2);
        QCOMPARE(r[0].title, QString("180.34 cm"));
        QCOMPARE(r[0].subtitle, QString("5 ft 11 in"));
        QCOMPARE(r[0].actions[0].verb, QString("copy"));
        QCOMPARE(r[0].actions[0].data, QString("180.34 cm"));
        QCOMPARE(r[1].title, QString("1.8034 m"));
        QCOMPARE(r[1].actions[0].data, QString("1.8034 m"));
        QVERIFY(p.query("come in", kNoCancel).isEmpty());
        // maths is unchanged
        const QList<Result> m = p.query("1+2", kNoCancel);
        QCOMPARE(m.size(), 1);
        QCOMPARE(m[0].id, QString("calc:result"));
        QCOMPARE(m[0].title, QString("3"));
        QCOMPARE(m[0].subtitle, QString("= 1+2"));
        QCOMPARE(m[0].actions[0].verb, QString("copy"));
        QCOMPARE(m[0].actions[0].data, QString("3"));
    }
    // ---- files
    void filesFindsByNameAndSkipsHidden() {
        QTemporaryDir home;
        QDir d(home.path());
        d.mkpath("Documents/Reports"); d.mkpath(".cache/stuff"); d.mkpath("node_modules/x");
        for (const char *f : { "Documents/Reports/budget-2026.ods", "Documents/notes.txt", ".cache/stuff/budget-secret.txt", "node_modules/x/budget.js" }) {
            QFile fh(home.path() + "/" + f); QVERIFY(fh.open(QIODevice::WriteOnly)); fh.write("x");
        }
        auto idx = std::make_shared<FileIndex>(QStringList{ home.path() }, home.path() + "/cache/files.txt");
        QVERIFY(idx->rebuild(kNoCancel));
        FilesProvider p(idx);
        const QList<Result> r = p.query("budget", kNoCancel);
        QCOMPARE(r.size(), 1);
        QCOMPARE(r[0].title, QString("budget-2026.ods"));
        QCOMPARE(r[0].actions[0].verb, QString("open"));
        QCOMPARE(r[0].actions[0].data, home.path() + "/Documents/Reports/budget-2026.ods");
        QVERIFY(p.query("b", kNoCancel).isEmpty());   // one letter is not searched
        QCOMPARE(p.query("reports", kNoCancel).first().icon, QString("folder"));
        // the cache survives a restart
        FileIndex again(QStringList{ home.path() }, home.path() + "/cache/files.txt");
        again.loadCache();
        QVERIFY(again.snapshot()->size() > 0);
        QCOMPARE(again.snapshot()->size(), idx->snapshot()->size());
    }
    void fileWalkIsBoundedAndCancellable() {
        QTemporaryDir home;
        QDir d(home.path());
        d.mkpath("a/b/c/d/e/f/g");
        for (int i = 0; i < 50; ++i) { QFile f(QString("%1/a/file%2.txt").arg(home.path()).arg(i)); f.open(QIODevice::WriteOnly); }
        FileIndex::Limits lim; lim.maxEntries = 10;
        FileIndex capped({ home.path() }, home.path() + "/c1.txt", lim);
        capped.rebuild(kNoCancel);
        QVERIFY(capped.snapshot()->size() <= 10);
        FileIndex::Limits shallow; shallow.maxDepth = 2;
        FileIndex sh({ home.path() }, home.path() + "/c2.txt", shallow);
        sh.rebuild(kNoCancel);
        for (const FileEntry &e : *sh.snapshot()) QVERIFY2(!e.path.endsWith("/c") && !e.path.endsWith("/d"), qPrintable(e.path));
        CancelToken c; c.cancel();
        FileIndex cancelled({ home.path() }, home.path() + "/c3.txt");
        QVERIFY(!cancelled.rebuild(c));
        QCOMPARE(cancelled.snapshot()->size(), 0);
    }
    void fileIndexSurvivesSymlinkLoop() {
        QTemporaryDir home;
        QDir(home.path()).mkpath("a");
        QVERIFY(QFile::link(home.path(), home.path() + "/a/loop"));
        FileIndex idx({ home.path() }, home.path() + "/c.txt");
        QVERIFY(idx.rebuild(kNoCancel));
        QVERIFY(idx.snapshot()->size() < 100);
    }
    void corruptFileCacheIsIgnored() {
        QTemporaryDir d;
        QFile f(d.path() + "/c.txt"); f.open(QIODevice::WriteOnly); f.write("garbage\nmore"); f.close();
        FileIndex idx({ d.path() }, d.path() + "/c.txt");
        idx.loadCache();
        QCOMPARE(idx.snapshot()->size(), 0);
    }
    // ---- settings entries
    void settingsAreStubsUntilTheAppExists() {
        SettingsProvider none([](const QString &) { return false; });
        const QList<Result> r = none.query("display", kNoCancel);
        QVERIFY(!r.isEmpty());
        QCOMPARE(r[0].title, QString("Displays"));
        QVERIFY(r[0].actions[0].stub);
        QVERIFY(r[0].subtitle.contains("not available yet"));
        SettingsProvider app([](const QString &n) { return n == "taos-settings"; });
        const Result a = app.query("sound", kNoCancel).first();
        QVERIFY(!a.actions[0].stub);
        QCOMPARE(a.actions[0].args, QStringList({ "taos-settings", "--section", "sound" }));
        const Result p = app.query("battery", kNoCancel).first();
        QVERIFY(p.actions[0].stub);
        QCOMPARE(app.query("bluetooth", kNoCancel).first().actions[0].args, QStringList({ "taos-settings", "--section", "network" }));
        QVERIFY(SettingsProvider().query("", kNoCancel).isEmpty());
    }
    // ---- Ask taOS
    void askAlwaysOffersARow() {
        auto cfg = std::make_shared<LauncherConfig>(m_tmp.path() + "/none.json");
        AskProvider none(cfg, [] { return QList<DesktopEntry>(); });
        QVERIFY(none.query("", kNoCancel).isEmpty());
        Result r = none.query("what is the weather", kNoCancel).first();
        QCOMPARE(r.title, QString("Ask taOS: what is the weather"));
        QCOMPARE(r.kind, QString("ask"));
        QVERIFY(r.actions[0].stub);
        QCOMPARE(r.actions[0].label, QString("Agent chat is not set up yet"));
        // a Messages desktop entry exists: open it with the question
        DesktopEntry e; e.id = "org.taos.Messages.desktop"; e.name = "Messages"; e.exec = "taos-messages %U"; e.isApplication = true;
        AskProvider chat(cfg, [e] { return QList<DesktopEntry>{ e }; });
        r = chat.query("hello", kNoCancel).first();
        QCOMPARE(r.actions[0].verb, QString("ask-open"));
        QCOMPARE(r.actions[0].args, QStringList({ "taos-messages" }));
        QCOMPARE(r.actions[0].data, QString("hello"));
        // a configured command wins
        cfg->setAskCommand({ "my-agent", "--say", "{query}" });
        r = chat.query("hello world", kNoCancel).first();
        QCOMPARE(r.actions[0].verb, QString("exec"));
        QCOMPARE(r.actions[0].args, QStringList({ "my-agent", "--say", "hello world" }));
    }
    // ---- mentions
    void mentionAutocomplete() {
        auto dir = std::make_shared<FakeDirectory>(QList<Agent>{ { "a1", "Parker", "online" }, { "a2", "Pixel Pete", "offline" }, { "a3", "Quill", "" } });
        auto cfg = std::make_shared<LauncherConfig>(m_tmp.path() + "/none.json");
        MentionProvider p(dir, cfg, false);
        QCOMPARE(p.query("hello", kNoCancel).size(), 0);   // not a mention
        QCOMPARE(p.query("@", kNoCancel).size(), 3);
        QList<Result> r = p.query("@par", kNoCancel);
        QCOMPARE(r.first().title, QString("@parker"));
        QCOMPARE(r.first().actions[0].verb, QString("complete"));
        QCOMPARE(r.first().actions[0].data, QString("@parker "));
        QCOMPARE(p.query("@pixel-p", kNoCancel).first().title, QString("@pixel-pete"));
        QCOMPARE(p.query("@parker @q", kNoCancel).first().actions[0].data, QString("@parker @quill "));   // earlier mention kept
        QVERIFY(p.query("@zzzz", kNoCancel).isEmpty());
    }
    void mentionSendDefaultsAndOverride() {
        auto dir = std::make_shared<FakeDirectory>(QList<Agent>{ { "a1", "Parker", "online" }, { "a2", "Quill", "online" } });
        auto cfg = std::make_shared<LauncherConfig>(m_tmp.path() + "/none.json");
        MentionProvider p(dir, cfg, false);
        Result r = p.query("@parker  can you summarise the inbox", kNoCancel).first();
        QCOMPARE(r.actions[0].verb, QString("send-mention"));
        QCOMPARE(r.actions[0].id, QString("send"));
        QCOMPARE(r.actions[0].shownHint(), QString("Send"));
        QCOMPARE(r.actions[1].id, QString("send-open"));
        QCOMPARE(r.actions[1].label, QString("Send and open chat"));
        QCOMPARE(r.actions[0].args, QStringList({ "a1" }));
        QCOMPARE(r.actions[0].data, QString("can you summarise the inbox"));
        cfg->setMentionOpensChat(true);
        r = p.query("@parker hi", kNoCancel).first();
        QCOMPARE(r.actions[0].id, QString("send-open"));
        QCOMPARE(r.actions[0].shownHint(), QString("Send and open"));
        QCOMPARE(r.actions[1].label, QString("Send only"));
    }
    void mentionSeveralAgents() {
        auto dir = std::make_shared<FakeDirectory>(QList<Agent>{ { "a1", "Parker", "online" }, { "a2", "Quill", "online" } });
        auto cfg = std::make_shared<LauncherConfig>(m_tmp.path() + "/none.json");
        Result one = MentionProvider(dir, cfg, false).query("@parker @quill hi", kNoCancel).first();
        QCOMPARE(one.actions[0].args, QStringList({ "a1" }));              // the chat takes one: first only
        QVERIFY(one.subtitle.contains("only @parker"));                     // and it says so
        Result many = MentionProvider(dir, cfg, true).query("@parker @quill hi", kNoCancel).first();
        QCOMPARE(many.actions[0].args, QStringList({ "a1", "a2" }));
        QCOMPARE(MentionProvider(dir, cfg, true).query("@parker @parker hi", kNoCancel).first().actions[0].args, QStringList({ "a1" }));   // no duplicates
    }
    void mentionEdgeCases() {
        auto dir = std::make_shared<FakeDirectory>(QList<Agent>{ { "a1", "Parker", "online" } });
        auto cfg = std::make_shared<LauncherConfig>(m_tmp.path() + "/none.json");
        MentionProvider p(dir, cfg, false);
        Result r = p.query("@nobody hello", kNoCancel).first();
        QVERIFY(r.actions[0].stub);
        QVERIFY(r.title.contains("nobody"));
        r = p.query("@parker ", kNoCancel).first();   // named but no message yet
        QVERIFY(r.actions[0].stub);
        QCOMPARE(r.actions[0].shownHint(), QString("Type a message"));
        // no agents at all: one honest row, never a fake list
        MentionProvider empty(std::make_shared<UnavailableDirectory>(), cfg, false);
        r = empty.query("@", kNoCancel).first();
        QVERIFY(r.actions[0].stub);
        QVERIFY(r.subtitle.contains("not connected"));
        QCOMPARE(MentionProvider::handleOf("Pixel Pete!"), QString("pixel-pete"));
    }
    void configFile() {
        const QString path = m_tmp.path() + "/launcher.json";
        QFile f(path); f.open(QIODevice::WriteOnly);
        f.write(R"({"mentionAction":"send_and_open","askCommand":["x","{query}"]})"); f.close();
        LauncherConfig c(path);
        QVERIFY(c.mentionOpensChat());
        QCOMPARE(c.askCommand(), QStringList({ "x", "{query}" }));
        QFile g(path); g.open(QIODevice::WriteOnly | QIODevice::Truncate); g.write("{broken"); g.close();
        c.load();
        QVERIFY(!c.mentionOpensChat());   // broken file = defaults
        QVERIFY(c.askCommand().isEmpty());
        QVERIFY(!LauncherConfig(m_tmp.path() + "/absent.json").mentionOpensChat());
    }
    // ---- launching
    void launchedProgramsDoNotInheritTheDaemonsQtEnvironment() {
        qputenv("QT_QPA_PLATFORM", "wayland");
        qputenv("QT_WAYLAND_SHELL_INTEGRATION", "layer-shell");
        qputenv("TAOS_LAUNCHER_OWN_ENV", "QT_QPA_PLATFORM,QT_WAYLAND_SHELL_INTEGRATION");
        qputenv("SOMETHING_ELSE", "kept");
        const QProcessEnvironment env = childEnvironment();
        QVERIFY(!env.contains("QT_QPA_PLATFORM"));
        QVERIFY(!env.contains("QT_WAYLAND_SHELL_INTEGRATION"));
        QVERIFY(!env.contains("TAOS_LAUNCHER_OWN_ENV"));
        QCOMPARE(env.value("SOMETHING_ELSE"), QString("kept"));
        // and for real: the child writes its environment to a file
        const QString out = m_tmp.path() + "/childenv.txt";
        Action a; a.verb = "exec"; a.args = { "sh", "-c", "env > " + out };
        QString err;
        QVERIFY2(runAction(a, &err), qPrintable(err));
        QTRY_VERIFY_WITH_TIMEOUT(QFileInfo(out).size() > 0, 3000);
        QFile f(out); QVERIFY(f.open(QIODevice::ReadOnly));
        const QByteArray text = f.readAll();
        QVERIFY(!text.contains("QT_QPA_PLATFORM"));
        QVERIFY(!text.contains("QT_WAYLAND_SHELL_INTEGRATION"));
        QVERIFY(text.contains("SOMETHING_ELSE=kept"));
        // a daemon that set nothing of its own (the variables came from the session) strips nothing
        qputenv("TAOS_LAUNCHER_OWN_ENV", "");
        QVERIFY(childEnvironment().contains("QT_QPA_PLATFORM"));
        qunsetenv("QT_QPA_PLATFORM"); qunsetenv("QT_WAYLAND_SHELL_INTEGRATION"); qunsetenv("TAOS_LAUNCHER_OWN_ENV");
    }
    void focusedOutputFromSwayJson() {
        QCOMPARE(focusedOutputFromJson(R"([{"name":"DP-1","focused":false},{"name":"HDMI-A-1","focused":true}])"), QString("HDMI-A-1"));
        QCOMPARE(focusedOutputFromJson("[]"), QString());
        QCOMPARE(focusedOutputFromJson("garbage"), QString());
    }
    // ---- frecency
    void frecencyDecaysAndPersists() {
        const QString path = m_tmp.path() + "/fr.json";
        const qint64 t0 = 1'800'000'000;
        {
            Frecency f(path);
            f.record("app:a", t0); f.record("app:a", t0); f.record("app:b", t0);
            QVERIFY(f.boost("app:a", t0) > f.boost("app:b", t0));
            QCOMPARE(f.boost("app:never", t0), 0.0);
            const double fresh = f.boost("app:a", t0);
            const double later = f.boost("app:a", t0 + 60 * 24 * 3600);
            QVERIFY(later < fresh / 2);   // 60 days is four half lives
            QCOMPARE(f.top("app:", 5, t0).value(0), QString("app:a"));
        }
        Frecency again(path);
        QVERIFY(again.boost("app:a", QDateTime::currentSecsSinceEpoch()) >= 0);
        QFile g(path); g.open(QIODevice::WriteOnly | QIODevice::Truncate); g.write("{{{"); g.close();
        Frecency broken(path);   // corrupt file: empty, no crash, next save replaces it
        QCOMPARE(broken.boost("app:a"), 0.0);
        broken.record("app:c");
        QVERIFY(broken.boost("app:c") > 0);
    }
    void resultCarriesLocationAndSearchMatchesIt() {
        // A writable apps dir with a host and an app-group copy of the same program.
        QTemporaryDir dir;
        const QString apps = dir.path() + "/applications";
        QDir().mkpath(apps);
        auto put = [&](const QString &id, const QString &body) {
            QFile f(apps + "/" + id);
            f.open(QIODevice::WriteOnly);
            f.write(body.toUtf8());
            f.close();
        };
        put("chromium.desktop", "[Desktop Entry]\nType=Application\nName=Chromium\nExec=chromium\nX-taOS-Location=host\n");
        put("chromium-group.desktop", "[Desktop Entry]\nType=Application\nName=Chromium\nExec=taos-appgroups run chromium\nX-taOS-Location=app-group:My apps\n");
        put("studio.desktop", "[Desktop Entry]\nType=Application\nName=Studio\nExec=studio\nX-taOS-Location=remote:studio\n");
        auto a = std::make_shared<AppsProvider>(frec(), QStringList{ apps }, "C", QStringList{});
        // Both copies survive: never folded by app id alone.
        QCOMPARE(a->query("chromium", kNoCancel).size(), 2);
        // A result carries its location kind and label.
        bool sawHost = false, sawGroup = false, sawRemote = false;
        for (const Result &r : a->query("chromium", kNoCancel)) {
            if (r.locationKind == QString::fromLatin1(taos::locationKindName(taos::LocationKind::Host)) && r.locationLabel.isEmpty()) sawHost = true;
            if (r.locationKind == QString::fromLatin1(taos::locationKindName(taos::LocationKind::Group)) && r.locationLabel == "My apps") sawGroup = true;
        }
        for (const Result &r : a->query("studio", kNoCancel)) {
            if (r.locationKind == QString::fromLatin1(taos::locationKindName(taos::LocationKind::Remote)) && r.locationLabel == "on studio") sawRemote = true;
        }
        QVERIFY(sawHost);
        QVERIFY(sawGroup);
        QVERIFY(sawRemote);
        // Searching by a location label finds only that location's app.
        const QList<Result> mine = a->query("My apps", kNoCancel);
        QCOMPARE(mine.size(), 1);
        QCOMPARE(mine.first().locationLabel, QString("My apps"));
    }
    // ---- web search
    void webPlainTextGivesTheDefaultAddressEncoded() {
        WebProvider p(webConfig());
        const QString text = QString::fromUtf8("a&b=c #1 ü");
        const QList<Result> r = p.query(text, kNoCancel);
        QCOMPARE(r.size(), 1);
        QCOMPARE(firstOf(r).title, QString("Search the web"));
        QCOMPARE(firstOf(r).subtitle, QString::fromUtf8("\"a&b=c #1 ü\""));
        QCOMPARE(firstOf(r).actions.size(), 1);
        QCOMPARE(firstOf(r).actions[0].verb, QString("open"));   // xdg-open with the address as its one argument
        QCOMPARE(firstOf(r).actions[0].data, QString("https://duckduckgo.com/?q=a%26b%3Dc%20%231%20%C3%BC"));
        QCOMPARE(firstOf(p.query("  spaced   out  ", kNoCancel)).subtitle, QString("\"spaced   out\""));
        QCOMPARE(p.query("ab", kNoCancel).size(), 1);   // exactly 2 characters
        QVERIFY(p.query("a", kNoCancel).isEmpty());     // 1 character gives no row
        QVERIFY(p.query("  x  ", kNoCancel).isEmpty());
        QVERIFY(p.query("", kNoCancel).isEmpty());
    }
    void webShortWordGivesItsRow() {
        WebProvider p(webConfig());
        QList<Result> r = p.query("yt lofi hip hop", kNoCancel);
        QCOMPARE(r.size(), 1);
        QCOMPARE(firstOf(r).id, QString("web:word"));
        QCOMPARE(firstOf(r).title, QString("Search YouTube for \"lofi hip hop\""));
        QCOMPARE(firstOf(r).actions[0].verb, QString("open"));
        QCOMPARE(firstOf(r).actions[0].data, QString("https://www.youtube.com/results?search_query=lofi%20hip%20hop"));
        QCOMPARE(firstOf(p.query("w  linux", kNoCancel)).title, QString("Search Wikipedia for \"linux\""));
        QCOMPARE(firstOf(p.query("gh taos", kNoCancel)).actions[0].data, QString("https://github.com/search?q=taos"));
        QCOMPARE(firstOf(p.query("maps  baker street", kNoCancel)).title, QString("Search OpenStreetMap for \"baker street\""));
        // capital letters and extra spaces in the short word
        QCOMPARE(firstOf(p.query("YT   lofi", kNoCancel)).title, QString("Search YouTube for \"lofi\""));
        QCOMPARE(firstOf(p.query("  Maps London ", kNoCancel)).title, QString("Search OpenStreetMap for \"London\""));
        // the short word alone, or a longer first word, gives the plain web row
        r = p.query("yt", kNoCancel);
        QCOMPARE(r.size(), 1);
        QCOMPARE(firstOf(r).id, QString("web:search"));
        QCOMPARE(firstOf(r).title, QString("Search the web"));
        r = p.query("ytx foo", kNoCancel);
        QCOMPARE(r.size(), 1);
        QCOMPARE(firstOf(r).id, QString("web:search"));
    }
    void webConfigChangesTheAddressAndWords() {
        auto cfg = webConfig("{\"webSearch\":\"https://example.org/find?q={query}&lang=en%20GB\",\n            \"webWords\":{\"yt\":{\"name\":\"Videos\",\"url\":\"https://videos.example.org/?s={query}\"},\n                        \"Docs\":{\"name\":\"Docs\",\"url\":\"http://docs.example.org/{query}\"}}}");
        WebProvider p(cfg);
        QCOMPARE(firstOf(p.query("hello", kNoCancel)).actions[0].data, QString("https://example.org/find?q=hello&lang=en%20GB"));
        Result r = firstOf(p.query("yt cats", kNoCancel));
        QCOMPARE(r.title, QString("Search Videos for \"cats\""));
        QCOMPARE(r.actions[0].data, QString("https://videos.example.org/?s=cats"));
        r = firstOf(p.query("docs setup", kNoCancel));
        QCOMPARE(r.title, QString("Search Docs for \"setup\""));
        QCOMPARE(r.actions[0].data, QString("http://docs.example.org/setup"));
        QCOMPARE(firstOf(p.query("w linux", kNoCancel)).title, QString("Search Wikipedia for \"linux\""));   // the others stay
    }
    void webBadAddressesAreIgnored() {
        const QString ddg = QStringLiteral("https://duckduckgo.com/?q=hello");
        for (const char *bad : { "{\"webSearch\":\"file:///etc/{query}\"}", "{\"webSearch\":\"javascript:alert({query})\"}",
                                 "{\"webSearch\":\"https://example.org/find\"}", "{\"webSearch\":\"https://example.org/?q={query}&x={query}\"}",
                                 "{\"webSearch\":42}", "{\"webSearch\":[\"https://example.org/{query}\"]}" }) {
            WebProvider p(webConfig(bad));
            QCOMPARE(firstOf(p.query("hello", kNoCancel)).actions[0].data, ddg);
        }
        WebProvider p(webConfig("{\"webWords\":{\n            \"yt\":{\"name\":\"Bad\",\"url\":\"file:///tmp/{query}\"},\n            \"gh\":{\"name\":\"Twice\",\"url\":\"https://x.example/{query}/{query}\"},\n            \"w\":{\"url\":\"https://x.example/{query}\"},\n            \"maps\":\"https://x.example/{query}\",\n            \"n\":{\"name\":7,\"url\":\"https://x.example/{query}\"},\n            \"m\":{\"name\":\"No address\"},\n            \"e\":{\"name\":\"\",\"url\":\"https://x.example/{query}\"}}}"));
        QCOMPARE(firstOf(p.query("yt cats", kNoCancel)).title, QString("Search YouTube for \"cats\""));   // the built in stays
        QCOMPARE(firstOf(p.query("gh taos", kNoCancel)).title, QString("Search GitHub for \"taos\""));
        QCOMPARE(firstOf(p.query("w linux", kNoCancel)).title, QString("Search Wikipedia for \"linux\""));
        QCOMPARE(firstOf(p.query("maps london", kNoCancel)).title, QString("Search OpenStreetMap for \"london\""));
        for (const char *w : { "n x", "m x", "e x" }) QCOMPARE(firstOf(p.query(QString::fromLatin1(w), kNoCancel)).id, QString("web:search"));
        WebProvider list(webConfig("{\"webWords\":[\"yt\"]}"));
        QCOMPARE(firstOf(list.query("yt cats", kNoCancel)).title, QString("Search YouTube for \"cats\""));
        WebProvider str(webConfig("{\"webWords\":\"yt\"}"));
        QCOMPARE(firstOf(str.query("yt cats", kNoCancel)).title, QString("Search YouTube for \"cats\""));
    }
    void webPlaceholderIsReplacedOnlyOnce() {
        WebProvider p(webConfig());
        QCOMPARE(firstOf(p.query("{query} 50%", kNoCancel)).actions[0].data, QString("https://duckduckgo.com/?q=%7Bquery%7D%2050%25"));
        QCOMPARE(firstOf(p.query("yt {query}", kNoCancel)).actions[0].data, QString("https://www.youtube.com/results?search_query=%7Bquery%7D"));
    }
    void webTextWithQuotesArrivesAsOneArgument() {
        WebProvider p(webConfig());
        Result r = firstOf(p.query(QStringLiteral("say \"hi\" $(id) ; rm -rf ~ 'x'"), kNoCancel));
        QCOMPARE(r.actions.size(), 1);
        QCOMPARE(r.actions[0].verb, QString("open"));
        QVERIFY(r.actions[0].args.isEmpty());
        QCOMPARE(r.actions[0].data, QString("https://duckduckgo.com/?q=say%20%22hi%22%20%24%28id%29%20%3B%20rm%20-rf%20~%20%27x%27"));
    }
    void webRowIsNotOnTopWhenSomethingElseMatches() {
        auto cfg = webConfig();
        QList<Row> rows = ranked("firefox", cfg);
        QCOMPARE(rows.first().section, QString("Top hit"));
        QCOMPARE(rows.first().r.title, QString("Firefox"));
        const int web = rowOf(rows, "web:search"), ask = rowOf(rows, "ask:query");
        QVERIFY(web > 0);
        QCOMPARE(ask, web + 1);   // beside "Ask taOS"
        QCOMPARE(rows.last().r.id, QString("ask:query"));
        // maths and unit conversions win
        rows = ranked("2+2", cfg);
        QCOMPARE(rows.first().r.id, QString("calc:result"));
        QVERIFY(rowOf(rows, "web:search") > 0);
        rows = ranked("5 km in mi", cfg);
        QCOMPARE(rows.first().r.id, QString("calc:convert"));
        QVERIFY(rowOf(rows, "web:search") > 0);
        // nothing else matches: the web row may be the top hit
        rows = ranked("zzqx wombat", cfg);
        QCOMPARE(rows.first().r.id, QString("web:search"));
        QCOMPARE(rows.first().section, QString("Top hit"));
        QCOMPARE(rows.last().r.id, QString("ask:query"));
    }
    void webShortWordRowIsTheTopHit() {
        auto cfg = webConfig();
        QList<Row> rows = ranked("yt firefox", cfg);   // an app matches part of the text
        QCOMPARE(rows.first().section, QString("Top hit"));
        QCOMPARE(rows.first().r.id, QString("web:word"));
        QCOMPARE(rows.first().r.title, QString("Search YouTube for \"firefox\""));
        rows = ranked("w 2+2", cfg);
        QCOMPARE(rows.first().r.id, QString("web:word"));
    }
    void webExactAppNameBeatsTheShortWordRow() {
        QTemporaryDir dir;
        const QString apps = dir.path() + "/applications";
        QDir().mkpath(apps);
        QFile f(apps + "/ytmusic.desktop"); f.open(QIODevice::WriteOnly);
        f.write("[Desktop Entry]\nType=Application\nName=YT music\nExec=ytmusic\n"); f.close();
        auto cfg = webConfig();
        const QList<Row> rows = ranked("yt music", cfg, apps);
        QCOMPARE(rows.first().section, QString("Top hit"));
        QCOMPARE(rows.first().r.title, QString("YT music"));
        QVERIFY(rowOf(rows, "web:word") > 0);
    }
};
QTEST_MAIN(TestProviders)
#include "launcher_test_providers.moc"
