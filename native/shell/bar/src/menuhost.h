// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QObject>
#include <QVariant>

class QQuickItem;
class NmClient;
class BluezClient;
class Audio;

// The bridge between the bar items and the network menu window: says where
// the menu should open, switches the backends to "live" while it is open
// (scan, discovery, pairing agent) and speaks state changes to assistive tech.
class MenuHost : public QObject {
    Q_OBJECT
    Q_PROPERTY(bool open READ isOpen NOTIFY openChanged)
    // The app and status menus: what was asked for, read by the overlay when it opens.
    Q_PROPERTY(QString menuKind READ menuKind NOTIFY openChanged)
    Q_PROPERTY(QVariantList titleRects READ titleRects NOTIFY menuAsked)
    Q_PROPERTY(int menuIndex READ menuIndex NOTIFY menuAsked)
    Q_PROPERTY(int foldedFrom READ foldedFrom NOTIFY menuAsked)
    Q_PROPERTY(QString statusId READ statusId NOTIFY menuAsked)
public:
    MenuHost(NmClient *nm, BluezClient *bt, Audio *audio, QObject *parent = nullptr);
    bool isOpen() const { return m_open; }
    // Switches the backends of that menu to live (or back). One menu at a time.
    Q_INVOKABLE void setOpen(bool on, const QString &kind);

    // From the bar: open the network menu on `output`, its right edge under `anchorRight` (px).
    Q_INVOKABLE void openNetwork(const QString &output, qreal anchorRight);
    Q_INVOKABLE void openAudio(const QString &output, qreal anchorRight);
    Q_INVOKABLE void openDisplay(const QString &output, qreal anchorRight);
    Q_INVOKABLE void openSystem(const QString &output, qreal anchorLeft);
    Q_INVOKABLE void openApp(const QString &output, const QVariantList &titles, int index, int foldedFrom);
    Q_INVOKABLE void openStatus(const QString &output, qreal anchorRight, const QString &id);
    QString menuKind() const { return m_asked; }
    QVariantList titleRects() const { return m_titles; }
    int menuIndex() const { return m_index; }
    int foldedFrom() const { return m_folded; }
    QString statusId() const { return m_statusId; }
    // From the menu, after its closing animation.
    Q_INVOKABLE void finishClose();
    // Announce a state change to screen readers, politely.
    Q_INVOKABLE void announce(QQuickItem *item, const QString &text);

signals:
    void openChanged();
    void menuAsked();
    // kind: "network", "audio" or "display"
    void openRequested(const QString &kind, const QString &output, qreal anchorRight);
    void closeFinished();

private:
    NmClient *m_nm;
    BluezClient *m_bt;
    Audio *m_audio;
    bool m_open = false;
    QString m_kind;
    QString m_asked;  // known before the menu window loads
    QString m_statusId;
    QVariantList m_titles;
    int m_index = 0;
    int m_folded = 0;
};
