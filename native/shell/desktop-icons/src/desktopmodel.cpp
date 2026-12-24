// SPDX-License-Identifier: AGPL-3.0-or-later
#include "desktopmodel.h"
#include "iconwatch.h"

#include <QUrl>
#include <cmath>
#include <limits>

#include "desktopcontroller.h"

DesktopModel::DesktopModel(DesktopController *c, const QString &output, bool primary, QObject *parent)
    : QAbstractListModel(parent), m_c(c), m_output(output), m_primary(primary) {
    connect(c, &DesktopController::itemsChanged, this, &DesktopModel::sync);
    connect(c, &DesktopController::settingsChanged, this, &DesktopModel::sync);   // `show` adds or removes every row
    c->addModel(this);
    sync();
}

DesktopModel::~DesktopModel() { m_c->removeModel(this); }

int DesktopModel::rowCount(const QModelIndex &parent) const { return parent.isValid() ? 0 : m_keys.size(); }

QHash<int, QByteArray> DesktopModel::roleNames() const {
    return {{KeyRole, "key"}, {KindRole, "kind"}, {NameRole, "name"}, {IconRole, "iconSource"}, {ThumbRole, "thumbnail"},
            {DescriptionRole, "description"}, {XRole, "cellX"}, {YRole, "cellY"}, {SelectedRole, "selected"}, {PathRole, "path"}};
}

QVariant DesktopModel::data(const QModelIndex &index, int role) const {
    if (!index.isValid() || index.row() >= m_keys.size()) return {};
    const QString &key = m_keys.at(index.row());
    const int i = DesktopItems::find(m_c->items(), key);
    if (i < 0) return {};
    const DesktopItem &it = m_c->items().at(i);
    switch (role) {
    case KeyRole: return it.key;
    case KindRole: return it.kind;
    case NameRole: return it.name;
    case IconRole: return taos::IconWatch::url(QStringLiteral("image://desktopicon/") + QString::fromLatin1(QUrl::toPercentEncoding(it.iconName)));
    case ThumbRole: return it.thumbnail.isEmpty() ? QString() : QUrl::fromLocalFile(it.thumbnail).toString();
    case DescriptionRole: return it.description;
    case XRole: return m_grid.cellRect(m_cells.value(key)).x();
    case YRole: return m_grid.cellRect(m_cells.value(key)).y();
    case SelectedRole: return m_selected.contains(key);
    case PathRole: return it.path;
    }
    return {};
}

int DesktopModel::rowOf(const QString &key) const { return m_keys.indexOf(key); }

void DesktopModel::setPrimary(bool p) {
    if (p == m_primary) return;
    m_primary = p;
    sync();
}

// Rows follow the controller's items: removed keys leave, new keys are appended, the rest keep their rows.
void DesktopModel::sync() {
    QStringList want;
    if (m_primary && m_c->show())
        for (const DesktopItem &it : m_c->items()) want << it.key;
    for (int r = m_keys.size() - 1; r >= 0; --r)
        if (!want.contains(m_keys.at(r))) {
            beginRemoveRows(QModelIndex(), r, r);
            m_selected.remove(m_keys.at(r));
            m_keys.removeAt(r);
            endRemoveRows();
        }
    for (const QString &k : std::as_const(want))
        if (!m_keys.contains(k)) {
            beginInsertRows(QModelIndex(), m_keys.size(), m_keys.size());
            m_keys << k;
            endInsertRows();
        }
    if (!m_current.isEmpty() && !m_keys.contains(m_current)) { m_current.clear(); emit currentChanged(); }
    relayout();
    emit selectionChanged();
}

void DesktopModel::setAreaSize(qreal w, qreal h) {
    const QSize s(qRound(w), qRound(h));
    if (s == m_area || s.isEmpty()) return;
    m_area = s;
    relayout();
}

void DesktopModel::relayout() {
    const IconSettings &s = m_c->settings();
    m_grid = Grid(m_area.isEmpty() ? QSize(1920, 1080) : m_area, m_c->metrics(), s.start != u"top-left");
    QStringList ordered;   // the controller's order (Home, Trash, then the sort), restricted to this model's rows
    for (const DesktopItem &it : m_c->items())
        if (m_keys.contains(it.key)) ordered << it.key;
    const QVector<QPoint> cells = m_grid.place(ordered, s.positions.value(m_output), !s.keepArranged);
    m_cells.clear();
    for (int i = 0; i < ordered.size(); ++i) m_cells.insert(ordered.at(i), cells.at(i));
    if (!m_keys.isEmpty()) emit dataChanged(index(0), index(m_keys.size() - 1));
}

void DesktopModel::refreshIcons() {
    if (!m_keys.isEmpty()) emit dataChanged(index(0), index(m_keys.size() - 1), {IconRole});
}

QStringList DesktopModel::selectedKeys() const {
    QStringList out;
    for (const QString &k : m_keys) if (m_selected.contains(k)) out << k;   // row order: stable for callers
    return out;
}

void DesktopModel::setCurrent(const QString &key) {
    if (key == m_current) return;
    m_current = key;
    emit currentChanged();
}

void DesktopModel::select(const QString &key, const QString &mode) {
    if (!m_keys.contains(key)) return;
    if (mode == u"toggle") { if (!m_selected.remove(key)) m_selected.insert(key); m_anchor = key; }
    else if (mode == u"add") m_selected.insert(key);
    else if (mode == u"range" && m_cells.contains(m_anchor)) {
        const int a = m_grid.flowIndex(m_cells.value(m_anchor)), b = m_grid.flowIndex(m_cells.value(key));
        m_selected.clear();
        for (auto it = m_cells.begin(); it != m_cells.end(); ++it) {
            const int f = m_grid.flowIndex(it.value());
            if (f >= std::min(a, b) && f <= std::max(a, b)) m_selected.insert(it.key());
        }
    } else { m_selected = {key}; m_anchor = key; }
    setCurrent(key);
    emit dataChanged(index(0), index(m_keys.size() - 1), {SelectedRole});
    emit selectionChanged();
}

void DesktopModel::selectRect(qreal x, qreal y, qreal w, qreal h, bool additive) {
    const QRectF band = QRectF(x, y, w, h).normalized();
    if (!additive) m_selected.clear();
    const GridMetrics m = m_c->metrics();
    for (auto it = m_cells.begin(); it != m_cells.end(); ++it) {
        const QRect cell = m_grid.cellRect(it.value());
        const QRectF icon(cell.x() + (cell.width() - m.icon) / 2.0, cell.y() + 4, m.icon, m.icon);   // the icon art, not the empty cell
        if (band.intersects(icon)) m_selected.insert(it.key());
    }
    if (!m_keys.isEmpty()) emit dataChanged(index(0), index(m_keys.size() - 1), {SelectedRole});
    emit selectionChanged();
}

void DesktopModel::selectAll() {
    m_selected = QSet<QString>(m_keys.begin(), m_keys.end());
    if (!m_keys.isEmpty()) emit dataChanged(index(0), index(m_keys.size() - 1), {SelectedRole});
    emit selectionChanged();
}

void DesktopModel::clearSelection() {
    if (m_selected.isEmpty()) return;
    m_selected.clear();
    emit dataChanged(index(0), index(m_keys.size() - 1), {SelectedRole});
    emit selectionChanged();
}

QString DesktopModel::itemAt(qreal x, qreal y) const {
    const GridMetrics m = m_c->metrics();
    for (auto it = m_cells.begin(); it != m_cells.end(); ++it) {
        const QRect cell = m_grid.cellRect(it.value());
        const QRectF icon(cell.x() + (cell.width() - m.icon) / 2.0 - 6, cell.y(), m.icon + 12, m.icon + 8);
        const QRectF label(cell.x() + 4, cell.y() + m.icon + 8, cell.width() - 8, cell.height() - m.icon - 8);
        if (icon.contains(QPointF(x, y)) || label.contains(QPointF(x, y))) return it.key();
    }
    return QString();
}

QString DesktopModel::neighbour(const QString &from, const QString &direction) const {
    if (!m_cells.contains(from)) {
        for (const DesktopItem &it : m_c->items()) if (m_cells.contains(it.key)) return it.key;   // nothing current: the first item
        return QString();
    }
    const QPointF a = m_grid.cellRect(m_cells.value(from)).center();
    QString best;
    double bestScore = std::numeric_limits<double>::max();
    for (auto it = m_cells.begin(); it != m_cells.end(); ++it) {
        if (it.key() == from) continue;
        const QPointF b = m_grid.cellRect(it.value()).center();
        const double dx = b.x() - a.x(), dy = b.y() - a.y();
        double along = 0, across = 0;
        if (direction == u"left") { along = -dx; across = std::abs(dy); }
        else if (direction == u"right") { along = dx; across = std::abs(dy); }
        else if (direction == u"up") { along = -dy; across = std::abs(dx); }
        else { along = dy; across = std::abs(dx); }
        if (along < 1) continue;
        const double score = along + 2.5 * across;
        if (score < bestScore) { bestScore = score; best = it.key(); }
    }
    return best;
}

QString DesktopModel::matchPrefix(const QString &prefix, const QString &from) const {
    if (prefix.isEmpty()) return QString();
    QStringList order;   // reading order: by flow
    for (const DesktopItem &it : m_c->items()) if (m_cells.contains(it.key)) order << it.key;
    std::stable_sort(order.begin(), order.end(), [&](const QString &x, const QString &y) {
        return m_grid.flowIndex(m_cells.value(x)) < m_grid.flowIndex(m_cells.value(y));
    });
    const int start = std::max(0, int(order.indexOf(from)));
    for (int n = 0; n < order.size(); ++n) {
        const QString &k = order.at((start + n + (prefix.size() == 1 ? 1 : 0)) % order.size());
        const int i = DesktopItems::find(m_c->items(), k);
        if (i >= 0 && m_c->items().at(i).name.startsWith(prefix, Qt::CaseInsensitive)) return k;
    }
    return QString();
}

void DesktopModel::moveSelection(const QString &anchor, qreal x, qreal y) {
    if (!m_cells.contains(anchor) || m_c->settings().keepArranged) { relayout(); return; }
    QStringList moving = selectedKeys();
    if (!moving.contains(anchor)) moving = {anchor};
    const QPoint target = m_grid.cellAt(QPointF(x, y));
    const QPoint delta = target - m_cells.value(anchor);
    QVector<QPoint> occupied;
    for (auto it = m_cells.begin(); it != m_cells.end(); ++it) if (!moving.contains(it.key())) occupied << it.value();
    moving.removeAll(anchor);
    moving.prepend(anchor);   // the anchor gets its cell first
    QHash<QString, QPoint> next = m_cells;
    for (const QString &k : std::as_const(moving)) {
        const QPoint cell = m_grid.nearestFree(m_cells.value(k) + delta, occupied);
        next.insert(k, cell);
        occupied << cell;
    }
    QString err;
    if (!m_c->savePositions(m_output, next, &err)) { emit m_c->errorRaised(err); relayout(); }
}

QPointF DesktopModel::positionOf(const QString &key) const {
    if (!m_cells.contains(key)) return QPointF(-1, -1);
    return m_grid.cellRect(m_cells.value(key)).topLeft();
}

void DesktopModel::reserveCell(const QString &key, qreal x, qreal y) {
    QVector<QPoint> occupied;
    for (auto it = m_cells.begin(); it != m_cells.end(); ++it) occupied << it.value();
    QHash<QString, QPoint> next = m_cells;
    next.insert(key, m_grid.nearestFree(m_grid.cellAt(QPointF(x, y)), occupied));
    QString err;
    if (!m_c->savePositions(m_output, next, &err)) emit m_c->errorRaised(err);
}
