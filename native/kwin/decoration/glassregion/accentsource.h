// SPDX-License-Identifier: AGPL-3.0-or-later
// The accent colour of the taOS look a person has chosen (theme, palette, light or dark), for the window frames.
// One object serves every window: the files are read once and watched once, however many windows are open.
#pragma once

#include <QColor>
#include <QDateTime>
#include <QFileSystemWatcher>
#include <QObject>
#include <QTimer>
#include <memory>

#include "themedef.h"

class AccentSource : public QObject {
    Q_OBJECT

public:
    static std::shared_ptr<AccentSource> shared();

    AccentSource();
    QColor color() const { return m_color; }
    // The accent at that moment; "auto" turns with the time of day although no file changes.
    QColor colorAt(const QDateTime &now) const;

signals:
    void changed();

private:
    void read();
    void refresh();
    void watch();

    ThemeDef m_look;
    QString m_mode;
    QColor m_color;
    QFileSystemWatcher m_files;
    QTimer m_settle;   // a save is several file events
    QTimer m_minute;   // runs in "auto" only
};
