// SPDX-License-Identifier: AGPL-3.0-or-later
// The second-level pages (the bar's shared bodies) as the person meets them inside quick settings.
namespace {
QString spoken(QQuickItem *i) {
    QAccessibleInterface *a = i ? QAccessible::queryAccessibleInterface(i) : nullptr;
    return a ? a->text(QAccessible::Name) : QString();
}
}   // namespace

void QuickSettingsTest::networkAndBluetoothAreTwoPages() {
    World w;
    QVERIFY(w.start({}));
    QVERIFY(w.press(u"tile-wifi-open"_s));
    QCOMPARE(w.root->property("subpage").toString(), u"net"_s);
    QTRY_VERIFY(w.shows(u"pageSwitch-wifi"_s));
    QVERIFY(!w.shows(u"pageSwitch-bluetooth"_s));
    QVERIFY2(!w.all().contains(u"Your devices"_s), qPrintable(w.all()));
    QCOMPARE(w.item(u"glassPanel"_s)->property("radius").toReal(), 28.0);
    QVERIFY(w.press(u"panelBack"_s));
    QCOMPARE(w.root->property("subpage").toString(), QString());
    QVERIFY(w.press(u"tile-bluetooth-open"_s));
    QCOMPARE(w.root->property("subpage").toString(), u"bt"_s);
    QTRY_VERIFY(w.shows(u"pageSwitch-bluetooth"_s));
    QVERIFY(!w.shows(u"pageSwitch-wifi"_s));
    QTRY_VERIFY2(w.all().contains(u"Your devices"_s) && w.all().contains(u"Headphones"_s), qPrintable(w.all()));
    w.item(u"pageSwitch-bluetooth"_s)->forceActiveFocus(Qt::TabFocusReason);
    QTest::keyClick(w.view.get(), Qt::Key_Space);
    QTRY_VERIFY(!w.bluez->powered());
}

void QuickSettingsTest::rowsAreTilesAndTheChosenOneIsMarked() {
    World w;
    QVERIFY(w.start({}));
    w.root->setProperty("subpage", u"net"_s);
    QTRY_VERIFY(w.item(u"wifiRow"_s));
    QQuickItem *row = w.item(u"wifiRow"_s);
    QCOMPARE(row->height(), 54.0);
    QCOMPARE(row->width(), 360.0);
    QQuickItem *icon = find(row, u"rowIcon"_s), *tick = find(row, u"rowTick"_s);
    QVERIFY(icon && tick);
    QCOMPARE(icon->width(), 34.0);
    QVERIFY(tick->isVisible());
    QCOMPARE(icon->property("color").value<QColor>(), w.theme.accent());
    QVERIFY2(w.all().contains(u"Connected"_s), qPrintable(w.all()));
}

void QuickSettingsTest::soundHasThickSlidersWithMute() {
    World w;
    w.backend.st.sources = {Fx::source(10, u"mic"_s, u"Desk microphone"_s)};
    w.backend.st.defaultSource = u"mic"_s;
    QVERIFY(w.start({}));
    w.root->setProperty("subpage", u"audio"_s);
    QTRY_VERIFY(w.shows(u"audioVolume"_s));
    QCOMPARE(w.item(u"audioVolume"_s)->height(), 38.0);
    QTRY_VERIFY(w.shows(u"micVolume"_s));
    QCOMPARE(w.item(u"micVolume"_s)->height(), 38.0);
    QVERIFY2(w.all().contains(u"Play through"_s) && w.all().contains(u"Microphone"_s), qPrintable(w.all()));
    QCOMPARE(spoken(w.item(u"muteOutput"_s)), u"Mute output"_s);
    QCOMPARE(spoken(w.item(u"muteInput"_s)), u"Mute microphone"_s);
    w.item(u"audioVolume"_s)->forceActiveFocus(Qt::TabFocusReason);
    QTest::keyClick(w.view.get(), Qt::Key_Left);
    QCOMPARE(w.audio->percent(), 58);
    QVERIFY(w.press(u"muteOutput"_s));
    QTRY_VERIFY(w.audio->muted());
}

// A wired card's modes: two short ones are one segmented control, and picking one reaches the sound server.
void QuickSettingsTest::aCardsModesAreOneSegmentedControl() {
    World w;
    AudioCard card;
    card.index = 1;
    card.name = u"card"_s;
    card.description = u"Built-in Audio"_s;
    card.activeProfile = u"output:analog-stereo"_s;
    card.profiles << Fx::prof("output:analog-stereo", "Stereo", 1, 0, 60) << Fx::prof("output:hdmi-stereo", "HDMI", 1, 0, 50);
    w.backend.st.cards = {card};
    w.sinkCard = 1;
    QVERIFY(w.start({}));
    w.root->setProperty("subpage", u"audio"_s);
    QTRY_VERIFY(w.shows(u"outMode_output:hdmi-stereo"_s));
    QCOMPARE(w.item(u"outMode_output:analog-stereo"_s)->parentItem(), w.item(u"outMode_output:hdmi-stereo"_s)->parentItem());
    QVERIFY(w.press(u"outMode_output:hdmi-stereo"_s));
    QVERIFY2(w.backend.calls.contains(u"profile 1 output:hdmi-stereo"_s), qPrintable(w.backend.calls.join(u", "_s)));
}

void QuickSettingsTest::displayPageHasBrightnessOnlyWhenTheScreenCan() {
    {
        World w;
        QVERIFY(w.start({}));
        w.root->setProperty("subpage", u"display"_s);
        QTRY_VERIFY(w.shows(u"displayBrightness"_s));
        w.item(u"displayBrightness"_s)->forceActiveFocus(Qt::TabFocusReason);
        QTest::keyClick(w.view.get(), Qt::Key_Right);
        QTRY_VERIFY(w.commands.contains(u"kscreen-doctor output.eDP-1.brightness.78"_s));
        QVERIFY2(!w.all().contains(u"Night light"_s), qPrintable(w.all()));
    }
    World w;
    Setup s;
    s.screen = false;
    QVERIFY(w.start(s));
    w.root->setProperty("subpage", u"display"_s);
    QTRY_VERIFY(w.item(u"displayBrightness"_s));
    QVERIFY(!w.shows(u"displayBrightness"_s));
}

void QuickSettingsTest::everyStopOnThePagesHasAName() {
    for (const QString &page : {u"net"_s, u"bt"_s, u"audio"_s, u"display"_s}) {
        World w;
        QVERIFY(w.start({}));
        w.root->setProperty("subpage", page);
        QTRY_VERIFY2(w.shows(u"panelBack"_s), qPrintable(page));
        QSet<QQuickItem *> seen;
        w.root->forceActiveFocus(Qt::TabFocusReason);
        for (int i = 0; i < 80; ++i) {
            QTest::keyClick(w.view.get(), Qt::Key_Tab);
            QQuickItem *f = w.view->activeFocusItem();
            QVERIFY(f);
            if (seen.contains(f)) break;
            seen.insert(f);
            QVERIFY2(!spoken(f).isEmpty(), qPrintable(page + u": no name: "_s + f->objectName()));
        }
        QVERIFY2(seen.size() >= 2, qPrintable(page));
    }
}
