// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QString>
#include <QStringList>

struct DockConfig;

// The dock's sections: one order over all its islands. A section is the apps (launcher, pinned and open apps), one
// measuring island, or one System or Custom item. dock.json:
//   "sections": ["apps","agents","status",...]
// Which sections are IN the dock stays where it always was (the zones' items and `hiddenMetrics`), so every older
// command keeps working; "sections" only says the order. Without the key the dock draws the order of the zones, as
// before. Ids this version does not know are kept where they stand. The screen (Customise the dock) and
// `taos-dock section ...` use these same edits.
namespace DockSections {
QStringList knownIds();
bool isKnown(const QString &id);
bool removable(const QString &id);           // every section but the apps: they hold the launcher and the pins
QString label(const QString &id);
QString hint(const QString &id);             // one short line for the list of sections to add
bool isMetric(const QString &id);
bool contains(const DockConfig &c, const QString &id);   // is it in the dock
bool ordered(const DockConfig &c);           // the person has an order of their own
QStringList order(const DockConfig &c);      // the sections in the dock, in order
// False with `error` when refused; `pos` counts the sections in the dock (-1: where it was last, else the end).
bool add(DockConfig *c, const QString &id, int pos, QString *error);
bool remove(DockConfig *c, const QString &id, QString *error);
bool move(DockConfig *c, const QString &id, int pos, QString *error);
void followZones(DockConfig *c);             // after the zones' order changed: their sections move with them
// Reset: the look and the sections go back to the defaults; pins, the gap and unknown entries stay.
void restore(DockConfig *c, const DockConfig &saved);
void reset(DockConfig *c);
// Reset with a way back, for the screen and the command line: the old choices are kept beside dock.json.
bool resetFile(DockConfig *c, const QString &path, QString *error);
bool canUndo(const QString &path);
bool undoFile(DockConfig *c, const QString &path, QString *error);   // the caller writes `c`
void forgetUndo(const QString &path);
}
