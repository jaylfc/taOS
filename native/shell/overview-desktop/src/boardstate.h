// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QObject>
#include <QTimer>
#include <QVariantMap>

class AppsFeed;
class ControllerFeed;
class Gpus;
class LocalStats;
class Pools;
class WeatherModel;
class WidgetConfigWatch;

// The board as text: one summary line and rows per widget. The same words are the cards' accessible
// descriptions (a screen reader and the faces read one source) and the agent path:
// $XDG_RUNTIME_DIR/taos/overview-board.json, written at most once a second while the board is visible,
// printed by `taos-overview-desktop board`.
class BoardState : public QObject {
    Q_OBJECT
    Q_PROPERTY(QVariantMap summaries READ summaries NOTIFY changed)
public:
    struct Sources {
        LocalStats *local = nullptr;
        Gpus *gpus = nullptr;
        ControllerFeed *feed = nullptr;
        AppsFeed *apps = nullptr;
        Pools *pools = nullptr;
        WeatherModel *weather = nullptr;
        WidgetConfigWatch *widgets = nullptr;
    };
    BoardState(const Sources &s, const QString &file, QObject *parent = nullptr);
    void setActive(bool on);
    QVariantMap summaries() const { return m_summaries; }
    static QString filePath(const QString &runtimeDir);
    static QString bytes(double b);   // "41.2 GB"; "Not available" when negative
public slots:
    void schedule();
signals:
    void changed();
private:
    void rebuild();
    void write();
    Sources m_s;
    QString m_file;
    QTimer m_throttle;
    bool m_active = false;
    QVariantMap m_summaries;
    QVariantMap m_rows;
};
