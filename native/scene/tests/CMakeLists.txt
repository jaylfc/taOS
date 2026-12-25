# SPDX-License-Identifier: AGPL-3.0-or-later
# Run the picture tests on software OpenGL, for example under xvfb-run with LIBGL_ALWAYS_SOFTWARE=1.
set(repo ${CMAKE_CURRENT_SOURCE_DIR}/../../..)
find_package(Python3 REQUIRED COMPONENTS Interpreter)
set(testfeed ${CMAKE_CURRENT_BINARY_DIR}/testfeed.json)
add_custom_command(OUTPUT ${testfeed}
    COMMAND ${Python3_EXECUTABLE} -I ${CMAKE_CURRENT_SOURCE_DIR}/testfeed.py ${testfeed}
    DEPENDS testfeed.py VERBATIM)
add_custom_target(testfeed ALL DEPENDS ${testfeed})

add_executable(tst_core tst_core.cpp)
target_link_libraries(tst_core PRIVATE taosscene Qt6::Test)
target_compile_definitions(tst_core PRIVATE FIXTURES="${repo}/shared/scene/fixtures")
add_test(NAME tst_core COMMAND tst_core)

add_library(taosscene_offscreen STATIC offscreen.cpp offscreen.h)
target_link_libraries(taosscene_offscreen PUBLIC taosscene)

add_executable(tst_picture tst_picture.cpp)
target_link_libraries(tst_picture PRIVATE taosscene_offscreen Qt6::Test)
target_compile_definitions(tst_picture PRIVATE TESTFEED="${testfeed}")
add_test(NAME tst_picture COMMAND tst_picture)
set_tests_properties(tst_picture PROPERTIES TIMEOUT 900)

# Stills and films of the picture, for people to look at.
add_executable(taos-scene-shot shot.cpp)
target_link_libraries(taos-scene-shot PRIVATE taosscene_offscreen)

# What the saver's windows do with input. Under xvfb like the picture tests.
if(TAOS_SAVER)
    add_executable(tst_input tst_input.cpp)
    target_link_libraries(tst_input PRIVATE taossaver Qt6::Test)
    add_test(NAME tst_input COMMAND tst_input)
endif()
