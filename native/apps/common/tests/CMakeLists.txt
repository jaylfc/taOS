# SPDX-License-Identifier: AGPL-3.0-or-later
# The shared parts of the look: their tests and a gallery that shows every part in every state. Nothing here is
# installed. Included from apps/tests, whose taos_apps_test() makes the test programs.
set(LOOK_DIR ${CMAKE_CURRENT_LIST_DIR})
taos_apps_test(tst_look_parts ${LOOK_DIR}/tst_look_parts.cpp)
target_include_directories(tst_look_parts PRIVATE ${CMAKE_CURRENT_SOURCE_DIR})
target_compile_definitions(tst_look_parts PRIVATE KIT_DIR="${TAOS_APPS_QML_DIR}")

add_executable(taos-look-gallery ${LOOK_DIR}/gallery_main.cpp)
target_link_libraries(taos-look-gallery PRIVATE taosqt)
taos_apps_use_common(taos-look-gallery)
qt_add_resources(taos-look-gallery look_gallery PREFIX "/look" BASE ${LOOK_DIR}
  FILES ${LOOK_DIR}/Gallery.qml ${LOOK_DIR}/Scene.qml ${LOOK_DIR}/Detail.qml ${LOOK_DIR}/States.qml)
