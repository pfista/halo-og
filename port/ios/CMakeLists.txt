cmake_minimum_required(VERSION 3.28)
project(HaloIOS LANGUAGES C CXX OBJC OBJCXX ASM)
get_filename_component(HALO_ROOT "../.." ABSOLUTE)
set(HALO_BUILD "${HALO_ROOT}/build/ios")
set(HALO_BUNDLE_IDENTIFIER "local.halo.og.ios" CACHE STRING "Unique iOS app bundle identifier")
set(HALO_BUILD_NUMBER "1" CACHE STRING "iOS app bundle build number")
set(HALO_VERSION_HEADER "${HALO_ROOT}/port/linux/include/halo_og_version.h")
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${HALO_VERSION_HEADER}")
file(STRINGS "${HALO_VERSION_HEADER}" HALO_VERSION_DEFINITION
    REGEX "^[ \t]*#define[ \t]+HALO_OG_VERSION[ \t]+\"[0-9]+(\\.[0-9]+)?(\\.[0-9]+)?\"[ \t]*$")
list(LENGTH HALO_VERSION_DEFINITION HALO_VERSION_COUNT)
if(NOT HALO_VERSION_COUNT EQUAL 1)
    message(FATAL_ERROR "Expected one numeric HALO_OG_VERSION in ${HALO_VERSION_HEADER}")
endif()
string(REGEX MATCH "\"([0-9.]+)\"" HALO_VERSION_MATCH "${HALO_VERSION_DEFINITION}")
set(HALO_OG_VERSION "${CMAKE_MATCH_1}")
set(HALO_IOS_SDL_PREFIX "" CACHE PATH "Optional prebuilt static SDL3 prefix for iOS")
if(HALO_IOS_SDL_PREFIX)
    find_package(SDL3 REQUIRED CONFIG PATHS "${HALO_IOS_SDL_PREFIX}" NO_DEFAULT_PATH NO_CMAKE_FIND_ROOT_PATH)
else()
    set(SDL_SHARED OFF CACHE BOOL "" FORCE)
    set(SDL_STATIC ON CACHE BOOL "" FORCE)
    set(SDL_TEST_LIBRARY OFF CACHE BOOL "" FORCE)
    set(SDL_TESTS OFF CACHE BOOL "" FORCE)
    set(SDL_OPENGLES OFF CACHE BOOL "" FORCE)
    add_subdirectory("${HALO_ROOT}/build/android/third_party/SDL3" "sdl")
endif()
file(GLOB HOST_SOURCES "${HALO_ROOT}/port/macos/host/*.c")
file(GLOB MINIUPNPC_SOURCES "${HALO_ROOT}/port/third_party/miniupnpc/src/*.c")
list(FILTER HOST_SOURCES EXCLUDE REGEX "host_(main|loader)\\.c$")
list(FILTER HOST_SOURCES EXCLUDE REGEX "host_(gl|gl_bridge|perf|renderer)\\.c$")
add_executable(Halo MACOSX_BUNDLE ${HOST_SOURCES} ${MINIUPNPC_SOURCES} host/host_loader.c host/host_main.m host/host_controls.m
    host/HaloImport.m host/HaloImportViewController.m
    "${HALO_ROOT}/port/macos/native/HaloPreferences.m" "${HALO_ROOT}/port/linux/src/xiso.c"
    "${HALO_ROOT}/port/macos/host/host_metal.mm" "${HALO_ROOT}/port/macos/host/metal_draw_encoder.mm"
    "${HALO_ROOT}/port/macos/native/HaloDirectoryHTTP.m"
    "${HALO_ROOT}/port/macos/native/HaloMapDownloads.m"
    "${HALO_ROOT}/port/macos/host/entry.s" "${HALO_BUILD}/host/host_import_table.c"
    "${HALO_BUILD}/embed/guest_image.s")
target_sources(Halo PRIVATE Assets.xcassets MetalStartup.bin "${HALO_ROOT}/port/macos/map-downloads.json" Settings.bundle/Root.plist)
set_source_files_properties(Assets.xcassets MetalStartup.bin "${HALO_ROOT}/port/macos/map-downloads.json"
    PROPERTIES MACOSX_PACKAGE_LOCATION Resources)
set_source_files_properties(Settings.bundle/Root.plist PROPERTIES MACOSX_PACKAGE_LOCATION "Resources/Settings.bundle")
# Runtime font licenses and provenance remain readable in the signed bundle.
set(HALO_FONT_NOTICES
    "${HALO_ROOT}/port/assets/fonts/Overpass-OFL.txt"
    "${HALO_ROOT}/port/assets/fonts/OpenCE-OFL.txt"
    "${HALO_ROOT}/port/assets/fonts/Newtown-LICENSE.txt"
    "${HALO_ROOT}/port/assets/fonts/README.md"
    "${HALO_ROOT}/port/third_party/stb/LICENSE")
target_sources(Halo PRIVATE ${HALO_FONT_NOTICES})
set_source_files_properties(${HALO_FONT_NOTICES} PROPERTIES MACOSX_PACKAGE_LOCATION "Resources/Licenses")
target_compile_definitions(Halo PRIVATE HALO_IOS=1 HALO_MACOS=1 HALO_MACOS_NATIVE_METAL=1 _DARWIN_C_SOURCE=1)
target_compile_definitions(Halo PRIVATE MINIUPNP_STATICLIB MINIUPNPC_SET_SOCKET_TIMEOUT
    MINIUPNPC_GET_SRC_ADDR _BSD_SOURCE _DEFAULT_SOURCE)
target_compile_options(Halo PRIVATE -O2 -g -Wall -Wextra -Wno-unused-parameter -Wno-unused-function
    "$<$<COMPILE_LANGUAGE:OBJC,OBJCXX>:-fobjc-arc;-fblocks>")
set_target_properties(Halo PROPERTIES OBJCXX_STANDARD 17 OBJCXX_STANDARD_REQUIRED YES
    XCODE_ATTRIBUTE_CLANG_CXX_LANGUAGE_STANDARD "c++17")
target_include_directories(Halo PRIVATE "${HALO_ROOT}" "${HALO_ROOT}/port/macos/host"
    "${HALO_ROOT}/port/android/include" "${HALO_ROOT}/port/linux/src"
    "${HALO_BUILD}/embed"
    "${HALO_ROOT}/port/third_party/miniupnpc/include" "${HALO_ROOT}/port/third_party/miniupnpc/src")
target_link_libraries(Halo PRIVATE SDL3::SDL3-static "-framework Foundation" "-framework UIKit"
    "-framework UniformTypeIdentifiers"
    "-framework GameController" "-framework Metal" "-framework QuartzCore")
set_target_properties(Halo PROPERTIES
    MACOSX_BUNDLE_INFO_PLIST "${CMAKE_CURRENT_SOURCE_DIR}/Info.plist.in"
    XCODE_ATTRIBUTE_PRODUCT_BUNDLE_IDENTIFIER "${HALO_BUNDLE_IDENTIFIER}"
    XCODE_ATTRIBUTE_ASSETCATALOG_COMPILER_APPICON_NAME "AppIcon"
    XCODE_ATTRIBUTE_TARGETED_DEVICE_FAMILY "1,2"
    XCODE_ATTRIBUTE_CODE_SIGN_STYLE "Automatic"
    XCODE_ATTRIBUTE_CLANG_ENABLE_OBJC_ARC YES
    XCODE_ATTRIBUTE_ENABLE_HARDENED_RUNTIME NO)
option(HALO_IOS_EXTENDED_VIRTUAL_ADDRESSING "Request extra virtual address space for development" OFF)
if(HALO_IOS_EXTENDED_VIRTUAL_ADDRESSING)
    set_target_properties(Halo PROPERTIES
        XCODE_ATTRIBUTE_CODE_SIGN_ENTITLEMENTS "${CMAKE_CURRENT_SOURCE_DIR}/Halo.entitlements")
endif()
if(HALO_DEVELOPMENT_TEAM)
    set_target_properties(Halo PROPERTIES XCODE_ATTRIBUTE_DEVELOPMENT_TEAM "${HALO_DEVELOPMENT_TEAM}")
endif()
if(HALO_BUNDLE_MAPS)
    file(GLOB HALO_MAPS "${HALO_ROOT}/assets/maps/*")
    target_sources(Halo PRIVATE ${HALO_MAPS})
    set_source_files_properties(${HALO_MAPS} PROPERTIES MACOSX_PACKAGE_LOCATION "GameData/maps")
endif()
