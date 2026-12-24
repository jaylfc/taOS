# SPDX-License-Identifier: AGPL-3.0-or-later
# The touch test is one program run as two ctest entries. Fails unless the functions the entries name are exactly the
# program's own, each once: cmake -DPROGRAM=<tst> "-DNAMES=a;b;c" -P check_split.cmake
execute_process(COMMAND ${CMAKE_COMMAND} -E env QT_QPA_PLATFORM=offscreen ${PROGRAM} -functions
                OUTPUT_VARIABLE out ERROR_VARIABLE err RESULT_VARIABLE rc)
if(NOT rc EQUAL 0)
  message(FATAL_ERROR "${PROGRAM} -functions: ${rc} ${err}")
endif()
string(REGEX MATCHALL "[A-Za-z_0-9]+\\(\\)" has "${out}")
list(TRANSFORM has REPLACE "\\(\\)" "")
set(named ${NAMES})
list(LENGTH named count)
set(once ${named})
list(REMOVE_DUPLICATES once)
list(LENGTH once distinct)
list(SORT has)
list(SORT named)
if(NOT count EQUAL distinct OR NOT "${has}" STREQUAL "${named}")
  message(FATAL_ERROR "the two entries do not run every function exactly once\n  program: ${has}\n  entries: ${named}")
endif()
list(LENGTH has n)
message(STATUS "${n} functions, each in exactly one entry")
