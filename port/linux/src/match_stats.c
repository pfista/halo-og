#include "match_stats.h"
#ifdef HALO_DESKTOP_STATS
#include "game_directory.h"
#include "port_config.h"

#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <SDL3/SDL.h>

/* Keep the credential in memory and away from the configurable directory. */
#define STATS_API "https://stats.oghalo.com/api/"
static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;
static char session[65], status_text[160] = "Stats off. Choose Link Discord in Multiplayer settings.";
static char challenge[44], username[STATS_USERNAME_MAX + 1];
static unsigned generation;
static int busy, notice, link_state, open_browser;

struct stats_job {
    unsigned generation;
    int browser;
    char code[13], session[65];
    struct stats_report report;
};

static int encode_report(const struct stats_report *report, char *buffer, int capacity)
{
    const char *map = report->map;
    for (const char *p = map; *p; ++p)
        if (*p == '/' || *p == '\\') map = p + 1;
    if (!*map || strspn(map, "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_. -") != strlen(map))
        return 0;
    int length = snprintf(buffer, capacity,
        "{\"seed\":%u,\"round\":%u,\"host\":%s,\"map\":\"%s\",\"mode\":%d,\"teams\":%s,"
        "\"flags\":%u,\"preset\":%d,\"limit\":%d,\"seconds\":%d,\"slot\":%d,\"board\":[",
        report->seed, report->round, report->host ? "true" : "false", map, report->mode,
        report->teams ? "true" : "false", report->flags, report->preset, report->limit, report->seconds, report->local_slot);
    if (length < 0 || length >= capacity) return 0;
    for (int i = 0; i < report->count; ++i) {
        const struct stats_line *p = &report->players[i];
        int written = snprintf(buffer + length, capacity - length, "%s[%d,%d,%d,%d,%d,%d,%d,%d]",
            i ? "," : "", p->slot, p->machine, p->team, p->score, p->team_score, p->kills, p->assists, p->deaths);
        if (written < 0 || written >= capacity - length) return 0;
        length += written;
    }
    if (capacity - length < 3) return 0;
    memcpy(buffer + length, "]}", 3);
    return 1;
}

static int current_job(const struct stats_job *job)
{
    pthread_mutex_lock(&lock);
    int current = job->generation == generation;
    pthread_mutex_unlock(&lock);
    return current;
}

/* The browser sees only a public challenge. The proof never leaves the game
 * except in the Authorization header sent to the fixed stats origin. */
static int browser_link(struct stats_job *job, char *response, int capacity, int *status)
{
    char start[128] = {0}, proof[65] = {0};
    int retry = 0;
    int size = halo_directory_http("POST", STATS_API "device", NULL, "{}", start, sizeof(start), status, &retry);
    if (*status != 200 || size != 108 || start[64] != '.' ||
        strspn(start, "0123456789abcdef") != 64 ||
        strspn(start + 65, "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_-") != 43) return -1;
    memcpy(proof, start, 64);
    pthread_mutex_lock(&lock);
    if (generation == job->generation) {
        memcpy(challenge, start + 65, sizeof(challenge));
        open_browser = job->browser;
    }
    pthread_mutex_unlock(&lock);
    Uint64 started = SDL_GetTicks();
    while (current_job(job) && SDL_GetTicks() - started < 600000) {
        SDL_Delay(3000);
        if (!current_job(job)) break;
        size = halo_directory_http("POST", STATS_API "link", proof, "{\"device\":true,\"includeUsername\":true}",
            response, capacity, status, &retry);
        if (*status != 202 && *status != 0 && *status < 500) return size;
    }
    return -1;
}

/* Called under the lock. A previous Worker can still return just the token.
 * Validate the entire response before copying either part into live state. */
static int accept_link(const char *response, int size)
{
    int test = size >= 5 && !memcmp(response, "test:", 5);
    const char *token = response + (test ? 5 : 0);
    int length = size - (test ? 5 : 0);
    if (length < 64 || strspn(token, "0123456789abcdef") != 64) return 0;
    if (length != 64) {
        if (token[64] != '@' || length < 67 || length > 65 + STATS_USERNAME_MAX ||
            strspn(token + 65, "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_.") != (size_t)(length - 65))
            return 0;
    }
    memcpy(session, token, 64);
    snprintf(username, sizeof(username), "%s", length == 64 ? "" : token + 65);
    link_state = test ? STATS_TEST : STATS_LINKED;
    return 1;
}

static void clear_session(void)
{
    memset(session, 0, sizeof(session));
    memset(username, 0, sizeof(username));
}

static void *stats_worker(void *context)
{
    struct stats_job *job = context;
    char response[256] = {0}, body[4097];
    int status = 0, retry = 0, size = -1;
    int linking = job->browser || job->code[0] != 0;
    if (job->browser) {
        size = browser_link(job, response, sizeof(response), &status);
    } else if (linking) {
        snprintf(body, sizeof(body), "{\"code\":\"%s\",\"includeUsername\":true}", job->code);
        size = halo_directory_http("POST", STATS_API "link", NULL, body, response, sizeof(response), &status, &retry);
    } else if (encode_report(&job->report, body, sizeof(body))) {
        for (int attempt = 0; attempt < 4 && current_job(job); ++attempt) {
            size = halo_directory_http("POST", STATS_API "report", job->session, body,
                response, sizeof(response), &status, &retry);
            /* A client can reach postgame before the host's upload. */
            if ((status != 425 && status < 500 && status != 0) || attempt == 3) break;
            SDL_Delay(1000u << attempt);
        }
    }
    pthread_mutex_lock(&lock);
    if (generation == job->generation) {
        const char *message;
        if (linking) {
            open_browser = 0;
            challenge[0] = 0;
            if (status == 200 && accept_link(response, size)) {
                message = link_state == STATS_TEST ? "Private stats test linked for up to one hour. Nothing will be posted." :
                    "Stats linked for player one until you quit or type stats off (up to 24 hours).";
            } else {
                clear_session();
                link_state = STATS_FAILED;
                message = "Stats off. Link failed. Try again in Multiplayer settings.";
            }
        } else if (status == 401) {
            clear_session();
            link_state = STATS_FAILED;
            message = "Stats session expired. Link again at stats.oghalo.com.";
        } else if (status == 200 && size >= 0) {
            if (!strcmp(response, "Test accepted")) link_state = STATS_PASSED;
            message = link_state == STATS_PASSED ? "Private stats test passed. Match checked and discarded." :
                "Stats linked. Match submitted to stats.oghalo.com.";
        } else message = "Stats linked. Last match was not accepted or the host did not share it.";
        snprintf(status_text, sizeof(status_text), "%s", message);
        busy = 0;
        notice = 1;
    }
    pthread_mutex_unlock(&lock);
    free(job);
    return NULL;
}

/* Called under the lock. No engine pointers cross the thread boundary. */
static void start_job(struct stats_job *job)
{
    pthread_t thread;
    if (job) {
        job->generation = generation;
        memcpy(job->session, session, sizeof(session));
        if (pthread_create(&thread, NULL, stats_worker, job) == 0) {
            pthread_detach(thread);
            busy = 1;
            return;
        }
    }
    free(job);
    if (!session[0]) link_state = STATS_FAILED;
    snprintf(status_text, sizeof(status_text), "Stats request could not start.");
    notice = 1;
}

static void disconnect_locked(void)
{
    ++generation;
    busy = open_browser = 0;
    challenge[0] = 0;
    link_state = STATS_OFF;
    clear_session();
    snprintf(status_text, sizeof(status_text), "Stats off. No further matches will be sent.");
}

int match_stats_state(char detail[STATS_USERNAME_MAX + 1])
{
    pthread_mutex_lock(&lock);
    int state = link_state;
    if (state == STATS_WAITING && challenge[0]) {
        for (int i = 0; i < 6; ++i) {
            char c = challenge[i];
            detail[i] = c >= 'a' && c <= 'z' ? (char)(c - 'a' + 'A') : c;
        }
        detail[6] = 0;
    } else {
        memcpy(detail, username, sizeof(username));
    }
    pthread_mutex_unlock(&lock);
    return state;
}

static void stats_action(int action)
{
    pthread_mutex_lock(&lock);
    if (busy || session[0]) {
        if (action == STATS_ACTION_TOGGLE) disconnect_locked();
    } else if (!config_boolean("network.online")) {
        link_state = STATS_OFFLINE;
        snprintf(status_text, sizeof(status_text), "Stats requires online play.");
        notice = 1;
    } else {
        struct stats_job *job = calloc(1, sizeof(*job));
        if (job) job->browser = action;
        link_state = STATS_WAITING;
        start_job(job);
    }
    pthread_mutex_unlock(&lock);
}

void match_stats_toggle(void)
{
    stats_action(STATS_ACTION_TOGGLE);
}

#ifndef HALO_MACOS
/* The second instance hands the URL to the networking thread. Opening a
 * window and starting the browser flow both belong on the main thread. */
static int pending_action;
int match_stats_receive_url(const char *url)
{
    int action = stats_url_action(url);
    if (!action) return 0;
    pthread_mutex_lock(&lock);
    if (!pending_action || pending_action == STATS_ACTION_RETURN) pending_action = action;
    pthread_mutex_unlock(&lock);
    return 1;
}
#endif

/* Called on the main thread, including while the game menus are open. */
void match_stats_update(void)
{
    char url[100] = {0};
    pthread_mutex_lock(&lock);
#ifndef HALO_MACOS
    int action = pending_action;
    pending_action = 0;
#endif
    if (open_browser) {
        snprintf(url, sizeof(url), "https://stats.oghalo.com/#%s/%s",
            open_browser == STATS_ACTION_TEST ? "test" : "link", challenge);
        open_browser = 0;
    }
    pthread_mutex_unlock(&lock);
#ifdef HALO_MACOS
    extern int host_halo_stats_menu(int state, const char *detail, const char *url);
    char detail[STATS_USERNAME_MAX + 1];
    int state = match_stats_state(detail);
    int action = host_halo_stats_menu(state, detail, url);
#else
    if (action) platform_show_stats_window();
    if (url[0] && !SDL_OpenURL(url)) action = -1;
#endif
    if (action == STATS_ACTION_TOGGLE || action == STATS_ACTION_LINK || action == STATS_ACTION_TEST)
        stats_action(action);
    if (action < 0) {
        pthread_mutex_lock(&lock);
        if (link_state == STATS_WAITING) {
            disconnect_locked();
            link_state = STATS_FAILED;
            snprintf(status_text, sizeof(status_text), "Browser unavailable. Get a code at stats.oghalo.com.");
        }
        pthread_mutex_unlock(&lock);
    }
}

int match_stats_command(const char *command, char *message, int capacity)
{
    if (strncmp(command, "stats", 5) || (command[5] && command[5] != ' ')) return 0;
    pthread_mutex_lock(&lock);
    const char *text = status_text;
    if (!strcmp(command, "stats off")) {
        disconnect_locked();
    } else if (!strcmp(command, "stats")) {
        if (busy) text = "Stats request in progress.";
    } else if (!strncmp(command, "stats link ", 11) && strlen(command + 11) == 12 &&
        strspn(command + 11, "0123456789abcdefABCDEF") == 12) {
        if (!config_boolean("network.online")) text = "Stats requires online play.";
        else if (busy || session[0]) text = "Type stats off before linking again.";
        else {
            struct stats_job *job = calloc(1, sizeof(*job));
            if (job) memcpy(job->code, command + 11, sizeof(job->code));
            link_state = STATS_WAITING;
            start_job(job);
            if (busy) text = "Linking Discord...";
        }
    } else text = "Use stats, stats link CODE or stats off. Get a code at stats.oghalo.com.";
    snprintf(message, capacity, "%s", text);
    notice = 0;
    pthread_mutex_unlock(&lock);
    return 1;
}

int match_stats_notice(char *message, int capacity)
{
    pthread_mutex_lock(&lock);
    int pending = notice;
    if (pending) snprintf(message, capacity, "%s", status_text);
    notice = 0;
    pthread_mutex_unlock(&lock);
    return pending;
}

int match_stats_linked(void)
{
    pthread_mutex_lock(&lock);
    int linked = session[0] != 0;
    pthread_mutex_unlock(&lock);
    return linked;
}

void match_stats_submit(const struct stats_report *report)
{
    if (!config_boolean("network.online") || (report->host && !config_boolean("network.public_games"))) return;
    pthread_mutex_lock(&lock);
    if (session[0] && !busy) {
        struct stats_job *job = calloc(1, sizeof(*job));
        if (job) job->report = *report;
        start_job(job);
    }
    pthread_mutex_unlock(&lock);
}
#endif
