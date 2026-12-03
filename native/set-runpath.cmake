# SPDX-License-Identifier: AGPL-3.0-or-later
# Rewrite the RUNPATH of an ELF file (no patchelf needed; cmake is already a build tool):
#   cmake -DFILE=<elf> -DRPATH=<new runpath> -P set-runpath.cmake
# A file that is not an ELF file is left alone. A file with no RUNPATH/RPATH is reported (and an error with -DREQUIRE=1).
# Limit of file(RPATH_SET): the new RUNPATH must not be longer than the one in the file (build trees link absolute paths,
# which are always longer than the relative ones written here).
if(NOT FILE OR NOT DEFINED RPATH)
  message(FATAL_ERROR "usage: cmake -DFILE=<elf> -DRPATH=<runpath> -P set-runpath.cmake")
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
file(RPATH_SET FILE "${FILE}" NEW_RPATH "${RPATH}")
