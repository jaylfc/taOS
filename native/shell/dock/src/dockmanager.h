// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QHash>
#include <QObject>
#include <QQmlEngine>

#include "dockcontroller.h"

class QQuickView;
class QScreen;
class Theme;
class FormFactor;

// The layer-shell surfaces: one dock strip per output (the primary, or all) and the menu overlay.
// Each output gets its own FormFactor (sizeClass / inputType / orientation / surface), so a phone
// driving an external monitor reports desktop on that output and phone on its built-in screen.
class DockManager : public QObject {
    Q_OBJECT
public:
    DockManager(DockController *c, Theme *theme, QObject *parent = nullptr);
    ~DockManager() override;
    void start();
    FormFactor *formFactor(QScreen *s) const { return m_formFactors.value(s); }
private slots:
    void apply();
    void rebuild();      // the layout changed (dock or taskbar, edge, tray): make the surfaces again
    void openMenu(qreal x, qreal y, int row);
    void closeMenu();
    void openSettings();
    void showTip(const QString &text, qreal x, qreal y, const QString &detail);
    void hideTip();
private:
    void openOverlay(const QString &qml, const QPointF &anchorInSurface);
    void addScreen(QScreen *s);
    void removeScreen(QScreen *s);
    void configure(QQuickView *v, QScreen *s);
    void updateFormFactor(QScreen *s);   // refresh the output's FormFactor from its screen
    bool wanted(QScreen *s) const;
    bool taskbar() const;
    QRect taskbarRect(const QSize &out) const;   // the taskbar surface in output coordinates
    DockController *m_c;
    Theme *m_theme;
    QHash<QScreen *, QQuickView *> m_views;
    QHash<QScreen *, FormFactor *> m_formFactors;   // one FormFactor per output
    QQuickView *m_menu = nullptr;
    QQuickView *m_tip = nullptr;
    QScreen *m_menuScreen = nullptr;
};
