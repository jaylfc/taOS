// SPDX-License-Identifier: AGPL-3.0-or-later
// Sleep, restart, shut down, lock and sign out. Every step is asynchronous: nothing here blocks the bar, the
// menu closes only on done(), and a failure says in plain words what did not work.
#include "systemmenu.h"

#include <QTimer>
#include <memory>

namespace {
constexpr int kCanTimeoutMs = 5000;
constexpr int kPowerTimeoutMs = 90000;  // polkit may be asking the person for a password
}

void SystemMenu::askCan(const QString &method, Can SystemMenu::*field) {
    if (!m_deps.login1Call) return;
    m_deps.login1Call(method, {}, kCanTimeoutMs, [this, field](const Login1Reply &r) {
        Can next = this->*field;
        if (!r.reachable)
            next = Can::NoLogin1;
        else if (r.ok)  // "challenge" asks for a password; "no" and "na" mean the row is not offered
            next = r.value == QLatin1String("yes") || r.value == QLatin1String("challenge") ? Can::Yes : Can::No;
        if (next == this->*field) return;
        this->*field = next;
        emit changed();
    });
}

void SystemMenu::power(const QString &method, const QString &verb, const QString &what) {
    if (m_busy || !m_deps.login1Call) return;
    m_busy = true;
    clearError();
    m_deps.login1Call(method, {true}, kPowerTimeoutMs, [this, verb, what](const Login1Reply &r) {
        if (r.ok) {
            m_busy = false;
            emit done();
        } else if (r.reachable) {
            // login1 has the request or has said no: asking systemctl as well could run it twice.
            const bool late = r.error.endsWith(QLatin1String(".NoReply")) || r.error.endsWith(QLatin1String(".Timeout"))
                              || r.error.endsWith(QLatin1String(".TimedOut"));
            fail(late ? tr("Could not %1. The system did not answer.").arg(what)
                      : tr("Could not %1. The system refused.").arg(what));
        } else if (m_hasSystemctl && m_deps.runCommand) {
            m_deps.runCommand(QStringLiteral("systemctl"), {verb}, [this, what](int code, const QByteArray &) {
                if (code != 0) {
                    fail(tr("Could not %1.").arg(what));
                    return;
                }
                m_busy = false;
                emit done();
            });
        } else {
            fail(tr("Could not %1.").arg(what));
        }
    });
}

void SystemMenu::sleep() {
    if (canSleep()) power(QStringLiteral("Suspend"), QStringLiteral("suspend"), tr("put the computer to sleep"));
}

void SystemMenu::lockScreen() {
    if (!canLock() || m_busy) return;
    m_busy = true;
    clearError();
    lockFallback(0);
}

// Screen saver, then swaylock, then logind: the next one only when the one before did not work.
void SystemMenu::lockFallback(int step) {
    const auto next = [this, step](bool ok) {
        if (!ok) {
            lockFallback(step + 1);
            return;
        }
        m_busy = false;
        emit done();
    };
    const auto command = [this, next](const QString &program, const QString &arg) {
        m_deps.runCommand(program, {arg}, [next](int code, const QByteArray &) { next(code == 0); });
    };
    switch (step) {
    case 0:
        if (m_screenSaver && m_deps.sessionCall) {
            const QString name = QStringLiteral("org.freedesktop.ScreenSaver");
            return m_deps.sessionCall(name, QStringLiteral("/org/freedesktop/ScreenSaver"), name,
                                      QStringLiteral("Lock"), next);
        }
        break;
    case 1:
        if (m_hasSwaylock && m_deps.runCommand) return command(QStringLiteral("swaylock"), QStringLiteral("-f"));
        break;
    case 2:
        if (m_hasLoginctl && m_deps.runCommand)
            return command(QStringLiteral("loginctl"), QStringLiteral("lock-session"));
        break;
    default:
        return fail(tr("Could not lock the screen."));
    }
    lockFallback(step + 1);
}

void SystemMenu::signOut() {
    m_busy = true;
    if (!has("taos-session") || !m_deps.runCommand) {
        endSession(0);
        return;
    }
    // taos-session holds the taOS account sign-in (not this desktop session). Its answer does not change the rest,
    // and a controller that does not answer must not hold the desktop: go on after a few seconds, once.
    const auto gone = std::make_shared<bool>(false);
    const auto goOn = [this, gone] {
        if (*gone) return;
        *gone = true;
        endSession(0);
    };
    QTimer::singleShot(m_deps.accountWaitMs, this, goOn);
    m_deps.runCommand(QStringLiteral("taos-session"), {QStringLiteral("logout")},
                      [goOn](int, const QByteArray &) { goOn(); });
}

// Our own session script first, then KDE, logind and sway: each only when the one before did not work.
void SystemMenu::endSession(int step) {
    const auto next = [this, step](bool ok) {
        if (!ok) {
            endSession(step + 1);
            return;
        }
        m_busy = false;
        emit done();
    };
    const auto command = [this, next](const QString &program, const QStringList &args) {
        m_deps.runCommand(program, args, [next](int code, const QByteArray &) { next(code == 0); });
    };
    switch (step) {
    case 0:
        if (m_hasKWinSession && m_deps.runCommand)
            return command(QStringLiteral("taos-kwin-session"), {QStringLiteral("logout")});
        break;
    case 1:
        if (m_kdeShutdown && m_deps.sessionCall) {
            const QString name = QStringLiteral("org.kde.Shutdown");
            return m_deps.sessionCall(name, QStringLiteral("/Shutdown"), name, QStringLiteral("logout"), next);
        }
        break;
    case 2:
        if (m_hasLoginctl && !m_deps.sessionId.isEmpty() && m_deps.runCommand)
            return command(QStringLiteral("loginctl"), {QStringLiteral("terminate-session"), m_deps.sessionId});
        break;
    case 3:
        if (m_hasSwaymsg && m_deps.hasSwaySocket && m_deps.runCommand)
            return command(QStringLiteral("swaymsg"), {QStringLiteral("exit")});
        break;
    default:
        return fail(tr("Could not sign out."));
    }
    endSession(step + 1);
}

void SystemMenu::requestConfirm(const QString &action) {
    if (action != QLatin1String("restart") && action != QLatin1String("shutdown")
        && action != QLatin1String("signout"))
        return;
    m_errorText.clear();
    m_armedAction = action;
    emit changed();
}

void SystemMenu::cancelConfirm() {
    if (m_armedAction.isEmpty()) return;
    m_armedAction.clear();
    emit changed();
}

void SystemMenu::confirmAction(const QString &action) {
    if (action.isEmpty() || m_armedAction != action || m_busy) return;
    m_armedAction.clear();
    if (action == QLatin1String("restart") && canRestart())
        power(QStringLiteral("Reboot"), QStringLiteral("reboot"), tr("restart the computer"));
    else if (action == QLatin1String("shutdown") && canShutdown())
        power(QStringLiteral("PowerOff"), QStringLiteral("poweroff"), tr("shut down the computer"));
    else if (action == QLatin1String("signout") && canSignOut())
        signOut();
    else
        fail(tr("That is not possible on this computer."));
    emit changed();
}
