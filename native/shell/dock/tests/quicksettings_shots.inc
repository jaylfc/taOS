// SPDX-License-Identifier: AGPL-3.0-or-later
// Pictures of the real panel for comparing with the approved one (not a check; skipped without a directory).
void QuickSettingsTest::pictures() {
    const QString dir = qEnvironmentVariable("TAOS_QS_SHOTS_DIR");
    if (dir.isEmpty()) QSKIP("TAOS_QS_SHOTS_DIR is not set");
    QDir().mkpath(dir);
    // TAOS_QS_WALL: a 1920x1080 picture to stand behind the panel, "%1" replaced by dark or light.
    auto wallpaper = [](const QString &mode) {
        QImage wall(qEnvironmentVariable("TAOS_QS_WALL").replace(u"%1"_s, mode));
        if (!wall.isNull()) return wall;
        wall = QImage(1920, 1080, QImage::Format_ARGB32_Premultiplied);
        QPainter p(&wall);
        QLinearGradient g(0, 0, 1920, 1080);
        const int v = mode == u"light"_s ? 215 : 90;
        g.setColorAt(0, QColor::fromHsv(175, 150, v - 40));
        g.setColorAt(0.6, QColor::fromHsv(165, 150, v));
        g.setColorAt(1, QColor::fromHsv(190, 170, v - 50));
        p.fillRect(wall.rect(), g);
        return wall;
    };
    auto state = [](const char *name) {
        Setup s;
        const QString n = QString::fromLatin1(name);
        if (n == u"wifi-only"_s) s.cables = {};
        if (n == u"two-ports"_s) s.cables = {u"enp6s0"_s, u"eno2"_s};
        if (n == u"no-bluetooth"_s) s.bluetooth = false;
        if (n == u"muted"_s) s.muted = true;
        if (n == u"no-brightness"_s) s.screen = false;
        if (n == u"long-names"_s) {
            s.ssid = u"The Very Long Network Name Of The House"_s;
            s.device = s.sinkName = u"Studio Reference Headphones Mark Four"_s;
            s.gecos = u"Alexandria Montgomery-Featherstonehaugh"_s;
        }
        if (n == u"picture"_s) s.face = true;
        return s;
    };
    for (const char *name : {"default", "wifi-only", "two-ports", "no-bluetooth", "muted", "no-brightness", "long-names", "power", "locked", "confirm", "low", "full", "picture", "net", "bt", "audio", "display"}) {
        for (const QString &mode : {u"dark"_s, u"light"_s}) {
            World w;
            Setup s = state(name);
            const QString n = QString::fromLatin1(name);
            if (n == u"confirm"_s) s.wifi = false;
            QVERIFY(w.start(s, QSize(440, 760)));
            w.themes->setMode(mode);
            if (n == u"power"_s) QVERIFY(w.press(u"foot-power"_s));
            if (n == u"confirm"_s) QVERIFY(w.press(u"tile-ethernet-toggle"_s));
            if (n == u"locked"_s) { w.saver.active = true; emit w.saver.ActiveChanged(true); }
            if (n == u"low"_s) w.audio->setPercent(0);
            if (n == u"full"_s) w.audio->setPercent(100);
            if (n == u"net"_s || n == u"bt"_s || n == u"audio"_s || n == u"display"_s) {
                w.root->setProperty("subpage", n);
                QTest::qWait(250);
            }
            if (QQuickItem *f = w.view->activeFocusItem()) f->setFocus(false);
            w.root->forceActiveFocus();
            QTest::qWait(250);
            QQuickItem *panel = w.item(u"glassPanel"_s);
            QVERIFY(panel);
            const QImage shot = w.view->grabWindow();
            const QRect r = panel->mapRectToScene(panel->boundingRect()).toRect().adjusted(-24, -24, 24, 24);
            QImage out(r.size(), QImage::Format_ARGB32_Premultiplied);
            QPainter p(&out);
            p.drawImage(QPoint(0, 0), wallpaper(mode), QRect(QPoint(1040 - 24, 1008 - r.height() + 24), r.size()));
            p.drawImage(QPoint(0, 0), shot.copy(r));
            p.end();
            QVERIFY(out.save(dir + u"/qs-%1-%2.png"_s.arg(n, mode)));
        }
    }
}
