"""Exercise Multiplayer menu labels and campaign admission on a host C compiler."""
from pathlib import Path
import subprocess
import tempfile
import unittest

from tools.test_network_pings import block

ROOT = Path(__file__).resolve().parents[1]

PREFIX = r'''
#include <assert.h>
#include <string.h>
#include <strings.h>
#include "halo_coop_protocol.h"

typedef int boolean;
#define NONE (-1)
#define FALSE 0
#define TRUE 1
#define NUMBEROF(a) ((int)(sizeof(a) / sizeof(*(a))))
#define VALID_INDEX(v,n) ((v) >= 0 && (v) < (n))
#define NUMBER_OF_GAME_DIFFICULTY_LEVELS 4
#define _stricmp strcasecmp
#define csstrcmp strcmp
static const char *tag_name_strip_path(const char *p) { return strrchr(p, '\\') + 1; }

struct network_player { short machine_index, controller_index, team_index; };
struct network_game {
    struct { char name[64]; } map;
    struct { short game_engine_index; } variant;
    short minimum_players, maximum_players, maximum_teams, machine_count, player_count, difficulty;
    struct network_player players[16];
    struct { short machine_index; } machines[16];
};
'''

CHECKS = r'''
int main(void)
{
    struct network_game game = {0};
    assert(HALO_COOP_PLAYERS == 2 && sizeof(NETWORK_COOP_HELLO) - 1 == 16);
    assert(HALO_COOP_ADVERTISED_VERSION != 20007);
    assert(network_coop_level(NULL) == NONE && network_coop_level("") == NONE);
    assert(network_coop_level("bloodgulch") == NONE && network_coop_level("other\\a30") == NONE);
    assert(network_coop_level("A30") == 1);
    assert(!network_coop_session(NULL) && !network_coop_roster_valid(NULL, FALSE));
    for (int i = 0; i < NUMBEROF(game.players); ++i) {
        game.players[i].machine_index = NONE;
        game.machines[i].machine_index = NONE;
    }
    game.minimum_players = game.maximum_players = 2;
    game.maximum_teams = 1;
    game.machine_count = game.player_count = 1;
    game.machines[0].machine_index = game.players[0].machine_index = 0;
    strcpy(game.map.name, main_get_solo_level_name(0));
    assert(network_coop_roster_valid(&game, FALSE) && !network_coop_roster_valid(&game, TRUE));
    game.machine_count = 2;
    game.machines[3].machine_index = 3;
    assert(!network_coop_roster_valid(&game, TRUE));
    game.player_count = 2;
    game.players[2].machine_index = 3;
    for (short i = 0; i < 10; ++i) {
        strcpy(game.map.name, main_get_solo_level_name(i));
        assert(network_coop_level(game.map.name) == i);
        assert(network_coop_level(tag_name_strip_path(game.map.name)) == i);
        assert(network_coop_session(&game));
        for (short d = 0; d < 4; ++d) {
            game.difficulty = d;
            assert(network_coop_roster_valid(&game, TRUE));
        }
    }
    struct network_game invalid;
#define REJECT(edit) do { invalid = game; edit; assert(!network_coop_roster_valid(&invalid, FALSE)); } while (0)
    REJECT(invalid.machine_count = 3);
    REJECT(invalid.player_count = 3);
    REJECT(invalid.players[1].machine_index = 1);
    REJECT(invalid.players[2].machine_index = 0);
    REJECT(invalid.players[2].machine_index = 16);
    REJECT(invalid.machines[3].machine_index = NONE);
    REJECT(invalid.players[2].controller_index = 4);
    REJECT(invalid.players[2].team_index = 1);
    REJECT(invalid.maximum_players = 4);
    REJECT(invalid.minimum_players = 1);
    REJECT(invalid.maximum_teams = 2);
    REJECT(invalid.difficulty = -1);
    REJECT(invalid.difficulty = 4);
    REJECT(invalid.variant.game_engine_index = 1);
    assert(!network_coop_session(&invalid));
    REJECT(strcpy(invalid.map.name, "a30"));
    REJECT(memset(invalid.map.name, 'x', sizeof(invalid.map.name)));
    REJECT(strcpy(invalid.map.name, "levels\\test\\bloodgulch\\bloodgulch"));
    assert(!network_coop_session(&invalid));
    return 0;
}
'''


def menu_label_fixture():
    menu = (ROOT / "source/interface/online_coop_menu.inc").read_text()
    text = (ROOT / "source/text/text_group.c").read_text()
    return "\n".join([block(menu, "enum { _coop_label") + ";", r'''
#include <stddef.h>
#define NONE (-1)
struct string_list_entry { struct { long size; void *address; } string; };
static struct string_list_entry entries[_coop_string_count];
static struct string_list { struct { long count; struct string_list_entry *address; } strings; }
    labels = {{_coop_string_count, entries}};
#define unicode_string_list_definition_get(index) (&labels)
#define TAG_BLOCK_GET_ELEMENT(block, index, type) (&(block)->address[index])
#define fallback_string(tag, index) NULL
static size_t ustrlen(const wchar_t *text) {
    size_t size = 0;
    while (text[size]) size++;
    return size;
}
''', block(menu, "static void online_coop_initialize_labels("),
        block(text, "wchar_t *unicode_string_list_get_string("), r'''
int main(void)
{
    const wchar_t *expected[] = { L"ONLINE CO-OP", L"=VIEW", L"" };
    _Static_assert(sizeof(expected) / sizeof(*expected) == _coop_string_count, "check every co-op label");
    online_coop_initialize_labels(entries);
    for (short i = 0; i < _coop_string_count; i++) {
        size_t size = ustrlen(expected[i]) + 1;
        if (entries[i].string.size != (long)(size * sizeof(wchar_t))) return 1;
        /* The actual text lookup terminates the label in place, even if empty. */
        wchar_t *label = unicode_string_list_get_string(0, i);
        for (size_t j = 0; j < size; j++)
            if (label[j] != expected[i][j]) return 2;
    }
    return 0;
}
'''])


class OnlineCoopTests(unittest.TestCase):
    def test_multiplayer_menu_labels(self):
        with tempfile.TemporaryDirectory() as temp:
            exe = Path(temp) / "labels.exe"
            subprocess.run(["clang", "-std=c11", "-fshort-wchar", "-Wall", "-Werror",
                            "-x", "c", "-", "-o", str(exe)], input=menu_label_fixture(), text=True, check=True)
            subprocess.run([str(exe)], cwd=temp, check=True)

    def test_campaign_and_roster(self):
        main = (ROOT / "source/main/main.c").read_text()
        coop = (ROOT / "port/linux/game/network_coop.c").read_text()
        source = "\n".join([PREFIX, block(main, "static char const *scenario_paths[10]") + ";",
                            block(main, "char const *main_get_solo_level_name("),
                            block(coop, "short network_coop_level("),
                            block(coop, "boolean network_coop_session("),
                            block(coop, "boolean network_coop_roster_valid("), CHECKS])
        with tempfile.TemporaryDirectory() as temp:
            exe = Path(temp) / "admission"
            subprocess.run(["cc", "-std=c11", "-Wall", "-Werror", "-I", str(ROOT / "port/linux/include"),
                            "-x", "c", "-", "-o", str(exe)], input=source, text=True, check=True)
            subprocess.run([str(exe)], cwd=temp, check=True)


if __name__ == "__main__":
    unittest.main()
