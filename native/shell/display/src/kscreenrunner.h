// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QProcessEnvironment>
#include <memory>

#include "swayrunner.h"

// Talks to KWin's compositor via kscreen-doctor instead of swaymsg.
class KScreenRunner : public SwayRunner {
public:
    explicit KScreenRunner(QString program = QString(),
                           QProcessEnvironment env = QProcessEnvironment::systemEnvironment());
    Result run(const QStringList &args) override;
    QString program() const { return m_program; }

private:
    QString m_program;
    QProcessEnvironment m_env;
};

// The one runner for the current session: KScreen on KWin, swaymsg otherwise.
std::unique_ptr<SwayRunner> makeOutputsRunner();
