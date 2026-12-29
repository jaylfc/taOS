// SPDX-License-Identifier: AGPL-3.0-or-later
// More of test_dockagents.cpp: lock and outside agents, the step between polls, readability, the side dock and
// the taskbar.

void DockAgents::anUnknownLockStateCountsAsLocked() {
    PrivateBus silent;   // nothing answers as the lock screen here
    QVERIFY(silent.start());
    DockMetrics m(silent.connect(u"agents-nolock"_s));
    AgentsPanel p(dock, &m, silent.connect(u"agents-nolock-panel"_s));
    QTest::qWait(300);
    QVERIFY(!p.canOpen());
    const int before = fake.requests();
    p.opened();
    QTest::qWait(400);
    QCOMPARE(fake.requests() - before, 1);
    QVERIFY(p.rows().isEmpty());
    p.closed();
}
void DockAgents::anAgentOnlyTheIslandKnowsHasNoPauseOrStop() {
    QJsonObject moods = usualMoods();
    moods["outsider"] = u"working"_s;
    fake.config({{"moods", moods}});
    metrics->pollController();
    openPanel();
    QTRY_VERIFY(in(u"agentLine:outsider"_s));
    QCOMPARE(buttons(u"outsider"_s), QStringList{u"message"_s});
    QVERIFY(text(u"agentState:outsider"_s).contains(u"Cannot be paused or stopped"_s));
}

// The controller is slow to say the last step again: the old one stays until the answer is there.
void DockAgents::aStepStaysBetweenTwoPolls() {
    openPanel();
    QTRY_COMPARE(text(u"agentState:researcher"_s), u"Working \u00b7 Asked the model"_s);
    fake.config({{"delay_ms", 500}, {"delay_path", "/api/agents/researcher/trace"},
                 {"trace", QJsonArray{QJsonObject{{"kind", "tool_call"}}}}});
    QStringList seen;
    const auto watch = connect(panel, &AgentsPanel::changed, this, [this, &seen] {
        for (const QVariant &r : panel->rows())
            if (r.toMap().value(u"name"_s) == u"researcher"_s) seen << r.toMap().value(u"now"_s).toString();
    });
    metrics->pollController();
    QTRY_COMPARE(text(u"agentState:researcher"_s), u"Working \u00b7 Used a tool"_s);   // asked again
    disconnect(watch);
    QVERIFY2(!seen.contains(QString()), "a published line lost its step between two polls");
    QJsonObject moods = usualMoods();
    moods["researcher"] = u"idle"_s;
    fake.config({{"moods", moods}, {"delay_ms", 0}});
    metrics->pollController();
    QTRY_COMPARE(text(u"agentState:researcher"_s), u"Idle"_s);
}

void DockAgents::theMarkAndTheStopAnswerAreReadable_data() {
    QTest::addColumn<QString>("mode");
    QTest::newRow("dark") << u"dark"_s;
    QTest::newRow("light") << u"light"_s;
}
void DockAgents::theMarkAndTheStopAnswerAreReadable() {
    QFETCH(QString, mode);
    QVERIFY(themes->setMode(mode));
    const auto back = qScopeGuard([this] { themes->setMode(u"dark"_s); });
    openPanel();
    const auto readable = [this](const QString &name) {
        QQuickItem *box = in(name);
        if (!box) return 0.0;
        for (QQuickItem *c : box->childItems())
            if (c->property("text").isValid())
                return Contrast::ratio(c->property("color").value<QColor>(), box->property("color").value<QColor>());
        return 0.0;
    };
    const double mark = readable(u"agentMark:courier"_s);
    QVERIFY2(mark >= 4.5, qPrintable(u"the mark of the waiting agent: %1 to 1"_s.arg(mark, 0, 'f', 2)));
    click(u"agentAction:researcher:stop"_s);
    QTRY_VERIFY(in(u"agentAction:researcher:confirm"_s));
    QCOMPARE(in(u"agentAction:researcher:confirm"_s)->property("color").value<QColor>(), theme->danger());
    const double stop = readable(u"agentAction:researcher:confirm"_s);
    QVERIFY2(stop >= 4.5, qPrintable(u"Stop: %1 to 1"_s.arg(stop, 0, 'f', 2)));
    overlay()->requestActivate();
    QVERIFY(QTest::qWaitForWindowActive(overlay()));
    QTRY_VERIFY(in(u"agentAction:researcher:cancel"_s)->hasActiveFocus());   // the safe answer
}

void DockAgents::aSideDockShowsHowManyWait() {
    for (const QByteArray pos : {"left", "right"})
        for (const int size : {24, 28, 48}) {
            setConfigFile("\"position\":\"" + pos + "\",\"size\":" + QByteArray::number(size));
            dock->settings()->reload();
            const QByteArray what = pos + " " + QByteArray::number(size);
            QTRY_VERIFY2(inDock(u"metricAgentsBadge"_s), what.constData());
            QTest::qWait(250);
            QQuickItem *badge = inDock(u"metricAgentsBadge"_s), *island = inDock(u"dock-zone:metric:agents"_s);
            QVERIFY2(island, what.constData());
            const QRectF b = badge->mapRectToScene(QRectF(0, 0, badge->width(), badge->height()));
            const QRectF i = island->mapRectToScene(QRectF(0, 0, island->width(), island->height()));
            QVERIFY2(i.contains(b), what.constData());
            QCOMPARE(inDock(u"metricAgentsBadgeText"_s)->property("text").toString(), u"1"_s);
        }
    // Twelve wait: the badge stays small and inside the smallest island.
    QJsonObject many = usualMoods();
    for (int i = 0; i < 11; ++i) many[u"waiter%1"_s.arg(i)] = u"needs_you"_s;
    fake.config({{"moods", many}});
    metrics->pollController();
    for (const QByteArray pos : {"left", "right"}) {
        setConfigFile("\"position\":\"" + pos + "\",\"size\":24");
        dock->settings()->reload();
        QTRY_VERIFY(inDock(u"metricAgentsBadgeText"_s));
        QTRY_COMPARE(inDock(u"metricAgentsBadgeText"_s)->property("text").toString(), u"9+"_s);
        QTest::qWait(250);
        QQuickItem *badge = inDock(u"metricAgentsBadge"_s), *island = inDock(u"dock-zone:metric:agents"_s);
        QVERIFY(island->mapRectToScene(QRectF(0, 0, island->width(), island->height()))
                    .contains(badge->mapRectToScene(QRectF(0, 0, badge->width(), badge->height()))));
    }
    QJsonObject moods = usualMoods();
    moods["courier"] = u"idle"_s;
    fake.config({{"moods", moods}});
    metrics->pollController();
    QTRY_VERIFY(!inDock(u"metricAgentsBadge"_s));
}

void DockAgents::inTaskbarModeTheCommandOpensTheApp() {
    QVERIFY(themes->setTheme(u"workbench"_s));
    const auto back = qScopeGuard([this] { themes->setTheme(u"parallax"_s); });
    QTest::qWait(400);
    spawned.clear();
    QVERIFY(dock->activateKey(u"metrics:agents"_s));
    QTRY_COMPARE(spawned, QStringList{u"taos-agents"_s});
    QVERIFY(!panelOpen());
}
