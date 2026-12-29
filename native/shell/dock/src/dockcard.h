// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QList>
#include <QObject>
#include <QPointer>
#include <QWindow>

class DockController;
class PillClient;

// The keyboard of the open pill card, and closing it on a click elsewhere.
//
// Other dock popups use a full-screen catcher, which eats the click. The card must not eat a click meant for a
// window, so while it is shown the dock surface may hold the keyboard (OnDemand): KWin then gives it the
// keyboard at once, and gives it away again when a window or the desktop is clicked, which closes the card.
// A press on the dock's own surface never moves the keyboard, so that case is read from the press itself.
class DockCard : public QObject {
    Q_OBJECT
public:
    DockCard(DockController *c, PillClient *pill, QObject *parent = nullptr);
    void watch(QWindow *dockSurface);
    bool shown() const { return m_shown; }

signals:
    void shownChanged();  // the surfaces take or give up the keyboard

protected:
    bool eventFilter(QObject *o, QEvent *e) override;

private:
    void update();
    void focusMoved(QWindow *w);
    bool isDock(QWindow *w) const;

    DockController *m_c;
    PillClient *m_pill;
    QList<QPointer<QWindow>> m_surfaces;
    int m_window = 0;           // the window that had the keyboard when the card opened
    bool m_shown = false;
    bool m_hadFocus = false;    // the keyboard reached the dock since the card opened
    bool m_outsidePress = false;
    bool m_closingOutside = false;
};
