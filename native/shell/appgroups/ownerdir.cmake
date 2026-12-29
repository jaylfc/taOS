# SPDX-License-Identifier: AGPL-3.0-or-later
# The confirmation directory. taos_appgroups_core links neither library. Each program links exactly one, after the core.
if(NOT TARGET taos_appgroups_ownerdir)
  add_library(taos_appgroups_ownerdir STATIC ${CMAKE_CURRENT_LIST_DIR}/src/ownerdir.cpp)
  target_include_directories(taos_appgroups_ownerdir PUBLIC ${CMAKE_CURRENT_LIST_DIR}/src)
  target_link_libraries(taos_appgroups_ownerdir PUBLIC Qt6::Core)
  set_target_properties(taos_appgroups_ownerdir PROPERTIES POSITION_INDEPENDENT_CODE ON)
endif()
if(NOT TARGET taos_appgroups_ownerdir_for_tests)
  add_library(taos_appgroups_ownerdir_for_tests STATIC ${CMAKE_CURRENT_LIST_DIR}/tests/ownerdir_for_tests.cpp)
  target_include_directories(taos_appgroups_ownerdir_for_tests PUBLIC ${CMAKE_CURRENT_LIST_DIR}/src)
  target_link_libraries(taos_appgroups_ownerdir_for_tests PUBLIC Qt6::Core)
  set_target_properties(taos_appgroups_ownerdir_for_tests PROPERTIES POSITION_INDEPENDENT_CODE ON)
endif()
