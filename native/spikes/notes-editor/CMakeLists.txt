# SPDX-License-Identifier: AGPL-3.0-or-later
# Notes editor spike: two throwaway designs to measure latency, memory, selection, IME, a11y
cmake_minimum_required(VERSION 3.21)
project(notes-editor-spike VERSION 0.1.0 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_AUTOMOC ON)
set(CMAKE_AUTOUIC ON)
set(CMAKE_AUTORCC ON)

find_package(Qt6 6.8 REQUIRED COMPONENTS Core Gui Widgets)

add_compile_definitions(QT_DISABLE_DEPRECATED_BEFORE=0x060800 QT_NO_CAST_FROM_ASCII
                        QT_NO_CAST_TO_ASCII QT_NO_URL_CAST_FROM_STRING)

# Design 1: Plain-text TextEdit with C++ highlighter
add_executable(notes-spike-design1
    design1/main.cpp
    design1/markdownhighlighter.cpp
    design1/markdownhighlighter.h
)
target_link_libraries(notes-spike-design1 PRIVATE Qt6::Core Qt6::Gui Qt6::Widgets)

# Design 2: List of blocks with rendered markdown
add_executable(notes-spike-design2
    design2/main.cpp
    design2/blockmodel.cpp
    design2/blockmodel.h
    design2/blockdelegate.cpp
    design2/blockdelegate.h
)
target_link_libraries(notes-spike-design2 PRIVATE Qt6::Core Qt6::Gui Qt6::Widgets)

# Test note generator
add_executable(notes-spike-generate-note
    generate_note.cpp
)
target_link_libraries(notes-spike-generate-note PRIVATE Qt6::Core)
