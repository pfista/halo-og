"""Exercise optional practice flags through the existing game-variant save flow.

The format helpers are compiled directly. Variant declarations, cleanup, editor
dirty comparison and playlist read/write functions come from production source.
The fixture replaces file/thread APIs and the Xbox content-signature provider;
it checks bytes and control flow, not real platform storage or XDK signatures.
The guest's 32-bit longs and 16-bit wchar_t are made explicit on the test host.
"""
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


def block(source, signature):
    start = source.index(signature)
    opening = source.index("{", start)
    depth = 0
    tokens = r'/\*.*?\*/|//[^\n]*|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|[{}]'
    for match in re.finditer(tokens, source[opening:], re.S):
        if match[0] == "{":
            depth += 1
        elif match[0] == "}":
            depth -= 1
            if not depth:
                return source[start:opening + match.end()]
    raise ValueError(f"Unclosed C block: {signature}")


PREFIX = r'''
#include <assert.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef uint8_t byte, boolean;
typedef uint16_t word, game_wchar_t;
typedef float real;
#define TRUE 1
#define FALSE 0
#define NONE (-1)
#define __stdcall
#define csmemcpy memcpy
#define csmemcmp memcmp
#define csmemset memset
#define NUMBEROF(a) (sizeof(a) / sizeof((a)[0]))
#define FLAG(n) (UINT32_C(1) << (n))
#define TEST_FLAG(f,n) (((uint32_t)(f) & FLAG(n)) != 0)
#define SET_FLAG(f,n,v) ((f) = (v) ? ((f) | FLAG(n)) : ((f) & ~FLAG(n)))
#define MAX(a,b) ((a) > (b) ? (a) : (b))
#define MIN(a,b) ((a) < (b) ? (a) : (b))
#define PIN(v,a,b) MIN(MAX(v,a),b)
#define FLOOR(v,a) MAX(v,a)
#define match_assert(file,line,condition) assert(condition)
#define match_vassert(file,line,condition,message) assert(condition)
#define error(...) ((void)0)
#define HALO_PORT_MAXIMUM_NETWORK_PLAYERS 128
enum { game_engine_ctf=1, game_engine_slayer, game_engine_oddball, game_engine_king, game_engine_race };
enum { NUMBER_OF_GAME_ENGINE_VEHICLE_SETS=8, MAXIMUM_ODDBALLS=16 };
enum { SAVED_GAME_FILE_BLOCK_SIZE=512, PLAYLIST_PROFILE_CHECKSUM_DATA_SIZE=104, MAXIMUM_GAME_VARIANT_NAME_LENGTH=12 };
enum { _saved_game_file_index_valid_bit=31, _saved_game_file_index_read_only_bit=30,
       _saved_game_file_type_player_profile=0, _saved_game_file_type_game_variant=1,
       _variant_is_system_default_bit=0, _permission_read_bit=0 };
/* VARIANT DECLARATIONS */
#define __GAME_ENGINE_H
#include "game/performance_variant.h"
#include "game/starting_equipment.h"
#include "game/weapon_sets.h"
/* WEAPON SET DECLARATIONS */
struct file_reference { unsigned index; };
struct thread_reference { unsigned complete; };
typedef struct _XCALCSIG_SIGNATURE { byte value[20]; } XCALCSIG_SIGNATURE;
/* PLAYLIST DECLARATIONS */
static struct playlist_profile_runtime_globals_prefix playlist_profile_globals;
static byte disk[3][SAVED_GAME_FILE_BLOCK_SIZE];
static unsigned selected_file, checksum_calls, write_calls;
static game_wchar_t display_name[12] = {'s','a','v','e','d',0};
static void saved_game_file_generate_checksum(const void *data, unsigned length, XCALCSIG_SIGNATURE *out) {
    const byte *bytes = data; uint32_t hash = 2166136261u;
    assert(length == sizeof(struct game_variant)); checksum_calls++;
    for (unsigned i = 0; i < length; i++) hash = (hash ^ bytes[i]) * 16777619u;
    for (unsigned i = 0; i < sizeof(out->value); i++) out->value[i] = (byte)(hash >> ((i % 4) * 8));
}
static boolean saved_game_files_take_mutex(void) { return TRUE; }
static void saved_game_files_release_mutex(void) {}
static boolean saved_game_file_open(struct file_reference *file, int32_t index) {
    file->index = (unsigned)index & 3; assert(file->index < 3); return TRUE;
}
static boolean saved_game_file_close(struct file_reference *file, int32_t index) { (void)file; (void)index; return TRUE; }
static boolean file_reference_create_from_path(struct file_reference *file, char *path, boolean directory) {
    (void)path; (void)directory; file->index = selected_file; return TRUE;
}
static boolean file_open(struct file_reference *file, unsigned flags) { (void)file; (void)flags; return TRUE; }
static void file_close(struct file_reference *file) { (void)file; }
static boolean file_set_position(struct file_reference *file, int32_t position) { (void)file; assert(position == 0); return TRUE; }
static boolean file_write(struct file_reference *file, unsigned size, const void *data) {
    assert(size == sizeof(disk[0])); memcpy(disk[file->index], data, size); write_calls++; return TRUE;
}
static boolean file_read(struct file_reference *file, unsigned size, void *data) {
    assert(size == sizeof(disk[0])); memcpy(data, disk[file->index], size); return TRUE;
}
static boolean synchronize_metadata_display_name_with_profile_name(int32_t index, game_wchar_t *name) { (void)index; (void)name; return TRUE; }
static void delete_enumerated_saved_game_file(int32_t index) { (void)index; assert(0); }
static game_wchar_t *saved_game_file_get_display_name(int32_t index) { (void)index; return display_name; }
static void ustrncpy(game_wchar_t *dst, const game_wchar_t *src, unsigned count) {
    unsigned i = 0; for (; i < count && src[i]; i++) dst[i] = src[i]; for (; i < count; i++) dst[i] = 0;
}
static boolean thread_has_exited(struct thread_reference *thread) { return thread->complete; }
static void dispose_thread(struct thread_reference *thread) { (void)thread; }
static void create_thread(unsigned stack, uint32_t (*proc)(void *), void *input, struct thread_reference **out) {
    static struct thread_reference complete = {1}; (void)stack; proc(input); *out = &complete;
}
static struct game_variant *build_game_variant_slayer(struct game_variant *variant) {
    memset(variant, 0, sizeof(*variant)); variant->game_engine_index = game_engine_slayer;
    variant->universal_variant.health = 1.0f; return variant;
}
static void game_engine_playlist_next(int32_t a, int32_t b, int32_t c) { (void)a; (void)b; (void)c; }
static void playlist_profile_write(int32_t, struct game_variant *);
/* Minimal editor context; the production dirty comparison accesses only these. */
struct player_profile { word flags; byte unused[46]; };
union edit_data { struct player_profile player; struct game_variant variant; };
/* (saving a player profile hands it to each local player using it; this fixture saves game variants only,
   so no local player has a profile) */
#define MAXIMUM_NUMBER_OF_LOCAL_PLAYERS 4
static struct { int32_t edit_profile_index; struct { union edit_data current, original; } edit_profile;
    struct { int32_t active_profile_index; } local_players[MAXIMUM_NUMBER_OF_LOCAL_PLAYERS]; } player_ui_globals;
static void player_ui_set_active_player_profile(short player, int32_t index, struct player_profile *profile) {
    (void)player; (void)index; (void)profile; assert(0);
}
static int32_t saved_game_file_get_type(int32_t index) { (void)index; return _saved_game_file_type_game_variant; }
static boolean player_profile_get(int32_t index, struct player_profile *profile) { (void)index; (void)profile; assert(0); return FALSE; }
static void player_profile_save(int32_t index, struct player_profile *profile) { (void)index; (void)profile; assert(0); }
static boolean saved_game_file_get_path_to_enclosing_directory(int32_t index, char *path) { (void)index; (void)path; return FALSE; }
static void saved_game_file_remember_last_used_multiplayer_variant_directory(char *path) { (void)path; assert(0); }
static int32_t playlist_profile_new(short player, game_wchar_t *name) { (void)player; (void)name; return (int32_t)FLAG(_saved_game_file_index_valid_bit) | 2; }
static int ustrncmp(const game_wchar_t *left, const game_wchar_t *right, unsigned count) {
    for (unsigned i=0;i<count;i++) { if (left[i]!=right[i]) return left[i]<right[i] ? -1 : 1; if (!left[i]) return 0; } return 0;
}
struct widget_instance { struct widget_instance *parent; short type; struct { short selected_index; } data3C; };
struct event_record { short type; };
static struct game_variant *player_ui_get_edit_playlist_profile(void) {
    return player_ui_globals.edit_profile_index==NONE ? NULL : &player_ui_globals.edit_profile.current.variant;
}
static boolean playlist_profile_variant_is_locked(struct game_variant const *variant) { (void)variant; return FALSE; }
static boolean player_ui_edit_playlist_profile_is_locked(void) { return FALSE; }
enum { _error_locked_game_type = 1 };
static void display_error_deferred(int error, int32_t index, boolean a, boolean b) {
    (void)error; (void)index; (void)a; (void)b; assert(0);
}
/* PRODUCTION FUNCTIONS */
'''


HARNESS = r'''
static void format_and_default(void) {
    const unsigned offsets[] = {29,30,31,41,42,43};
    struct game_variant legacy, edited;
    memset(&legacy, 0, sizeof(legacy));
    assert(sizeof(legacy) == 104 && offsetof(struct game_variant, flags) == 100);
    assert(offsetof(struct game_variant, universal_variant.pad0) == offsets[0]);
    assert(offsetof(struct game_variant, universal_variant.pad1) == offsets[1]);
    assert(offsetof(struct game_variant, universal_variant.pad2) == offsets[2]);
    assert(offsetof(struct game_variant, universal_variant.pad4) == offsets[3]);
    assert(offsetof(struct game_variant, universal_variant.pad5) == offsets[4]);
    assert(offsetof(struct game_variant, universal_variant.pad6) == offsets[5]);
    assert(_performance_option_match_timer == 1 && _performance_option_spawn_markers == 2 &&
        _performance_option_timer_audio == 4 && _performance_option_silent_movement == 8 &&
        _performance_option_silent_weapon_ready == 16 && _performance_option_input_delay == 32 && _performance_option_hardcore == 64 && _performance_option_fiesta == 128 && _performance_option_hardcore_camo == 256 &&
        _performance_option_turn_with_aim == 16384 && PERFORMANCE_MATCH_RULE_FLAGS == (480 | 16384) &&
        PERFORMANCE_PRACTICE_FLAGS == 7 && PERFORMANCE_OPTIONS_MASK == (12799 | 16384 | 196608) &&
        _performance_option_self_movement == 4096 && _performance_option_self_weapon_ready == 8192 &&
        PERFORMANCE_INPUT_DELAY_MILLISECONDS == 33);
    assert(performance_variant_get_flags(NULL) == 0);
    assert(performance_variant_get_input_delay_milliseconds(NULL) == 0);
    assert(!performance_variant_set_input_delay_milliseconds(NULL, 33));
    performance_variant_set_flags(NULL, 3);
    edited = legacy; performance_variant_set_flags(&edited, 0);
    assert(!memcmp(&legacy, &edited, sizeof(legacy)));
    for (unsigned flags = 1; flags <= 511; flags++) {
        memset(&legacy, 0x5a, sizeof(legacy)); edited = legacy;
        performance_variant_set_flags(&edited, flags);
        assert(performance_variant_get_flags(&edited) == flags);
        assert(performance_variant_get_input_delay_milliseconds(&edited) == ((flags & 32) ? 33 : 0));
        for (unsigned i = 0; i < sizeof(edited); i++) {
            boolean extension = FALSE;
            for (unsigned n = 0; n < NUMBEROF(offsets); n++) if (i == offsets[n]) extension = TRUE;
            if (!extension) assert(((byte *)&legacy)[i] == ((byte *)&edited)[i]);
        }
        assert(edited.universal_variant.pad0 == 'P' && edited.universal_variant.pad1 == 'F');
        assert(edited.universal_variant.pad2 == 'O' && edited.universal_variant.pad4 == ((flags & 256) ? 2 : 1));
        assert(edited.universal_variant.pad5 == (byte)flags &&
            edited.universal_variant.pad6 == (byte)(flags ^ ((flags & 256) ? 0xA4 : 0xA5)));
        /* The old decoder rejects v2 as a whole; both zero-low-byte Camo and
         * combinations retain the six-byte extension and 104-byte ABI. */
        if (flags & 256) assert(edited.universal_variant.pad4 != 1);
        for (unsigned n = 0; n < NUMBEROF(offsets); n++) {
            for (unsigned bit = 0; bit < 8; bit++) {
                struct game_variant damaged = edited;
                ((byte *)&damaged)[offsets[n]] ^= 1u << bit;
                assert(performance_variant_get_flags(&damaged) == 0);
            }
        }
    }
    edited.universal_variant.pad4 = 3; assert(performance_variant_get_flags(&edited) == 0);
    performance_variant_set_flags(&edited, 3);
    edited.universal_variant.pad5 = 128; edited.universal_variant.pad6 = 128 ^ 0xA5;
    assert(performance_variant_get_flags(&edited) == _performance_option_fiesta);
    performance_variant_set_flags(&edited, 512); assert(performance_variant_get_flags(&edited) == 0);
    for (unsigned n = 0; n < NUMBEROF(offsets); n++) assert(((byte *)&edited)[offsets[n]] == 0);
    for (unsigned padding = 0; padding < 256; padding++) {
        memset(&legacy, padding, sizeof(legacy)); edited = legacy;
        assert(performance_variant_get_flags(&legacy) == 0);
        assert(!memcmp(&edited, &legacy, sizeof(legacy)));
    }
}

static void input_delay_duration(void) {
    struct game_variant variant, before;
    build_game_variant_slayer(&variant);
    for (unsigned flags = 0; flags <= 511; flags++) {
        performance_variant_set_flags(&variant, flags);
        before = variant;
        assert(!performance_variant_set_input_delay_milliseconds(&variant, 1));
        assert(!performance_variant_set_input_delay_milliseconds(&variant, 34));
        assert(!performance_variant_set_input_delay_milliseconds(&variant, UINT32_MAX));
        assert(!memcmp(&variant, &before, sizeof(variant)));
        assert(performance_variant_set_input_delay_milliseconds(&variant, 33));
        assert(performance_variant_get_flags(&variant) == (flags | 32));
        assert(performance_variant_get_input_delay_milliseconds(&variant) == 33);
        assert(performance_variant_set_input_delay_milliseconds(&variant, 0));
        assert(performance_variant_get_flags(&variant) == (flags & ~32u));
        assert(performance_variant_get_input_delay_milliseconds(&variant) == 0);
    }
}

static void starting_equipment_choices(void) {
    struct game_variant variant, before;
    assert(starting_equipment_get(NULL) == _starting_equipment_custom);
    assert(!starting_equipment_set(NULL, _starting_equipment_fiesta));
    /* Legacy Custom/Generic choices retain arbitrary unused padding bytes. */
    memset(&variant, 0x5a, sizeof(variant));
    before = variant;
    assert(starting_equipment_set(&variant, _starting_equipment_generic));
    before.universal_variant.flags |= 1u << 5;
    assert(!memcmp(&variant, &before, sizeof(variant)));
    assert(starting_equipment_get(&variant) == _starting_equipment_generic);
    assert(starting_equipment_set(&variant, _starting_equipment_custom));
    before.universal_variant.flags &= ~(1u << 5);
    assert(!memcmp(&variant, &before, sizeof(variant)));
    assert(starting_equipment_get(&variant) == _starting_equipment_custom);
    for (unsigned value = 0; value <= 255; value++) {
        unsigned flags = (value & 127) | ((value & 128) ? 256 : 0);
        build_game_variant_slayer(&variant);
        performance_variant_set_flags(&variant, flags);
        variant.universal_variant.flags = 0x12340000;
        assert(starting_equipment_set(&variant, _starting_equipment_fiesta));
        assert(starting_equipment_get(&variant) == _starting_equipment_fiesta);
        assert(performance_variant_get_flags(&variant) == (flags | 128));
        assert(variant.universal_variant.flags == (0x12340000 | (1u << 5)));
        before = variant;
        assert(!starting_equipment_set(&variant, -1));
        assert(!starting_equipment_set(&variant, 3));
        assert(!memcmp(&variant, &before, sizeof(variant)));
        assert(starting_equipment_set(&variant, _starting_equipment_custom));
        assert(starting_equipment_get(&variant) == _starting_equipment_custom);
        assert(performance_variant_get_flags(&variant) == flags);
        assert(variant.universal_variant.flags == 0x12340000);
        assert(starting_equipment_set(&variant, _starting_equipment_fiesta));
        assert(starting_equipment_set(&variant, _starting_equipment_generic));
        assert(starting_equipment_get(&variant) == _starting_equipment_generic);
        assert(performance_variant_get_flags(&variant) == flags);
    }
}

static void persistence(void) {
    struct game_variant original, loaded, copy;
    const int32_t profile0 = (int32_t)FLAG(_saved_game_file_index_valid_bit);
    for (unsigned flags = 0; flags <= 511; flags++) {
        build_game_variant_slayer(&original);
        original.human_readable_game_description[0] = 'A';
        original.universal_variant.score_to_win = 25;
        performance_variant_set_flags(&original, flags);
        if (flags & 128) assert(starting_equipment_set(&original, _starting_equipment_fiesta));
        playlist_profile_save(profile0, &original);
        memset(&loaded, 0xcc, sizeof(loaded));
        assert(playlist_profile_get(profile0, &loaded));
        assert(!memcmp(&original, &loaded, sizeof(original)));
        assert(performance_variant_get_flags(&loaded) == flags);
        assert(starting_equipment_get(&loaded) == ((flags & 128) ? _starting_equipment_fiesta : _starting_equipment_custom));
        selected_file = 0; assert(playlist_profile_get_from_path("fixture", &loaded));
        assert(!memcmp(&original, &loaded, sizeof(original)));
        /* Copy, rename, save-as, reload; saving another type cannot change it. */
        copy = loaded; copy.human_readable_game_description[0] = 'B';
        playlist_profile_save(profile0 | 1, &copy);
        selected_file = 1; assert(playlist_profile_get_from_path("copy", &loaded));
        assert(!memcmp(&copy, &loaded, sizeof(copy)));
        assert(performance_variant_get_flags(&loaded) == flags);
        performance_variant_set_flags(&loaded, flags ^ 511);
        playlist_profile_save(profile0 | 2, &loaded);
        assert(playlist_profile_get(profile0 | 1, &loaded));
        assert(performance_variant_get_flags(&loaded) == flags);
    }
    /* A damaged checksum falls back to a stock variant through indexed reads. */
    disk[0][42] ^= 1;
    assert(playlist_profile_get(profile0, &loaded));
    assert(performance_variant_get_flags(&loaded) == 0);
    selected_file = 0; assert(!playlist_profile_get_from_path("damaged", &loaded));
    /* Even a valid save signature cannot turn an unknown extension on. */
    disk[1][41] = 3;
    saved_game_file_generate_checksum(disk[1], 104, (XCALCSIG_SIGNATURE *)(disk[1] + 104));
    assert(playlist_profile_get(profile0 | 1, &loaded));
    assert(performance_variant_get_flags(&loaded) == 0);
    assert(write_calls == 1536 && checksum_calls > write_calls);
}

static void editor_dirty(void) {
    player_ui_globals.edit_profile_index = 0;
    build_game_variant_slayer(&player_ui_globals.edit_profile.original.variant);
    player_ui_globals.edit_profile.current = player_ui_globals.edit_profile.original;
    assert(!player_ui_edit_profile_is_dirty());
    performance_variant_set_flags(&player_ui_globals.edit_profile.current.variant, 32);
    assert(player_ui_edit_profile_is_dirty());
    performance_variant_set_flags(&player_ui_globals.edit_profile.current.variant, 0);
    assert(!player_ui_edit_profile_is_dirty());
    player_ui_globals.edit_profile.current.variant.flags = 0xabcd;
    assert(!player_ui_edit_profile_is_dirty());
    performance_variant_set_flags(&player_ui_globals.edit_profile.current.variant, 4096);
    assert(player_ui_edit_profile_is_dirty());
    performance_variant_set_flags(&player_ui_globals.edit_profile.current.variant, 8192);
    assert(player_ui_edit_profile_is_dirty());
}

static void self_sound_modes(void) {
    struct game_variant variant, loaded;
    const unsigned offsets[] = {29,30,31,41,42,43};
    const int32_t profile = (int32_t)FLAG(_saved_game_file_index_valid_bit);
    assert(PERFORMANCE_PRO_FLAGS == (1u|4u|64u|256u|4096u|8192u));
    for (unsigned turning = 0; turning <= 1; ++turning)
    for (short movement = 0; movement < 3; movement++)
    for (short weapon = 0; weapon < 3; weapon++) {
        unsigned sound_flags = performance_variant_sound_flags(movement,8,4096) |
            performance_variant_sound_flags(weapon,16,8192);
        assert(performance_variant_sound_mode(sound_flags,8,4096) == movement);
        assert(performance_variant_sound_mode(sound_flags,16,8192) == weapon);
        for (unsigned extras = 0; extras <= 511; extras++) {
            if (extras & 24) continue;
            unsigned flags = extras | sound_flags | (turning ? _performance_option_turn_with_aim : 0);
            build_game_variant_slayer(&variant);
            performance_variant_set_flags(&variant, flags);
            assert(performance_variant_get_flags(&variant) == flags);
            assert(performance_variant_flags_valid(flags));
            if (turning) {
                assert(variant.universal_variant.pad4 & 32);
                assert(performance_variant_preset(flags) == performance_variant_preset(flags & ~_performance_option_turn_with_aim));
            }
            if (!(flags & (PERFORMANCE_SELF_SOUND_FLAGS | _performance_option_turn_with_aim))) continue;
            assert((variant.universal_variant.pad4 & 3) == 3);
            assert(variant.universal_variant.pad6 == (byte)(variant.universal_variant.pad5 ^ 0xA5 ^ variant.universal_variant.pad4));
            /* Previous readers reject the new format instead of confusing it
             * with Normal or Silent. Every single-bit padding mutation fails. */
            assert(variant.universal_variant.pad4 != 1 && variant.universal_variant.pad4 != 2);
            for (unsigned n = 0; n < NUMBEROF(offsets); n++) for (unsigned bit = 0; bit < 8; bit++) {
                struct game_variant damaged = variant;
                ((byte *)&damaged)[offsets[n]] ^= 1u << bit;
                assert(performance_variant_get_flags(&damaged) == 0);
            }
            playlist_profile_save(profile, &variant);
            assert(playlist_profile_get(profile, &loaded));
            assert(!memcmp(&variant, &loaded, sizeof(variant)));
            assert(performance_variant_get_flags(&loaded) == flags);
            loaded.human_readable_game_description[0] = 'S';
            playlist_profile_save(profile | 1, &loaded);
            assert(playlist_profile_get(profile | 1, &variant));
            assert(performance_variant_get_flags(&variant) == flags);
            assert(variant.human_readable_game_description[0] == 'S');
        }
    }
    for (unsigned mode = 1; mode <= 3; mode++) {
        unsigned flags = (mode << 16) | 7 | 16384 | 4096;
        performance_variant_set_flags(&variant, flags);
        assert(performance_variant_get_flags(&variant) == flags);
        assert(variant.universal_variant.pad4 == ((mode << 6) | 43));
        assert(performance_variant_preset(flags) == 3);
    }
    const unsigned malformed[] = {262144u,4096u|8u,8192u|16u,512u,1024u,2048u,32768u};
    for (unsigned i = 0; i < NUMBEROF(malformed); i++) {
        assert(!performance_variant_flags_valid(malformed[i]));
        performance_variant_set_flags(&variant, malformed[i]);
        assert(performance_variant_get_flags(&variant) == 0);
        for (unsigned n = 0; n < NUMBEROF(offsets); n++) assert(((byte *)&variant)[offsets[n]] == 0);
    }
}

static void expanded_weapon_sets(void) {
    struct game_variant original, loaded;
    const int32_t profile=(int32_t)FLAG(_saved_game_file_index_valid_bit);
    assert(NUMBER_OF_GAME_ENGINE_WEAPON_SETS==13);
    assert(_game_engine_weapons_no_grenades==10 && _game_engine_weapons_uncut==GAME_WEAPON_SET_UNCUT &&
        _game_engine_weapons_all==GAME_WEAPON_SET_ALL);
    for(int32_t weapon_set=0;weapon_set<NUMBER_OF_GAME_ENGINE_WEAPON_SETS;weapon_set++) {
        build_game_variant_slayer(&original);
        original.universal_variant.weapon_set=weapon_set;
        assert(starting_equipment_set(&original,_starting_equipment_fiesta));
        playlist_profile_save(profile,&original);
        assert(playlist_profile_get(profile,&loaded));
        assert(!memcmp(&original,&loaded,sizeof(original)));
        assert(loaded.universal_variant.weapon_set==weapon_set && starting_equipment_get(&loaded)==_starting_equipment_fiesta);
        selected_file=0;assert(playlist_profile_get_from_path("expanded",&loaded));
        assert(!memcmp(&original,&loaded,sizeof(original)));
        player_ui_begin_editing_profile(profile);
        player_ui_get_edit_playlist_profile()->universal_variant.weapon_set=(weapon_set+1)%NUMBER_OF_GAME_ENGINE_WEAPON_SETS;
        assert(player_ui_edit_profile_is_dirty());
        player_ui_end_editing_profile();
        assert(playlist_profile_get(profile,&loaded) && loaded.universal_variant.weapon_set==weapon_set);
        player_ui_begin_editing_profile(profile);
        player_ui_get_edit_playlist_profile()->universal_variant.weapon_set=(weapon_set+1)%NUMBER_OF_GAME_ENGINE_WEAPON_SETS;
        assert(player_ui_save_profile());
        assert(playlist_profile_get(profile,&loaded));
        assert(loaded.universal_variant.weapon_set==(weapon_set+1)%NUMBER_OF_GAME_ENGINE_WEAPON_SETS);
        assert(starting_equipment_get(&loaded)==_starting_equipment_fiesta);
    }
}

static void editor_save_and_cancel(void) {
    struct game_variant original, loaded;
    const int32_t profile=(int32_t)FLAG(_saved_game_file_index_valid_bit);
    build_game_variant_slayer(&original);
    playlist_profile_save(profile,&original);
    player_ui_begin_editing_profile(profile);
    performance_variant_set_flags(&player_ui_globals.edit_profile.current.variant,39);
    assert(player_ui_edit_profile_is_dirty());
    player_ui_end_editing_profile();
    assert(player_ui_globals.edit_profile_index==NONE);
    assert(playlist_profile_get(profile,&loaded) && performance_variant_get_flags(&loaded)==0);
    player_ui_begin_editing_profile(profile);
    assert(performance_variant_get_flags(&player_ui_globals.edit_profile.current.variant)==0);
    performance_variant_set_flags(&player_ui_globals.edit_profile.current.variant,4);
    assert(player_ui_save_profile() && player_ui_globals.edit_profile_index==NONE);
    assert(playlist_profile_get(profile,&loaded) && performance_variant_get_flags(&loaded)==4);
    /* The default-type rename/save-as path must retain the new flags too. */
    player_ui_begin_editing_profile(profile | FLAG(_saved_game_file_index_read_only_bit));
    performance_variant_set_flags(&player_ui_globals.edit_profile.current.variant,39);
    player_ui_globals.edit_profile.current.variant.human_readable_game_description[0]='C';
    assert(player_ui_save_profile());
    assert(playlist_profile_get(profile | 2,&loaded) && performance_variant_get_flags(&loaded)==39);
    assert(loaded.human_readable_game_description[0]=='C');
    assert(playlist_profile_get(profile,&loaded) && performance_variant_get_flags(&loaded)==4);
    /* Fiesta uses the real Item Options setter, dirty comparison and Save. */
    player_ui_begin_editing_profile(profile);
    assert(starting_equipment_set(player_ui_get_edit_playlist_profile(), _starting_equipment_fiesta));
    assert(player_ui_edit_profile_is_dirty());
    player_ui_end_editing_profile();
    assert(playlist_profile_get(profile,&loaded) && starting_equipment_get(&loaded)!=_starting_equipment_fiesta);
    player_ui_begin_editing_profile(profile);
    assert(starting_equipment_set(player_ui_get_edit_playlist_profile(), _starting_equipment_fiesta));
    assert(player_ui_save_profile());
    assert(playlist_profile_get(profile,&loaded) && starting_equipment_get(&loaded)==_starting_equipment_fiesta);
    assert(performance_variant_get_flags(&loaded)==132);
    /* Camo follows the existing dirty/Save/Cancel flow without a new file. */
    player_ui_begin_editing_profile(profile);
    performance_variant_set_flags(player_ui_get_edit_playlist_profile(),388);
    assert(player_ui_edit_profile_is_dirty());
    player_ui_end_editing_profile();
    assert(playlist_profile_get(profile,&loaded) && performance_variant_get_flags(&loaded)==132);
    player_ui_begin_editing_profile(profile);
    performance_variant_set_flags(player_ui_get_edit_playlist_profile(),388);
    assert(player_ui_save_profile());
    assert(playlist_profile_get(profile,&loaded) && performance_variant_get_flags(&loaded)==388);
}

static void selecting_game_engine(void) {
    const int engines[]={game_engine_ctf,game_engine_king,game_engine_slayer,game_engine_oddball,game_engine_race};
    const int32_t profile=(int32_t)FLAG(_saved_game_file_index_valid_bit);
    struct widget_instance list={0}, item={0};
    struct event_record event={0};
    boolean deleted=FALSE;
    struct game_variant original,loaded;
    list.type=3; item.parent=&list;
    for (unsigned flags=0;flags<=511;flags++) {
        build_game_variant_slayer(&original);
        playlist_profile_save(profile,&original);
        player_ui_begin_editing_profile(profile);
        performance_variant_set_flags(player_ui_get_edit_playlist_profile(),flags);
        /* The Step 1 choices reset only mode-specific rules, including when
         * revisiting a prior mode; every practice choice must survive. */
        for (unsigned selection=0;selection<sizeof(engines)/sizeof(engines[0]);selection++) {
            list.data3C.selected_index=(short)selection;
            assert(playlist_profile_set_game_engine(&item,&event,&deleted));
            assert(player_ui_get_edit_playlist_profile()->game_engine_index==engines[selection]);
            assert(performance_variant_get_flags(player_ui_get_edit_playlist_profile())==flags);
        }
        assert(player_ui_save_profile());
        assert(playlist_profile_get(profile,&loaded));
        assert(loaded.game_engine_index==game_engine_race && performance_variant_get_flags(&loaded)==flags);
    }
}

int main(void) { format_and_default(); input_delay_duration(); starting_equipment_choices(); persistence(); editor_dirty(); editor_save_and_cancel(); selecting_game_engine(); expanded_weapon_sets(); self_sound_modes(); return 0; }
'''


class PerformanceVariantsTest(unittest.TestCase):
    def test_real_variant_and_playlist_flow(self):
        engine = (ROOT / "source/game/game_engine.h").read_text()
        playlist = (ROOT / "source/saved games/playlist_profile.c").read_text()
        playlist_private = playlist[playlist.index("/* ---------- private code */"):]
        declarations = "\n".join(block(engine, signature) + ";" for signature in (
            "struct universal_variant\n", "struct ctf_variant\n", "struct slayer_variant\n",
            "struct king_variant\n", "struct oddball_variant\n", "struct race_variant\n",
            "union game_engine_variant\n", "struct game_variant\n"))
        playlist_declarations = "\n".join(block(playlist, signature) + ";" for signature in (
            "struct playlist_profile_write_request\n", "struct playlist_profile_runtime_globals_prefix\n"))
        engine_source = (ROOT / "source/game/game_engine.c").read_text()
        functions = [block(engine_source, "void game_engine_variant_cleanup(\n")]
        functions += [block(playlist_private, name) for name in (
            "static boolean playlist_profile_read(\n",
            "static unsigned long __stdcall playlist_profile_write_thread_proc(\n",
            "static void playlist_profile_write(\n")]
        functions += [block(playlist, name) for name in (
            "boolean playlist_profile_get_from_path(\n", "boolean playlist_profile_get(\n", "void playlist_profile_save(\n")]
        player_ui = (ROOT / "source/interface/player_ui.c").read_text()
        functions += [block(player_ui[player_ui.index("/* ---------- private code */"):], "static void clear_profile_edit_data(\n")]
        functions += [block(player_ui, name) for name in (
            "boolean player_ui_edit_profile_is_dirty(\n", "void player_ui_begin_editing_profile(\n",
            "void player_ui_end_editing_profile(\n", "boolean player_ui_save_profile(\n")]
        handlers = (ROOT / "source/interface/ui_widget_event_handler_functions.c").read_text()
        functions += [block(handlers[handlers.index("/* ---------- private code */"):], "static boolean playlist_profile_set_game_engine(\n")]
        generated = PREFIX.replace("/* VARIANT DECLARATIONS */", declarations)
        generated = generated.replace("/* WEAPON SET DECLARATIONS */", block(engine_source, "enum game_engine_weapons\n") + ";")
        generated = generated.replace("/* PLAYLIST DECLARATIONS */", playlist_declarations)
        generated = generated.replace("/* PRODUCTION FUNCTIONS */", "\n".join(functions))
        generated = re.sub(r"\bunsigned long\b", "uint32_t", generated)
        generated = re.sub(r"\blong\b", "int32_t", generated)
        generated = re.sub(r"\bwchar_t\b", "game_wchar_t", generated) + HARNESS
        with tempfile.TemporaryDirectory() as directory:
            fixture = Path(directory) / "variants.c"
            executable = Path(directory) / ("variants.exe" if sys.platform == "win32" else "variants")
            fixture.write_text(generated)
            compiler = shutil.which("clang") or shutil.which("cc")
            if not compiler:
                self.fail("A native C compiler is required")
            flags = ["-D_CRT_SECURE_NO_WARNINGS"] if sys.platform == "win32" else []
            subprocess.run([compiler, "-std=c11", "-Wall", "-Wextra", "-Werror", "-Wno-unused-parameter", *flags,
                            "-I", str(ROOT / "source"), str(fixture), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)


if __name__ == "__main__":
    unittest.main()
