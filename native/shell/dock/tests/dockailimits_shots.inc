// SPDX-License-Identifier: AGPL-3.0-or-later
// Pictures of the drawn dock with the AI limits panel (made-up plans only), when TAOS_DOCK_LIMITS_SHOTS names a folder.
// One run draws one screen: TAOS_SHOT_SIZE, TAOS_THEME_VARIANT, TAOS_SHOTS_WALL. TAOS_DOCK_LIMITS_CASES is a list of
// position:size:scene, the scene one of panel, old, near, keys, off, error, numbers, names.

void DockAiLimitsPanelTest::shots() {
    const QString out = qEnvironmentVariable("TAOS_DOCK_LIMITS_SHOTS");
    if (out.isEmpty()) QSKIP("no TAOS_DOCK_LIMITS_SHOTS folder");
    QDir().mkpath(out);
    const QSize screen = QGuiApplication::primaryScreen()->size();
    const QString variant = qEnvironmentVariable("TAOS_THEME_VARIANT", u"dark"_s);
    const QImage wall(qEnvironmentVariable("TAOS_SHOTS_WALL"));
    const QStringList cases = qEnvironmentVariable("TAOS_DOCK_LIMITS_CASES", u"bottom:28:panel"_s).split(u' ', Qt::SkipEmptyParts);
    for (const QString &job : cases) {
        const QStringList c = job.split(u':');
        const QString scene = c.at(2);
        rig.dock->closeMenu();
        rig.setConfigFile("\"position\":\"" + c.at(0).toLatin1() + "\",\"size\":" + c.at(1).toLatin1()
                          + (scene == u"numbers" || scene == u"names" ? ",\"limitsStyle\":\"" + scene.toLatin1() + "\"" : QByteArray()));
        rig.dock->settings()->reload();
        const auto coding = [&](int left, qint64 age) {
            return plan(u"Coding plan"_s, {window(u"week"_s, left, friday())}, clock - age);
        };
        QByteArray body = answer({coding(71, 60), plan(u"Second plan"_s, {window(u"5h"_s, 38, clock + 3 * 3600),
                                                                          window(u"week"_s, 64, friday())}, clock - 120)});
        if (scene == u"old") body = answer({coding(71, 3 * 3600), plan(u"Second plan"_s, {window(u"5h"_s, 38, clock + 3 * 3600)}, clock - 26 * 3600)});
        if (scene == u"near") body = answer({coding(14, 60), plan(u"Second plan"_s, {window(u"5h"_s, 4, clock + 40 * 60),
                                                                                     window(u"week"_s, 55, friday())}, clock - 60)});
        if (scene == u"off") body = "{\"on\":false,\"plans\":[]}";
        load(body, scene == u"error" ? 500 : 200);
        QTest::qWait(300);
        const bool island_ = scene == u"numbers" || scene == u"names";
        if (!island_) {
            command();
            QTRY_VERIFY(panelOpen());
        }
        if (scene == u"keys") {
            rig.overlay()->requestActivate();
            QVERIFY(QTest::qWaitForWindowActive(rig.overlay()));
            QTest::keyClick(rig.overlay(), Qt::Key_Down);
        }
        QTest::qWait(600);
        QImage canvas(screen, QImage::Format_ARGB32_Premultiplied);
        canvas.fill(variant == u"light" ? Qt::white : Qt::black);
        QPainter p(&canvas);
        p.setRenderHint(QPainter::SmoothPixmapTransform);
        if (!wall.isNull()) {
            const QImage scaled = wall.scaled(screen, Qt::KeepAspectRatioByExpanding, Qt::SmoothTransformation);
            p.drawImage(0, 0, scaled, (scaled.width() - screen.width()) / 2, (scaled.height() - screen.height()) / 2);
        }
        p.drawImage(QRect(rig.dock->layout().surfacePos(screen), rig.dockView()->size()), rig.dockView()->grabWindow());
        if (!island_) p.drawImage(QPoint(0, 0), rig.overlay()->grabWindow());
        p.end();
        QVERIFY(canvas.save(u"%1/%2-%3x%4-%5-%6-%7.png"_s.arg(out, variant).arg(screen.width()).arg(screen.height())
                                .arg(c.at(0), c.at(1), scene)));
    }
}
