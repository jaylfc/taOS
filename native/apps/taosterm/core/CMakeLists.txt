cmake_minimum_required(VERSION 3.21)
project(taosterm-core LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

find_package(PkgConfig REQUIRED)
pkg_check_modules(LIBVTERM REQUIRED vterm)

add_library(taosterm_core
    TermCore.cpp
    TermCore.h
)

target_include_directories(taosterm_core PUBLIC
    ${CMAKE_CURRENT_SOURCE_DIR}
    ${LIBVTERM_INCLUDE_DIRS}
)

target_link_libraries(taosterm_core PUBLIC
    ${LIBVTERM_LIBRARIES}
)

target_compile_options(taosterm_core PRIVATE
    -Wall -Wextra -Wpedantic -Werror
    -Wno-unused-parameter
)

set_target_properties(taosterm_core PROPERTIES
    POSITION_INDEPENDENT_CODE ON
    CXX_VISIBILITY_PRESET hidden
    VISIBILITY_INLINES_HIDDEN ON
)

install(TARGETS taosterm_core
    EXPORT taosterm-core-targets
    LIBRARY DESTINATION lib
    ARCHIVE DESTINATION lib
    RUNTIME DESTINATION bin
    INCLUDES DESTINATION include
)

install(FILES TermCore.h
    DESTINATION include/taosterm
)

install(EXPORT taosterm-core-targets
    FILE taosterm-core-config.cmake
    NAMESPACE taosterm::
    DESTINATION lib/cmake/taosterm
)

include(CTest)
enable_testing()

add_subdirectory(tests)