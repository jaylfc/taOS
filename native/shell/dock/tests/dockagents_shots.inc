// SPDX-License-Identifier: AGPL-3.0-or-later
// The layout tests of the drawn panel, and pictures of the drawn dock with it (made-up agents only) when
// TAOS_DOCK_AGENTS_SHOTS names a folder.
// One run draws one screen: TAOS_SHOT_SIZE, TAOS_THEME_VARIANT, TAOS_SHOTS_WALL. TAOS_DOCK_AGENTS_CASES is a list of
// position:size:scene, the scene one of panel, stop, refused, menu, keys, empty, signedout.

void DockAgents::itStaysOnTheScreenOnEveryEdgeAndSize() {
    for (const QByteArray pos : {"bottom", "left", "right"})
        for (const int size : {24, 28, 48}) {
            setConfigFile("\"position\":\"" + pos + "\",\"size\":" + QByteArray::number(size));
            dock->settings()->reload();
            QTest::qWait(150);
            openPanel();
            QQuickItem *glass = in(u"glassPanel"_s);
            QVERIFY(glass);
            const QRectF r = glass->mapRectToScene(QRectF(0, 0, glass->width(), glass->height()));
            const QSize screen = QGuiApplication::primaryScreen()->size();
            const QByteArray what = pos + " " + QByteArray::number(size);
            QVERIFY2(QRectF(QPointF(), screen).contains(r), what.constData());
            const QRect strip = dock->layout().strip.translated(dock->layout().surfacePos(screen));
            QVERIFY2(!r.intersects(strip), what.constData());
            dock->closeMenu();
            QTRY_COMPARE(panel->status(), u"closed"_s);
        }
}

void DockAgents::manyAgentsScroll() {
    QJsonObject moods;
    for (int i = 0; i < 25; ++i) moods.insert(u"outside-%1"_s.arg(i, 2, 10, QLatin1Char('0')), u"idle"_s);
    moods.insert(u"courier"_s, u"needs_you"_s);
    fake.config({{"moods", moods}});
    metrics->pollController();
    openPanel();
    QQuickItem *flick = in(u"agentsScroll"_s);
    QVERIFY(flick);
    QVERIFY(flick->property("contentHeight").toReal() > flick->height());
}

void DockAgents::shots() {
    const QString out = qEnvironmentVariable("TAOS_DOCK_AGENTS_SHOTS");
    if (out.isEmpty()) QSKIP("no TAOS_DOCK_AGENTS_SHOTS folder");
    QDir().mkpath(out);
    const QSize screen = QGuiApplication::primaryScreen()->size();
    const QString variant = qEnvironmentVariable("TAOS_THEME_VARIANT", u"dark"_s);
    const QImage wall(qEnvironmentVariable("TAOS_SHOTS_WALL"));
    const QStringList cases = qEnvironmentVariable("TAOS_DOCK_AGENTS_CASES", u"bottom:28:panel"_s).split(u' ', Qt::SkipEmptyParts);
    for (const QString &job : cases) {
        const QStringList c = job.split(u':');
        reset();
        const QString scene = c.at(2);
        setConfigFile("\"position\":\"" + c.at(0).toLatin1() + "\",\"size\":" + c.at(1).toLatin1());
        dock->settings()->reload();
        if (scene == u"refused")
            fake.config({{"outcome", QJsonObject{{"researcher/pause", QJsonObject{{"status", 403}, {"body", QJsonObject{{"detail", "forbidden"}}}}}}}});
        if (scene == u"empty") fake.config({{"agents", "empty"}, {"moods", QJsonObject()}});
        if (scene == u"signedout") QFile::remove(session());
        QTest::qWait(200);
        if (scene == u"empty" || scene == u"signedout") {
            dock->activateKey(u"metrics:agents"_s);
            QTRY_COMPARE(panel->status(), scene);
        } else {
            openPanel();
        }
        QTest::qWait(300);
        if (scene == u"stop") click(u"agentAction:researcher:stop"_s);
        if (scene == u"refused") click(u"agentAction:researcher:pause"_s);
        if (scene == u"menu") QTest::mouseClick(overlay(), Qt::RightButton, Qt::NoModifier, middle(in(u"agentName:researcher"_s)));
        if (scene == u"keys") { overlay()->requestActivate(); QVERIFY(QTest::qWaitForWindowActive(overlay())); key(Qt::Key_Down); key(Qt::Key_Down); key(Qt::Key_Down); }
        QTest::qWait(500);
        QImage canvas(screen, QImage::Format_ARGB32_Premultiplied);
        canvas.fill(variant == u"light" ? Qt::white : Qt::black);
        QPainter p(&canvas);
        p.setRenderHint(QPainter::SmoothPixmapTransform);
        if (!wall.isNull()) {
            const QImage scaled = wall.scaled(screen, Qt::KeepAspectRatioByExpanding, Qt::SmoothTransformation);
            p.drawImage(0, 0, scaled, (scaled.width() - screen.width()) / 2, (scaled.height() - screen.height()) / 2);
        }
        p.drawImage(QRect(dock->layout().surfacePos(screen), dockView()->size()), dockView()->grabWindow());
        p.drawImage(QPoint(0, 0), overlay()->grabWindow());
        p.end();
        QVERIFY(canvas.save(u"%1/%2-%3x%4-%5-%6-%7.png"_s.arg(out, variant).arg(screen.width()).arg(screen.height())
                                .arg(c.at(0), c.at(1), scene)));
    }
}
