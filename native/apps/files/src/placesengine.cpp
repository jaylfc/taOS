#include "placesengine.h"
using namespace Qt::StringLiterals;
namespace Taos::FilesApp {
PlacesEngine::PlacesEngine(QObject *parent) : QObject(parent), m_rows({u"id"_s}, u"id"_s) {}
void PlacesEngine::setClient(Taos::Client *c) { m_client = c; }
void PlacesEngine::setActive(bool on) { m_active = on; }
void PlacesEngine::setRefreshMs(int ms) { m_timer.setInterval(ms); }
void PlacesEngine::refresh() {}
}
