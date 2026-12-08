# SPDX-License-Identifier: AGPL-3.0-or-later
# taos-idle-watch: who is keeping the screen awake. The model is a static library so
# the tests link the very same code the daemon and the CLI run. Standalone:
#   cmake -S native/shell/idlewatch -B build -G Ninja -DCMAKE_PREFIX_PATH=<qt>
# From the shell tree: add_subdirectory(idlewatch) (parent provides Qt6).
cmake_minimum_required(VERSION 3.21)
if(CMAKE_SOURCE_DIR STREQUAL CMAKE_CURRENT_SOURCE_DIR)
  project(taos-idlewatch VERSION 0.1.0 LANGUAGES CXX)
  set(CMAKE_CXX_STANDARD 17)
  set(CMAKE_CXX_STANDARD_REQUIRED ON)
  set(CMAKE_AUTOMOC ON)
  find_package(Qt6 6.8 REQUIRED COMPONENTS Core DBus Test)
  enable_testing()
else()
  find_package(Qt6 6.8 REQUIRED COMPONENTS Core DBus Test)
endif()

add_library(taosidlewatch_core STATIC
    src/blockers.cpp src/blockers.h
    src/logindsource.cpp src/logindsource.h
    src/idlestate.cpp src/idlestate.h
    src/service.cpp src/service.h)
target_include_directories(taosidlewatch_core PUBLIC src)
target_link_libraries(taosidlewatch_core PUBLIC Qt6::Core Qt6::DBus)
target_compile_definitions(taosidlewatch_core PUBLIC TAOS_IDLEWATCH_VERSION="${PROJECT_VERSION}")

# The ext-idle-notify-v1 protocol client (idlestate.cpp). Generated at build time
# from the system wayland-protocols XML; the daemon links libwayland-client. When
# the host lacks wayland-scanner or the protocol XML, idlestate.cpp is skipped and
# the idle state stays Unknown (the blocker list is the only signal) - disclosed.
find_program(WAYLAND_SCANNER wayland-scanner)
set(IDLE_NOTIFY_XML "/usr/share/wayland-protocols/staging/ext-idle-notify/ext-idle-notify-v1.xml")
if(WAYLAND_SCANNER AND EXISTS "${IDLE_NOTIFY_XML}")
  set(_idle_gen "${CMAKE_CURRENT_BINARY_DIR}/generated")
  file(MAKE_DIRECTORY "${_idle_gen}")
  add_custom_command(OUTPUT "${_idle_gen}/ext-idle-notify-v1-client-header.h"
    COMMAND ${WAYLAND_SCANNER} client-header "${IDLE_NOTIFY_XML}" "${_idle_gen}/ext-idle-notify-v1-client-header.h"
    DEPENDS "${IDLE_NOTIFY_XML}" VERBATIM)
  target_sources(taosidlewatch_core PRIVATE "${_idle_gen}/ext-idle-notify-v1-client-header.h")
  target_include_directories(taosidlewatch_core PRIVATE "${_idle_gen}")
  target_link_libraries(taosidlewatch_core PUBLIC wayland-client)
else()
  message(WARNING "taos-idlewatch: wayland-scanner or ext-idle-notify XML not found; idle state stays Unknown")
endif()

# The daemon binary: `taos-idle-watch status --json` + the session service.
qt_add_executable(taos-idle-watch src/main.cpp)
target_link_libraries(taos-idle-watch PRIVATE taosidlewatch_core)
install(TARGETS taos-idle-watch RUNTIME DESTINATION bin)

# The card's ctest selector: `ctest --test-dir build -R idle-blockers`.
qt_add_executable(idle-blockers tests/test_idle_blockers.cpp)
target_link_libraries(idle-blockers PRIVATE taosidlewatch_core Qt6::Test)
add_test(NAME idle-blockers COMMAND idle-blockers)
set_tests_properties(idle-blockers PROPERTIES
    ENVIRONMENT "QT_QPA_PLATFORM=offscreen;LC_ALL=C"
    TIMEOUT 120)

# The logind inhibitor parser, pinned to the real systemd-inhibit/logind shapes.
# Named under the card's `idle-blockers` selector so `-R idle-blockers` runs both.
qt_add_executable(idle-blockers-logind tests/test_logind_parser.cpp)
target_link_libraries(idle-blockers-logind PRIVATE taosidlewatch_core Qt6::Test)
add_test(NAME idle-blockers-logind COMMAND idle-blockers-logind)
set_tests_properties(idle-blockers-logind PROPERTIES
    ENVIRONMENT "QT_QPA_PLATFORM=offscreen;LC_ALL=C"
    TIMEOUT 120)

# The D-Bus service + the card's test contract on a private bus.
qt_add_executable(idle-blockers-service tests/test_service.cpp)
target_link_libraries(idle-blockers-service PRIVATE taosidlewatch_core Qt6::Test)
add_test(NAME idle-blockers-service COMMAND idle-blockers-service)
set_tests_properties(idle-blockers-service PROPERTIES
    ENVIRONMENT "QT_QPA_PLATFORM=offscreen;LC_ALL=C"
    TIMEOUT 120)
