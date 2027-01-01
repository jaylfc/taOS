# SPDX-License-Identifier: AGPL-3.0-or-later
# What the agents panel stands on: the SAME client and the SAME engine as the native Agents app (native/qt/taosqt,
# native/apps/agents), built into the dock as a static library so that an install needs no extra shared library.
set(TAOS_DOCK_NATIVE_DIR ${CMAKE_CURRENT_LIST_DIR}/../..)
list(APPEND CMAKE_MODULE_PATH ${TAOS_DOCK_NATIVE_DIR}/qt/cmake)
include(TaosClientFfi)
set(_qt ${TAOS_DOCK_NATIVE_DIR}/qt/taosqt)
add_library(taosdock_agents STATIC
    ${_qt}/error.cpp ${_qt}/client.cpp ${_qt}/eventstream.cpp ${_qt}/session.cpp ${_qt}/desktopsession.cpp
    ${_qt}/jsonmodel.cpp ${_qt}/livequery.cpp ${_qt}/machines.cpp
    ${_qt}/client.h ${_qt}/eventstream.h ${_qt}/session.h ${_qt}/desktopsession.h ${_qt}/jsonmodel.h ${_qt}/livequery.h
    ${_qt}/machines.h ${_qt}/error.h
    ${TAOS_DOCK_NATIVE_DIR}/apps/agents/src/agentdirectory.cpp ${TAOS_DOCK_NATIVE_DIR}/apps/agents/src/agentdirectory.h
    ${TAOS_DOCK_NATIVE_DIR}/apps/agents/src/agentview.cpp
    ${TAOS_DOCK_NATIVE_DIR}/apps/agents/src/agentlayout.cpp
    ${TAOS_DOCK_NATIVE_DIR}/apps/agents/src/agentlistmodel.cpp ${TAOS_DOCK_NATIVE_DIR}/apps/agents/src/agentlistmodel.h)
target_include_directories(taosdock_agents PUBLIC ${TAOS_DOCK_NATIVE_DIR}/qt ${TAOS_DOCK_NATIVE_DIR}/apps/agents/src)
target_compile_definitions(taosdock_agents PUBLIC TAOSQT_BUILD)
target_link_libraries(taosdock_agents PUBLIC Qt6::Core Qt6::Gui Qt6::Network Qt6::Qml taos_client_ffi)
