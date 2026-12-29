// SPDX-License-Identifier: AGPL-3.0-or-later
// A native app whose QML is the file named first: the whole main() of an app (Taos::runQmlApp), for test_resize_kwin.py.
#include "taosqt/qmlapp.h"

#include <QFileInfo>

int main(int argc, char *argv[])
{
    if (argc < 2)
        return 2;
    Taos::AppInfo info;
    info.appId = QStringLiteral("my.taos.resizeprobe");
    info.displayName = QStringLiteral("Resize probe");
    return Taos::runQmlApp(argc, argv, info, QUrl::fromLocalFile(QFileInfo(QString::fromLocal8Bit(argv[1])).absoluteFilePath()));
}
