// SPDX-License-Identifier: AGPL-3.0-or-later
// Pictures of the drawn dock with its preview panel, made-up windows only, when TAOS_PREVIEW_SHOTS names a folder.
// One run draws one screen: its size is the offscreen platform's (configfile), the variant TAOS_THEME_VARIANT.
static QString shotApps(const QString &dir) {
    const QString apps = dir + QStringLiteral("/shot-apps");
    QDir().mkpath(apps);
    const struct { const char *id, *name; } list[] = {{"my.taos.agents", "Agents"}, {"my.taos.messages", "Messages"}, {"my.taos.projects", "Projects"},
        {"my.taos.decisions", "Decisions"}, {"my.taos.store", "Store"}, {"my.taos.files", "Files"}, {"my.taos.activity", "Activity"}, {"my.taos.settings", "Settings"}};
    for (const auto &a : list) {
        QFile f(apps + QLatin1Char('/') + QLatin1String(a.id) + QStringLiteral(".desktop"));
        if (f.open(QIODevice::WriteOnly))
            f.write(QByteArray("[Desktop Entry]\nType=Application\nName=") + a.name + "\nExec=" + a.id + "\nIcon=" + a.id + "\nStartupWMClass=" + a.id + "\n");
    }
    return apps;
}

void DockPreviews::pictures() {
    const QString out = qEnvironmentVariable("TAOS_PREVIEW_SHOTS");
    if (out.isEmpty()) QSKIP("no TAOS_PREVIEW_SHOTS folder");
    QDir().mkpath(out);
    const QSize screen = view->screen()->size();
    const QString variant = qEnvironmentVariable("TAOS_THEME_VARIANT", QStringLiteral("dark"));
    view->setColor(Qt::transparent);
    const QImage wall(qEnvironmentVariable("TAOS_PREVIEW_WALL"));
    const QStringList titles = {QStringLiteral("Release plan"), QStringLiteral("Board"), QStringLiteral("Build log"),
        QStringLiteral("Quarterly numbers for the whole team, with every region compared"), QStringLiteral("Roadmap"),
        QStringLiteral("Notes"), QStringLiteral("Reviews"), QStringLiteral("Design"), QStringLiteral("Backlog"), QStringLiteral("Archive")};
    for (const QString &job : qEnvironmentVariable("TAOS_PREVIEW_CASES").split(QLatin1Char(' '), Qt::SkipEmptyParts)) {
        const QStringList c = job.split(QLatin1Char(':'));   // position:size:windows[:keys]
        previews->dismiss();
        leaveDock();
        dock->releaseKeyboard();
        QFile cfg(tmp.path() + QStringLiteral("/dock.json"));
        QVERIFY(cfg.open(QIODevice::WriteOnly | QIODevice::Truncate));
        cfg.write("{\"previewDelay\":50,\"position\":\"" + c.at(0).toLatin1() + "\",\"size\":" + c.at(1).toLatin1()
                  + ",\"pinned\":[\"my.taos.agents\",\"my.taos.messages\",\"my.taos.projects\",\"my.taos.decisions\",\"my.taos.store\",\"my.taos.files\",\"my.taos.activity\",\"my.taos.settings\"]}");
        cfg.close();
        dock->settings()->reload();
        QVERIFY(dock->settings()->set(QStringLiteral("zones"), QStringLiteral("pinned open -system -custom")));
        dock->setOutputSize(screen);
        QVector<WindowInfo> w;
        for (int i = 0; i < c.at(2).toInt(); ++i) w << win(i + 1, "my.taos.projects", titles.at(i % titles.size()), i == 0, i == 2);
        if (w.size() > 1) w[1].noCapture = c.size() > 3;
        setWindows(w);
        dock->reveal();
        view->resize(dock->layout().surface);
        QTest::qWait(250);
        if (c.size() > 3) {
            dock->handleCommand(QStringLiteral("focus"));
            view->rootObject()->setProperty("focusIndex", rowOf(QStringLiteral("my.taos.projects")));
            QTest::keyClick(view, c.at(0) == QLatin1String("left") ? Qt::Key_Right : c.at(0) == QLatin1String("right") ? Qt::Key_Left : Qt::Key_Up);
        } else {
            over(QStringLiteral("my.taos.projects"));
        }
        QTRY_VERIFY(previews->isOpen() && panel());
        QTRY_VERIFY(previews->pictures().size() >= w.size() - (c.size() > 3 ? 1 : 0));
        if (c.size() <= 3) onPanel(QStringLiteral("dock-preview:1"));
        QTest::qWait(400);
        QImage canvas(screen, QImage::Format_ARGB32_Premultiplied);
        canvas.fill(Qt::black);
        QPainter p(&canvas);
        p.setRenderHint(QPainter::SmoothPixmapTransform);
        const QImage scaled = wall.scaled(screen, Qt::KeepAspectRatioByExpanding, Qt::SmoothTransformation);
        p.drawImage(0, 0, scaled, (scaled.width() - screen.width()) / 2, (scaled.height() - screen.height()) / 2);
        const QImage d = view->grabWindow(), v = panel()->grabWindow();
        p.drawImage(QRect(dock->layout().surfacePos(screen), view->size()), d);
        p.drawImage(surface->geometry(), v);
        p.end();
        QVERIFY(canvas.save(QStringLiteral("%1/%2-%3x%4-%5-%6-%7w%8.png").arg(out, variant).arg(screen.width()).arg(screen.height())
                            .arg(c.at(0), c.at(1), c.at(2), c.size() > 3 ? QStringLiteral("-keyboard") : QString())));
    }
}

// What the dock itself spends on ten full-HD windows. The fake KWin runs in this process, so its drawing and writing
// are in the CPU figure too; what the real KWin spends on rendering and read-back is not measured here.
void DockPreviews::cost() {
    if (!qEnvironmentVariableIsSet("TAOS_PREVIEW_COST")) QSKIP("no TAOS_PREVIEW_COST");
    const auto rssKb = [] {
        QFile f(QStringLiteral("/proc/self/status"));
        if (!f.open(QIODevice::ReadOnly)) return 0;
        for (const QByteArray &l : f.readAll().split('\n'))
            if (l.startsWith("VmRSS:")) return l.mid(6).trimmed().split(' ').first().toInt();
        return 0;
    };
    const auto cpuMs = [] {
        rusage u{};
        getrusage(RUSAGE_SELF, &u);
        return (u.ru_utime.tv_sec + u.ru_stime.tv_sec) * 1000 + (u.ru_utime.tv_usec + u.ru_stime.tv_usec) / 1000;
    };
    QVector<WindowInfo> w;
    for (int i = 1; i <= 10; ++i) w << win(i, "foot", QStringLiteral("window %1").arg(i));
    setWindows(w);
    shot->size = QSize(1920, 1080);
    QTest::qWait(300);
    const int rss = rssKb();
    const auto cpu = cpuMs();
    QElapsedTimer t;
    t.start();
    openOn(QStringLiteral("foot"));
    QTRY_COMPARE(previews->pictures().size(), 10);
    qInfo("ten pictures after %lld ms (delay %d), cpu %ld ms, rss +%d KiB", t.elapsed(), dock->settings()->previewDelay(), long(cpuMs() - cpu), rssKb() - rss);
    qint64 held = 0;
    for (const QVariant &u : previews->pictures()) held += previews->store()->get(u.toString().section(QLatin1Char('/'), -1)).sizeInBytes();
    qInfo("held in the store: %lld bytes", held);
    const auto steady = cpuMs();
    QTest::qWait(WindowPreviews::kRefreshMs * 3);
    qInfo("while open: %ld ms of cpu in %d ms", long(cpuMs() - steady), WindowPreviews::kRefreshMs * 3);
    previews->dismiss();
    shot->size = QSize(960, 600);
    const auto idle = cpuMs();
    QTest::qWait(3000);
    qInfo("closed again: %ld ms of cpu in 3000 ms, rss +%d KiB", long(cpuMs() - idle), rssKb() - rss);
}
