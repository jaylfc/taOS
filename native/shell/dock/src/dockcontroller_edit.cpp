// SPDX-License-Identifier: AGPL-3.0-or-later
// The controller's side of Customise the dock: the screen's edits are docksections.h's, the same ones the command
// line makes. A drag shows its result without writing it; dropping writes once.
#include "dockcontroller.h"

#include <QAccessible>
#include <QQuickItem>

#include "dockmetrics.h"
#include "docksections.h"

void DockController::applyPlan() {
    const DockConfig &c = m_settings.config();
    m_model.setZones(c.zones);
    m_model.setMinimiseIntoIcon(c.minimiseIntoIcon);
    m_model.setSections(m_editing || DockSections::ordered(c) ? DockSections::order(c) : QStringList());
}

void DockController::beginEdit() {
    if (m_editing) return;
    releaseKeyboard();
    hideTip();
    m_editing = true;
    m_menuOpen = true;   // an auto-hiding dock stays while it is customised
    m_undoable = false;
    m_model.setEditing(true);
    applyPlan();
    emit editingChanged();
    emit editUndoChanged();
    relayout();
}

void DockController::endEdit() {
    if (!m_editing) return;
    editCancel();
    m_editing = false;
    m_menuOpen = false;
    m_editFocus.clear();
    m_model.setEditing(false);
    applyPlan();
    emit editFocusChanged();
    emit editingChanged();
    relayout();
    m_hideTimer.start();
    emit menuClosed();
}

static QString sectionOfIsland(const QString &island) {
    return island.startsWith(QLatin1String("metric:")) ? island.mid(7) : island;
}

QVariantList DockController::editSections() const {
    QVariantList l;
    if (!m_editing) return l;
    const QVector<DockModel::ZoneRun> runs = m_model.zoneRuns();
    for (int i = 0; i < m_layout.zoneRects.size() && i < runs.size(); ++i) {
        const QString id = sectionOfIsland(runs[i].zone);
        const QRect &r = m_layout.zoneRects[i];
        l << QVariantMap{{QStringLiteral("id"), id}, {QStringLiteral("label"), DockSections::label(id)},
                         {QStringLiteral("removable"), DockSections::removable(id)}, {QStringLiteral("x"), r.x()},
                         {QStringLiteral("y"), r.y()}, {QStringLiteral("width"), r.width()}, {QStringLiteral("height"), r.height()}};
    }
    return l;
}

// The sections that are away and work on this computer: a measuring island only when it has something to read.
// While one is being dragged the list stays as it was, so the card in the hand is not taken away.
void DockController::syncAvailable() {
    QVariantList l;
    const DockConfig &c = m_editDrag.isEmpty() ? m_settings.config() : m_editBase;
    for (const QString &id : DockSections::knownIds()) {
        if (!m_editing || DockSections::contains(c, id)) continue;
        if (DockSections::isMetric(id) && !(m_metrics && m_metrics->isAvailable(id))) continue;
        l << QVariantMap{{QStringLiteral("id"), id}, {QStringLiteral("label"), DockSections::label(id)},
                         {QStringLiteral("hint"), DockSections::hint(id)}};
    }
    if (l == m_available) return;
    m_available = l;
    emit editAvailableChanged();
}

void DockController::setEditFocus(const QString &id) {
    if (id == m_editFocus) return;
    m_editFocus = id;
    emit editFocusChanged();
}

bool DockController::commitEdit(const DockConfig &c, const QString &said) {
    if (!m_settings.replace(c)) return false;
    emit editSaid(said);
    return true;
}

bool DockController::editAdd(const QString &id) {
    editCancel();
    DockConfig c = m_settings.config();
    if (!DockSections::add(&c, id, -1, nullptr)) return false;
    const QStringList now = DockSections::order(c);
    return commitEdit(c, tr("%1 added, place %2 of %3").arg(DockSections::label(id)).arg(now.indexOf(id) + 1).arg(now.size()));
}

bool DockController::editRemove(const QString &id) {
    editCancel();
    DockConfig c = m_settings.config();
    const int at = DockSections::order(c).indexOf(id);
    if (!DockSections::remove(&c, id, nullptr)) {
        if (!DockSections::removable(id)) emit editSaid(tr("The apps stay in the dock: they hold the launcher and your pinned apps"));
        return false;
    }
    if (!commitEdit(c, tr("%1 removed").arg(DockSections::label(id)))) return false;
    const QStringList now = DockSections::order(c);
    if (m_editFocus == id && !now.isEmpty()) setEditFocus(now.value(std::min(at, int(now.size()) - 1)));
    return true;
}

bool DockController::editStep(const QString &id, int by) {
    editCancel();
    DockConfig c = m_settings.config();
    const QStringList was = DockSections::order(c);
    const int to = was.indexOf(id) + by;
    if (!was.contains(id) || !DockSections::move(&c, id, to, nullptr)) return false;
    return commitEdit(c, tr("%1 moved to place %2 of %3").arg(DockSections::label(id)).arg(to + 1).arg(was.size()));
}

bool DockController::editDrag(const QString &id, int position) {
    if (!m_editing || !DockSections::isKnown(id)) return false;
    if (m_editDrag != id) {
        editCancel();
        m_editBase = m_settings.config();
        m_editDrag = id;
        emit editDragChanged();
    }
    DockConfig c = m_editBase;
    const int count = DockSections::order(c).size() + (DockSections::contains(c, id) ? 0 : 1);
    const int to = qBound(0, position, count - 1);
    if (DockSections::contains(c, id)) {
        if (DockSections::order(c).indexOf(id) != to && !DockSections::move(&c, id, to, nullptr)) return false;
    } else if (!DockSections::add(&c, id, to, nullptr)) {
        return false;
    }
    m_settings.previewConfig(c);
    return true;
}

bool DockController::editDragAt(const QString &id, qreal main) {
    int before = 0;
    for (const QVariant &v : editSections()) {
        const QVariantMap s = v.toMap();
        if (s.value(QStringLiteral("id")).toString() == id) continue;
        const qreal centre = m_layout.vertical ? s.value(QStringLiteral("y")).toReal() + s.value(QStringLiteral("height")).toReal() / 2
                                               : s.value(QStringLiteral("x")).toReal() + s.value(QStringLiteral("width")).toReal() / 2;
        if (centre < main) ++before;
    }
    return editDrag(id, before);
}

bool DockController::editDrop() {
    if (m_editDrag.isEmpty()) return false;
    const QString id = m_editDrag;
    const DockConfig c = m_settings.config();
    // put back where it was: nothing to write
    if (DockSections::contains(m_editBase, id) && DockSections::order(c) == DockSections::order(m_editBase)) {
        editCancel();
        return true;
    }
    m_editDrag.clear();
    emit editDragChanged();
    const QStringList now = DockSections::order(c);
    return commitEdit(c, tr("%1 is in place %2 of %3").arg(DockSections::label(id)).arg(now.indexOf(id) + 1).arg(now.size()));
}

void DockController::editCancel() {
    if (m_editDrag.isEmpty()) return;
    m_editDrag.clear();
    m_settings.endPreview();   // back to the file
    emit editDragChanged();
}

void DockController::editReset() {
    editCancel();
    DockConfig c = m_settings.config();
    QString e;
    if (!DockSections::resetFile(&c, m_settings.path(), &e) || !commitEdit(c, tr("The dock is reset. Undo is next to Reset"))) {
        emit editSaid(tr("The dock could not be reset"));
        return;
    }
    m_undoable = true;
    emit editUndoChanged();
}

void DockController::editUndo() {
    if (!m_undoable) return;
    editCancel();
    DockConfig c = m_settings.config();
    if (!DockSections::undoFile(&c, m_settings.path(), nullptr) || !commitEdit(c, tr("The reset is undone"))) return;
    DockSections::forgetUndo(m_settings.path());
    m_undoable = false;
    emit editUndoChanged();
}

// As the bar's menus do it (MenuHost::announce).
void DockController::announce(QQuickItem *item, const QString &text) {
    if (!item || text.isEmpty() || !QAccessible::isActive()) return;
    QAccessibleAnnouncementEvent ev(item, text);
    ev.setPoliteness(QAccessible::AnnouncementPoliteness::Polite);
    QAccessible::updateAccessibility(&ev);
}
