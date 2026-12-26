// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once

#include <QPixmap>
#include <QString>

namespace Thumb {

QPixmap thumbFor(const QString &filePath, int maxWidth = 128, int maxHeight = 128);

} // namespace Thumb