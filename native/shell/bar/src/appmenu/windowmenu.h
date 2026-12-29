// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// The rows of the bar's Window menu, in the form of menurows.h, and what pressing one does. Row ids start with
// "win.". A row the window does not allow is greyed and says why.
#include <QCoreApplication>
#include <QVariant>
#include "windowactions.h"
#include "windowtracker.h"

class WindowMenu {
    Q_DECLARE_TR_FUNCTIONS(WindowMenu)
public:
    // screen: the one the window is on now.
    static QVariantList rows(const WindowState &window, const QList<TrackedDesktop> &desktops,
                             const QList<ScreenChoice> &screens, const QString &screen);
    // Only an enabled row of `rows` acts.
    static bool press(WindowActions &actions, const QString &uuid, const QVariantList &rows, const QString &id);
};
