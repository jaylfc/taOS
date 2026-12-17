# SPDX-License-Identifier: AGPL-3.0-or-later
# taosplugins_core: manifests, the registry, the supervisor and the faces' client. Included by the shell, the
# Store's core and Settings, so each build has exactly one copy whichever adds it first.
if(NOT TARGET taosplugins_core)
  find_package(Qt6 6.8 REQUIRED COMPONENTS Core DBus)
  set(_TP ${CMAKE_CURRENT_LIST_DIR}/src)
  add_library(taosplugins_core STATIC
      ${_TP}/pluginmanifest.cpp ${_TP}/pluginmanifest.h
      ${_TP}/pluginregistry.cpp ${_TP}/pluginregistry.h
      ${_TP}/pluginsupervisor.cpp ${_TP}/pluginsupervisor.h
      ${_TP}/pluginfaces.cpp ${_TP}/pluginfaces.h)
  target_include_directories(taosplugins_core PUBLIC ${_TP})
  target_link_libraries(taosplugins_core PUBLIC Qt6::Core Qt6::DBus)
  set_target_properties(taosplugins_core PROPERTIES POSITION_INDEPENDENT_CODE ON AUTOMOC ON)
endif()
