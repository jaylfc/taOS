# SPDX-License-Identifier: AGPL-3.0-or-later
find_package(Qt6 6.8 REQUIRED COMPONENTS Qml Quick QuickControls2)

set(TAOS_CLUSTER_QML qml/Main.qml qml/PaneLayout.qml qml/Overview.qml qml/Machines.qml
                     qml/MachineDetail.qml qml/MachineTile.qml qml/NotBuilt.qml qml/qmldir)
taos_add_native_app(
  APP_ID my.taos.cluster
  DISPLAY_NAME "Cluster"
  COMMENT "The home cluster: where machines, apps and groups live and how to move them"
  QML_MAIN qml/Main.qml
  QML_FILES ${TAOS_CLUSTER_QML}
  LIBS Qt6::Quick Qt6::QuickControls2 taos_cluster_engine)
taos_apps_use_common(taos-cluster)
# The same QML list, for the tests that load the app against a fake controller.
set(TAOS_CLUSTER_QML ${TAOS_CLUSTER_QML} PARENT_SCOPE)
add_subdirectory(tests)
