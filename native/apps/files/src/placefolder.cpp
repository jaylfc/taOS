#include "placefolder.h"
namespace Taos::FilesApp {
PlaceFolder::PlaceFolder(QObject *parent) : FilesEngine(parent) {}
void PlaceFolder::setClient(Taos::Client *c) { FilesEngine::setClient(c); }
QStringList PlaceFolder::capabilities(const QString &) { return {}; }
void PlaceFolder::setState(const QString &s, const QString &e) { FilesEngine::setState(s, e); }
void PlaceFolder::load() { FilesEngine::load(); }
void PlaceFolder::list() { FilesEngine::list(); }
void PlaceFolder::watch() { FilesEngine::watch(); }
void PlaceFolder::unwatch() { FilesEngine::unwatch(); }
void PlaceFolder::fetchStats() { FilesEngine::fetchStats(); }
bool PlaceFolder::newFolder(const QString &) { return false; }
bool PlaceFolder::rename(const QString &, const QString &) { return false; }
bool PlaceFolder::copy(const QString &, const QString &, const QString &) { return false; }
bool PlaceFolder::moveToBin(const QString &) { return false; }
}
