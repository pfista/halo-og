#ifndef HALO_MATCH_STATS_H
#define HALO_MATCH_STATS_H

#if !defined(HALO_IOS) && (!defined(HALO_ANDROID) || defined(HALO_MACOS))
#define HALO_DESKTOP_STATS 1
#include <string.h>

/* Custom URLs are public launch actions only. Only a local menu click can
 * toggle an existing session. Never accept a credential or redirect here. */
enum stats_action {
    STATS_ACTION_NONE, STATS_ACTION_TOGGLE, STATS_ACTION_LINK, STATS_ACTION_TEST, STATS_ACTION_RETURN
};
static inline int stats_url_action(const char *url)
{
    if (url) {
        if (!strcmp(url, "halo-og://stats/link")) return STATS_ACTION_LINK;
        if (!strcmp(url, "halo-og://stats/test")) return STATS_ACTION_TEST;
        if (!strcmp(url, "halo-og://stats/return")) return STATS_ACTION_RETURN;
    }
    return STATS_ACTION_NONE;
}
#ifndef HALO_MACOS
int match_stats_receive_url(const char *url);
void platform_show_stats_window(void);
#endif
enum stats_link_state {
    STATS_OFF, STATS_WAITING, STATS_LINKED, STATS_TEST, STATS_PASSED, STATS_FAILED, STATS_OFFLINE
};
enum { STATS_MAX_PLAYERS = 32, STATS_USERNAME_MAX = 32 };
struct stats_line {
    int slot, machine, team, score, team_score, kills, assists, deaths;
};
struct stats_report {
    unsigned seed, round, flags;
    int host, mode, teams, preset, limit, seconds, local_slot, count;
    char map[128];
    struct stats_line players[STATS_MAX_PLAYERS];
};

int match_stats_command(const char *command, char *message, int capacity);
int match_stats_notice(char *message, int capacity);
int match_stats_linked(void);
/* One snapshot. Detail is the public comparison while waiting, the Discord
 * username while linked, or empty. Neither the proof nor session is exposed. */
int match_stats_state(char detail[STATS_USERNAME_MAX + 1]);
void match_stats_toggle(void);
void match_stats_update(void);
void match_stats_submit(const struct stats_report *report);
#endif
#endif
