// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QFileSystemWatcher>
#include <QObject>
#include <QPointF>
#include <QStringList>
#include <QTimer>
#include <QVariantList>
#include <QVariantMap>
#include <QVector>

#include "desktopitems.h"
#include "desktopview.h"
#include "grid.h"
#include "iconwatch.h"
#include "iconsettings.h"

class DesktopModel;

// The engine behind every output's desktop: the items (watched live), the settings, and the actions. One per
// process; each output's DesktopModel lays the same items out on its own grid. QML reaches it as `Desk`.
class DesktopController : public QObject {
    Q_OBJECT
    Q_PROPERTY(int iconRevision READ iconRevision NOTIFY iconsChanged)
    Q_PROPERTY(bool enabled READ enabled NOTIFY settingsChanged)
    // The icons layer is mapped: enabled in its own settings AND the shared desktop view is "icons" (not "overview").
    Q_PROPERTY(bool active READ active NOTIFY settingsChanged)
    Q_PROPERTY(bool show READ show NOTIFY settingsChanged)
    Q_PROPERTY(bool singleClick READ singleClick NOTIFY settingsChanged)
    Q_PROPERTY(bool plateLabels READ plateLabels NOTIFY settingsChanged)
    Q_PROPERTY(int iconSize READ iconSize NOTIFY settingsChanged)
    Q_PROPERTY(int cellWidth READ cellWidth NOTIFY settingsChanged)
    Q_PROPERTY(int cellHeight READ cellHeight NOTIFY settingsChanged)
    Q_PROPERTY(bool keepArranged READ keepArranged NOTIFY settingsChanged)
public:
    struct Options {
        QString settingsPath;   // default: IconSettingsFile::path()
        bool watch = true;
        QString viewPath;       // the shared desktop view file; default: DesktopViewFile::path()
    };
    explicit DesktopController(const Options &o, QObject *parent = nullptr);

    const QVector<DesktopItem> &items() const { return m_items; }
    const IconSettings &settings() const { return m_settings.get(); }
    LiveIconSettings *liveSettings() { return &m_settings; }
    GridMetrics metrics() const { return GridMetrics::forSize(settings().iconSize); }
    bool enabled() const { return settings().enabled; }
    bool active() const { return settings().enabled && !m_view.overview(); }
    const DesktopView &view() const { return m_view; }
    // What is on screen, reported by the surfaces' owner: mapped surfaces out of all (for `status` and agents).
    void setMapped(int mapped, int total) { m_mapped = mapped; m_surfaces = total; }
    bool show() const { return settings().show; }
    bool singleClick() const { return settings().click == u"single"; }
    bool plateLabels() const { return settings().labels == u"plate"; }
    int iconSize() const { return metrics().icon; }
    int cellWidth() const { return metrics().cell.width(); }
    int cellHeight() const { return metrics().cell.height(); }
    bool keepArranged() const { return settings().keepArranged; }

    void addModel(DesktopModel *m);
    void removeModel(DesktopModel *m);
    DesktopModel *primaryModel() const;
    // Saves the cells of one output's items (after a move); a write error is reported, not swallowed.
    bool savePositions(const QString &output, const QHash<QString, QPoint> &cells, QString *error = nullptr);

    Q_INVOKABLE QVariantList menuRows(const QStringList &keys) const;
    Q_INVOKABLE void runRow(const QString &id, const QStringList &keys);
    Q_INVOKABLE void open(const QStringList &keys);
    Q_INVOKABLE QString rename(const QString &key, const QString &newName);   // "" when done, else the reason
    Q_INVOKABLE void trash(const QStringList &keys);
    Q_INVOKABLE void dropOn(const QString &targetKey, const QStringList &keys);
    Q_INVOKABLE bool canDropOn(const QString &targetKey) const;
    Q_INVOKABLE void requestMenu(const QString &output, qreal x, qreal y, const QStringList &keys);
    Q_INVOKABLE void copy(const QStringList &keys);
    Q_INVOKABLE QVariantMap properties(const QString &key) const;
    int pasteCount() const;

    // The running desktop's agent verbs (local socket): select, menu, rename, properties, reload.
    bool handleCommand(const QString &line, QString *reply);

    int iconRevision() const { return taos::IconWatch::revision(); }

public slots:
    void refresh();

signals:
    void iconsChanged();
    void itemsChanged();
    void settingsChanged();
    void menuRequested(const QString &output, qreal x, qreal y, const QStringList &keys);
    void renameRequested(const QString &key);
    void propertiesRequested(const QString &output, const QString &key);
    void selectRequested(const QString &key);
    void errorRaised(const QString &message);   // shown inline on the desktop and announced

private:
    void rewatch();
    QStringList pastePaths() const;
    LiveIconSettings m_settings;
    DesktopView m_view;
    int m_mapped = 0;
    int m_surfaces = 0;
    QVector<DesktopItem> m_items;
    QVector<DesktopModel *> m_models;
    QFileSystemWatcher m_watch;
    QTimer m_debounce;
    QString m_menuOutput;
    QPointF m_menuPoint;
};
