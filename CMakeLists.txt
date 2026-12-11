# SPDX-License-Identifier: GPL-2.0-or-later
cmake_minimum_required(VERSION 3.20)
project(game.kodiscene LANGUAGES CXX)

find_package(Kodi REQUIRED CONFIG)
if(NOT CMAKE_SYSTEM_NAME STREQUAL "Linux" OR NOT APP_VERSION_MAJOR STREQUAL "22")
  message(FATAL_ERROR "This source build requires the Linux Kodi 22 Piers SDK")
endif()

set(KSE_SOURCES native/game.cpp native/renderer.cpp native/scene.cpp native/session.cpp)
set(KSE_HEADERS native/renderer.hpp native/scene.hpp native/session.hpp)
set(BUILD_SHARED_LIBS ON)
build_addon(${PROJECT_NAME} KSE "")

set(manual_metadata "${PROJECT_SOURCE_DIR}/addon/game.kodiscene")
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${manual_metadata}/addon.xml")
file(STRINGS "${manual_metadata}/addon.xml" manual_addon REGEX "^<addon ")
string(REGEX MATCH " version=\"([0-9.]+)\"" manual_version "${manual_addon}")
if(NOT CMAKE_MATCH_1 STREQUAL KSE_VERSION)
  message(FATAL_ERROR "Keep the Piers template version aligned with the private native manifest")
endif()

target_include_directories(${PROJECT_NAME} SYSTEM PRIVATE "${KODI_INCLUDE_DIR}/.." third_party)
target_compile_features(${PROJECT_NAME} PRIVATE cxx_std_20)
target_compile_options(${PROJECT_NAME} PRIVATE -fstack-protector-strong
  "-ffile-prefix-map=${PROJECT_SOURCE_DIR}=/usr/src/kodi-scene-engine"
  "-ffile-prefix-map=${KODI_INCLUDE_DIR}=/usr/include/kodi")
set(exports "${PROJECT_SOURCE_DIR}/native/exports.map")
set_target_properties(${PROJECT_NAME} PROPERTIES CXX_VISIBILITY_PRESET hidden LINK_DEPENDS "${exports}")
target_link_options(${PROJECT_NAME} PRIVATE "-Wl,-z,defs,-z,now,-z,relro,-z,noexecstack,--strip-debug,--version-script=${exports}")

# AddonHelpers expects the template under game.kodiscene. Install data from the
# existing package roots so that the source and private lanes share the art.
if(PACKAGE_ZIP OR PACKAGE_TGZ)
  set(metadata_destination "${PROJECT_NAME}")
  set(metadata_component COMPONENT "${PROJECT_NAME}-${KSE_VERSION}-${PLATFORM_TAG}")
else()
  set(metadata_destination "${CMAKE_INSTALL_DATADIR}/addons/${PROJECT_NAME}")
endif()
install(FILES "${manual_metadata}/icon.png" "${manual_metadata}/fanart.jpg"
  LICENSE.txt ASSETS.md DEPENDENCIES.md DESTINATION "${metadata_destination}" ${metadata_component})
install(DIRECTORY licenses/ DESTINATION "${metadata_destination}/licenses" ${metadata_component})
include(CPack)
