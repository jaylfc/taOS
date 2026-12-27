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

# The feed the screensaver merges from the hub's answers: a pure piece, no socket, no hub.
if(TAOS_SAVER)
    add_executable(tst_saverfeed tst_saverfeed.cpp)
    target_link_libraries(tst_saverfeed PRIVATE taossaver Qt6::Test)
    add_test(NAME tst_saverfeed COMMAND tst_saverfeed)

    add_executable(tst_poweroled tst_poweroled.cpp)
    target_link_libraries(tst_poweroled PRIVATE taossaver Qt6::Test)
    add_test(NAME tst_poweroled COMMAND tst_poweroled)

    add_executable(tst_readings tst_readings.cpp)
    target_link_libraries(tst_readings PRIVATE taossaver Qt6::Test)
    add_test(NAME tst_readings COMMAND tst_readings)

    # The screensaver's way in, end to end against a fake socket and a fake hub on 127.0.0.1.
    add_executable(tst_saveraccess tst_saveraccess.cpp)
    target_link_libraries(tst_saveraccess PRIVATE taossaver Qt6::Test Qt6::Network)
    add_test(NAME tst_saveraccess COMMAND tst_saveraccess)
endif()

add_library(taosscene_offscreen STATIC offscreen.cpp offscreen.h)
target_link_libraries(taosscene_offscreen PUBLIC taosscene)

add_executable(tst_picture tst_picture.cpp)
target_link_libraries(tst_picture PRIVATE taosscene_offscreen Qt6::Test)
target_compile_definitions(tst_picture PRIVATE TESTFEED="${testfeed}" FIXTURES="${repo}/shared/scene/fixtures")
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

    # The picture the program gives of itself.
    add_executable(tst_still tst_still.cpp)
    target_link_libraries(tst_still PRIVATE taossaver Qt6::Test Qt6::Network)
    add_test(NAME tst_still COMMAND tst_still)
endif()
