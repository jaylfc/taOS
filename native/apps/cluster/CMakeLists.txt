# SPDX-License-Identifier: AGPL-3.0-or-later
find_package(Qt6 6.8 REQUIRED COMPONENTS Qml Quick QuickControls2)

# The engine as an OBJECT library: linked straight into the app and the tests
# so its QML registration is not dropped.
add_library(taos_cluster_engine OBJECT
  src/clusterdevices.cpp src/clusterdevices.h
  src/clustermachines.cpp src/clustermachines.h)
target_include_directories(taos_cluster_engine PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/src)
target_link_libraries(taos_cluster_engine PUBLIC taosqt Qt6::Core Qt6::Gui Qt6::Qml)
set_target_properties(taos_cluster_engine PROPERTIES POSITION_INDEPENDENT_CODE ON)

set(TAOS_CLUSTER_QML Main.qml DeviceList.qml DeviceDetail.qml MachineList.qml MachineDetail.qml HardwareCard.qml AddWorkerSheet.qml qmldir)
taos_add_native_app(
  APP_ID my.taos.cluster
  DISPLAY_NAME "Cluster"
  COMMENT "Paired devices, and what each one may do"
  QML_MAIN Main.qml
  QML_FILES DeviceList.qml DeviceDetail.qml MachineList.qml MachineDetail.qml HardwareCard.qml AddWorkerSheet.qml qmldir
  LIBS Qt6::Quick Qt6::QuickControls2 taos_cluster_engine)
taos_apps_use_common(taos-cluster)
set(TAOS_CLUSTER_QML ${TAOS_CLUSTER_QML} PARENT_SCOPE)
add_subdirectory(tests)
