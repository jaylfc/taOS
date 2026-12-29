# SPDX-License-Identifier: AGPL-3.0-or-later
# taos-piece-host: the process a supervisor holds for a desktop piece that is a script (see README.md).
# Its tests are native/update/tests/test_piece_host.py: they build this one file with the C compiler alone.
add_executable(taos-piece-host taos-piece-host.c)
target_compile_options(taos-piece-host PRIVATE -Wall -Wextra)
set_target_properties(taos-piece-host PROPERTIES C_STANDARD 11)
install(TARGETS taos-piece-host RUNTIME DESTINATION bin)
