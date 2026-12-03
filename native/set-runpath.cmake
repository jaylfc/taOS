# SPDX-License-Identifier: AGPL-3.0-or-later
# Rewrite the RUNPATH of an ELF file (no patchelf needed; cmake is already a build tool):
#   cmake -DFILE=<elf> -DRPATH=<new runpath> -P set-runpath.cmake
# A file that is not an ELF file, or has no RUNPATH/RPATH at all is left alone (nothing points anywhere).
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
  return()
endif()
file(RPATH_SET FILE "${FILE}" NEW_RPATH "${RPATH}")
