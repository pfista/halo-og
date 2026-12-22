"""Exercise the production postgame snapshot and HTTP worker without a live account."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
PORT = ROOT / "port/linux/src"

FIXTURE = r'''
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>
#include "match_stats.h"
#include "game_directory.h"
#include <stdatomic.h>

static int online = 1, public_host = 1, reports, role = 2, private_test;
static const char *link_suffix = "@public.user_1";
static int expired;
int config_boolean(const char *key) {
    return !strcmp(key, "network.online") ? online : public_host;
}
static atomic_int opened, polls;
static int raises, expect_test;
void platform_show_stats_window(void) { raises++; }
void SDL_Delay(unsigned ms) { (void)ms; usleep(1000); }
unsigned long long SDL_GetTicks(void) { return 42; }
int SDL_OpenURL(const char *url) {
    const char *prefix=expect_test ? "https://stats.oghalo.com/#test/" : "https://stats.oghalo.com/#link/";
    assert(!strncmp(url,prefix,strlen(prefix)) && strlen(url)==strlen(prefix)+43);
    assert(strspn(url+strlen(prefix),"b")==43);
    opened++;
    return 1;
}

int halo_directory_http(const char *method, const char *url, const char *token,
    const char *body, char *response, int capacity, int *status, int *retry) {
    assert(!strcmp(method,"POST") && capacity > 69);
    *status = 200;
    if (!strcmp(url,"https://stats.oghalo.com/api/device")) {
        assert(!token && !strcmp(body,"{}") && capacity>108);
        memset(response,'c',64); response[64]='.'; memset(response+65,'b',43); response[108]=0;
        return 108;
    }
    if (!strcmp(url,"https://stats.oghalo.com/api/link")) {
        if (token) {
            assert(strlen(token)==64 && strspn(token,"c")==64 && !strcmp(body,"{\"device\":true,\"includeUsername\":true}"));
            if (!opened || !polls++) { *status=202; return 0; }
        } else assert(!strcmp(body,"{\"code\":\"012345abcdef\",\"includeUsername\":true}"));
        int prefix = private_test ? 5 : 0;
        if (private_test) memcpy(response, "test:", prefix);
        memset(response+prefix, 'a', 64);
        strcpy(response+prefix+64,link_suffix);
        return (int)strlen(response);
    }
    assert(!strcmp(url,"https://stats.oghalo.com/api/report"));
    assert(token && strlen(token)==64 && strspn(token,"a")==64);
    if (expired) { *status=401; return 0; }
    if (private_test) {
        strcpy(response, "Test accepted");
        return (int)strlen(response);
    }
    if (++reports == 1) { *status=425; return 0; }
    puts(body);
    return 0;
}
enum { NONE=-1, _game_connection_network_server=2, game_engine_ctf=1, game_engine_race=5,
    _get_score_individual=0, _get_score_team=1, TICKS_PER_SECOND=30 };
struct network_game { unsigned random_seed, number_of_games_played; struct { char name[128]; } map; };
static struct network_game game_fixture = {2020, 0, {"levels\\test\\hangemhigh\\hangemhigh"}};
struct network_game *network_game_get_game(void) { return &game_fixture; }
int game_connection(void) { return role; }
int network_game_distributed_client(void) { return role==1; }
int game_time_get(void) { return 485*30; }
#define performance_variant_get_flags(v) (1 | 4 | 64 | 256 | 4096 | 8192)
#define game_engine_verified_profile(v,o) 26
#define DATUM_INDEX_TO_ABSOLUTE_INDEX(i) (i)
#define csstrncpy strncpy
static struct {int game_engine_index; struct {int teams, score_to_win;} universal_variant;} global_variant = {2,{1,50}};
struct player_datum {
    int local_player_index, team_index, quit_out_of_game;
    struct {int machine_index;} network_player_data;
    struct {int kills[1], assists[1], deaths;} statistics;
};
static struct player_datum player_data[] = {
    {0,0,0,{0},{{23},{6},22}}, {1,0,0,{0},{{27},{9},19}},
    {-1,1,0,{1},{{21},{4},26}}, {-1,1,0,{2},{{20},{5},24}}
};
static int score(int i,int team) {
    return team ? (player_data[i].team_index ? 41 : 50) : player_data[i].statistics.kills[0];
}
static struct engine {int (*get_player_score)(int,int);} engine = {score}, *game_engine = &engine;
struct data_iterator {int datum_index;};
#define data_iterator_new(i,data) ((i)->datum_index=-1)
static struct player_datum *data_iterator_next(struct data_iterator *i) {
    return ++i->datum_index < 4 ? player_data + i->datum_index : NULL;
}
/* CAPTURE */
/* Run the normal game loop's pre-pause input block. Calling the stats
 * updater directly would miss a handoff wired only into the error loop. */
static void input_frame_begin(void) {}
static void input_update(void) {}
static void input_abstraction_update(void) {}
static void shell_idle(void) {}
static void event_manager_update(void) {}
static void telnet_console_process(void) {}
static void pump_game_frame(void) {
    /* MAIN FRAME */
}
static void wait_notice(void) {
    char text[160];
    for (int i=0;i<2000;i++) {
        if (match_stats_notice(text,sizeof(text))) return;
        usleep(1000);
    }
    assert(0);
}
int main(void) {
    char text[160], check[STATS_USERNAME_MAX+1];
    game_engine_share_result();
    assert(!match_stats_linked() && reports==0);
    online=0;
    assert(match_stats_command("stats link 012345abcdef",text,sizeof(text)));
    assert(strstr(text,"requires"));
    online=1;
    assert(!match_stats_command("pb",text,sizeof(text)));
    assert(match_stats_command("stats link 012345abcdef",text,sizeof(text)));
    wait_notice();
    assert(match_stats_linked());
    assert(match_stats_state(check)==STATS_LINKED && !strcmp(check,"public.user_1"));
    public_host=0;
    game_engine_share_result();
    public_host=1;
    role=0;
    game_engine_share_result();
    role=2;
    game_engine_share_result();
    wait_notice();
    assert(reports==2);
    role=1;
    player_data[0].local_player_index=-1;
    player_data[2].local_player_index=0;
    game_engine_share_result();
    wait_notice();
    assert(reports==3 && match_stats_command("stats off",text,sizeof(text)));
    assert(!match_stats_linked());
    assert(match_stats_state(check)==STATS_OFF && !check[0]);
    private_test=1;
    link_suffix="@test_user";
    assert(match_stats_command("stats link 012345abcdef",text,sizeof(text)));
    wait_notice();
    assert(match_stats_linked() && match_stats_command("stats",text,sizeof(text)));
    assert(strstr(text,"Private stats test linked"));
    game_engine_share_result();
    wait_notice();
    assert(match_stats_command("stats",text,sizeof(text)));
    assert(strstr(text,"checked and discarded"));
    assert(match_stats_state(check)==STATS_PASSED && !strcmp(check,"test_user"));
    match_stats_toggle();
    assert(match_stats_state(check)==STATS_OFF && !check[0]);
    match_stats_toggle();
    for (int i=0; i<2000 && !opened; ++i) { pump_game_frame(); usleep(1000); }
    assert(opened==1);
    wait_notice();
    assert(match_stats_state(check)==STATS_TEST && polls>=2 && !strcmp(check,"test_user"));
    match_stats_toggle();
    match_stats_toggle();
    match_stats_toggle();
    usleep(10000);
    pump_game_frame();
    assert(match_stats_state(check)==STATS_OFF && !match_stats_linked() && opened==1);
    assert(!match_stats_receive_url(NULL));
    assert(!match_stats_receive_url("halo://stats/link"));
    assert(!match_stats_receive_url("halo-og://stats/return?code=abc"));
    assert(!match_stats_receive_url("halo-og://stats/link/anything"));
    assert(!match_stats_receive_url("halo-og://stats/off"));
    assert(match_stats_receive_url("halo-og://stats/return"));
    pump_game_frame();
    assert(raises==1 && match_stats_state(check)==STATS_OFF);
    online=0;
    assert(match_stats_receive_url("halo-og://stats/link"));
    pump_game_frame();
    assert(match_stats_state(check)==STATS_OFFLINE && opened==1);
    assert(match_stats_notice(text,sizeof(text)));
    online=1;
    opened=polls=0;
    expect_test=1;
    assert(match_stats_receive_url("halo-og://stats/test"));
    assert(match_stats_receive_url("halo-og://stats/link"));
    pump_game_frame();
    assert(match_stats_receive_url("halo-og://stats/test"));
    for (int i=0; i<2000 && !opened; ++i) { pump_game_frame(); usleep(1000); }
    assert(opened==1);
    wait_notice();
    assert(match_stats_state(check)==STATS_TEST);
    assert(match_stats_receive_url("halo-og://stats/return"));
    pump_game_frame();
    assert(match_stats_receive_url("halo-og://stats/link"));
    pump_game_frame();
    assert(match_stats_state(check)==STATS_TEST && opened==1);
    match_stats_toggle();
    opened=polls=expect_test=private_test=0;
    link_suffix="@abcdefghijklmnopqrstuvwxyz012345";
    assert(match_stats_receive_url("halo-og://stats/link"));
    for (int i=0; i<2000 && !opened; ++i) { pump_game_frame(); usleep(1000); }
    assert(opened==1);
    wait_notice();
    assert(match_stats_state(check)==STATS_LINKED && !strcmp(check,link_suffix+1));
    expired=1;
    game_engine_share_result();
    wait_notice();
    assert(match_stats_state(check)==STATS_FAILED && !check[0] && !match_stats_linked());
    const char *bad[]={"@a", "@", "@abcdefghijklmnopqrstuvwxyz0123456", "@fake\nuser", "@not@valid", ":bad"};
    for (int i=0;i<6;i++) {
        link_suffix=bad[i];
        assert(match_stats_command("stats link 012345abcdef",text,sizeof(text)));
        wait_notice();
        assert(match_stats_state(check)==STATS_FAILED && !check[0] && !match_stats_linked());
    }
    /* Older Workers have no suffix. Don't carry the previous name forward. */
    link_suffix="";
    assert(match_stats_command("stats link 012345abcdef",text,sizeof(text)));
    wait_notice();
    assert(match_stats_state(check)==STATS_LINKED && !check[0]);
    return 0;
}
'''


class MatchStats(unittest.TestCase):
    def test_link_and_compare(self):
        engine = (ROOT / "source/game/game_engine.c").read_text()
        start = engine.index("static void game_engine_share_result(")
        end = engine.index("\n}", start) + 2
        main = (ROOT / "source/main/main.c").read_text()
        loop = main.index("\nvoid main_loop(")
        frame = main[main.index("input_frame_begin();", loop):main.index("if (!shell_application_is_paused())", loop)]
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "SDL3").mkdir()
            (folder / "SDL3/SDL.h").write_text("typedef unsigned long long Uint64;\n"
                "void SDL_Delay(unsigned);\nUint64 SDL_GetTicks(void);\nint SDL_OpenURL(const char *);\n")
            fixture = folder / "fixture.c"
            fixture.write_text(FIXTURE.replace("/* CAPTURE */", engine[start:end]).replace("/* MAIN FRAME */", frame))
            binary = folder / "capture"
            subprocess.run([shutil.which("cc") or "clang", "-I", str(folder), "-I", str(PORT),
                            str(fixture), str(PORT / "match_stats.c"), "-pthread", "-o", str(binary)], check=True)
            host, client = map(json.loads, subprocess.check_output([binary], text=True).splitlines())
            self.assertEqual((host.pop("slot"), host.pop("host")), (0, True))
            self.assertEqual((client.pop("slot"), client.pop("host")), (2, False))
            self.assertEqual(host, client)
            self.assertEqual(host["map"], "hangemhigh")
            self.assertEqual(host["preset"], 26)
            self.assertEqual(host["seconds"], 480)
            self.assertEqual(host["board"][0], [0, 0, 0, 23, 50, 23, 6, 22])
            self.assertEqual(host["board"][2], [2, 1, 1, 21, 41, 21, 4, 26])
