// SPDX-License-Identifier: AGPL-3.0-or-later
// The gallery of the shared parts, for pictures. Not installed. `--view=scene|detail|states|empty|offline|long`;
// the usual TAOS_THEME_VARIANT, TAOS_PHONE_CHROME and TAOS_SCREENSHOT[_SIZE] apply.
#include <QUrl>

#include "taosqt/qmlapp.h"

int main(int argc, char *argv[])
{
    const Taos::AppInfo info{QStringLiteral("my.taos.look-gallery"), QStringLiteral("Parts of the look"), QStringLiteral("0.1")};
    return Taos::runQmlApp(argc, argv, info, QUrl(QStringLiteral("qrc:/look/Gallery.qml")));
}
