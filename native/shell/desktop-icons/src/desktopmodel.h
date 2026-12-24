// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QAbstractListModel>
#include <QHash>
#include <QPoint>
#include <QRectF>
#include <QSet>
#include <QSize>
#include <QStringList>

#include "grid.h"

class DesktopController;

// One output's desktop: the controller's items laid out on this output's grid, plus the selection and the keyboard
// cursor. Rows keep a stable order (an item keeps its row while it exists), so a change elsewhere on the desktop
// never recreates a tile that is being renamed or dragged. Only the primary output shows items; the others still
// answer right-click and drops.
class DesktopModel : public QAbstractListModel {
    Q_OBJECT
    Q_PROPERTY(QString output READ output CONSTANT)
    Q_PROPERTY(QString current READ current WRITE setCurrent NOTIFY currentChanged)
    Q_PROPERTY(int selectedCount READ selectedCount NOTIFY selectionChanged)
    Q_PROPERTY(QStringList selectedKeys READ selectedKeys NOTIFY selectionChanged)
public:
    void refreshIcons();   // an icon was installed or updated: the tiles ask again
    enum Role { KeyRole = Qt::UserRole + 1, KindRole, NameRole, IconRole, ThumbRole, DescriptionRole, XRole, YRole, SelectedRole, PathRole };
    DesktopModel(DesktopController *c, const QString &output, bool primary, QObject *parent = nullptr);
    ~DesktopModel() override;

    int rowCount(const QModelIndex &parent = QModelIndex()) const override;
    QVariant data(const QModelIndex &index, int role) const override;
    QHash<int, QByteArray> roleNames() const override;

    QString output() const { return m_output; }
    bool primary() const { return m_primary; }
    void setPrimary(bool p);
    QString current() const { return m_current; }
    void setCurrent(const QString &key);
    int selectedCount() const { return m_selected.size(); }
    QStringList selectedKeys() const;
    const Grid &grid() const { return m_grid; }
    QPoint cellOf(const QString &key) const { return m_cells.value(key, QPoint(-1, -1)); }

    Q_INVOKABLE void setAreaSize(qreal w, qreal h);
    Q_INVOKABLE void select(const QString &key, const QString &mode);   // only | toggle | range | add
    Q_INVOKABLE void selectRect(qreal x, qreal y, qreal w, qreal h, bool additive);
    Q_INVOKABLE void selectAll();
    Q_INVOKABLE void clearSelection();
    Q_INVOKABLE QString itemAt(qreal x, qreal y) const;                 // the item whose icon or label is under the point
    Q_INVOKABLE QString neighbour(const QString &from, const QString &direction) const;   // left | right | up | down
    Q_INVOKABLE QString matchPrefix(const QString &prefix, const QString &from) const;    // type-to-select
    // Drops the selection so `anchor` lands on the cell under (x, y); the others keep their offsets. Saves the layout.
    Q_INVOKABLE void moveSelection(const QString &anchor, qreal x, qreal y);
    Q_INVOKABLE QPointF positionOf(const QString &key) const;           // the tile's top-left, or (-1, -1)
    // The cell nearest (x, y) for an item that is about to appear (New folder at the pointer). Saved at once.
    void reserveCell(const QString &key, qreal x, qreal y);
    void relayout();

signals:
    void currentChanged();
    void selectionChanged();

private:
    int rowOf(const QString &key) const;
    void sync();
    DesktopController *m_c;
    QString m_output;
    bool m_primary;
    QSize m_area;
    Grid m_grid;
    QStringList m_keys;                 // row order (stable)
    QHash<QString, QPoint> m_cells;     // key -> cell
    QSet<QString> m_selected;
    QString m_current, m_anchor;
};
