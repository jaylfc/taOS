// SPDX-License-Identifier: AGPL-3.0-or-later
#include "gpupage.h"

#include "taosqt/client.h"

// RED: the page engine is not written yet.
namespace TaosSettings {
GpuPage::GpuPage(QObject *parent) : QObject(parent) {}
QString GpuPage::appGroupsProgram() const { return m_appGroups; }
QVariantList GpuPage::cards() const { return {}; }
QVariantList GpuPage::subjects() const { return {}; }
QVariantMap GpuPage::subject() const { return {}; }
void GpuPage::refresh() { m_phase = QStringLiteral("error"); emit changed(); }
void GpuPage::select(const QString &, const QString &, const QString &) {}
bool GpuPage::selectToken(const QString &) { return false; }
void GpuPage::closeSubject() {}
QString GpuPage::effect(bool, const QStringList &, int) const { return {}; }
QString GpuPage::restartNote() const { return {}; }
void GpuPage::apply(bool, const QStringList &, int) { emit applied(false); }
void GpuPage::resetToDefault() { emit applied(false); }
void GpuPage::clearApplyMessages() {}
} // namespace TaosSettings
