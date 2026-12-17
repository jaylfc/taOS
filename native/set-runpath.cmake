# SPDX-License-Identifier: AGPL-3.0-or-later
# Rewrite the RUNPATH of an ELF file:
#   cmake -DFILE=<elf> -DRPATH=<new runpath> [-DPATCHELF=<path>] [-DREQUIRE=1] -P set-runpath.cmake
# A file that is not an ELF file is left alone. A file with no RUNPATH/RPATH is reported (and an error with -DREQUIRE=1).
# file(RPATH_SET) can only rewrite a RUNPATH entry that is at least as long as the replacement; it aborts the script
# when the replacement is longer, so that case is detected up front by length and routed to patchelf --set-rpath,
# which writes any length (and converts a legacy RPATH to a RUNPATH). PATCHELF is taken from the -D option, else
# $PATH; when neither path can do the job the script fails, so a caller never gets a silently unchanged file.
if(NOT FILE OR NOT DEFINED RPATH)
  message(FATAL_ERROR "usage: cmake -DFILE=<elf> -DRPATH=<runpath> [-DPATCHELF=<path>] [-DREQUIRE=1] -P set-runpath.cmake")
endif()
file(READ "${FILE}" _magic LIMIT 4 HEX)
if(NOT _magic STREQUAL "7f454c46")
  return()   # a script, not an ELF file: nothing to rewrite
endif()
execute_process(COMMAND readelf -d "${FILE}" OUTPUT_VARIABLE _dyn ERROR_QUIET)
if(NOT _dyn MATCHES "(RUNPATH|RPATH)")
  # cmake can rewrite a RUNPATH, not add one. A library or plugin that needs one (REQUIRE) is an error, never skipped.
  if(REQUIRE)
    message(FATAL_ERROR "set-runpath: ${FILE} has no RUNPATH or RPATH to rewrite")
  endif()
  message(STATUS "set-runpath: ${FILE} has no RUNPATH: left as it is")
  return()
endif()
# The current RUNPATH entry (readelf prints it between brackets). file(RPATH_SET) refuses a replacement longer than
# this entry (it aborts the script, so it cannot be retried), so compare lengths up front.
string(REGEX MATCH "Library (runpath|rpath): \\[(.*)\\]" _rp "${_dyn}")
if(NOT _rp MATCHES "^Library (runpath|rpath): \\[(.*)\\]$")
  message(FATAL_ERROR "set-runpath: could not read the RUNPATH of ${FILE} from readelf output")
endif()
set(_cur "${CMAKE_MATCH_2}")
string(LENGTH "${RPATH}" _newlen)
string(LENGTH "${_cur}" _curlen)
if(${_newlen} LESS_EQUAL ${_curlen})
  # The entry is long enough: let cmake rewrite it (keeps the script's no-patchelf behaviour for the common case).
  file(RPATH_SET FILE "${FILE}" NEW_RPATH "${RPATH}")
  return()
endif()
# The replacement is longer than the entry: only patchelf can write it.
if(NOT PATCHELF)
  find_program(PATCHELF_EXECUTABLE NAMES patchelf)
  if(PATCHELF_EXECUTABLE)
    set(PATCHELF "${PATCHELF_EXECUTABLE}")
  endif()
endif()
if(NOT PATCHELF)
  message(FATAL_ERROR "set-runpath: the RUNPATH of ${FILE} must grow from ${_curlen} to ${_newlen} bytes, but no patchelf was found (set -DPATCHELF=<path> or install patchelf)")
endif()
execute_process(COMMAND "${PATCHELF}" --set-rpath "${RPATH}" "${FILE}"
                RESULT_VARIABLE _pe_rc ERROR_QUIET)
if(NOT _pe_rc EQUAL 0)
  message(FATAL_ERROR "set-runpath: patchelf --set-rpath failed on ${FILE} (exit ${_pe_rc})")
endif()