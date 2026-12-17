# SPDX-License-Identifier: AGPL-3.0-or-later
# Throwaway spike build for game-bakeoff E0-3.
# Standalone: cmake -S . -B build -G Ninja -DCMAKE_PREFIX_PATH=<qt6>
# Not part of any taOS build; built and run separately for the spike.
cmake_minimum_required(VERSION 3.21)
project(taos-spike-e0-3 LANGUAGES CXX)
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_AUTOMOC ON)
set(CMAKE_AUTORCC ON)
set(CMAKE_AUTOUIC ON)

find_package(Qt6 6.8 REQUIRED COMPONENTS Core Gui Quick WebEngine)

add_executable(spike-e0-3 main.cpp viewer.qml scene.qrc)
target_link_libraries(spike-e0-3 PRIVATE Qt6::Core Qt6::Gui Qt6::Quick Qt6::WebEngine)