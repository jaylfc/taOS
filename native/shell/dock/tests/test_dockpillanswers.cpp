// SPDX-License-Identifier: AGPL-3.0-or-later
// The answers of a question in the pill: the approving one stands last and alone is painted bright, and Enter on a
// question that has just arrived never approves. The real PillFace.qml, PillClient and taos-pilld on a private bus.
#include <QtTest>
#include <QQmlEngine>
#include <QQuickItem>
#include <QQuickView>
#include <QtQml>

#include "dockcontroller.h"
#include "fakebus.h"
#include "pillclient.h"
#include "pillservice.h"
#include "pillstore.h"
#include "theme.h"

using namespace Qt::StringLiterals;

namespace {
class StubDock : public QObject {
    Q_OBJECT
    Q_PROPERTY(bool pillExpanded READ no CONSTANT)
    Q_PROPERTY(bool autohide READ no CONSTANT)
    Q_PROPERTY(bool revealed READ yes CONSTANT)
    Q_PROPERTY(int minText READ minText CONSTANT)
    Q_PROPERTY(QString iconRevision READ rev CONSTANT)
public:
    bool no() const { return false; }
    bool yes() const { return true; }
    int minText() const { return 11; }
    QString rev() const { return u"1"_s; }
    Q_INVOKABLE void openDecisionsApp() {}
};
class FakeNotifyd : public QObject {
    Q_OBJECT
    Q_CLASSINFO("D-Bus Interface", "my.taos.Notifyd.Presenter1")
public:
    QStringList sent;
public slots:
    void InvokeAction(quint32, const QString &key) { sent << key; }
    void Dismiss(quint32, quint32) {}
};
QQuickItem *find(QQuickItem *root, const QString &name) {
    if (!root) return nullptr;
    if (root->objectName() == name) return root;
    for (QQuickItem *c : root->childItems())
        if (QQuickItem *f = find(c, name)) return f;
    return nullptr;
}
}  // namespace

class DockPillAnswersTest : public QObject {
    Q_OBJECT
    PrivateBus m_bus;
    Taos::Pilld::PillStore m_store;
    std::unique_ptr<Taos::Pilld::PillService> m_svc;
    std::unique_ptr<PillClient> m_pill;
    FakeNotifyd m_notifyd;
    Theme m_theme;
    StubDock m_dock;
    std::unique_ptr<QQmlEngine> m_engine;
    std::unique_ptr<QQuickView> m_view;
    quint32 m_id = 100;
    QStringList m_keys;   // of the question shown now

    QQuickItem *face() const { return m_view->rootObject(); }
    QQuickItem *button(const QString &key) const { return find(face(), u"pillAction:"_s + key); }
    void enter() { QMetaObject::invokeMethod(face(), "activatePrimary"); QTest::qWait(80); }
    // A new question with these answers ("key\tlabel" or "key\tlabel\trole"), all of them drawn.
    void ask(const QStringList &answers) {
        m_keys.clear();
        for (const QString &a : answers) m_keys << a.section(u'\t', 0, 0);
        m_notifyd.sent.clear();
        m_svc->pushNotification(++m_id, u"Agents"_s, u"Mira asks"_s, u"May I?"_s, answers, true);
        QTRY_COMPARE(m_pill->notifyId(), m_id);
        QTRY_VERIFY(button(m_keys.first()) && button(m_keys.first())->isVisible());
        QTest::qWait(30);
    }
    QStringList leftToRight() const {
        QMap<qreal, QString> at;
        for (const QString &k : m_keys) at.insert(button(k)->mapToScene(QPointF()).x(), k);
        return at.values();
    }
    QStringList bright() const {
        QStringList out;
        for (const QString &k : m_keys)
            if (button(k)->property("color").value<QColor>() == m_theme.accent()) out << k;
        return out;
    }

private slots:
    void initTestCase() {
        QVERIFY2(m_bus.start(), "dbus-daemon");
        QDBusConnection srv = m_bus.connect(u"srv"_s), cli = m_bus.connect(u"cli"_s), ntf = m_bus.connect(u"ntf"_s);
        QVERIFY(ntf.registerService(u"org.freedesktop.Notifications"_s));
        QVERIFY(ntf.registerObject(u"/my/taos/Notifyd"_s, &m_notifyd, QDBusConnection::ExportAllSlots));
        m_store.setLocked(false);
        m_svc = std::make_unique<Taos::Pilld::PillService>(&m_store);
        m_svc->setTrustedDirs({QCoreApplication::applicationDirPath(), u"/usr/bin"_s, u"/bin"_s});
        QVERIFY(m_svc->attach(srv));
        m_pill = std::make_unique<PillClient>(cli);
        m_pill->setAnswerGuardMs(200);
        m_pill->start();
        QTRY_VERIFY_WITH_TIMEOUT(m_pill->connected(), 3000);
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Theme", &m_theme);
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Dock", &m_dock);
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Pill", m_pill.get());
        m_engine = std::make_unique<QQmlEngine>();
        m_view = std::make_unique<QQuickView>(m_engine.get(), nullptr);
        m_view->setResizeMode(QQuickView::SizeRootObjectToView);
        m_view->resize(760, 62);
        m_view->setSource(QUrl::fromLocalFile(QStringLiteral(TAOS_DOCK_QML_DIR "/PillFace.qml")));
        QVERIFY2(m_view->errors().isEmpty(), "PillFace.qml");
        m_view->show();
        QTest::qWait(150);
    }
    void answers_data() {
        QTest::addColumn<QStringList>("answers");
        QTest::addColumn<QStringList>("order");
        QTest::addColumn<QStringList>("painted");
        QTest::addColumn<QString>("enterSends");
        QTest::newRow("approve_deny") << QStringList{u"approve\tYes\tprimary"_s, u"deny\tNo\tdanger"_s}
                                      << QStringList{u"deny"_s, u"approve"_s} << QStringList{u"approve"_s} << u"deny"_s;
        QTest::newRow("refusal in the middle") << QStringList{u"approve\tYes\tprimary"_s, u"later\tLater"_s, u"deny\tNo\tdanger"_s}
                                               << QStringList{u"later"_s, u"deny"_s, u"approve"_s} << QStringList{u"approve"_s} << u"deny"_s;
        QTest::newRow("free options") << QStringList{u"red\tRed"_s, u"blue\tBlue"_s, u"green\tGreen"_s}
                                      << QStringList{u"red"_s, u"blue"_s, u"green"_s} << QStringList{} << u"red"_s;
        QTest::newRow("app without roles") << QStringList{u"open\tOpen"_s, u"snooze\tSnooze"_s}
                                           << QStringList{u"open"_s, u"snooze"_s} << QStringList{} << u"open"_s;
    }
    void answers() {
        QFETCH(QStringList, answers);
        QFETCH(QStringList, order);
        QFETCH(QStringList, painted);
        QFETCH(QString, enterSends);
        ask(answers);
        QCOMPARE(leftToRight(), order);
        QCOMPARE(bright(), painted);
        enter();   // right after arrival: the swap guard answers nothing
        QCOMPARE(m_notifyd.sent, QStringList{});
        QTest::qWait(250);
        enter();
        QTRY_COMPARE(m_notifyd.sent, QStringList{enterSends});
    }
    // A body that needs its second line is drawn whole in the question's 64 px (a large dock makes the pill narrow).
    void a_two_line_question_is_not_cut() {
        m_view->resize(440, 64);
        m_svc->pushNotification(++m_id, u"Agents"_s, u"Decision needed"_s, u"May I publish the release notes and the changelog today?"_s,
                                {u"deny\tDeny\tdanger"_s, u"approve\tApprove\tprimary"_s}, true);
        QTRY_COMPARE(m_pill->notifyId(), m_id);
        QTRY_VERIFY(button(u"approve"_s) && button(u"approve"_s)->isVisible());
        QTest::qWait(60);
        QQuickItem *body = find(face(), u"pillQuestionBody"_s);
        QVERIFY(body);
        QCOMPARE(body->property("lineCount").toInt(), 2);
        QQuickItem *clip = body->parentItem();
        while (clip && !clip->clip()) clip = clip->parentItem();
        QVERIFY(clip);
        const qreal bottom = body->mapToItem(clip, QPointF(0, body->height())).y();
        QVERIFY2(bottom <= clip->height() + 0.5, qPrintable(u"%1 of %2"_s.arg(bottom).arg(clip->height())));
        QVERIFY(body->height() >= body->property("contentHeight").toReal() - 0.5);
        m_view->resize(760, 62);
    }
    // With nothing but an approval to press, Enter opens the question instead.
    void enter_never_approves_even_when_that_is_all_there_is() {
        quint32 openedId = 0;
        m_pill->setOpenCardHandler([&](quint32 id, const QString &) { openedId = id; });
        ask({u"approve\tYes\tprimary"_s});
        QTest::qWait(250);
        enter();
        QCOMPARE(m_notifyd.sent, QStringList{});
        QCOMPARE(openedId, m_id);
    }
    // The keyboard's place in the open timer card must not carry over to the answers of a question.
    void a_question_after_the_open_card_starts_on_the_refusal() {
        for (; m_id > 100; --m_id) m_svc->dismiss(u"notify:%1"_s.arg(m_id));
        m_id = 200;
        QTRY_COMPARE(m_pill->kind(), u"rest"_s);
        m_pill->setOpen(true);
        QTRY_VERIFY(m_pill->cardShown());
        face()->setProperty("focusedActionIndex", 1);
        ask({u"deny\tNo\tdanger"_s, u"approve\tYes\tprimary"_s});
        QTest::qWait(250);
        enter();
        QTRY_COMPARE(m_notifyd.sent, QStringList{u"deny"_s});
        m_pill->setOpen(false);
    }
};

QTEST_MAIN(DockPillAnswersTest)
#include "test_dockpillanswers.moc"
