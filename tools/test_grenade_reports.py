"""The host takes a client's grenade damage from a grenade, each grenade once.

A client reports what its own grenades hit. The host used to take those
reports from any player who held a grenade, as often as the rate limit allowed,
so a modified client holding one grenade could deal grenade damage without end.

The functions that decide it come from production `network_damage.c`: what a
player's grenades can deal, what pays for a report, the rate limit and the
note of a throw. The game around them is a stand-in: two grenade types whose
damage is listed in a table, a clock, and one unit per player. This is not a
live network test; a two-machine game still has to show that the host's copy
of a player throws when the player does.
"""
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

from tools.test_network_pings import block

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "port/linux/game/network_damage.c"

PREFIX = r'''
#include <assert.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
typedef unsigned char byte;
typedef int boolean;
typedef float real;
typedef struct { real x, y, z; } real_point3d;
typedef struct { real i, j, k; } real_vector3d;
#define TRUE 1
#define FALSE 0
#define NONE (-1)
#define MIN(a,b) ((a)<(b)?(a):(b))
#define MAX(a,b) ((a)>(b)?(a):(b))
#define FLAG(bit) (1u<<(bit))
#define TEST_FLAG(flags,bit) (((flags)&FLAG(bit))!=0)
#define SET_FLAG(flags,bit,value) ((flags)=(value) ? ((flags)|FLAG(bit)) : ((flags)&~FLAG(bit)))
#define csmemset memset
#define DATUM_INDEX_TO_ABSOLUTE_INDEX(index) ((int32_t)((uint32_t)(index)&0xffff))
#define TAG_BLOCK_GET_ELEMENT(block,index,type) (&((type *)(block)->address)[index])
enum { TICKS_PER_SECOND=30, MAXIMUM_TRACKED_PLAYERS=4, NUMBER_OF_UNIT_GRENADE_TYPES=2,
    _game_connection_local=0, _game_connection_network_client, _game_connection_network_server };
struct tag_reference { int32_t index; };
struct tag_block { int32_t count; void *address; };
struct game_globals_grenade { struct tag_reference projectile; };
struct game_globals { struct tag_block grenades, falling_damage; };
struct unit_datum { struct { int32_t player_index; signed char grenade_counts[NUMBER_OF_UNIT_GRENADE_TYPES]; } unit; };
struct player_datum { int32_t unit_index; };
static struct { boolean infinite_ammo; } cheat;
enum { _error_silent = 2 };
static int unseen_logged, refused_logged;
static void error(short priority, char const *format, ...) {
    assert(priority == _error_silent);
    if (strstr(format, "is refused")) refused_logged++; else unseen_logged++;
}

/* the stand-in game */
enum { FRAG, PLASMA,
    FRAG_PROJECTILE=100, PLASMA_PROJECTILE, ROCKET_LAUNCHER=200,
    FRAG_EXPLOSION=1, FRAG_SHOCK_WAVE, FRAG_IMPACT, PLASMA_EXPLOSION, PLASMA_SHOCK_WAVE, PLASMA_ATTACHED,
    ROCKET_EXPLOSION, VEHICLE_COLLISION };
static int32_t now, connection = _game_connection_network_server;
static boolean infinite_grenades, rocket_deals_frag_explosion;
static struct unit_datum units[MAXIMUM_TRACKED_PLAYERS];
static struct player_datum players[MAXIMUM_TRACKED_PLAYERS];
static struct game_globals_grenade grenades[NUMBER_OF_UNIT_GRENADE_TYPES] = {{{FRAG_PROJECTILE}}, {{PLASMA_PROJECTILE}}};
static struct game_globals globals = {{NUMBER_OF_UNIT_GRENADE_TYPES, grenades}, {0, NULL}};
static int32_t game_time_get(void) { return now; }
static int32_t game_connection(void) { return connection; }
static struct game_globals *scenario_get_game_globals(void) { return &globals; }
static boolean game_engine_infinite_grenades(int32_t player_index) { (void)player_index; return infinite_grenades; }
static struct player_datum *distributed_player(short index) { return &players[index]; }
static int32_t distributed_living_unit(struct player_datum const *player) { return player->unit_index; }
static struct unit_datum *unit_get(int32_t index) { assert(index >= 0 && index < MAXIMUM_TRACKED_PLAYERS); return &units[index]; }
/* DECLARATIONS */
/* what each grenade and weapon deals, as the tags would have it */
static real distributed_source_deals(int32_t source, int32_t damage, boolean grenade, byte *kinds, struct damage_reach *reach) {
    boolean area = FALSE, point = FALSE;
    if (source == FRAG_PROJECTILE) { area = damage == FRAG_EXPLOSION || damage == FRAG_SHOCK_WAVE; point = damage == FRAG_IMPACT; }
    if (source == PLASMA_PROJECTILE) { area = damage == PLASMA_EXPLOSION || damage == PLASMA_SHOCK_WAVE; point = damage == PLASMA_ATTACHED; }
    if (source == ROCKET_LAUNCHER) area = damage == ROCKET_EXPLOSION || (rocket_deals_frag_explosion && damage == FRAG_EXPLOSION);
    *kinds = (byte)((area ? FLAG(_damage_source_area_bit) : 0) | (point ? FLAG(_damage_source_impact_bit) : 0));
    reach->distance = -1.0f; reach->ticks = 0.0f; reach->carried_ticks = 0.0f;
    return *kinds ? (grenade ? (real)GRENADE_HITS_PER_SECOND : 2.0f) : 0.0f;
}
/* what network_damage_new_game clears besides */
static short damage_event_count, damage_report_count;
static boolean damage_dealing_report, damage_replaying_kill;
static struct { int32_t time; } damage_history[TARGET_HISTORY_TICKS], damage_trails[MAXIMUM_TRACKED_PLAYERS][PLAYER_TRAIL_POINTS];
static struct { int32_t source_index; } damage_rate_cache[DAMAGE_RATE_CACHE_SIZE];
/* FUNCTIONS */
'''

HARNESS = r'''
#define PLAYER 1
static void new_game(void) {
    now = 0; connection = _game_connection_network_server; infinite_grenades = rocket_deals_frag_explosion = FALSE;
    unseen_logged = refused_logged = 0;
    memset(units, 0, sizeof(units));
    for (int index = 0; index < MAXIMUM_TRACKED_PLAYERS; index++) { players[index].unit_index = index; units[index].unit.player_index = index; }
    network_damage_new_game();
}
/* the host's tick: its clock, and what each living player's unit holds (distributed_note_weapons) */
static void ticks(int count) {
    while (count-- > 0) {
        now++;
        for (short index = 0; index < MAXIMUM_TRACKED_PLAYERS; index++)
            if (players[index].unit_index != NONE) distributed_note_grenades(index, players[index].unit_index);
    }
}
/* the unit throws, as the host's game has it (unit_throw_grenade_move_to_hand): one less, and noted */
static void throws(short player, short type) {
    assert(units[player].unit.grenade_counts[type] > 0);
    units[player].unit.grenade_counts[type]--;
    network_damage_note_grenade(player, type);
}
/* a report, as distributed_report_valid takes it: damage the player can deal, a grenade's from a grenade, paid for */
static boolean report_from(short player, int32_t damage, int32_t object, real where, boolean explosion) {
    struct distributed_hit_report report;
    byte kinds, grenade_types;
    struct damage_reach reach;
    real rate;
    memset(&report, 0, sizeof(report));
    report.object_index = object; report.damage.definition_index = damage;
    report.damage.epicenter.x = report.damage.origin.x = where;
    rate = distributed_player_deals(player, damage, &kinds, &reach, &grenade_types);
    return rate > 0.0f && distributed_report_taken(player, &report, rate, explosion, TRUE, grenade_types);
}
static boolean report(int32_t damage, int32_t object, real where, boolean explosion) {
    return report_from(PLAYER, damage, object, where, explosion);
}
#define HELD(type) (units[PLAYER].unit.grenade_counts[type])

/* The fault: a player who only holds a grenade dealt its damage without end. */
static void holding(void) {
    new_game(); HELD(FRAG) = 1; ticks(1);
    /* One held grenade is one explosion, with all its hits, and the unit no longer has it. */
    assert(report(FRAG_EXPLOSION, 10, 1.0f, TRUE) && HELD(FRAG) == 0);
    assert(report(FRAG_EXPLOSION, 11, 1.0f, TRUE) && report(FRAG_SHOCK_WAVE, 10, 1.0f, TRUE));
    for (int second = 1; second <= 12; second++) {
        ticks(TICKS_PER_SECOND);
        assert(!report(FRAG_EXPLOSION, 10, 1.0f + (real)second, TRUE));
        assert(!report(FRAG_SHOCK_WAVE, 10, 1.0f + (real)second, TRUE));
    }
    /* (the refusals reach the host's log every few seconds, not each) */
    assert(refused_logged == 4);
    /* Two held are two, and holding frags pays for no plasma grenade. */
    new_game(); HELD(FRAG) = 2; ticks(1);
    assert(!report(PLASMA_EXPLOSION, 10, 1.0f, TRUE));
    assert(report(FRAG_EXPLOSION, 10, 1.0f, TRUE) && HELD(FRAG) == 1);
    ticks(TICKS_PER_SECOND);
    assert(report(FRAG_EXPLOSION, 10, 2.0f, TRUE) && HELD(FRAG) == 0);
    ticks(TICKS_PER_SECOND);
    assert(!report(FRAG_EXPLOSION, 10, 3.0f, TRUE));
    /* A player who never had one deals none. */
    new_game(); ticks(1);
    assert(!report(FRAG_EXPLOSION, 10, 1.0f, TRUE) && !report(FRAG_IMPACT, 10, 1.0f, FALSE));
}
/* A grenade the host saw thrown: its explosion's hits and both its damages, and no held grenade taken. */
static void thrown(void) {
    new_game(); HELD(FRAG) = 2; ticks(1); throws(PLAYER, FRAG); ticks(45);
    for (int32_t object = 10; object < 16; object++)
        assert(report(FRAG_EXPLOSION, object, 1.0f, TRUE) && report(FRAG_SHOCK_WAVE, object, 1.0f, TRUE));
    assert(HELD(FRAG) == 1 && !unseen_logged && !refused_logged);
    /* No object is hit twice by one explosion. */
    assert(!report(FRAG_EXPLOSION, 10, 1.0f, TRUE));
    /* It bounces off a player before it goes off: that takes no grenade. */
    new_game(); HELD(FRAG) = 1; ticks(1); throws(PLAYER, FRAG); ticks(20);
    assert(report(FRAG_IMPACT, 10, 0.5f, FALSE));
    ticks(25);
    assert(report(FRAG_EXPLOSION, 10, 1.0f, TRUE) && report(FRAG_SHOCK_WAVE, 10, 1.0f, TRUE));
    /* Its thrower is dead by then, their unit gone. */
    new_game(); HELD(FRAG) = 1; ticks(1); throws(PLAYER, FRAG); ticks(5); players[PLAYER].unit_index = NONE; ticks(40);
    assert(report(FRAG_EXPLOSION, 10, 1.0f, TRUE) && report(FRAG_SHOCK_WAVE, 10, 1.0f, TRUE));
    /* Two thrown are two explosions, and a third that nothing pays for is refused. */
    new_game(); HELD(FRAG) = 2; throws(PLAYER, FRAG); ticks(30); throws(PLAYER, FRAG); ticks(30);
    assert(report(FRAG_EXPLOSION, 10, 1.0f, TRUE));
    ticks(30);
    assert(report(FRAG_EXPLOSION, 10, 2.0f, TRUE));
    ticks(30);
    assert(!report(FRAG_EXPLOSION, 10, 3.0f, TRUE));
    /* Another player's throw pays for nothing of this one's. */
    new_game(); units[2].unit.grenade_counts[FRAG] = 1; throws(2, FRAG); ticks(45);
    assert(!report(FRAG_EXPLOSION, 10, 1.0f, TRUE) && report_from(2, FRAG_EXPLOSION, 10, 1.0f, TRUE));
}
/* One explosion's reports reach the host on two of its ticks: still one grenade, and each hit once. */
static void two_ticks(void) {
    new_game(); HELD(FRAG) = 2; ticks(1); throws(PLAYER, FRAG); ticks(45);
    assert(report(FRAG_EXPLOSION, 10, 1.0f, TRUE) && report(FRAG_SHOCK_WAVE, 10, 1.0f, TRUE));
    ticks(7);
    assert(report(FRAG_EXPLOSION, 11, 1.0f, TRUE) && report(FRAG_SHOCK_WAVE, 11, 1.0f, TRUE) && HELD(FRAG) == 1);
    /* Said again on a later tick, a hit is another grenade's or nothing: here the one still held, gone off there too. */
    assert(report(FRAG_EXPLOSION, 10, 1.0f, TRUE) && HELD(FRAG) == 0);
    ticks(TICKS_PER_SECOND);
    assert(!report(FRAG_EXPLOSION, 10, 1.0f, TRUE));
    assert(report(FRAG_EXPLOSION, 11, 1.0f, TRUE));
    ticks(1);
    assert(!report(FRAG_EXPLOSION, 11, 1.0f, TRUE) && !report(FRAG_EXPLOSION, 12, 2.0f, TRUE));
    /* It is remembered only as long as a report may be old. */
    new_game(); HELD(FRAG) = 1; ticks(1); throws(PLAYER, FRAG); ticks(45);
    assert(report(FRAG_EXPLOSION, 10, 1.0f, TRUE));
    ticks(GRENADE_EXPLOSION_TICKS + 1);
    assert(!report(FRAG_EXPLOSION, 11, 1.0f, TRUE));
}
/* A plasma grenade stuck to a player: its explosion, then its blow to what it sticks to, at one point. */
static void stuck(void) {
    new_game(); HELD(PLASMA) = 1; ticks(1); throws(PLAYER, PLASMA); ticks(60);
    assert(report(PLASMA_EXPLOSION, 10, 1.0f, TRUE) && report(PLASMA_SHOCK_WAVE, 10, 1.0f, TRUE));
    assert(report(PLASMA_ATTACHED, 10, 1.0f, FALSE));
    /* The same from a throw the host did not see. */
    new_game(); HELD(PLASMA) = 1; ticks(60);
    assert(report(PLASMA_EXPLOSION, 10, 1.0f, TRUE) && report(PLASMA_ATTACHED, 10, 1.0f, FALSE) && HELD(PLASMA) == 0);
    /* Holding one pays for an explosion, never for the blow alone, which takes no grenade and could be said without end. */
    new_game(); HELD(PLASMA) = 2; ticks(60);
    assert(!report(PLASMA_ATTACHED, 10, 1.0f, FALSE) && HELD(PLASMA) == 2);
}
/* The player threw as the host had them killed: the host saw no throw, and their unit is gone. */
static void died(void) {
    new_game(); HELD(FRAG) = 2; ticks(30); players[PLAYER].unit_index = NONE; ticks(50);
    assert(report(FRAG_EXPLOSION, 10, 1.0f, TRUE) && report(FRAG_SHOCK_WAVE, 10, 1.0f, TRUE));
    ticks(TICKS_PER_SECOND);
    assert(!report(FRAG_EXPLOSION, 10, 2.0f, TRUE));
    /* Ten seconds after they last held one, none. */
    new_game(); HELD(FRAG) = 1; ticks(30); players[PLAYER].unit_index = NONE; ticks(RECENT_WEAPON_TICKS + 1);
    assert(!report(FRAG_EXPLOSION, 10, 1.0f, TRUE));
}
/* The host missed the throw (the button never came): one of the grenades its copy still holds, no faster than throws go. */
static void unseen(void) {
    new_game(); HELD(FRAG) = 4; ticks(1);
    assert(report(FRAG_EXPLOSION, 10, 1.0f, TRUE) && HELD(FRAG) == 3);
    /* (the host's log says so once, not for each of the explosion's hits) */
    assert(report(FRAG_EXPLOSION, 11, 1.0f, TRUE) && unseen_logged == 1 && !refused_logged);
    ticks(GRENADE_UNSEEN_THROW_TICKS - 1);
    assert(!report(FRAG_EXPLOSION, 10, 2.0f, TRUE) && HELD(FRAG) == 3 && refused_logged == 1);
    ticks(1);
    assert(report(FRAG_EXPLOSION, 10, 2.0f, TRUE) && HELD(FRAG) == 2 && unseen_logged == 2);
    /* With infinite grenades the unit keeps its count, as when it throws. */
    new_game(); infinite_grenades = TRUE; HELD(FRAG) = 1; ticks(1);
    assert(report(FRAG_EXPLOSION, 10, 1.0f, TRUE) && HELD(FRAG) == 1);
    ticks(GRENADE_UNSEEN_THROW_TICKS);
    assert(report(FRAG_EXPLOSION, 10, 2.0f, TRUE) && HELD(FRAG) == 1);
}
/* A throw is good for ten seconds, in this game only, and only the host notes one. */
static void expiry(void) {
    new_game(); HELD(FRAG) = 1; throws(PLAYER, FRAG); ticks(RECENT_WEAPON_TICKS);
    assert(report(FRAG_EXPLOSION, 10, 1.0f, TRUE));
    new_game(); HELD(FRAG) = 1; throws(PLAYER, FRAG); ticks(RECENT_WEAPON_TICKS + 1);
    assert(!report(FRAG_EXPLOSION, 10, 1.0f, TRUE));
    new_game(); HELD(FRAG) = 1; throws(PLAYER, FRAG); network_damage_new_game(); ticks(45);
    assert(!report(FRAG_EXPLOSION, 10, 1.0f, TRUE));
    new_game(); HELD(FRAG) = 1; connection = _game_connection_network_client; throws(PLAYER, FRAG);
    connection = _game_connection_network_server; ticks(45);
    assert(!report(FRAG_EXPLOSION, 10, 1.0f, TRUE));
    /* More throws than are kept: the newest are. */
    new_game();
    for (int index = 0; index < MAXIMUM_GRENADE_THROWS + 3; index++) { HELD(FRAG) = 1; throws(PLAYER, FRAG); ticks(1); }
    for (int index = 0; index < MAXIMUM_GRENADE_THROWS; index++) { ticks(1); assert(report(FRAG_EXPLOSION, 10, (real)index, TRUE)); }
    ticks(1);
    assert(!report(FRAG_EXPLOSION, 10, 99.0f, TRUE));
}
/* Damage a weapon of theirs deals too needs no grenade, and other damage is as it was. */
static void weapons(void) {
    new_game(); ticks(1);
    damage_players[PLAYER].definition_indices[0] = ROCKET_LAUNCHER; damage_players[PLAYER].times[0] = now;
    assert(report(ROCKET_EXPLOSION, 10, 1.0f, TRUE) && !report(FRAG_EXPLOSION, 10, 1.0f, TRUE));
    rocket_deals_frag_explosion = TRUE;
    ticks(TICKS_PER_SECOND);
    assert(report(FRAG_EXPLOSION, 10, 2.0f, TRUE));
}
int main(int argc, char **argv) {
    assert(argc == 2);
    if (!strcmp(argv[1], "holding")) holding();
    else if (!strcmp(argv[1], "thrown")) thrown();
    else if (!strcmp(argv[1], "two_ticks")) two_ticks();
    else if (!strcmp(argv[1], "stuck")) stuck();
    else if (!strcmp(argv[1], "died")) died();
    else if (!strcmp(argv[1], "unseen")) unseen();
    else if (!strcmp(argv[1], "expiry")) expiry();
    else if (!strcmp(argv[1], "weapons")) weapons();
    else assert(0);
    puts("grenade reports fixture passed");
    return 0;
}
'''


def fixture(source):
    constants = block(source, "enum\n{\n\tMAXIMUM_DAMAGE_EVENTS_PER_TICK") + ";"
    kinds = block(source, "enum\n{\n\t/* a projectile's impact, or its detonation on what it sticks to") + ";"
    declarations = [constants, kinds] + [block(source, signature) + ";" for signature in (
        "struct distributed_damage\n", "struct distributed_hit_report\n", "struct damage_reach\n",
        "struct distributed_falling_damage\n")]
    declarations += [
        block(source, "static struct\n{\n\tlong definition_indices[MAXIMUM_RECENT_WEAPONS];") +
        " damage_players[MAXIMUM_TRACKED_PLAYERS];",
        block(source, "static struct\n{\n\tlong time;\n\tshort count;") + " damage_explosions[MAXIMUM_TRACKED_PLAYERS];",
        block(source, "static struct damage_grenade_explosion\n") +
        " damage_grenade_explosions[MAXIMUM_TRACKED_PLAYERS][MAXIMUM_GRENADE_EXPLOSIONS];",
        block(source, "struct damage_grenade_source\n") + ";",
        "static real distributed_source_deals(long source, long damage, boolean grenade, byte *kinds, "
        "struct damage_reach *reach);",
    ]
    functions = [block(source, signature) for signature in (
        "static void distributed_reach_combine(",
        "static short distributed_grenade_throw(",
        "static short distributed_grenade_held(",
        "static short distributed_grenade_explosion(",
        "static boolean distributed_grenade_source(",
        "static void distributed_grenade_spend(",
        "static void distributed_grenade_refused(",
        "static real distributed_player_deals(",
        "static void distributed_note_grenades(",
        "static boolean distributed_report_paid(",
        "static boolean distributed_report_taken(",
        "void network_damage_note_grenade(",
        "void network_damage_new_game(",
    )]
    text = PREFIX.replace("/* DECLARATIONS */", "\n".join(declarations)).replace(
        "/* FUNCTIONS */", "\n".join(functions)) + HARNESS
    # The game's C long is 32 bits; this host's may be 64.
    text = re.sub(r"\bunsigned long\b", "uint32_t", text)
    return re.sub(r"\blong\b", "int32_t", text)


def compile_fixture(source, folder, name):
    path = Path(folder) / f"{name}.c"
    path.write_text(fixture(source))
    executable = path.with_suffix("")
    compiled = subprocess.run([shutil.which("clang") or shutil.which("cc"), "-std=gnu11", "-O1", "-g", "-Wall",
                               "-Wextra", "-Werror", "-Wno-unused-function", "-Wno-unused-variable",
                               "-fsanitize=address,undefined", "-fno-sanitize-recover=undefined", str(path),
                               "-o", str(executable)], capture_output=True, text=True, timeout=120)
    if compiled.returncode:
        raise RuntimeError(compiled.stderr)
    return executable


def replace_once(source, old, new):
    if source.count(old) != 1:
        raise AssertionError(f"expected once: {old}")
    return source.replace(old, new)


@unittest.skipUnless(shutil.which("clang") or shutil.which("cc"), "C compiler required")
class GrenadeReportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.directory = tempfile.TemporaryDirectory(prefix="halo-grenade-reports-")
        try:
            cls.executable = compile_fixture(SOURCE.read_text(), cls.directory.name, "grenade_reports")
        except Exception:
            cls.directory.cleanup()
            raise

    @classmethod
    def tearDownClass(cls):
        cls.directory.cleanup()

    def run_case(self, scenario):
        result = subprocess.run([str(self.executable), scenario], capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_holding_a_grenade_deals_only_that_grenade(self): self.run_case("holding")
    def test_a_thrown_grenade_deals_its_explosion_once(self): self.run_case("thrown")
    def test_an_explosion_reported_on_two_ticks_is_one_grenade(self): self.run_case("two_ticks")
    def test_a_stuck_plasma_grenade_deals_its_blow_with_its_explosion(self): self.run_case("stuck")
    def test_a_grenade_thrown_as_its_thrower_died(self): self.run_case("died")
    def test_a_throw_the_host_missed_is_one_of_the_grenades_held(self): self.run_case("unseen")
    def test_a_throw_lasts_ten_seconds_and_one_game(self): self.run_case("expiry")
    def test_what_a_weapon_deals_needs_no_grenade(self): self.run_case("weapons")

    def test_the_old_rule_fails_these_cases(self):
        """Negative controls: each case must notice the fault it is for."""
        source = SOURCE.read_text()
        # A held grenade is never spent, as before: holding one deals explosions without end.
        never_spent = replace_once(source, "\t\t\t\tunit->unit.grenade_counts[grenade_type]--;\n", "\t\t\t\t;\n")
        never_spent = replace_once(
            never_spent, "\t\t\tif (!unit || unit->unit.grenade_counts[grenade_type] <= 0)\n"
            "\t\t\t\tdamage_players[player_index].grenade_times[grenade_type] = -RECENT_WEAPON_TICKS - 1;\n", "")
        never_spent = replace_once(
            never_spent, "\tif (game_time_get() - damage_players[player_index].unseen_throw_time < "
            "GRENADE_UNSEEN_THROW_TICKS)\n\t\treturn NONE;\n", "")
        # An explosion is remembered for its own tick only, as in OpenCE: its hits on a later tick need a grenade.
        forgotten = replace_once(source, "\tGRENADE_EXPLOSION_TICKS = REPORT_MAXIMUM_AGE_TICKS,",
                                 "\tGRENADE_EXPLOSION_TICKS = 0,")
        with tempfile.TemporaryDirectory(prefix="halo-grenade-controls-") as folder:
            for name, mutated, cases in (("never_spent", never_spent, ("holding", "unseen", "died")),
                                         ("forgotten", forgotten, ("two_ticks",))):
                executable = compile_fixture(mutated, folder, name)
                for case in cases:
                    result = subprocess.run([str(executable), case], capture_output=True, text=True, timeout=60)
                    self.assertNotEqual(result.returncode, 0, f"{name} passed {case}")

    def test_the_host_notes_a_throw_where_the_game_makes_one(self):
        units = (ROOT / "source/units/units.c").read_text()
        move_to_hand = block(units[units.rindex("static void unit_throw_grenade_move_to_hand("):],
                             "static void unit_throw_grenade_move_to_hand(")
        # After the count is taken and the grenade exists: the one place a player's grenade comes from.
        self.assertLess(move_to_hand.index("--unit->unit.grenade_counts[unit->unit.current_grenade_index];"),
                        move_to_hand.index("network_damage_note_grenade(unit_index, unit->unit.current_grenade_index);"))
        self.assertEqual(units.count("network_damage_note_grenade(unit_index"), 1)


if __name__ == "__main__":
    unittest.main()
