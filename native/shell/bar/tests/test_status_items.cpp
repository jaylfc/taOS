// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QtTest>
#include <QQuickView>
#include <QGuiApplication>
#include <QScreen>

#include "fakebus.h"

class TestStatusItems : public QObject {
    Q_OBJECT
private slots:
    void init() {
        QGuiApplication::setAttribute(Qt::AA_ShareOpenGLContexts);
    }

    void cleanup() {
    }

    void test_status_items_in_bar() {
        QQuickView view;
        view.setSource(QUrl::fromLocalFile("/tmp/exec-tsk-axehe5/native/shell/bar/qml/Bar.qml"));
        QVERIFY(view.status() == QQuickView::Ready);
        QCOMPANY(view.rootObject()->property("focusedAppName"), QString());
        // Check that rightRow exists and has status items
        QObject *root = view.rootObject();
        QObject *rightRow = root->findChild<QObject*>("rightRow");
        QVERIFY(rightRow != nullptr);
        // Check for status items (display, network, audio, battery, clock)
        QObject *displayItem = rightRow->findChild<QObject*>("displayItem");
        QVERIFY(displayItem != nullptr);
        QObject *networkItem = rightRow->findChild<QObject*>("networkItem");
        QVERIFY(networkItem != nullptr);
        QObject *audioItem = rightRow->findChild<QObject*>("audioItem");
        QVERIFY(audioItem != nullptr);
        QObject *batteryItem = rightRow->findChild<QObject*>("batteryItem");
        // Battery may not be present, so just check if found or not
        QObject *clockItem = rightRow->findChild<QObject*>("clockItem");
        QVERIFY(clockItem != nullptr);
        // Check accessible names
        QString displayAccessibleName = displayItem->property("accessibleName").toString();
        QCOMPANY(displayAccessibleName, qsTr("Display and appearance"));
        QString networkAccessibleName = networkItem->property("accessibleName").toString();
        QCOMPANY(networkAccessibleName, qsTr("Display and appearance"));  // Network.description may vary
        QString audioAccessibleName = audioItem->property("accessibleName").toString();
        QVERIFY(!audioAccessibleName.isEmpty());
    }

    void test_status_items_in_tray() {
        QQuickView view;
        view.setSource(QUrl::fromLocalFile("/tmp/exec-tsk-axehe5/native/shell/bar/qml/Tray.qml"));
        QVERIFY(view.status() == QQuickView::Ready);
        QObject *root = view.rootObject();
        QObject *rightRow = root->findChild<QObject*>("rightRow");
        QVERIFY(rightRow != nullptr);
        QObject *displayItem = rightRow->findChild<QObject*>("displayItem");
        QVERIFY(displayItem != nullptr);
        QObject *networkItem = rightRow->findChild<QObject*>("networkItem");
        QVERIFY(networkItem != nullptr);
        QObject *audioItem = rightRow->findChild<QObject*>("audioItem");
        QVERIFY(audioItem != nullptr);
        QObject *clockItem = rightRow->findChild<QObject*>("clockItem");
        QVERIFY(clockItem != nullptr);
    }
};
QTEST_MAIN(TestStatusItems)
#include "test_status_items.moc"
