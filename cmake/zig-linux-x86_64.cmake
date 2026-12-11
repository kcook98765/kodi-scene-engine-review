# SPDX-License-Identifier: GPL-2.0-or-later
if(NOT IS_ABSOLUTE "$ENV{KSE_ZIG}" OR NOT EXISTS "$ENV{KSE_ZIG}")
  message(FATAL_ERROR "KSE_ZIG must identify an existing Zig executable by absolute path")
endif()
set(CMAKE_C_COMPILER "$ENV{KSE_ZIG}" cc -target x86_64-linux-gnu.2.34)
set(CMAKE_CXX_COMPILER "$ENV{KSE_ZIG}" c++ -target x86_64-linux-gnu.2.34)
if(DEFINED ENV{KSE_NINJA})
  set(CMAKE_MAKE_PROGRAM "$ENV{KSE_NINJA}" CACHE FILEPATH "Ninja for the Piers wrapper and its child build")
endif()
