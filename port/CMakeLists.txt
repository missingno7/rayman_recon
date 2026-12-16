cmake_minimum_required(VERSION 3.20)

# Native SDL3 port of DOS Rayman (GOG v1.21) built from the historical reconstruction. See port/README.md.
#
# Ownership:
#   ../src/            historical reconstruction: authoritative, matched against RAYMAN.EXE, never edited for the port
#   derive/            reviewed patches for the few historical units that cannot compile natively unchanged
#   compat/            Watcom/DOS dialect and services (headers pre-included into historical units + their C side)
#   video/             native implementations of the original low-level drawing/timing contracts (ASM_SPEC.md)
#   platform/          SDL3 host: window, presentation, input, files, time
#   game/              port-owned glue: entry points, per-unit prototype headers, unit treatment (units.json)
#   tests/             native regression gates
project(rayman_port VERSION 0.1.0 LANGUAGES C)   # the port's release version (rayman_sdl3 --version)

set(CMAKE_C_STANDARD 11)
set(CMAKE_C_STANDARD_REQUIRED ON)

# SDL 3.4.16: an installed SDL3 package when there is one (desktop development), otherwise built here from the
# pinned release tarball as a shared library (Android: libSDL3.so, which SDL's Java activity loads next to the game's
# libmain.so; release builds: SDL3.dll / libSDL3.so shipped next to the program). The tarball: the local copy when
# present, otherwise downloaded from SDL's GitHub release; hash-checked either way. The Android Gradle project unpacks
# SDL's Java glue from the same tarball.
set(RAY_SDL3_VERSION "3.4.16")
set(RAY_SDL3_SHA256 "7322236cd12090c3eb40b9728be4d49c76f66ad17d04369584d4ecad5cf77c68")
set(RAY_SDL3_TARBALL "C:/tools/download/sdl3/SDL3-${RAY_SDL3_VERSION}.tar.gz" CACHE FILEPATH
    "SDL3 release source tarball (hash-checked); downloaded when missing")
option(RAY_SDL3_FROM_SOURCE "Build SDL3 from the pinned tarball even when an SDL3 package is installed" OFF)
if(NOT ANDROID AND NOT RAY_SDL3_FROM_SOURCE)
    find_package(SDL3 CONFIG QUIET)
endif()
if(NOT SDL3_FOUND)
    if(EXISTS "${RAY_SDL3_TARBALL}")
        set(_sdl_url "${RAY_SDL3_TARBALL}")
    else()
        set(_sdl_url "https://github.com/libsdl-org/SDL/releases/download/release-${RAY_SDL3_VERSION}/SDL3-${RAY_SDL3_VERSION}.tar.gz")
    endif()
    set(SDL_SHARED ON CACHE BOOL "" FORCE)
    set(SDL_STATIC OFF CACHE BOOL "" FORCE)
    set(SDL_TEST_LIBRARY OFF CACHE BOOL "" FORCE)
    set(SDL_TESTS OFF CACHE BOOL "" FORCE)
    set(SDL_EXAMPLES OFF CACHE BOOL "" FORCE)
    set(SDL_INSTALL OFF CACHE BOOL "" FORCE)
    include(FetchContent)
    FetchContent_Declare(SDL3 URL "${_sdl_url}" URL_HASH SHA256=${RAY_SDL3_SHA256})
    FetchContent_MakeAvailable(SDL3)
endif()

# stb_vorbis v1.22 (public domain / MIT, nothings/stb commit 1ee679ca, 2021-07-12): decodes Ogg Vorbis CD audio tracks
# (GOG's Music/raymanNN.ogg, platform/ogg.c). The local copy when present, otherwise downloaded; hash-checked.
set(RAY_STB_VORBIS_SHA256 "4c7cb2ff1f7011e9d67950446b7eb9ca044f2e464d76bfbb0b84dd2e23e65636")
set(RAY_STB_VORBIS "C:/tools/download/stb/stb_vorbis-1ee679ca.c" CACHE FILEPATH "stb_vorbis.c (hash-checked)")
if(NOT EXISTS "${RAY_STB_VORBIS}")
    set(RAY_STB_VORBIS "${CMAKE_CURRENT_BINARY_DIR}/stb/stb_vorbis-1ee679ca.c")
    if(NOT EXISTS "${RAY_STB_VORBIS}")
        file(DOWNLOAD
            "https://raw.githubusercontent.com/nothings/stb/1ee679ca2ef753a528db5ba6801e1067b40481b8/stb_vorbis.c"
            "${RAY_STB_VORBIS}" EXPECTED_HASH SHA256=${RAY_STB_VORBIS_SHA256} TLS_VERIFY ON)
    endif()
endif()
file(SHA256 "${RAY_STB_VORBIS}" _stb_hash)
if(NOT _stb_hash STREQUAL RAY_STB_VORBIS_SHA256)
    message(FATAL_ERROR "stb_vorbis hash mismatch: ${RAY_STB_VORBIS}")
endif()
find_package(Python3 REQUIRED COMPONENTS Interpreter)

set(RAY_ROOT ${CMAKE_CURRENT_SOURCE_DIR}/.. CACHE PATH "Repository root (src/, config/, docs/); override when building a copy of port/")
set(RAY_SRC ${RAY_ROOT}/src)
set(RAY_PORT ${CMAKE_CURRENT_SOURCE_DIR})
set(RAY_DATA "" CACHE PATH "Directory with the player's original Rayman data, for the tests only (the build reads no game file)")
set(RAY_CD_TEST_IMAGE "${RAY_ROOT}/assets/DOS_CD/RAYMAN.cue" CACHE FILEPATH "The player's Rayman CD image (CUE/BIN) used by the CD and end-to-end gates")

# --- Historical units -------------------------------------------------------------------------------------
# Every 'game' profile unit of config/units.json; derivatives replace their src file (derive/provenance.json).
file(READ ${RAY_ROOT}/config/units.json _units_json)
file(READ ${RAY_PORT}/game/units.json _port_units_json)
file(READ ${RAY_PORT}/derive/provenance.json _prov_json)
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS
    ${RAY_ROOT}/config/units.json ${RAY_PORT}/game/units.json ${RAY_PORT}/derive/provenance.json)

string(JSON _prov_units GET "${_prov_json}" units)
string(JSON _nderived LENGTH "${_prov_units}")
set(RAY_DERIVED_DIR ${CMAKE_CURRENT_BINARY_DIR}/derived)
set(RAY_DERIVED_NAMES "")
set(RAY_DERIVED_OUTPUTS "")
set(RAY_DERIVED_DEPENDS "")
set(RAY_DERIVED_WITH_DIRS "")
if(_nderived GREATER 0)
    math(EXPR _last "${_nderived} - 1")
    foreach(i RANGE ${_last})
        string(JSON _name MEMBER "${_prov_units}" ${i})
        string(JSON _patch GET "${_prov_units}" ${_name} patch)
        list(APPEND RAY_DERIVED_NAMES ${_name})
        list(APPEND RAY_DERIVED_OUTPUTS ${RAY_DERIVED_DIR}/${_name})
        list(APPEND RAY_DERIVED_DEPENDS ${RAY_SRC}/${_name} ${RAY_PORT}/derive/${_patch})
        string(JSON _withdir ERROR_VARIABLE _nowithdir GET "${_prov_units}" ${_name} with_directory)
        if(NOT _nowithdir AND _withdir)
            get_filename_component(_d ${_name} DIRECTORY)
            list(APPEND RAY_DERIVED_WITH_DIRS ${_d})
            file(GLOB _dirfiles ${RAY_SRC}/${_d}/*)
            foreach(_f IN LISTS _dirfiles)
                file(RELATIVE_PATH _r ${RAY_SRC} ${_f})
                if(NOT _r IN_LIST RAY_DERIVED_NAMES)
                    list(APPEND RAY_DERIVED_OUTPUTS ${RAY_DERIVED_DIR}/${_r})
                    list(APPEND RAY_DERIVED_DEPENDS ${_f})
                endif()
            endforeach()
        endif()
    endforeach()
    add_custom_command(
        OUTPUT ${RAY_DERIVED_OUTPUTS}
        COMMAND ${CMAKE_COMMAND} -E env RAY_ROOT=${RAY_ROOT}
                ${Python3_EXECUTABLE} ${RAY_PORT}/tools/derive.py apply --out ${RAY_DERIVED_DIR}
        DEPENDS ${RAY_DERIVED_DEPENDS} ${RAY_PORT}/tools/derive.py ${RAY_PORT}/derive/provenance.json
        COMMENT "Applying port derivatives to the current historical sources")
endif()

string(JSON _units GET "${_units_json}" units)
string(JSON _nunits LENGTH "${_units}")
math(EXPR _last "${_nunits} - 1")
set(RAY_HIST_SOURCES "")
foreach(i RANGE ${_last})
    string(JSON _key MEMBER "${_units}" ${i})
    string(JSON _profile GET "${_units}" ${_key} profile)
    if(NOT _profile STREQUAL "game")
        continue()
    endif()
    string(JSON _source GET "${_units}" ${_key} source)
    string(JSON _replaced ERROR_VARIABLE _notreplaced GET "${_port_units_json}" replaced_units ${_source})
    if(NOT _notreplaced)
        continue()
    endif()
    get_filename_component(_stem ${_source} NAME_WE)
    string(REGEX REPLACE "^src/" "" _rel ${_source})
    get_filename_component(_reldir ${_rel} DIRECTORY)
    if(_rel IN_LIST RAY_DERIVED_NAMES OR (_reldir AND _reldir IN_LIST RAY_DERIVED_WITH_DIRS))
        set(_path ${RAY_DERIVED_DIR}/${_rel})
    else()
        set(_path ${RAY_ROOT}/${_source})
    endif()
    list(APPEND RAY_HIST_SOURCES ${_path})
    set(_opts "")
    if(EXISTS ${RAY_PORT}/game/protos/${_stem}.h)
        list(APPEND _opts "-include${RAY_PORT}/game/protos/${_stem}.h")
    endif()
    string(JSON _defs ERROR_VARIABLE _nodefs GET "${_port_units_json}" unit_defines ${_source})
    if(NOT _nodefs)
        string(JSON _ndefs LENGTH "${_defs}")
        math(EXPR _dl "${_ndefs} - 1")
        foreach(j RANGE ${_dl})
            string(JSON _d GET "${_defs}" ${j})
            set_property(SOURCE ${_path} APPEND PROPERTY COMPILE_DEFINITIONS ${_d})
        endforeach()
    endif()
    if(_opts)
        set_property(SOURCE ${_path} APPEND PROPERTY COMPILE_OPTIONS ${_opts})
    endif()
endforeach()

# Watcom 10.6 language semantics the historical code relies on (port/docs/ARCHITECTURE.md):
#   unsigned plain char, wrapping signed arithmetic, no type-based alias assumptions,
#   tentative definitions shared across units, SysV bit-field layout on every host.
set(RAY_HIST_FLAGS -funsigned-char -fwrapv -fno-strict-aliasing -fcommon)
if(CMAKE_C_COMPILER_ID MATCHES "GNU|Clang")
    # Incompatible pointer assignments are reviewed sites (port/docs/abi_sites.json), not build errors.
    list(APPEND RAY_HIST_FLAGS -Wno-unknown-pragmas -Werror=implicit-function-declaration
         -Werror=int-conversion -Werror=return-type -Wno-error=incompatible-pointer-types)
    # Some original paths read locals they never wrote (e.g. SET_RAY_DIST when GET_SPRITE_POS fails: DOS used
    # whatever the stack held). Port policy (port/docs/DIVERGENCES.md "Uninitialized locals"): every local of the
    # historical units starts at zero, so such reads are identical on every run and architecture instead of
    # depending on host stack contents. RAY_UNINIT_LOCALS=pattern (0xFE bytes) or none builds the variants that
    # measure the policy's runtime scope (port/tests/uninit_scope.py); only `zero` is a supported build.
    set(RAY_UNINIT_LOCALS zero CACHE STRING "Historical units' uninitialized locals: zero (policy), pattern, none")
    if(RAY_UNINIT_LOCALS STREQUAL "zero" OR RAY_UNINIT_LOCALS STREQUAL "pattern")
        list(APPEND RAY_HIST_FLAGS -ftrivial-auto-var-init=${RAY_UNINIT_LOCALS})
    elseif(NOT RAY_UNINIT_LOCALS STREQUAL "none")
        message(FATAL_ERROR "RAY_UNINIT_LOCALS must be zero, pattern or none")
    endif()
    if(MINGW)
        list(APPEND RAY_HIST_FLAGS -mno-ms-bitfields)
    endif()
    if(ANDROID)
        # Bionic's compile-time FORTIFY rejects the original's raw memory dumps (save.c writes 0xa7a bytes from
        # &ray into a temporary file it deletes at once); the desktop builds compile them unchecked as well.
        list(APPEND RAY_HIST_FLAGS -U_FORTIFY_SOURCE -D_FORTIFY_SOURCE=0)
    endif()
endif()

# game/port_main.c mirrors PcMain and is compiled exactly like the historical units it calls.
# render/scene_capture.c reads game state for the native renderer (port/docs/RENDERER.md). Observation points,
# redirected at link time (no source change, each original called exactly once): the passes DO_MAIN_LOOP_PC_NORMAL
# calls (wrapped in render/scene_capture.c), and the drawing primitives and frame swaps (render/record.c).
add_library(rayman_hist STATIC ${RAY_HIST_SOURCES} ${RAY_PORT}/game/port_main.c ${RAY_PORT}/game/dos_records.c
    ${RAY_PORT}/render/scene_capture.c ${RAY_PORT}/render/effect_capture.c
    ${RAY_PORT}/render/menu_capture.c ${RAY_PORT}/game/display_screen.c
    ${RAY_PORT}/game/cd_policy.c)
set(RAY_RENDER_PASSES CLEAR_FIXE_LUCIOLE Display_Back_Screen display_flocons_behind DRAW_MAP display_grp_stars
    DISPLAY_ALL_OBJECTS display_pix_gerbes Display_Sprite_On_Front display_flocons_before Display_and_free_luciole
    DO_DARK2_AFFICHE_TEXT
    DISPLAY_TEXT_FEE DISPLAY_FIXE DisplayCrackers DisplayProgrammerMessage display_time DISPLAY_GAME_VIGNET
    DO_OPTIONS_IN_GAME Do_Effect_Pause HANDLE_KEY ClearBorder)
set(RAY_RENDER_PRIMITIVES DrawSpriteNormalNoClip DrawSpriteNormal DrawSpriteNormal256 DrawSpriteFlipNormalNoClip
    DrawSpriteFlipNormal DrawSpriteFlipNormal256 DrawSpriteColorNormal DrawSpriteColorFlipNormal DrawSpriteDiffNormal
    Display_Bloc Display_Bloc_Plein Display_Bloc_Clippe Display_Bloc_Plein_Clippe Copy_Plan0Diff_To_Buf asm_04d55
    fplot_Normal flocon_clipping draw_flocon1_Normal draw_flocon2_Normal draw_flocon3_Normal draw_flocon4_Normal
    draw_flocon5_Normal draw_flocon6_Normal draw_flocon7_Normal draw_normal_5755 draw_pluie5_Normal
    draw_pluie6_Normal draw_pluie7_Normal DrawBlackBoxNormal DrawFondBoxNormal DrawBorderBoxNormal
    DisplayAnyPictureNormal clear_borders_Normal N_CLRSCR ClearDrawAndDisplayBufferNormal DisplayBufferModeNormal
    draw_sprite_deform draw_effect_segment copy_dwords Swap_To_Screen get_joy_input1_dos1 get_joy_input1_dos2
    fill fill_cld fill_cld_count copy copy_guarded copy_cld_count copy_rect copy_rect320 clear_memory LoadPcxOptions port_read _dos_read)
set(RAY_RENDER_SCENES DO_UBI_LOGO DO_GROS_RAYMAN InitDemoJeu DO_NEW_MENUS DO_WORLD_MAP DEPART_WORLD DEPART_LEVEL
    START_LEVEL_ANIM INIT_GAME_MODE_NORMAL DO_MAIN_LOOP_PC_NORMAL FIN_GAME_MODE_NORMAL DO_CONTINUE DO_VICTOIRE
    FinDemoJeu FIN_GAME_LOOP FIN_MAP_LOOP FIN_DEAD_LOOP INIT_MOTEUR_LEVEL playVideo)
# Screen effects' pixel passes (render/effect_capture.c, render/effects.h).
set(RAY_RENDER_EFFECTS effect_helper_63838 PlasmaBox DisplayJumellesNormal effect_helper_6c9bc CaptureVideo
    CadreTrans SYNCHRO_LOOP DISPLAY_FOND_MENU FireBox)
# Playing without a CD (game/cd_policy.c): the insert-CD prompt and the save-time disc check, answered only when no
# CD source exists.
set(RAY_PORT_POLICY verify_cdrom_response check_cd_for_save)
foreach(sym IN LISTS RAY_RENDER_PASSES RAY_RENDER_PRIMITIVES RAY_RENDER_SCENES RAY_RENDER_EFFECTS RAY_PORT_POLICY)
    target_link_options(rayman_hist INTERFACE "-Wl,--wrap=${sym}")
endforeach()
target_include_directories(rayman_hist PRIVATE
    ${RAY_PORT}/compat/include ${RAY_SRC}/include ${RAY_SRC} ${RAY_PORT} ${RAY_ROOT}/docs/semantics/generated)
target_compile_options(rayman_hist PRIVATE ${RAY_HIST_FLAGS}
    "SHELL:-include ${RAY_PORT}/compat/include/port_watcom.h")
target_compile_definitions(rayman_hist PRIVATE RAYMAN_PORT=1)

# Layout gate for render/effect_layouts.h: compiles the effect units next to the port's copies of their state
# structures (static assertions); built with the game, linked nowhere.
add_library(rayman_effect_layouts OBJECT ${RAY_PORT}/render/effect_layout_633e0.c
    ${RAY_PORT}/render/effect_layout_6c3b0.c)
add_dependencies(rayman_effect_layouts rayman_hist)
target_include_directories(rayman_effect_layouts PRIVATE ${RAY_DERIVED_DIR}
    ${RAY_PORT}/compat/include ${RAY_SRC}/include ${RAY_SRC} ${RAY_PORT} ${RAY_ROOT}/docs/semantics/generated)
target_compile_options(rayman_effect_layouts PRIVATE ${RAY_HIST_FLAGS}
    "SHELL:-include ${RAY_PORT}/compat/include/port_watcom.h")
target_compile_definitions(rayman_effect_layouts PRIVATE RAYMAN_PORT=1)

# --- Port-owned code ---------------------------------------------------------------------------------------
add_library(rayman_native STATIC
    compat/src/dos_clib.c
    compat/src/dos_services.c
    compat/src/gameport.c
    compat/src/hmi.c
    compat/src/inline_helpers.c
    compat/src/pc_hardware.c
    compat/src/unimplemented.c
    video/vga.c
    video/lowlevel_normal.c
    video/lowlevel_adapters.c
    platform/host.c
    platform/files.c
    platform/clock.c
    platform/movie_trace.c
    platform/cdrom.c
    platform/cd_audio.c
    platform/cd_host.c
    platform/config.c
    platform/display.c
    platform/ogg.c
    platform/audio.c
    platform/pad.c
    platform/touch.c
    render/world.c
    render/native.c
    render/effects.c
    render/record.c)
target_include_directories(rayman_native PUBLIC ${RAY_PORT} ${RAY_SRC}/include)
target_include_directories(rayman_native PRIVATE ${RAY_SRC}/include)
target_compile_options(rayman_native PRIVATE -funsigned-char -fwrapv -fno-strict-aliasing)
set_source_files_properties(platform/ogg.c PROPERTIES
    COMPILE_DEFINITIONS "STB_VORBIS_SOURCE=\"${RAY_STB_VORBIS}\"" COMPILE_OPTIONS "-w")   # third-party code: no warnings
if(MINGW)
    target_compile_options(rayman_native PRIVATE -mno-ms-bitfields)
endif()
target_link_libraries(rayman_native PUBLIC SDL3::SDL3)

if(ANDROID)
    # SDL's activity loads libmain.so and calls its SDL_main (game/entry.c's main, renamed by SDL_main.h).
    add_library(rayman SHARED game/entry.c)
    set_target_properties(rayman PROPERTIES OUTPUT_NAME main)
    target_compile_definitions(rayman PRIVATE PORT_VERSION="${PROJECT_VERSION}")
    target_link_libraries(rayman PRIVATE rayman_native rayman_hist rayman_native m android log)
    return()   # the gates below run the desktop build
endif()
add_executable(rayman game/entry.c)
target_compile_definitions(rayman PRIVATE PORT_VERSION="${PROJECT_VERSION}")
if(UNIX AND NOT APPLE)
    # Linux release: libSDL3.so.0 ships next to the program; the build directory gets a copy of it too, so the
    # program finds it the same way there (no build path in the binary)
    set_target_properties(rayman PROPERTIES BUILD_WITH_INSTALL_RPATH ON INSTALL_RPATH "$ORIGIN")
    add_custom_command(TARGET rayman POST_BUILD
        COMMAND ${CMAKE_COMMAND} -E copy_if_different $<TARGET_SONAME_FILE:SDL3::SDL3> $<TARGET_FILE_DIR:rayman>)
endif()
if(WIN32)
    # A Windows GUI program: no console window next to the game (game/entry.c writes rayman_log.txt instead).
    set_target_properties(rayman PROPERTIES WIN32_EXECUTABLE ON)
endif()
# rayman_sdl3(.exe), like its settings file rayman_sdl3.json: it lives in the game folder next to the original
# RAYMAN.EXE, which a "rayman.exe" would replace on case-insensitive file systems.
set_target_properties(rayman PROPERTIES OUTPUT_NAME rayman_sdl3)
target_link_libraries(rayman PRIVATE rayman_native rayman_hist rayman_native m)
if(WIN32)
    add_custom_command(TARGET rayman POST_BUILD
        COMMAND ${CMAKE_COMMAND} -E copy_if_different $<TARGET_FILE:SDL3::SDL3> $<TARGET_FILE_DIR:rayman>)
endif()

# --- Gates ---------------------------------------------------------------------------------------------------
enable_testing()
# Source connection to the historical reconstruction (no build needed): derivatives still apply to the reviewed
# bases, the PcMain mirror is current, the per-unit prototypes are current, every 64-bit-sensitive site has a
# reviewed verdict.
add_test(NAME port_derivatives COMMAND ${Python3_EXECUTABLE} ${RAY_PORT}/tools/derive.py check)
add_test(NAME port_mirror COMMAND ${Python3_EXECUTABLE} ${RAY_PORT}/tools/mirror.py check)
add_test(NAME port_prototypes COMMAND ${Python3_EXECUTABLE} ${RAY_PORT}/tools/gen_protos.py --check)
add_test(NAME port_abi_audit COMMAND ${Python3_EXECUTABLE} ${RAY_PORT}/tools/abi_audit.py)
set_tests_properties(port_derivatives port_mirror PROPERTIES ENVIRONMENT "RAY_ROOT=${RAY_ROOT}")
set_tests_properties(port_prototypes port_abi_audit PROPERTIES ENVIRONMENT "CC=${CMAKE_C_COMPILER};RAY_ROOT=${RAY_ROOT}")

# Native unit tests of the compat layer and record decoding.
add_executable(port_unit_tests tests/unit_tests.c)
target_link_libraries(port_unit_tests PRIVATE rayman_native rayman_hist rayman_native m)
target_include_directories(port_unit_tests PRIVATE ${RAY_SRC}/include ${RAY_PORT})
add_test(NAME port_unit_tests COMMAND port_unit_tests)

# Screen-effect differential proof (x86_64 and i686 derivatives vs unmodified units at DOS pointer width).
include(tests/effect_diff.cmake)

# End to end: the six original recorded demos (worlds 1-5) through the whole game, deterministic, against the reviewed golden summary
# shared by all architectures (tests/golden).
# The game's own RAYMAN.CFG survives a restart (two sessions, scripted menu walk).
# Semantic renderer: exact against the original draw buffer, and a wider presentation changes nothing but margins.
add_test(NAME port_wide_demos COMMAND ${Python3_EXECUTABLE} ${RAY_PORT}/tests/e2e_wide.py
    $<TARGET_FILE:rayman> ${RAY_DATA} ${RAY_CD_TEST_IMAGE})
set_tests_properties(port_wide_demos PROPERTIES TIMEOUT 1800)
add_test(NAME port_config_roundtrip COMMAND ${Python3_EXECUTABLE} ${RAY_PORT}/tests/config_roundtrip.py
    $<TARGET_FILE:rayman> ${RAY_DATA} ${RAY_CD_TEST_IMAGE})

foreach(_demo 0 1 2 3 4 5)
    add_test(NAME port_e2e_demo${_demo} COMMAND ${Python3_EXECUTABLE} ${RAY_PORT}/tests/e2e_demo.py
        $<TARGET_FILE:rayman> ${RAY_DATA} ${_demo} ${RAY_CD_TEST_IMAGE})
    set_tests_properties(port_e2e_demo${_demo} PROPERTIES TIMEOUT 1800)
endforeach()

add_executable(port_cd_tests tests/cd_tests.c)
target_include_directories(port_cd_tests PRIVATE ${RAY_SRC}/include ${RAY_SRC} ${RAY_PORT})
target_link_libraries(port_cd_tests PRIVATE rayman_native rayman_hist rayman_native m)
add_test(NAME port_cd_tests COMMAND port_cd_tests ${RAY_CD_TEST_IMAGE})

# GOG's multi-file CD (game.ins: game.gog + Music/*.ogg), when a GOG Rayman Forever install is configured.
set(RAY_GOG_TEST_DIR "" CACHE PATH "A GOG Rayman Forever install (game.ins, game.gog, Music/) for port_cd_ogg_tests")
add_executable(port_cd_ogg_tests tests/cd_ogg_tests.c)
target_include_directories(port_cd_ogg_tests PRIVATE ${RAY_PORT})
target_link_libraries(port_cd_ogg_tests PRIVATE rayman_native rayman_hist rayman_native m)
add_test(NAME port_cd_ogg_tests COMMAND port_cd_ogg_tests "${RAY_GOG_TEST_DIR}")

add_executable(port_cd_audio_tests tests/cd_audio_tests.c)
target_include_directories(port_cd_audio_tests PRIVATE ${RAY_PORT})
target_link_libraries(port_cd_audio_tests PRIVATE rayman_native rayman_hist rayman_native m)
add_test(NAME port_cd_audio_tests COMMAND port_cd_audio_tests ${RAY_CD_TEST_IMAGE})
set_tests_properties(port_cd_audio_tests PROPERTIES ENVIRONMENT "SDL_VIDEODRIVER=dummy;SDL_AUDIODRIVER=dummy")
add_test(NAME port_cd_missing_disc COMMAND ${Python3_EXECUTABLE} ${RAY_PORT}/tests/cd_missing_disc.py
    $<TARGET_FILE:rayman> ${RAY_DATA} ${CMAKE_CURRENT_BINARY_DIR}/cd-no-image-save)
add_test(NAME port_cd_movie COMMAND ${Python3_EXECUTABLE} ${RAY_PORT}/tests/cd_movie.py
    $<TARGET_FILE:rayman> ${RAY_DATA} ${RAY_CD_TEST_IMAGE})
set_tests_properties(port_cd_movie PROPERTIES TIMEOUT 1800)

set(HMI_REFERENCE ${CMAKE_CURRENT_BINARY_DIR}/hmi_reference.c)
add_custom_command(OUTPUT ${HMI_REFERENCE}
    COMMAND ${Python3_EXECUTABLE} ${RAY_PORT}/tools/gen_hmi_reference.py ${RAY_ROOT} ${HMI_REFERENCE}
    DEPENDS ${RAY_PORT}/tools/gen_hmi_reference.py
        ${RAY_SRC}/hmi/hmi_local.h ${RAY_SRC}/hmi/hmi_samples.c
        ${RAY_SRC}/hmi/hmi_status.c ${RAY_SRC}/hmi/hmi_active.c ${RAY_SRC}/hmi/hmi_voice_params.c)
add_executable(port_hmi_tests tests/hmi_tests.c ${HMI_REFERENCE})
target_include_directories(port_hmi_tests PRIVATE ${RAY_SRC}/hmi)
target_link_libraries(port_hmi_tests PRIVATE rayman_native rayman_hist rayman_native m)
add_test(NAME port_hmi_tests COMMAND port_hmi_tests ${RAY_DATA} ${CMAKE_CURRENT_BINARY_DIR}/hmi-test-save)

# Original FLC decoder, private native layout and independent scalar chunk fixtures/corpus.
set(RAY_MOVIE_TEST_DATA "${RAY_ROOT}/assets/DOS" CACHE PATH "Player's read-only INTRO.DAT/CONCLU.DAT test inputs")
# Native renderer gate (port/docs/RENDERER.md 8): demos, menus, key-script scenarios, the intro movie.
add_test(NAME port_native_demos COMMAND ${Python3_EXECUTABLE} ${RAY_PORT}/tests/e2e_native.py
    $<TARGET_FILE:rayman> ${RAY_DATA} ${RAY_CD_TEST_IMAGE} "${RAY_MOVIE_TEST_DATA}")
set_tests_properties(port_native_demos PROPERTIES TIMEOUT 3000)
add_executable(port_movie_tests tests/movie_tests.c)
add_dependencies(port_movie_tests rayman_hist)
target_compile_options(port_movie_tests PRIVATE ${RAY_HIST_FLAGS}
    "SHELL:-include ${RAY_PORT}/compat/include/port_watcom.h")
target_compile_definitions(port_movie_tests PRIVATE PORT_MOVIE_SOURCE="${RAY_DERIVED_DIR}/movie.c")
target_include_directories(port_movie_tests PRIVATE ${RAY_PORT}/compat/include ${RAY_SRC}/include ${RAY_SRC} ${RAY_PORT})
target_link_libraries(port_movie_tests PRIVATE rayman_native rayman_hist rayman_native m)
add_test(NAME port_movie_tests COMMAND port_movie_tests ${RAY_MOVIE_TEST_DATA} ${CMAKE_CURRENT_BINARY_DIR}/movie-test-save ${RAY_CD_TEST_IMAGE})

add_test(NAME port_movie_e2e COMMAND ${Python3_EXECUTABLE} ${RAY_PORT}/tests/e2e_movie.py
    $<TARGET_FILE:rayman> ${RAY_DATA} ${RAY_MOVIE_TEST_DATA} ${RAY_CD_TEST_IMAGE})
set_tests_properties(port_movie_e2e PROPERTIES TIMEOUT 600)
