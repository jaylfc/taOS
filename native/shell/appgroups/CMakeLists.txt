# SPDX-License-Identifier: AGPL-3.0-or-later
# The container apps engine: taos_appgroups_core (Qt Core only) and the CLI taos-appgroups.
# Standalone:   cmake -S native/shell/appgroups -B build -G Ninja -DCMAKE_PREFIX_PATH=<qt>
# From another project (the Store links the core): add_subdirectory(.../shell/appgroups appgroups).
cmake_minimum_required(VERSION 3.21)
if(CMAKE_SOURCE_DIR STREQUAL CMAKE_CURRENT_SOURCE_DIR)
  project(taos-appgroups VERSION 0.1.0 LANGUAGES CXX)
  set(CMAKE_CXX_STANDARD 17)
  set(CMAKE_CXX_STANDARD_REQUIRED ON)
  set(CMAKE_AUTOMOC ON)
  find_package(Qt6 6.8 REQUIRED COMPONENTS Core Test)
  enable_testing()
else()
  find_package(Qt6 6.8 REQUIRED COMPONENTS Core Test)
endif()

file(GLOB TAOS_APPGROUPS_CATALOG CONFIGURE_DEPENDS ${CMAKE_CURRENT_SOURCE_DIR}/catalog/*.json)
file(GLOB TAOS_APPGROUPS_ICONS CONFIGURE_DEPENDS ${CMAKE_CURRENT_SOURCE_DIR}/icons/*.svg)

add_library(taos_appgroups_core STATIC src/appgroups.cpp src/appgroups.h src/manifest.cpp src/manifest.h src/placement.cpp src/placement.h src/singlewindow.cpp src/singlewindow.h src/owner.cpp src/owner.h src/callbackbroker.cpp src/callbackbroker.h)
target_include_directories(taos_appgroups_core PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/src)
target_link_libraries(taos_appgroups_core PUBLIC Qt6::Core)
set_target_properties(taos_appgroups_core PROPERTIES POSITION_INDEPENDENT_CODE ON)

# Test-only core: allows TAOS_APPGROUPS_OWNER_DIR so the test suite can point the owner
# socket at a private directory. The production core (and the taos-appgroups binary) does
# not compile this in, so a caller cannot choose who vouches for consent.
add_library(taos_appgroups_core_test STATIC src/appgroups.cpp src/appgroups.h src/manifest.cpp src/manifest.h src/placement.cpp src/placement.h src/singlewindow.cpp src/singlewindow.h src/owner.cpp src/owner.h src/callbackbroker.cpp src/callbackbroker.h)
target_include_directories(taos_appgroups_core_test PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/src)
target_link_libraries(taos_appgroups_core_test PUBLIC Qt6::Core)
target_compile_definitions(taos_appgroups_core_test PUBLIC TAOS_APPGROUPS_TEST_OWNER_DIR)
set_target_properties(taos_appgroups_core_test PROPERTIES POSITION_INDEPENDENT_CODE ON)
# The bundled catalogue and the generic icons travel inside the binary (the object library keeps them linked
# into a static library consumer).
qt_add_resources(taos_appgroups_core "taos_appgroups_data" PREFIX "/appgroups/catalog" BASE ${CMAKE_CURRENT_SOURCE_DIR}/catalog FILES ${TAOS_APPGROUPS_CATALOG})
qt_add_resources(taos_appgroups_core "taos_appgroups_icons" PREFIX "/appgroups/icons" BASE ${CMAKE_CURRENT_SOURCE_DIR}/icons FILES ${TAOS_APPGROUPS_ICONS})
qt_add_resources(taos_appgroups_core_test "taos_appgroups_data_test" PREFIX "/appgroups/catalog" BASE ${CMAKE_CURRENT_SOURCE_DIR}/catalog FILES ${TAOS_APPGROUPS_CATALOG})
qt_add_resources(taos_appgroups_core_test "taos_appgroups_icons_test" PREFIX "/appgroups/icons" BASE ${CMAKE_CURRENT_SOURCE_DIR}/icons FILES ${TAOS_APPGROUPS_ICONS})

add_executable(taos-appgroups src/main.cpp)
target_link_libraries(taos-appgroups PRIVATE taos_appgroups_core)
install(TARGETS taos-appgroups RUNTIME DESTINATION bin)

# Test-only CLI: same code as taos-appgroups but linked against the test core so the
# test suite can point the owner socket at a private directory.
add_executable(taos-appgroups-test src/main.cpp)
target_link_libraries(taos-appgroups-test PRIVATE taos_appgroups_core_test)

add_executable(tst_appgroups tests/tst_appgroups.cpp)
target_link_libraries(tst_appgroups PRIVATE taos_appgroups_core_test Qt6::Test)
target_compile_definitions(tst_appgroups PRIVATE FAKE_INCUS="${CMAKE_CURRENT_SOURCE_DIR}/tests/fakeincus.sh"
                            APPGROUPS_CLI="$<TARGET_FILE:taos-appgroups-test>" CATALOG_DIR="${CMAKE_CURRENT_SOURCE_DIR}/catalog")
add_dependencies(tst_appgroups taos-appgroups-test)
add_test(NAME tst_appgroups COMMAND ${CMAKE_COMMAND} -E env QT_QPA_PLATFORM=offscreen $<TARGET_FILE:tst_appgroups>)
set_tests_properties(tst_appgroups PROPERTIES TIMEOUT 120)

# Production-security test: runs the test suite against the production taos-appgroups binary,
# verifying that TAOS_APPGROUPS_OWNER_DIR is ignored and the peer/directory validation
# in the production path correctly refuses a caller-chosen socket.
add_executable(tst_appgroups_production tests/tst_appgroups.cpp)
target_link_libraries(tst_appgroups_production PRIVATE taos_appgroups_core Qt6::Test)
target_compile_definitions(tst_appgroups_production PRIVATE FAKE_INCUS="${CMAKE_CURRENT_SOURCE_DIR}/tests/fakeincus.sh"
                            APPGROUPS_CLI="$<TARGET_FILE:taos-appgroups>" CATALOG_DIR="${CMAKE_CURRENT_SOURCE_DIR}/catalog")
add_dependencies(tst_appgroups_production taos-appgroups)
add_test(NAME tst_appgroups_production COMMAND ${CMAKE_COMMAND} -E env QT_QPA_PLATFORM=offscreen $<TARGET_FILE:tst_appgroups_production>)
set_tests_properties(tst_appgroups_production PROPERTIES TIMEOUT 120)

add_executable(tst_gpucompute tests/tst_gpucompute.cpp)
target_link_libraries(tst_gpucompute PRIVATE taos_appgroups_core_test Qt6::Test)
target_compile_definitions(tst_gpucompute PRIVATE FAKE_INCUS="${CMAKE_CURRENT_SOURCE_DIR}/tests/fakeincus.sh"
                            APPGROUPS_CLI="$<TARGET_FILE:taos-appgroups-test>" CATALOG_DIR="${CMAKE_CURRENT_SOURCE_DIR}/catalog")
add_dependencies(tst_gpucompute taos-appgroups-test)
add_test(NAME tst_gpucompute COMMAND ${CMAKE_COMMAND} -E env QT_QPA_PLATFORM=offscreen $<TARGET_FILE:tst_gpucompute>)
set_tests_properties(tst_gpucompute PROPERTIES TIMEOUT 120)
