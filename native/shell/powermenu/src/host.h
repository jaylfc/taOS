// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QObject>
#include <QQmlEngine>
#include <QQuickView>

#include "menu.h"

namespace taos::powermenu {

// The one layer-shell surface of the menu: over everything, all four edges, with the keyboard.
class Host : public QObject {
    Q_OBJECT
public:
    Host(QQmlEngine *engine, Menu *menu, QObject *parent = nullptr);
    bool load(QString *error);
    bool eventFilter(QObject *o, QEvent *e) override;
private:
    void show();
    Menu *m_menu;
    QQuickView m_view;
};

}  // namespace taos::powermenu
