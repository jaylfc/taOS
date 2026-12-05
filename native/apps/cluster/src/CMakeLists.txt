# SPDX-License-Identifier: AGPL-3.0-or-later
add_library(taos_cluster_engine OBJECT src/widthclass.cpp src/widthclass.h
                                     src/clusterengine.cpp src/clusterengine.h
                                     src/register.cpp)
target_include_directories(taos_cluster_engine PUBLIC ${CMAKE_CURRENT_SOURCE_DIR})
target_link_libraries(taos_cluster_engine PUBLIC taosqt Qt6::Core Qt6::Gui Qt6::Qml)
set_target_properties(taos_cluster_engine PROPERTIES POSITION_INDEPENDENT_CODE ON)
