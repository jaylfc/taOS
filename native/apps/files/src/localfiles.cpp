#include "localfiles.h"
namespace Taos::FilesApp {
Listing scanFolder(const QString &) { return {Listing::Failed, {}}; }
QString nameProblem(const QString &) { return {}; }
bool newFolder(const QString &, const QString &, QString *) { return false; }
bool renameEntry(const QString &, const QString &, const QString &, QString *) { return false; }
bool copyEntry(const QString &, const QString &, const QString &, QString *) { return false; }
bool moveToBin(const QString &, QString *) { return false; }
}
