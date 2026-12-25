# SPDX-License-Identifier: AGPL-3.0-or-later
set(repo ${CMAKE_CURRENT_SOURCE_DIR}/../../..)
add_executable(tst_core tst_core.cpp)
target_link_libraries(tst_core PRIVATE taosscene Qt6::Test)
target_compile_definitions(tst_core PRIVATE FIXTURES="${repo}/shared/scene/fixtures")
add_test(NAME tst_core COMMAND tst_core)
