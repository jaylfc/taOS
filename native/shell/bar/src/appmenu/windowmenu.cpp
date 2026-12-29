// SPDX-License-Identifier: AGPL-3.0-or-later
#include "windowmenu.h"

#include "appinfo.h"
#include "menurows.h"

namespace {
constexpr int kMaxChoices = 16;
constexpr int kMaxChoiceChars = 64;
const QLatin1String kDesktop("win.desktop:");
const QLatin1String kScreen("win.screen:");

QVariantMap row(const QString &id, const QString &text, bool enabled, const QString &reason) {
    return {{QStringLiteral("id"), id}, {QStringLiteral("text"), text}, {QStringLiteral("enabled"), enabled},
            {QStringLiteral("reason"), enabled ? QString() : reason}};
}

QVariantMap choice(const QString &id, const QString &text, bool on) {
    QVariantMap r = row(id, appinfo::plain(text, kMaxChoiceChars), true, {});
    r.insert(QStringLiteral("check"), QStringLiteral("radio"));
    r.insert(QStringLiteral("checked"), on);
    return r;
}

// A submenu of places to move to, or one greyed row saying why there is none.
QVariantMap places(const QString &id, const QString &text, const QVariantList &choices, bool allowed,
                   const QString &notAllowed, const QString &only) {
    const bool usable = allowed && choices.size() > 1;
    QVariantMap r = row(id, text, usable, allowed ? only : notAllowed);
    if (usable) {
        r.insert(QStringLiteral("submenu"), true);
        r.insert(QStringLiteral("rows"), choices);
    }
    return r;
}
}  // namespace

QVariantList WindowMenu::rows(const WindowState &w, const QList<TrackedDesktop> &desktops,
                              const QList<ScreenChoice> &screens, const QString &screen) {
    QVariantMap full = row(QStringLiteral("win.maximise"), tr("Full Size"), w.maximisable,
                           tr("Its size is fixed"));
    full.insert(QStringLiteral("check"), QStringLiteral("checkmark"));
    full.insert(QStringLiteral("checked"), w.maximised);

    QVariantList spaces, outputs;
    for (const TrackedDesktop &d : desktops.mid(0, kMaxChoices))
        spaces << choice(kDesktop + d.id, d.name, w.desktops.contains(d.id));
    for (const ScreenChoice &s : screens.mid(0, kMaxChoices))
        outputs << choice(kScreen + s.name, s.label.isEmpty() ? s.name : s.label, s.name == screen);

    return {row(QStringLiteral("win.minimise"), tr("Minimise"), w.minimisable,
                tr("It cannot be minimised")),
            full,
            places(QStringLiteral("win.desktops"), tr("Move to Desktop"), spaces, w.desktopChangeable,
                   tr("It cannot change desktops"), tr("There is only one desktop")),
            places(QStringLiteral("win.screens"), tr("Move to Screen"), outputs, w.movable,
                   tr("It cannot be moved"), tr("There is only one screen")),
            QVariantMap{{QStringLiteral("separator"), true}},
            row(QStringLiteral("win.close"), tr("Close Window"), w.closeable, tr("It cannot be closed"))};
}

bool WindowMenu::press(WindowActions &actions, const QString &uuid, const QVariantList &rows, const QString &id) {
    if (!menurows::pressable(rows, id)) return false;
    if (id == QLatin1String("win.close")) return actions.close(uuid);
    if (id == QLatin1String("win.minimise")) return actions.minimise(uuid);
    if (id == QLatin1String("win.maximise")) {
        const auto now = actions.state(uuid);
        return now && actions.setMaximised(uuid, !now->maximised);
    }
    if (id.startsWith(kDesktop)) return actions.moveToDesktop(uuid, id.mid(kDesktop.size()));
    if (id.startsWith(kScreen)) return actions.moveToScreen(uuid, id.mid(kScreen.size()));
    return false;
}
