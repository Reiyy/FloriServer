cmake_minimum_required(VERSION 3.22.1)
project(rotaenotime LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

if(${ANDROID_ABI} STREQUAL "arm64-v8a")
    set(ROTAENO_LINK_FLAGS "-Wl,-z,max-page-size=16384")
else()
    set(ROTAENO_LINK_FLAGS "")
endif()

find_library(LOG_LIB log)

add_library(rotaenotime SHARED
    time_hook.cpp
)

target_compile_options(rotaenotime PRIVATE
    -Os
    -Wall
    -Wextra
    -Wno-unused-parameter
    -fno-exceptions
    -fno-rtti
    -ffunction-sections
    -fdata-sections
    -fvisibility=hidden
)

target_link_options(rotaenotime PRIVATE
    ${ROTAENO_LINK_FLAGS}
    -nostdlib++
    -Wl,--as-needed
    -Wl,--gc-sections
    -Wl,--exclude-libs,ALL
)

target_link_libraries(rotaenotime PRIVATE
    ${LOG_LIB}
    dl
)
