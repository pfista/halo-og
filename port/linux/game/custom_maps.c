/* Discover v5 multiplayer maps through the existing platform file API.
   Cache loading uses the basename and the cache's scenario tag index, so a
   custom map does not need to pretend its source scenario used a stock path. */
#include "cseries.h"
#include "cache/cache_files.h"
#include "halo_custom_maps.h"
#include "halo_expanded_cache.h"
#include "port_config.h"
#include "forge_layout.h"
#include "halo_ogmap.h"
#include <xtl.h>

static char *map_list[HALO_CUSTOM_MAP_LIMIT];
static char custom_names[HALO_CUSTOM_MAP_LIMIT][HALO_CUSTOM_MAP_NAME_SIZE];
static short map_count;
static int newer_map_shown;
/* A saved Forge layout is listed after its map, under the map's own name:
   everything that takes a map from the list takes this one too. Only its
   address, in here, tells the layout. */
static struct native_map_layout map_layouts[HALO_MAP_LAYOUT_LIMIT];
static int map_layout_count;

static char const *stock_names[] = {
    "beavercreek", "sidewinder", "damnation", "ratrace", "prisoner",
    "hangemhigh", "chillout", "carousel", "boardingaction", "bloodgulch",
    "wizard", "putput", "longest"
};

char const *native_map_basename(char const *map)
{
    char const *p, *name = map;
    if (!map) return "";
    for (p = map; *p; p++)
        if (*p == '\\' || *p == '/') name = p + 1;
    return name;
}

int native_map_is_custom(char const *map)
{
    unsigned int i;
    char const *name = native_map_basename(map);
    for (i = 0; i < NUMBEROF(stock_names); i++)
        if (!_stricmp(name, stock_names[i])) return FALSE;
    return name[0] != 0;
}

/* The menu and the campaign: files of the Xbox's own that are not
   multiplayer maps. */
static char const *retail_names[] = {
    "ui", "a10", "a30", "a50", "b30", "b40", "c10", "c20", "c40", "d20", "d40"
};

/* A converted community cache, by name: a map that is not one of the Xbox's
   multiplayer maps, its menu or a campaign level. Such content is authored
   beyond the Xbox's budgets, so its resource arenas may be the larger ones. */
int native_map_is_community(char const *map)
{
    unsigned int i;
    char const *name = native_map_basename(map);
    if (!native_map_is_custom(name)) return FALSE;
    for (i = 0; i < NUMBEROF(retail_names); i++)
        if (!_stricmp(name, retail_names[i])) return FALSE;
    return TRUE;
}

static unsigned long little_u32(unsigned char const *p)
{
    return (unsigned long)p[0] | (unsigned long)p[1] << 8 |
        (unsigned long)p[2] << 16 | (unsigned long)p[3] << 24;
}

int native_map_header_valid(unsigned char const *header, char const *filename)
{
    char name[32], build[32];
    unsigned long length;
    unsigned int i, name_length;
    if (memcmp(header, "daeh", 4) || memcmp(header + 0x7FC, "toof", 4) ||
        little_u32(header + 4) != 5 || header[0x60] != 1 || header[0x61] != 0 ||
        !memchr(header + 0x20, 0, 32) || !memchr(header + 0x40, 0, 32))
        return FALSE;
    memcpy(name, header + 0x20, 32);
    memcpy(build, header + 0x40, 32);
    length = little_u32(header + 8);
    if (length < 2048 || length > HALO_PORT_MULTIPLAYER_CACHE_SIZE ||
        !cache_files_build_region(build)) return FALSE;
    name_length = (unsigned int)strlen(name);
    if (!name_length || _strnicmp(filename, name, name_length) ||
        (_stricmp(filename + name_length, ".map") && _stricmp(filename + name_length, ".ogmap"))) return FALSE;
    for (i = 0; i < name_length; i++) {
        unsigned char c = (unsigned char)name[i];
        if (!((c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') ||
            (c >= '0' && c <= '9') || c == '_' || c == '-' || c == ' '))
            return FALSE;
    }
    return TRUE;
}

/* What a map's .ogmap says of it, by name: the menus ask again every frame.
   A map without one is remembered too, until the next look through the folders. */
static struct { char map[HALO_CUSTOM_MAP_NAME_SIZE]; struct ogmap info; } details[HALO_CUSTOM_MAP_LIMIT];
static int detail_count;

#ifdef HALO_MACOS
static int map_can_download(char const *map)
{
    unsigned int i;
    unsigned int length = (unsigned int)strlen(map);
    if (!native_map_is_custom(map) || !length || length >= HALO_CUSTOM_MAP_NAME_SIZE) return FALSE;
    for (i = 0; i < NUMBEROF(retail_names); i++)
        if (!_stricmp(map, retail_names[i])) return FALSE;
    for (i = 0; i < length; i++) {
        unsigned char c = (unsigned char)map[i];
        if (!((c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') ||
            (c >= '0' && c <= '9') || c == '_' || c == '-' || c == ' ')) return FALSE;
    }
    return TRUE;
}

/* The host's folder of downloaded maps, by the lowercase name it gives them. */
static HANDLE open_managed(char const *map, char const *extension, char *path, unsigned int capacity)
{
    int i, length = snprintf(path, capacity, "m:\\%s.%s", map, extension);
    if (length < 0 || (unsigned int)length >= capacity) return INVALID_HANDLE_VALUE;
    for (i = 0; i < length; i++)
        if (path[i] >= 'A' && path[i] <= 'Z') path[i] += 'a' - 'A';
    return CreateFileA(path, GENERIC_READ, 0, NULL, OPEN_EXISTING, 0, NULL);
}
#endif

/* The .ogmap the game plays for a map, and where it is. A file the player put
   in the maps folder goes before a downloaded one. */
static HANDLE open_ogmap(char const *map, char *path, unsigned int capacity)
{
    char const *name = native_map_basename(map);
    HANDLE file;
    int length;
    if (!native_map_is_community(name)) return INVALID_HANDLE_VALUE;
    length = snprintf(path, capacity, "%s%s.ogmap", cache_files_map_directory(), name);
    if (length < 0 || (unsigned int)length >= capacity) return INVALID_HANDLE_VALUE;
    file = CreateFileA(path, GENERIC_READ, 0, NULL, OPEN_EXISTING, 0, NULL);
#ifdef HALO_MACOS
    if (file == INVALID_HANDLE_VALUE && map_can_download(name)) {
        char directory[1024];
        HANDLE own;
        snprintf(path, capacity, "%s%s.map", cache_files_map_directory(), name);
        own = CreateFileA(path, GENERIC_READ, 0, NULL, OPEN_EXISTING, 0, NULL);
        if (own != INVALID_HANDLE_VALUE) CloseHandle(own);
        else if (halo_map_download_directory(directory, sizeof(directory))) {
            file = open_managed(name, "ogmap", path, capacity);
            /* The host has checked its bytes. */
            if (file != INVALID_HANDLE_VALUE && halo_map_download_request(name) != 1) {
                CloseHandle(file);
                file = INVALID_HANDLE_VALUE;
            }
        }
    }
#endif
    return file;
}

void *native_map_open_ogmap(char const *map)
{
    char path[256];
    return open_ogmap(map, path, sizeof(path));
}

static struct ogmap const *map_details(char const *map)
{
    static struct ogmap const none;
    char const *name = native_map_basename(map);
    HANDLE file;
    int i;
    if (!*name || strlen(name) >= HALO_CUSTOM_MAP_NAME_SIZE) return &none;
    for (i = 0; i < detail_count; i++)
        if (!_stricmp(details[i].map, name)) return &details[i].info;
    if (detail_count == HALO_CUSTOM_MAP_LIMIT) return &none;
    memset(&details[i], 0, sizeof(details[i]));
    strcpy(details[i].map, name);
    detail_count++;
    file = native_map_open_ogmap(name);
    if (file != INVALID_HANDLE_VALUE) {
        ogmap_read(file, &details[i].info);
        CloseHandle(file);
    }
    return &details[i].info;
}

char const *native_map_title(char const *map)
{
    char const *title = map_details(map)->title;
    return *title ? title : NULL;
}

char const *native_map_pack(char const *map)
{
    char const *pack = map_details(map)->pack;
    return *pack ? pack : NULL;
}

/* Packs stay together, each sorted by the title the player sees. */
static int map_compare(void const *a, void const *b)
{
    char const *left = *(char *const *)a, *right = *(char *const *)b;
    char const *left_title = native_map_title(left), *right_title = native_map_title(right);
    int order = _stricmp(map_details(left)->pack, map_details(right)->pack);
    if (!order) order = _stricmp(left_title ? left_title : left, right_title ? right_title : right);
    return order ? order : _stricmp(left, right);
}

int native_map_get_path(char const *map, char *path, unsigned int capacity)
{
    char const *name = native_map_basename(map);
    /* These private identities are never directory-discovered or advertised.
       Cache lookup resolves a logical map only after validated selection. */
    if (native_map_cache_current()->expanded &&
        !strcmp(name, native_map_cache_current()->physical_name)) {
        char const *selected_path = native_map_cache_current()->physical_path;
        unsigned int length = (unsigned int)strlen(selected_path);
        if (!length || length >= capacity) return FALSE;
        memcpy(path, selected_path, length + 1);
        return TRUE;
    }
    return native_map_get_original_path(map, path, capacity);
}

int native_map_get_original_path(char const *map, char *path, unsigned int capacity)
{
    char const *name = native_map_basename(map);
    HANDLE packed = open_ogmap(name, path, capacity);
    int length;
    if (packed != INVALID_HANDLE_VALUE) {
        CloseHandle(packed);
        return TRUE;
    }
    length = snprintf(path, capacity, "%s%s.map", cache_files_map_directory(), name);
    if (length < 0 || (unsigned int)length >= capacity) return FALSE;
#ifdef HALO_MACOS
    HANDLE file = CreateFileA(path, GENERIC_READ, 0, NULL, OPEN_EXISTING, 0, NULL);
    if (file != INVALID_HANDLE_VALUE) {
        CloseHandle(file);
        return TRUE;
    }
    if (map_can_download(name)) {
        char directory[1024], overlay[256];
        if (halo_map_download_directory(directory, sizeof(directory)) &&
            halo_map_download_request(name) == 1) {
            /* It may have become ready since the look for an .ogmap above. */
            file = open_managed(name, "ogmap", overlay, sizeof(overlay));
            if (file == INVALID_HANDLE_VALUE) file = open_managed(name, "map", overlay, sizeof(overlay));
            if (file != INVALID_HANDLE_VALUE) {
                CloseHandle(file);
                if (strlen(overlay) < capacity) strcpy(path, overlay);
            }
        }
    }
#endif
    return TRUE;
}

int native_map_download_pending(char const *map)
{
#ifdef HALO_MACOS
    char path[256];
    HANDLE file;
    int status;
    if (!map_can_download(native_map_basename(map)) || !native_map_get_original_path(map, path, sizeof(path))) return 0;
    file = CreateFileA(path, GENERIC_READ, 0, NULL, OPEN_EXISTING, 0, NULL);
    if (file != INVALID_HANDLE_VALUE) {
        CloseHandle(file);
        return 0;
    }
    status = halo_map_download_request(native_map_basename(map));
    return status == 2 ? status : 0;
#else
    (void)map;
    return 0;
#endif
}

static void discover_maps(char const *directory, char const *extension, int managed, int community, int digsite, int forge)
{
    WIN32_FIND_DATAA entry;
    HANDLE search;
    char pattern[256];
    short i;
#ifndef HALO_MACOS
    (void)managed;
#endif
    snprintf(pattern, sizeof(pattern), "%s*.%s", directory, extension);
    search = FindFirstFileA(pattern, &entry);
    if (search != INVALID_HANDLE_VALUE) {
        do {
            unsigned char header[2048];
            unsigned long read;
            HANDLE file;
            char path[256];
            struct ogmap info = {0};
            int duplicate = FALSE;
            if ((entry.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) ||
                strlen(entry.cFileName) + strlen(directory) >= sizeof(path))
                continue;
            snprintf(path, sizeof(path), "%s%s", directory, entry.cFileName);
            file = CreateFileA(path, GENERIC_READ, 0, NULL, OPEN_EXISTING, 0, NULL);
            if (file == INVALID_HANDLE_VALUE) continue;
            read = 0;
            if (!ReadFile(file, header, sizeof(header), &read, NULL)) read = 0;
            if (ogmap_name(entry.cFileName) && (!ogmap_read(file, &info) || info.map_size < sizeof(header))) read = 0;
            CloseHandle(file);
            if (info.newer && !newer_map_shown) {
                char message[256];
                void platform_show_message(char const *title, char const *text);
                newer_map_shown = TRUE;
                snprintf(message, sizeof(message), "%s was made for a newer version of Halo OG. Update the game to play it.",
                    entry.cFileName);
                platform_show_message("Newer map file", message);
            }
            if (read != sizeof(header) || !native_map_header_valid(header, entry.cFileName)) continue;
            if (!(!_stricmp(info.pack, HALO_DIGSITE_PACK) ? digsite : community)) continue;
            /* Forge layouts target one BSP. It checks the map itself too, for
               files that do not tell. */
            if (forge && info.sections > 1) continue;
            /* Stock caches are represented by the retail list. Do not let a
               hidden stock set reappear through directory discovery. */
            if (!native_map_is_custom((char *)header + 0x20)) continue;
#ifdef HALO_MACOS
            /* Only names whose complete bytes the host has verified against
               the approved catalog can enter the managed-map namespace. */
            if (managed) {
                unsigned int j;
                int canonical = TRUE;
                for (j = 0; entry.cFileName[j]; j++)
                    if (entry.cFileName[j] >= 'A' && entry.cFileName[j] <= 'Z') canonical = FALSE;
                if (!canonical || halo_map_download_request((char *)header + 0x20) != 1) continue;
            }
#endif
            for (i = 0; i < map_count; i++)
                if (!_stricmp(native_map_basename(map_list[i]), (char *)header + 0x20)) duplicate = TRUE;
            if (duplicate) continue;
            if (map_count == HALO_CUSTOM_MAP_LIMIT) {
                fprintf(stderr, "[maps] multiplayer map list is full (%d)\n", HALO_CUSTOM_MAP_LIMIT);
                break;
            }
            memcpy(custom_names[map_count], header + 0x20, HALO_CUSTOM_MAP_NAME_SIZE);
            map_list[map_count] = custom_names[map_count];
            map_count++;
        } while (FindNextFileA(search, &entry));
        CloseHandle(search);
    }
}

/* The picture and caption the Xbox menu has for one of its own maps, or -1. */
int native_map_stock_index(char const *map)
{
    unsigned int i;
    char const *name = native_map_basename(map);
    for (i = 0; i < NUMBEROF(stock_names); i++)
        if (!_stricmp(name, stock_names[i])) return (int)i;
    return -1;
}

struct native_map_layout const *native_map_list_layout(char const *entry)
{
    int i;
    for (i = 0; i < map_layout_count; i++)
        if (entry == map_layouts[i].map) return &map_layouts[i];
    return NULL;
}

static int layout_compare(void const *a, void const *b)
{
    struct native_map_layout const *left = a, *right = b;
    int order = memcmp(left->base, right->base, sizeof(left->base));
    return order ? order : left->slot - right->slot;
}

static void discover_layouts(void)
{
    WIN32_FIND_DATAA entry;
    HANDLE search = FindFirstFileA("u:\\forge-*.name", &entry);
    map_layout_count = 0;
    if (search == INVALID_HANDLE_VALUE) return;
    do {
        struct native_map_layout found;
        struct forge_layout layout;
        if (!forge_named_map(entry.cFileName, found.base, found.map, HALO_CUSTOM_MAP_NAME_SIZE)) continue;
        for (found.slot = 0; found.slot < FORGE_SLOT_COUNT; found.slot++) {
            if (map_layout_count == HALO_MAP_LAYOUT_LIMIT) break;
            if (!forge_load(&layout, found.base, found.slot) || !layout.count) continue;
            found.objects = layout.count;
            map_layouts[map_layout_count++] = found;
        }
    } while (FindNextFileA(search, &entry));
    CloseHandle(search);
    qsort(map_layouts, map_layout_count, sizeof(map_layouts[0]), layout_compare);
}

struct native_map_layout const *native_map_find_layout(char const *map, int slot)
{
    int i;
    discover_layouts();
    for (i = 0; i < map_layout_count; i++)
        if (map_layouts[i].slot == slot && !_stricmp(map_layouts[i].map, native_map_basename(map))) return &map_layouts[i];
    return NULL;
}

/* Each layout goes right after its map; one whose map is not listed stays out. */
static void list_layouts(void)
{
    int i, k;
    discover_layouts();
    for (i = map_layout_count - 1; i >= 0; i--)
        for (k = 0; k < map_count && map_count < HALO_CUSTOM_MAP_LIMIT; k++)
            if (!native_map_list_layout(map_list[k]) &&
                !_stricmp(native_map_basename(map_list[k]), map_layouts[i].map)) {
                memmove(map_list + k + 2, map_list + k + 1, (map_count - k - 1) * sizeof(map_list[0]));
                snprintf(map_layouts[i].map, sizeof(map_layouts[i].map), "%s", map_list[k]);
                map_list[k + 1] = map_layouts[i].map;
                map_count++;
                break;
            }
}

char **native_multiplayer_map_list(char **stock, short stock_count, int forge, short *count)
{
    short i, visible_stock_count;
    int community = config_boolean("maps.show_community");
    int digsite = config_boolean("maps.show_digsite");
    /* The menu calls this on reopening. Only complete, atomically published
       files are visible; no worker thread mutates these guest-side arrays. */
    map_count = config_boolean("maps.show_og") ? stock_count : 0;
    visible_stock_count = map_count;
    detail_count = 0;
    for (i = 0; i < map_count; i++) map_list[i] = stock[i];
    /* These preferences affect this host selection menu only. The load/join
       and approved download paths above never consult map visibility. */
    if (community || digsite)
    {
        /* Of the same map, its .ogmap goes first here and in the path above. */
        discover_maps(cache_files_map_directory(), "ogmap", FALSE, community, digsite, forge);
        discover_maps(cache_files_map_directory(), "map", FALSE, community, digsite, forge);
#ifdef HALO_MACOS
        {
            char directory[1024];
            if (halo_map_download_directory(directory, sizeof(directory))) {
                discover_maps("m:\\", "ogmap", TRUE, community, digsite, forge);
                discover_maps("m:\\", "map", TRUE, community, digsite, forge);
            }
        }
#endif
    }
    qsort(map_list + visible_stock_count, map_count - visible_stock_count, sizeof(map_list[0]), map_compare);
    /* An edited config or an absent community set must never leave the stock
       spinner with zero entries. This does not replace or unload any cache. */
    if (!map_count)
    {
        map_count = stock_count;
        for (i = 0; i < stock_count; i++) map_list[i] = stock[i];
    }
    /* Forge opens a map as it is; its own menu loads a layout. */
    if (forge) map_layout_count = 0;
    else list_layouts();
    *count = map_count;
    return map_list;
}
