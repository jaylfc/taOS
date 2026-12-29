// SPDX-License-Identifier: AGPL-3.0-or-later
// Window previews of the dock: which app's panel is open and why, its windows, the keyboard's place in it and the
// pictures. No geometry and no drawing here (windowpreviews_surface.cpp, qml/WindowPreviews.qml).
#pragma once
#include <QDBusConnection>
#include <QObject>
#include <QPointer>
#include <QSet>
#include <QTimer>
#include <QVariantList>
#include <memory>

#include "lockwatch.h"
#include "windowpreviews_shot.h"

class DockController;

class WindowPreviews : public QObject {
    Q_OBJECT
    Q_PROPERTY(bool open READ isOpen NOTIFY changed)
    Q_PROPERTY(QString appName READ appName NOTIFY changed)
    Q_PROPERTY(QString icon READ icon NOTIFY changed)
    Q_PROPERTY(QVariantList cards READ cards NOTIFY changed)          // {id, title, location, minimised, focused}
    Q_PROPERTY(QVariantMap pictures READ pictures NOTIFY picturesChanged)   // window id -> image url; absent: no picture
    Q_PROPERTY(bool keyboard READ keyboard NOTIFY currentChanged)
    Q_PROPERTY(int current READ current NOTIFY currentChanged)
public:
    static constexpr int kGraceMs = 300;     // the way from the icon to the panel
    static constexpr int kRefreshMs = 2000;  // a fresh still picture while the panel stays open
    WindowPreviews(DockController *dock, const QDBusConnection &bus, QObject *parent = nullptr);

    std::shared_ptr<PreviewStore> store() const { return m_store; }
    bool isOpen() const { return m_open; }
    QString key() const { return m_key; }         // the dock item the panel belongs to
    QString output() const { return m_output; }   // the screen it was opened on
    QString appName() const { return m_appName; }
    QString icon() const { return m_icon; }
    QVariantList cards() const { return m_cards; }
    QVariantMap pictures() const { return m_pictures; }
    bool keyboard() const { return m_keyboard; }
    int current() const { return m_current; }
    void setColumns(int n) { m_columns = qMax(1, n); }   // how the panel folded, for Up and Down

    // The pointer is on (inside) or has left the dock item of `row`. True: the panel stands in for the tooltip.
    Q_INVOKABLE bool hover(int row, bool inside, const QString &output = QString());
    Q_INVOKABLE void hoverDock(bool inside);    // the pointer is anywhere on the dock
    Q_INVOKABLE void hoverPanel(bool inside);   // the pointer is on the panel or the way to it
    Q_INVOKABLE bool openFromKeyboard(int row, const QString &output = QString());
    Q_INVOKABLE bool key(int key, int modifiers);   // while the keyboard is in the panel
    Q_INVOKABLE void choose(int windowId);          // to the front (a minimised one comes back)
    Q_INVOKABLE void closeWindow(int windowId);     // this window only
    Q_INVOKABLE void dismiss();

signals:
    void changed();
    void picturesChanged();
    void currentChanged();

private:
    bool allowed() const;
    int windowCount(int row) const;
    void show(const QString &key);
    void rebuild();               // the cards of m_key from the dock's model; closes when there is none left
    void pictureRound(bool all);  // queues every window, or only those not asked for yet in this opening
    void nextPicture();
    QString captureHandle(int id) const;
    void graceStart();
    void setCurrent(int i);

    DockController *m_dock;
    QDBusConnection m_bus;
    Taos::Pairing::LockWatch m_lock;
    std::shared_ptr<PreviewStore> m_store = std::make_shared<PreviewStore>();
    QTimer m_delay, m_grace, m_refresh;
    bool m_open = false, m_keyboard = false, m_busy = false, m_refused = false;
    bool m_onItem = false, m_onDock = false, m_onPanel = false;
    int m_current = 0, m_columns = 1;
    quint64 m_generation = 0, m_shot = 0;   // generation: one opening; a late picture of an earlier one is dropped
    QString m_key, m_pendingKey, m_output, m_appName, m_icon;
    QVariantList m_cards;
    QVariantMap m_pictures;
    QList<int> m_queue;
    QSet<int> m_asked;            // asked for since the panel opened on this app
};
