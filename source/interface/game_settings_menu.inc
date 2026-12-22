/* Local device preferences, staged until Accept. Main-menu pages clone
 * retail widgets; gameplay uses the smaller, resident pause-menu assets. */
#include "../../port/linux/include/halo_contributors.h"
#include "../../port/linux/include/halo_original_credits.h"
#include "../../port/linux/src/match_stats.h"
#define DEVICE_SETTINGS_ENTRY "ui\\shell\\main_menu\\main_menu_item_settings"
#define DEVICE_PROFILE_PICKER "ui\\shell\\main_menu\\settings_select\\player_setup\\player_profile_select_screen"
#define DEVICE_OPTIONS_PREFIX "ui\\shell\\main_menu\\settings_select\\multiplayer_setup\\indicator_options_edit\\"
#define DEVICE_CHOOSER_PREFIX "ui\\shell\\main_menu\\multiplayer_type_select\\"
#define DEVICE_CONTROLS_PREFIX "ui\\shell\\main_menu\\settings_select\\player_setup\\player_profile_edit\\advanced_controls\\"
enum { _device_settings_initialize = 31990, _device_settings_accept,
    _device_settings_next, _device_settings_previous, _device_settings_enter_timer, _device_settings_cancel,
    _device_settings_about_next, _device_settings_about_previous, _device_settings_about_initialize, _device_settings_link_stats };
enum { _device_settings_chooser_preview = 31980, _device_settings_option_help };
enum { _ds_game, _ds_audio, _ds_video, _ds_timer, _ds_controller, _ds_multiplayer, _ds_map_packs, _ds_page_count };
enum { _ds_main, _ds_pause_1p, _ds_pause_2p, _ds_pause_4p, _ds_solo, _ds_coop, _ds_layout_count };
enum { _ds_settings_label, _ds_profile_label, _ds_game_label, _ds_about_label, _ds_audio_label,
    _ds_video_label, _ds_accept_label, _ds_back_help, _ds_audio_help,
    _ds_video_help, _ds_failure_help, _ds_partial_failure_help,
    _ds_timer_label, _ds_timer_help, _ds_timer_link_label, _ds_timer_link_help,
    _ds_select_key_label, _ds_accept_key_label, _ds_failure_brief, _ds_partial_failure_brief,
    _ds_about_heading, _ds_about_info, _ds_multiplayer_label, _ds_multiplayer_help,
    _ds_controller_label, _ds_controller_help, _ds_pause_timer_link_label,
    _ds_packs_label, _ds_packs_help, _ds_stats_label, _ds_stats_help, _ds_row_label_start,
    _ds_help_start = _ds_row_label_start + NUMBER_OF_DEVICE_SETTINGS,
    _ds_value_start = _ds_help_start + NUMBER_OF_DEVICE_SETTINGS };
static short const device_settings_choices[] = {_ds_audio, _ds_video, _ds_controller, _ds_multiplayer, _ds_map_packs};
#define DEVICE_SETTINGS_CHOICE_COUNT NUMBEROF(device_settings_choices)
/* Pause ends after Controller. NONE opens Timer Audio from either Audio page. */
enum { DEVICE_PAUSE_PAGE_COUNT = _ds_controller + 1, DEVICE_PAUSE_CHOICE_COUNT = 3 };
static short const device_settings_pause_audio[] = {_device_setting_master_volume, _device_setting_effects_volume, NONE};
static short const device_settings_deadzone_presets[] = {0, 3277, 6553, 9000, 9830, 13107, 16000};
static char const *const device_settings_deadzone_labels[] = {"0%", "10%", "20%", "Xbox", "30%", "40%", "49%"};
#ifdef HALO_DESKTOP_STATS
enum { DEVICE_STATS_LINK = 1 };
#else
enum { DEVICE_STATS_LINK = 0 };
#endif
enum { DEVICE_MULTIPLAYER_ROWS = 2 + DEVICE_STATS_LINK };
#define DEVICE_SETTINGS_MAX_PAGE_ROWS 7
#if defined(HALO_MACOS) && !defined(HALO_IOS)
static short const device_settings_page_counts[_ds_page_count] = {DEVICE_SETTINGS_CHOICE_COUNT, 6, 7, 7, 6, DEVICE_MULTIPLAYER_ROWS, 3};
#elif HALO_DEVICE_MOBILE
static short const device_settings_page_counts[_ds_page_count] = {DEVICE_SETTINGS_CHOICE_COUNT, 6, 7, 5, 5, DEVICE_MULTIPLAYER_ROWS, 3};
#else
static short const device_settings_page_counts[_ds_page_count] = {DEVICE_SETTINGS_CHOICE_COUNT, 6, 6, 7, 5, DEVICE_MULTIPLAYER_ROWS, 3};
#endif
/* A Pause page shows its settings and ACCEPT. One more setting than fits
 * belongs on a sub-page, as Audio's TIMER AUDIO; the rows are never squeezed. */
typedef char device_settings_pages_fit_a_pause_panel[
    DEVICE_SETTINGS_MAX_PAGE_ROWS + 1 <= NATIVE_PAUSE_MAXIMUM_ROWS ? 1 : -1];
static short const device_settings_page_rows[_ds_page_count][DEVICE_SETTINGS_MAX_PAGE_ROWS] = {
    {NONE, NONE, NONE, NONE, NONE},
    {_device_setting_master_volume, _device_setting_music_volume, _device_setting_effects_volume,
     _device_setting_dialogue_volume, NONE, _device_setting_menu_music},
#if HALO_DEVICE_MOBILE
#if defined(HALO_IOS)
    /* iOS always fills the screen and presents with the display, so Fullscreen
     * and VSync change nothing there and have no row. */
    {_device_setting_interpolation, _device_setting_direct_camera, _device_setting_frame_limit,
     _device_setting_render_height, _device_setting_asset_quality,
     _device_setting_timer_position, _device_setting_timer_scale},
#else
    /* Android has no windowed mode. */
    {_device_setting_vsync, _device_setting_interpolation, _device_setting_frame_limit,
     _device_setting_render_height, _device_setting_asset_quality,
     _device_setting_timer_position, _device_setting_timer_scale},
#endif
    {_device_setting_timer_volume, _device_setting_timer_countdown, _device_setting_timer_beeps,
     _device_setting_timer_minutes, _device_setting_timer_items},
#else
    {_device_setting_fullscreen, _device_setting_vsync, _device_setting_interpolation,
     _device_setting_asset_quality, _device_setting_render_height, _device_setting_frame_limit
#if defined(HALO_MACOS)
     , _device_setting_anti_aliasing
#endif
    },
    {_device_setting_timer_volume, _device_setting_timer_countdown, _device_setting_timer_beeps,
     _device_setting_timer_minutes, _device_setting_timer_items,
     _device_setting_timer_position, _device_setting_timer_scale},
#endif
    {_device_setting_look_sensitivity_horizontal, _device_setting_look_sensitivity_vertical,
     _device_setting_look_acceleration, _device_setting_left_stick_deadzone, _device_setting_right_stick_deadzone
#if defined(HALO_MACOS) && !defined(HALO_IOS)
     /* The Mac's Video page is full; this is a view-response choice, as the rows above are. */
     , _device_setting_direct_camera
#endif
    },
    {_device_setting_join_in_progress, _device_setting_show_default_game_types, NONE},
    {_device_setting_show_og_maps, _device_setting_show_community_maps, _device_setting_show_digsite_maps}};
static short device_settings_row_count(short layout, short page)
{
    if (layout != _ds_main && page == _ds_game) return DEVICE_PAUSE_CHOICE_COUNT;
    if (layout != _ds_main && page == _ds_audio) return NUMBEROF(device_settings_pause_audio);
    return device_settings_page_counts[page];
}

static short const *device_settings_rows(short layout, short page)
{
    return layout != _ds_main && page == _ds_audio ? device_settings_pause_audio : device_settings_page_rows[page];
}

static short const device_settings_page_titles[_ds_page_count] = {_ds_game_label, _ds_audio_label, _ds_video_label, _ds_timer_label, _ds_controller_label, _ds_multiplayer_label, _ds_packs_label};
static short const device_settings_page_help[_ds_page_count] = {_ds_back_help, _ds_audio_help, _ds_video_help, _ds_timer_help, _ds_controller_help, _ds_multiplayer_help, _ds_packs_help};
#define DEVICE_SETTINGS_STRING_COUNT (_ds_value_start + MAXIMUM_NUMBER_OF_LOCAL_PLAYERS * NUMBER_OF_DEVICE_SETTINGS)
static struct
{
    struct ui_widget_definition entry, settings_screen, settings_menu, settings_title;
    struct ui_widget_definition settings_preview, settings_picture, settings_description;
    struct ui_widget_definition settings_choice[3], screen[_ds_layout_count][_ds_page_count];
    struct ui_widget_definition about_screen, about_title, about_body;
    struct ui_widget_definition column[_ds_layout_count][_ds_page_count], choice[_ds_layout_count][DEVICE_SETTINGS_CHOICE_COUNT];
    struct ui_widget_definition timer_link[_ds_layout_count];
    struct ui_widget_definition stats_link;
    struct ui_widget_event_handler_reference stats_events[2];
    long stats_tag;
    struct ui_widget_definition heading[_ds_page_count], footer[_ds_page_count], row[NUMBER_OF_DEVICE_SETTINGS], accept;
    struct ui_widget_definition pause_styles[NUMBER_OF_NATIVE_PAUSE_STYLES];
    /* Split screen shows the same pages in the kit's smaller rows. */
    struct ui_widget_definition split_heading[_ds_page_count], split_row[NUMBER_OF_DEVICE_SETTINGS], split_accept;
    struct ui_widget_child_reference settings_children[4], settings_menu_children[3], settings_preview_children[2];
    struct ui_widget_child_reference about_children[3];
    struct ui_widget_game_data_input_reference settings_menu_input;
    struct ui_widget_child_reference screen_children[_ds_layout_count][_ds_page_count][5];
    struct ui_widget_child_reference column_children[_ds_layout_count][_ds_page_count][DEVICE_SETTINGS_MAX_PAGE_ROWS + 1];
    struct ui_widget_event_handler_reference entry_events[2], settings_events[3][2], about_events[7];
    struct ui_widget_event_handler_reference choice_events[_ds_layout_count][DEVICE_SETTINGS_CHOICE_COUNT][2];
    struct ui_widget_event_handler_reference timer_events[_ds_layout_count][2];
    struct ui_widget_event_handler_reference root_events[3], accept_events[2], row_events[5];
    struct string_list strings;
    struct string_list descriptions;
    struct string_list_entry description_entries[3];
    struct string_list_entry string_entries[DEVICE_SETTINGS_STRING_COUNT];
    wchar_t text[DEVICE_SETTINGS_STRING_COUNT][128];
    long entry_tag, settings_tag, about_tag, screen_tags[_ds_layout_count][_ds_page_count];
    long timer_tags[_ds_layout_count];
    char timer_names[_ds_layout_count][64];
    long row_tags[NUMBER_OF_DEVICE_SETTINGS], heading_tags[_ds_page_count], footer_tags[_ds_page_count], accept_tag;
    long split_row_tags[NUMBER_OF_DEVICE_SETTINGS], split_heading_tags[_ds_page_count], split_accept_tag;
    char split_row_names[NUMBER_OF_DEVICE_SETTINGS][64];
    char screen_names[_ds_layout_count][_ds_page_count][64], column_names[_ds_layout_count][_ds_page_count][64];
    char choice_names[_ds_layout_count][DEVICE_SETTINGS_CHOICE_COUNT][64], row_names[NUMBER_OF_DEVICE_SETTINGS][64];
    unsigned about_page;
    wchar_t about_text[1024];
    boolean ready, native_pages;
} device_settings;
static struct
{
    struct ui_widget_definition row_labels[NUMBER_OF_DEVICE_SETTINGS], spinners[NUMBER_OF_DEVICE_SETTINGS];
    struct ui_widget_child_reference row_children[NUMBER_OF_DEVICE_SETTINGS][2];
    struct ui_widget_definition game_preview, game_picture[2], game_description;
    struct ui_widget_definition audio_key, audio_accept_label;
    struct ui_widget_child_reference audio_key_children[4];
    long audio_accept_tag, audio_key_tag;
    struct ui_widget_child_reference game_preview_children[3];
    struct ui_widget_game_data_input_reference game_input, option_input;
    struct ui_widget_event_handler_reference detail_events[5], spinner_events[4];
    struct string_list game_descriptions;
    struct string_list_entry game_description_entries[DEVICE_SETTINGS_CHOICE_COUNT];
    long game_menu_tag, spinner_tags[NUMBER_OF_DEVICE_SETTINGS];
    char label_names[NUMBER_OF_DEVICE_SETTINGS][64], value_names[NUMBER_OF_DEVICE_SETTINGS][64];
} device_settings_native;
static struct
{
    struct ui_widget_definition root[2], list[2], entry[2];
    struct ui_widget_child_reference root_children[2][5], list_children[2][5];
    struct ui_widget_event_handler_reference events[2][2];
    long tags[2];
    boolean ready;
} device_settings_campaign;
static char const *const device_settings_campaign_roots[2] = {
    "ui\\shell\\solo_game\\pause_game\\pause_game",
    "ui\\shell\\solo_game\\pause_game\\pause_game_split_screen"};
static struct device_settings_draft
{
    struct widget_instance *root;
    short page, layout;
    boolean audio_session, entering_timer, resume_audio;
    double timer_snapshot[NUMBER_OF_DEVICE_SETTINGS];
    double original[NUMBER_OF_DEVICE_SETTINGS], values[NUMBER_OF_DEVICE_SETTINGS];
} device_settings_drafts[MAXIMUM_NUMBER_OF_LOCAL_PLAYERS];

static struct tag_reference device_settings_reference(long group, long index)
{
    struct tag_reference reference = {0};
    reference.group_tag = group;
    reference.index = index;
    return reference;
}

static void device_settings_text(short index, char const *text)
{
    short i;
    for (i = 0; text[i] && i < 127; i++) device_settings.text[index][i] = (unsigned char)text[i];
    device_settings.text[index][i] = 0;
    device_settings.string_entries[index].string.address = device_settings.text[index];
    device_settings.string_entries[index].string.size = (i + 1) * sizeof(wchar_t);
}

static long device_settings_link_tag(short layout, short page)
{
    return page == _ds_multiplayer ? device_settings.stats_tag : device_settings.timer_tags[layout];
}

#ifdef HALO_DESKTOP_STATS
static void device_settings_refresh_stats(void)
{
    char detail[STATS_USERNAME_MAX + 1], waiting[32], linked[96];
    int state = match_stats_state(detail);
    const char *title = "LINK DISCORD...", *help = "Share player one's stats.\r\nSign in through your browser.";
    if (state == STATS_WAITING)
    {
        snprintf(waiting, sizeof(waiting), "CANCEL %.6s", detail[0] ? detail : "LINK");
        title = waiting;
        help = "Check the code in your browser.\r\nSelect to cancel.";
    }
    else if (state == STATS_LINKED || state == STATS_TEST || state == STATS_PASSED)
    {
        const char *note = state == STATS_LINKED ? "Select to stop sharing." :
            state == STATS_TEST ? "Private test. Nothing shared." : "Test passed. Match discarded.";
        title = state == STATS_LINKED ? "DISCONNECT STATS" : "END PRIVATE TEST";
        if (detail[0])
        {
            /* The main menu doesn't wrap long words. Leave room for a line of m's. */
            size_t length = strlen(detail);
            if (length > 28)
                snprintf(linked, sizeof(linked), "@%.16s\r\n%s\r\n%s", detail, detail + 16, note);
            else
                snprintf(linked, sizeof(linked), "%s@%s\r\n%s",
                    length <= 22 ? "Linked as " : "", detail, note);
            help = linked;
        }
        else help = state == STATS_LINKED ? "Player one is linked.\r\nSelect to stop sharing." : note;
    }
    else if (state == STATS_FAILED) help = "Link failed or expired.\r\nSelect to try again.";
    else if (state == STATS_OFFLINE) help = "Enable online play to link.";
    device_settings_text(_ds_stats_label, title);
    device_settings_text(_ds_stats_help, help);
}
#endif

#define DEVICE_ABOUT_CREDITS_PER_PAGE 8
static unsigned device_settings_about_contributor_page_count(void)
{
    unsigned pages = (HALO_OG_CONTRIBUTOR_COUNT + DEVICE_ABOUT_CREDITS_PER_PAGE - 1) / DEVICE_ABOUT_CREDITS_PER_PAGE;
    return pages ? pages : 1;
}

static unsigned device_settings_about_page_count(void)
{
    return device_settings_about_contributor_page_count() + HALO_OG_ORIGINAL_CREDIT_PAGE_COUNT;
}

static void device_settings_refresh_about(void)
{
    char text[NUMBEROF(device_settings.about_text)];
    unsigned i, first = device_settings.about_page * DEVICE_ABOUT_CREDITS_PER_PAGE;
    unsigned last = first + DEVICE_ABOUT_CREDITS_PER_PAGE, used, contributor_pages;
    contributor_pages = device_settings_about_contributor_page_count();
    if (device_settings.about_page < contributor_pages)
    {
        if (last > HALO_OG_CONTRIBUTOR_COUNT) last = HALO_OG_CONTRIBUTOR_COUNT;
        used = (unsigned)snprintf(text, sizeof(text),
            "Based on Xbox build " HALO_OG_ENGINE_BUILD_NUMBER "\r\n"
            "Original Xbox NTSC gameplay target\r\n30 Hz simulation\r\nhttps://oghalo.com\r\n\r\n"
            "Contributors (%u/%u)", device_settings.about_page + 1, contributor_pages);
        for (i = first; i < last && used < sizeof(text); i++)
        {
            struct halo_contributor_credit const *credit = &halo_contributor_credits[i];
            int added = snprintf(text + used, sizeof(text) - used, "\r\n%s%s - %u %s, %u LOC added",
                credit->github ? "@" : "", credit->github ? credit->github : credit->name,
                credit->commits, credit->commits == 1 ? "commit" : "commits", credit->added_lines);
            if (added < 0) break;
            used += (unsigned)added;
        }
    }
    else
    {
        unsigned page = device_settings.about_page - contributor_pages;
        used = (unsigned)snprintf(text, sizeof(text),
            "Original Halo: Combat Evolved\r\nXbox (2001) - Credits (%u/%u)\r\n\r\n%s",
            page + 1, HALO_OG_ORIGINAL_CREDIT_PAGE_COUNT, halo_original_credit_pages[page].text);
    }
    if (used < sizeof(text)) snprintf(text + used, sizeof(text) - used,
        "\r\nSelect: Next page    Left/Right: Page");
    for (i = 0; text[i] && i < NUMBEROF(device_settings.about_text) - 1; i++)
        device_settings.about_text[i] = (unsigned char)text[i];
    device_settings.about_text[i] = 0;
    device_settings.string_entries[_ds_about_info].string.address = device_settings.about_text;
    device_settings.string_entries[_ds_about_info].string.size = (i + 1) * sizeof(wchar_t);
}

static long device_settings_register(char const *name, struct ui_widget_definition *definition)
{
    return cache_files_register_runtime_ui_tag(UI_WIDGET_DEFINITION_TAG, name, definition);
}

static void device_settings_text_definition(struct ui_widget_definition *definition,
    struct ui_widget_definition const *style, long strings, short label, boolean interactive)
{
    performance_pause_clear_definition(definition);
    definition->type = _ui_widget_type_text_box;
    definition->controller_index = _widget_controller_any;
    definition->bounds = (rectangle2d){0, 0, 23, 284};
    definition->text_label_string_list = device_settings_reference(UNICODE_STRING_LIST_TAG, strings);
    definition->text_font = style->text_font;
    definition->text_color = style->text_color;
    definition->justification = _text_justification_center;
    definition->string_list_index = label;
    if (interactive) definition->background_bitmap = style->background_bitmap;
}

/* A Pause row in one of the kit's styles. Text that is not a row to select,
 * a page's title, is the same row without its selection box. */
static void device_settings_pause_text_definition(struct ui_widget_definition *definition,
    struct ui_widget_definition const *style, long strings, short label, boolean interactive)
{
    if (interactive) *definition = *style;
    else native_pause_title_definition(definition, style);
    definition->text_label_string_list = device_settings_reference(UNICODE_STRING_LIST_TAG, strings);
    definition->string_list_index = label;
}

static boolean device_settings_build_about(long strings, struct ui_widget_definition const *base,
    struct ui_widget_definition const *style, struct ui_widget_child_reference const *legend)
{
    long tag;
    device_settings_text_definition(&device_settings.about_title, style, strings, _ds_about_heading, FALSE);
    device_settings.about_title.bounds = (rectangle2d){30, 64, 62, 595};
    device_settings.about_title.justification = _text_justification_left;
    device_settings.about_title.text_color = (real_argb_color){1, 1, 1, 1};
    tag = device_settings_register("ui\\native_settings\\about_title", &device_settings.about_title);
    if (tag == NONE) return FALSE;
    csmemset(device_settings.about_children, 0, sizeof(device_settings.about_children));
    device_settings.about_children[0].widget_tag = device_settings_reference(UI_WIDGET_DEFINITION_TAG, tag);

    device_settings_text_definition(&device_settings.about_body, style, strings, _ds_about_info, FALSE);
    device_settings.about_body.bounds = (rectangle2d){90, 64, 400, 595};
    device_settings.about_body.text_font.index = tag_loaded(FONT_GROUP_TAG, "ui\\small_ui");
    device_settings.about_body.justification = _text_justification_left;
    device_settings.about_body.text_color = (real_argb_color){1, 0.8f, 0.8f, 0.8f};
    tag = device_settings_register("ui\\native_settings\\about_body", &device_settings.about_body);
    if (tag == NONE) return FALSE;
    device_settings.about_children[1].widget_tag = device_settings_reference(UI_WIDGET_DEFINITION_TAG, tag);

    /* Reuse the complete stock Select/Back legend, including its offsets and
       mouse targets. It stays at the same bottom position as Settings. */
    device_settings.about_children[2] = *legend;
    performance_pause_clear_definition(&device_settings.about_screen);
    device_settings.about_screen.type = _ui_widget_type_container;
    device_settings.about_screen.controller_index = _widget_controller_any;
    device_settings.about_screen.bounds = base->bounds;
    device_settings.about_screen.background_bitmap = base->background_bitmap;
    device_settings.about_screen.flags = FLAG(_widget_pass_unhandled_events_to_children_bit);
    /* Only the About page cursor is local state; these handlers never apply or
       initialize an Audio/Video draft. The stock Select legend advances it. */
    device_settings.about_events[0] = device_settings.root_events[1];
    device_settings.about_events[1] = device_settings.root_events[2];
    performance_pause_event_definition(&device_settings.about_events[2], _widget_event_created,
        _device_settings_about_initialize, FLAG(_event_handler_run_function_bit), NONE);
    performance_pause_event_definition(&device_settings.about_events[3], _gamepad_analog_button_a,
        _device_settings_about_next, FLAG(_event_handler_run_function_bit), NONE);
    performance_pause_event_definition(&device_settings.about_events[4], _gamepad_binary_button_start,
        _device_settings_about_next, FLAG(_event_handler_run_function_bit), NONE);
    performance_pause_event_definition(&device_settings.about_events[5], _gamepad_binary_button_dpad_right,
        _device_settings_about_next, FLAG(_event_handler_run_function_bit), NONE);
    performance_pause_event_definition(&device_settings.about_events[6], _gamepad_binary_button_dpad_left,
        _device_settings_about_previous, FLAG(_event_handler_run_function_bit), NONE);
    performance_pause_block(&device_settings.about_screen.event_handlers, 7, device_settings.about_events);
    performance_pause_block(&device_settings.about_screen.child_widgets, 3, device_settings.about_children);
    device_settings.about_tag = device_settings_register("ui\\native_settings\\about", &device_settings.about_screen);
    return device_settings.about_tag != NONE;
}

static boolean device_settings_build_chooser(long strings, long profile_tag)
{
    static char const *const templates[] = {
        DEVICE_CHOOSER_PREFIX "multiplayer_type_select_screen",
        DEVICE_CHOOSER_PREFIX "multiplayer_type_select_list",
        DEVICE_CHOOSER_PREFIX "multiplayer_type_list_ext_desc",
        "ui\\shell\\main_menu\\settings_select\\player_setup\\player_profile_edit\\profile_edit_extended_desc_pic",
        DEVICE_CHOOSER_PREFIX "multiplayer_options_txt"};
    static char const *const choices[] = {"ui\\native_settings\\profile", "ui\\native_settings\\game", "ui\\native_settings\\about_choice"};
    static wchar_t descriptions[3][96] = {
        L"Choose a player profile to\r\nchange its name, controls\r\nand multiplayer color.",
        L"Adjust audio, video,\r\ncontroller and multiplayer\r\nsettings for this device.",
        L"Version and historical\r\nengine origin for Halo OG."};
    struct ui_widget_definition *base[NUMBEROF(templates)];
    long i, event, tag;
    for (i = 0; i < (long)NUMBEROF(templates); i++)
    {
        tag = tag_loaded(UI_WIDGET_DEFINITION_TAG, templates[i]);
        if (tag == NONE) return FALSE;
        base[i] = ui_widget_definition_get(tag);
    }
    if (base[0]->child_widgets.count != 4 || base[1]->child_widgets.count != 4 ||
        base[2]->child_widgets.count != 2) return FALSE;
    device_settings.settings_screen = *base[0];
    device_settings.settings_menu = *base[1];
    device_settings.settings_preview = *base[2];
    device_settings.settings_picture = *base[3];
    device_settings.settings_description = *base[4];
    csmemcpy(device_settings.settings_children, base[0]->child_widgets.address, sizeof(device_settings.settings_children));
    csmemcpy(device_settings.settings_menu_children, base[1]->child_widgets.address, sizeof(device_settings.settings_menu_children));
    csmemcpy(device_settings.settings_preview_children, base[2]->child_widgets.address, sizeof(device_settings.settings_preview_children));
    if (!device_settings_build_about(strings, base[0],
        ui_widget_definition_get(device_settings.settings_menu_children[0].widget_tag.index),
        &device_settings.settings_children[2])) return FALSE;
    /* Retain the stock list artwork and layout without its multiplayer setup
     * callbacks, which would change the number of local players. */
    performance_pause_block(&device_settings.settings_screen.event_handlers, 2, &device_settings.root_events[1]);
    for (i = 0; i < 3; i++)
    {
        device_settings.settings_choice[i] = *ui_widget_definition_get(device_settings.settings_menu_children[i].widget_tag.index);
        device_settings.settings_choice[i].text_label_string_list = device_settings_reference(UNICODE_STRING_LIST_TAG, strings);
        device_settings.settings_choice[i].string_list_index = (short)(_ds_profile_label + i);
        for (event = 0; event < 2; event++)
            performance_pause_event_definition(&device_settings.settings_events[i][event], event ? _gamepad_binary_button_start : _gamepad_analog_button_a,
                0, FLAG(_event_handler_open_widget_bit), i == 2 ? device_settings.about_tag :
                    i ? device_settings.screen_tags[_ds_main][_ds_game] : profile_tag);
        performance_pause_block(&device_settings.settings_choice[i].event_handlers, 2, device_settings.settings_events[i]);
        tag = device_settings_register(choices[i], &device_settings.settings_choice[i]);
        if (tag == NONE) return FALSE;
        device_settings.settings_menu_children[i].widget_tag.index = tag;
        device_settings.description_entries[i].string.address = descriptions[i];
        device_settings.description_entries[i].string.size = (ustrlen(descriptions[i]) + 1) * sizeof(wchar_t);
    }
    performance_pause_block(&device_settings.descriptions.strings, 3, device_settings.description_entries);
    tag = cache_files_register_runtime_ui_tag(UNICODE_STRING_LIST_TAG, "ui\\native_settings\\descriptions", &device_settings.descriptions);
    if (tag == NONE) return FALSE;
    device_settings.settings_description.text_label_string_list = device_settings_reference(UNICODE_STRING_LIST_TAG, tag);
    tag = device_settings_register("ui\\native_settings\\preview_text", &device_settings.settings_description);
    if (tag == NONE) return FALSE;
    device_settings.settings_preview_children[1].widget_tag.index = tag;
    tag = device_settings_register("ui\\native_settings\\preview_pic", &device_settings.settings_picture);
    if (tag == NONE) return FALSE;
    device_settings.settings_preview_children[0].widget_tag.index = tag;
    performance_pause_block(&device_settings.settings_preview.child_widgets, 2, device_settings.settings_preview_children);
    tag = device_settings_register("ui\\native_settings\\preview", &device_settings.settings_preview);
    if (tag == NONE) return FALSE;
    device_settings.settings_menu.extended_description_widget = device_settings_reference(UI_WIDGET_DEFINITION_TAG, tag);
    csmemset(&device_settings.settings_menu_input, 0, sizeof(device_settings.settings_menu_input));
    device_settings.settings_menu_input.function = 1; /* Native settings picture/text focus handler. */
    performance_pause_block(&device_settings.settings_menu.game_data_inputs, 1, &device_settings.settings_menu_input);
    performance_pause_block(&device_settings.settings_menu.child_widgets, 3, device_settings.settings_menu_children);
    tag = device_settings_register("ui\\native_settings\\menu", &device_settings.settings_menu);
    if (tag == NONE) return FALSE;
    device_settings.settings_children[1].widget_tag.index = tag;
    device_settings_text_definition(&device_settings.settings_title, &device_settings.settings_choice[0], strings, _ds_settings_label, FALSE);
    device_settings.settings_title.bounds = (rectangle2d){30, 64, 62, 595};
    device_settings.settings_title.justification = _text_justification_left;
    device_settings.settings_title.text_color = (real_argb_color){1, 1, 1, 1};
    tag = device_settings_register("ui\\native_settings\\title", &device_settings.settings_title);
    if (tag == NONE) return FALSE;
    device_settings.settings_children[0].widget_tag.index = tag;
    /* The stock separator already follows the three Settings rows. */
    performance_pause_block(&device_settings.settings_screen.child_widgets, 4, device_settings.settings_children);
    device_settings.settings_tag = device_settings_register("ui\\native_settings\\settings", &device_settings.settings_screen);
    return device_settings.settings_tag != NONE;
}

/* Reuse the stock chooser and Advanced Controls editor. A zero-child spinner
 * renders its selected dynamic string directly, keeping exact configured values
 * and avoiding a separate widget allocation for each possible volume step. */
static boolean device_settings_build_native_pages(long strings, long const *heading_tags, long const *column_tags)
{
    static char const *const templates[] = {
        DEVICE_CONTROLS_PREFIX "advanced_controls_screen",
        DEVICE_CONTROLS_PREFIX "advanced_controls_menu",
        DEVICE_CONTROLS_PREFIX "advanced_controls_help",
        DEVICE_CONTROLS_PREFIX "op_controller_sensitivity",
        DEVICE_CONTROLS_PREFIX "controller_sensitivity_label",
        DEVICE_CONTROLS_PREFIX "controller_sensitivity_spinner",
        DEVICE_CHOOSER_PREFIX "multiplayer_options_pic",
        DEVICE_CHOOSER_PREFIX "multiplayer_type_select_list"};
    static wchar_t descriptions[DEVICE_SETTINGS_CHOICE_COUNT][96] = {
        L"Adjust music, sound effects,\r\ndialogue and overall volume.",
#if defined(HALO_IOS)
        L"Choose smooth motion, camera,\r\nframe rate and resolution.",
#else
        L"Choose fullscreen, VSync\r\nand smooth motion settings.",
#endif
#if defined(HALO_MACOS) && !defined(HALO_IOS)
        L"Choose stick deadzones,\r\nlook acceleration and\r\nDirect Camera.",
#else
        L"Choose stick deadzones\r\nand look acceleration\r\nfor this device.",
#endif
        L"Choose game types and let\r\nplayers join matches after\r\nthey start.",
        L"Choose which maps appear\r\nwhen you host a game or\r\nopen Forge."};
    struct ui_widget_definition *base[NUMBEROF(templates)];
    struct ui_widget_child_reference *chooser_rows;
    long i, tag, page, row;
    for (i = 0; i < (long)NUMBEROF(templates); i++)
    {
        tag = tag_loaded(UI_WIDGET_DEFINITION_TAG, templates[i]);
        if (tag == NONE) return FALSE;
        base[i] = ui_widget_definition_get(tag);
    }
    if (base[0]->child_widgets.count != 3 || base[1]->child_widgets.count != 5 ||
        base[3]->child_widgets.count != 2 || base[5]->type != _ui_widget_type_spinner_list ||
        base[7]->child_widgets.count != 4) return FALSE;
    chooser_rows = base[7]->child_widgets.address;
    device_settings.screen[_ds_main][_ds_game] = device_settings.settings_screen;
    device_settings.column[_ds_main][_ds_game] = device_settings.settings_menu;
    device_settings.heading[_ds_game] = device_settings.settings_title;
    device_settings.heading[_ds_game].string_list_index = _ds_game_label;
    csmemcpy(device_settings.screen_children[_ds_main][_ds_game], device_settings.settings_children,
        sizeof(device_settings.settings_children));
    /* The original list has four rows. Reuse its last button for extra
     * choices, keeping the same font, background and row spacing. */
    device_settings.screen_children[_ds_main][_ds_game][0].widget_tag.index = heading_tags[_ds_game];
    device_settings.screen_children[_ds_main][_ds_game][1].widget_tag.index = column_tags[_ds_game];
    performance_pause_block(&device_settings.screen[_ds_main][_ds_game].child_widgets, 4,
        device_settings.screen_children[_ds_main][_ds_game]);
    for (i = 0; i < (long)DEVICE_SETTINGS_CHOICE_COUNT; i++)
    {
        long source_row = i < 4 ? i : 3;
        tag = tag_loaded(UI_WIDGET_DEFINITION_TAG, device_settings.choice_names[_ds_main][i]);
        if (tag == NONE) return FALSE;
        device_settings.choice[_ds_main][i] = *ui_widget_definition_get(chooser_rows[source_row].widget_tag.index);
        device_settings.choice[_ds_main][i].text_label_string_list = device_settings_reference(UNICODE_STRING_LIST_TAG, strings);
        device_settings.choice[_ds_main][i].string_list_index = device_settings_page_titles[device_settings_choices[i]];
        performance_pause_block(&device_settings.choice[_ds_main][i].event_handlers, 2, device_settings.choice_events[_ds_main][i]);
        device_settings.column_children[_ds_main][_ds_game][i] = chooser_rows[source_row];
        if (i >= 3)
        {
            short pitch = device_settings.choice[_ds_main][2].bounds.y1 - device_settings.choice[_ds_main][1].bounds.y1;
            device_settings.column_children[_ds_main][_ds_game][i].vertical_offset =
                chooser_rows[2].vertical_offset + (i - 3) * pitch;
            device_settings.screen_children[_ds_main][_ds_game][3].vertical_offset += pitch;
        }
        device_settings.column_children[_ds_main][_ds_game][i].widget_tag.index = tag;
        device_settings_native.game_description_entries[i].string.address = descriptions[i];
        device_settings_native.game_description_entries[i].string.size = (ustrlen(descriptions[i]) + 1) * sizeof(wchar_t);
    }
    performance_pause_block(&device_settings_native.game_descriptions.strings, DEVICE_SETTINGS_CHOICE_COUNT, device_settings_native.game_description_entries);
    tag = cache_files_register_runtime_ui_tag(UNICODE_STRING_LIST_TAG, "ui\\native_settings\\game_descriptions", &device_settings_native.game_descriptions);
    if (tag == NONE) return FALSE;
    device_settings_native.game_description = device_settings.settings_description;
    device_settings_native.game_description.text_label_string_list = device_settings_reference(UNICODE_STRING_LIST_TAG, tag);
    device_settings_native.game_preview_children[2] = device_settings.settings_preview_children[1];
    tag = device_settings_register("ui\\native_settings\\game_preview_text", &device_settings_native.game_description);
    if (tag == NONE) return FALSE;
    device_settings_native.game_preview_children[2].widget_tag.index = tag;
    device_settings_native.game_picture[0] = device_settings.settings_picture;
    device_settings_native.game_picture[1] = *base[6];
    for (i = 0; i < 2; i++)
    {
        tag = device_settings_register(i ? "ui\\native_settings\\video_picture" : "ui\\native_settings\\audio_picture",
            &device_settings_native.game_picture[i]);
        if (tag == NONE) return FALSE;
        device_settings_native.game_preview_children[i] = device_settings.settings_preview_children[0];
        device_settings_native.game_preview_children[i].widget_tag.index = tag;
    }
    device_settings_native.game_preview = device_settings.settings_preview;
    performance_pause_block(&device_settings_native.game_preview.child_widgets, 3, device_settings_native.game_preview_children);
    tag = device_settings_register("ui\\native_settings\\game_preview", &device_settings_native.game_preview);
    if (tag == NONE) return FALSE;
    device_settings.column[_ds_main][_ds_game].extended_description_widget = device_settings_reference(UI_WIDGET_DEFINITION_TAG, tag);
    device_settings_native.game_input.function = _device_settings_chooser_preview;
    device_settings_native.game_menu_tag = column_tags[_ds_game];
    performance_pause_block(&device_settings.column[_ds_main][_ds_game].game_data_inputs, 1, &device_settings_native.game_input);
    performance_pause_block(&device_settings.column[_ds_main][_ds_game].child_widgets, DEVICE_SETTINGS_CHOICE_COUNT,
        device_settings.column_children[_ds_main][_ds_game]);
    csmemcpy(device_settings_native.detail_events, device_settings.root_events, sizeof(device_settings.root_events));
    csmemcpy(&device_settings_native.detail_events[3], device_settings.accept_events, sizeof(device_settings.accept_events));
    for (i = 0; i < 4; i++) device_settings_native.spinner_events[i] = device_settings.row_events[i < 2 ? i : i + 1];
    for (row = 0; row < NUMBER_OF_DEVICE_SETTINGS; row++)
    {
        device_settings.row[row] = *base[3];
        device_settings_native.row_labels[row] = *base[4];
        device_settings_native.spinners[row] = *base[5];
        csmemcpy(device_settings_native.row_children[row], base[3]->child_widgets.address,
            sizeof(device_settings_native.row_children[row]));
        device_settings_native.row_labels[row].text_label_string_list = device_settings_reference(UNICODE_STRING_LIST_TAG, strings);
        device_settings_native.row_labels[row].string_list_index = (short)(_ds_row_label_start + row);
        snprintf(device_settings_native.label_names[row], sizeof(device_settings_native.label_names[row]), "ui\\native_settings\\label_%ld", row);
        tag = device_settings_register(device_settings_native.label_names[row], &device_settings_native.row_labels[row]);
        if (tag == NONE) return FALSE;
        device_settings_native.row_children[row][0].widget_tag.index = tag;
        /* Built-in left/right navigation assumes child items. Custom handlers
         * own these value-only spinners, including the arrow animation. */
        device_settings_native.spinners[row].flags = 0;
        device_settings_native.spinners[row].list_flags = 0;
        device_settings_native.spinners[row].text_label_string_list = device_settings_reference(UNICODE_STRING_LIST_TAG, strings);
        device_settings_native.spinners[row].bounds.x1 = row == _device_setting_timer_position ? 136 : 112;
        device_settings_native.spinners[row].list_footer_bounds.x0 = device_settings_native.spinners[row].bounds.x1;
        device_settings_native.spinners[row].list_footer_bounds.x1 = device_settings_native.spinners[row].bounds.x1 + 6;
        performance_pause_block(&device_settings_native.spinners[row].event_handlers, 4, device_settings_native.spinner_events);
        performance_pause_block(&device_settings_native.spinners[row].game_data_inputs, 0, NULL);
        performance_pause_block(&device_settings_native.spinners[row].child_widgets, 0, NULL);
        snprintf(device_settings_native.value_names[row], sizeof(device_settings_native.value_names[row]), "ui\\native_settings\\value_%ld", row);
        tag = device_settings_register(device_settings_native.value_names[row], &device_settings_native.spinners[row]);
        if (tag == NONE) return FALSE;
        device_settings_native.spinner_tags[row] = tag;
        device_settings_native.row_children[row][1].widget_tag.index = tag;
        device_settings_native.row_children[row][1].horizontal_offset = 366;
        performance_pause_block(&device_settings.row[row].child_widgets, 2, device_settings_native.row_children[row]);
    }
    device_settings.timer_link[_ds_main] = *base[4];
    device_settings.timer_link[_ds_main].bounds = base[3]->bounds;
    device_settings.timer_link[_ds_main].background_bitmap = base[3]->background_bitmap;
    device_settings.timer_link[_ds_main].text_label_string_list = device_settings_reference(UNICODE_STRING_LIST_TAG, strings);
    device_settings.timer_link[_ds_main].string_list_index = _ds_timer_link_label;
    performance_pause_block(&device_settings.timer_link[_ds_main].event_handlers, 2, device_settings.timer_events[_ds_main]);
#ifdef HALO_DESKTOP_STATS
    device_settings.stats_link = device_settings.timer_link[_ds_main];
    device_settings.stats_link.string_list_index = _ds_stats_label;
    performance_pause_block(&device_settings.stats_link.event_handlers, 2, device_settings.stats_events);
#endif
    {
        struct ui_widget_child_reference *children = base[0]->child_widgets.address;
        struct ui_widget_definition *key = ui_widget_definition_get(children[2].widget_tag.index);
        if (key->child_widgets.count != 4) return FALSE;
        device_settings_native.audio_key = *key;
        csmemcpy(device_settings_native.audio_key_children, key->child_widgets.address,
            sizeof(device_settings_native.audio_key_children));
        device_settings_native.audio_accept_label = *ui_widget_definition_get(device_settings_native.audio_key_children[3].widget_tag.index);
        device_settings_native.audio_accept_label.text_label_string_list = device_settings_reference(UNICODE_STRING_LIST_TAG, strings);
        device_settings_native.audio_accept_label.string_list_index = _ds_accept_key_label;
        device_settings_native.audio_accept_tag = device_settings_register("ui\\native_settings\\audio_accept_label", &device_settings_native.audio_accept_label);
        if (device_settings_native.audio_accept_tag == NONE) return FALSE;
        device_settings_native.audio_key_children[3].widget_tag.index = device_settings_native.audio_accept_tag;
        performance_pause_block(&device_settings_native.audio_key.child_widgets, 4, device_settings_native.audio_key_children);
        device_settings_native.audio_key_tag = device_settings_register("ui\\native_settings\\audio_key", &device_settings_native.audio_key);
        if (device_settings_native.audio_key_tag == NONE) return FALSE;
    }
    device_settings_native.option_input.function = _device_settings_option_help;
    for (page = _ds_audio; page < _ds_page_count; page++)
    {
        short count = device_settings_page_counts[page];
        short first = device_settings_page_rows[page][0];
        device_settings.screen[_ds_main][page] = *base[0];
        device_settings.column[_ds_main][page] = *base[1];
        device_settings.heading[page] = device_settings.settings_title;
        device_settings.heading[page].string_list_index = device_settings_page_titles[page];
        device_settings.heading[page].bounds = (rectangle2d){30, 67, 62, 566};
        device_settings.footer[page] = *base[2];
        device_settings.footer[page].text_label_string_list = device_settings_reference(UNICODE_STRING_LIST_TAG, strings);
        device_settings.footer[page].string_list_index = (short)(_ds_help_start + first);
        csmemcpy(device_settings.screen_children[_ds_main][page], base[0]->child_widgets.address,
            3 * sizeof(struct ui_widget_child_reference));
        if (page == _ds_audio || (page == _ds_multiplayer && DEVICE_STATS_LINK))
            device_settings.screen_children[_ds_main][page][2].widget_tag.index = device_settings_native.audio_key_tag;
        device_settings.screen_children[_ds_main][page][0].widget_tag.index = column_tags[page];
        device_settings.screen_children[_ds_main][page][1].widget_tag.index = heading_tags[page];
        performance_pause_child(&device_settings.screen_children[_ds_main][page][3], device_settings.footer_tags[page], 0, 0);
        performance_pause_block(&device_settings.screen[_ds_main][page].child_widgets, 4, device_settings.screen_children[_ds_main][page]);
        performance_pause_block(&device_settings.screen[_ds_main][page].event_handlers, 5, device_settings_native.detail_events);
        /* Keep the original help position as a root child so save failures
         * remain addressable independently of the currently focused row. */
        device_settings.column[_ds_main][page].extended_description_widget.index = NONE;
        performance_pause_block(&device_settings.column[_ds_main][page].event_handlers, 0, NULL);
        performance_pause_block(&device_settings.column[_ds_main][page].game_data_inputs, 1, &device_settings_native.option_input);
        for (row = 0; row < count; row++)
            performance_pause_child(&device_settings.column_children[_ds_main][page][row], device_settings_page_rows[page][row] == NONE ? device_settings_link_tag(_ds_main, page) :
                device_settings.row_tags[device_settings_page_rows[page][row]], 54, (short)(73 + row * 30));
        performance_pause_block(&device_settings.column[_ds_main][page].child_widgets, count, device_settings.column_children[_ds_main][page]);
    }
    device_settings.native_pages = TRUE;
    return TRUE;
}

static boolean device_settings_build(void)
{
    static char const *const captions[] = {
        "SETTINGS", "PROFILE SETTINGS", "GAME SETTINGS", "ABOUT", "AUDIO", "VIDEO", "ACCEPT",
        "A: Select    B: Back", "Effects includes announcer.\r\nLeft/Right: Adjust    B: Cancel",
#if defined(HALO_MACOS) && !defined(HALO_IOS)
        "Accept saves. B: Cancel\r\nRelaunch for anti-aliasing\r\nchanges.",
#else
        "Left/Right: Adjust\r\nAccept saves. B: Cancel",
#endif
        "Could not apply settings.\r\nYour changes remain here.",
        "Could not restore all settings.\r\nReview values and try again.",
        "TIMER AUDIO", "Host Timer Sounds must be on.\r\nAccept keeps changes. B: Cancel",
        "TIMER AUDIO...", "Choose timer volume and cues.\r\nHost Timer Sounds must be on.",
        "=SELECT", "=ACCEPT", "COULD NOT SAVE", "REVIEW SETTINGS", "", "",
        "MULTIPLAYER", "Left/Right: Adjust\r\nAccept saves. B: Cancel",
        "CONTROLLER", "Left/Right: Adjust\r\nAccept saves. B: Cancel",
        /* In Pause the link to the sub-page lines up with the names of the
         * settings around it; it has no value to show. */
        "Timer Audio...\t",
        "MAP PACKS", "Keep at least one pack on.\r\nAccept saves. B: Cancel"};
    static char const *const row_labels[] = {
        "MASTER VOLUME:", "MUSIC VOLUME:", "EFFECTS VOLUME:", "DIALOGUE VOLUME:", "TIMER VOLUME:",
        "MENU MUSIC:", "FULLSCREEN:", "VSYNC:", "SMOOTH MOTION:",
        "COUNTDOWN:", "BEEPS:", "MINUTE ANNOUNCEMENTS:", "ITEM CUES:", "TIMER POSITION:", "TIMER SIZE:",
        "ORIGINAL XBOX:", "COMMUNITY:", "JOIN IN PROGRESS:", "LEFT STICK DEADZONE:", "RIGHT STICK DEADZONE:", "LOOK ACCELERATION:", "", "ASSET QUALITY:"
        , "RESOLUTION:"
        , "FPS LIMIT:"
#if defined(HALO_MACOS) && !defined(HALO_IOS)
        , "ANTI-ALIASING:"
#endif
#if HALO_DEVICE_HAS_DIRECT_CAMERA
        , "DIRECT CAMERA:"
#endif
        , "DEFAULT GAME TYPES:", "HORIZONTAL SENSITIVITY:", "VERTICAL SENSITIVITY:", "DIGSITE MP:"
        };
    static char const *const help[] = {
        "Hear the whole battlefield.\r\nAdjust master game audio.",
        "Set the mood.\r\nAdjust music volume.",
        "Listen for trouble.\r\nEffects, ambience and multiplayer calls.",
        "Orders, clearly received.\r\nAdjust spoken dialogue volume.",
        "Adjust timer announcements volume.\r\nHost Timer Sounds must be on.\r\nAudio Accept saves all changes.",
        "A familiar welcome.\r\nTurn main-menu music on or off.",
        "Fill the visor.\r\nSwitch fullscreen or windowed play.",
        "Keep the picture together.\r\nSync with the display to reduce tearing.",
        "Keep your eyes on the action.\r\nSmooth motion; original game timing.",
        "Play timer countdown announcements.\r\nHost Timer Sounds must be on.",
        "Play timer countdown beeps.\r\nHost Timer Sounds must be on.",
        "Announce elapsed minutes.\r\nHost Timer Sounds must be on.",
        "Play scheduled rocket and powerup cues\r\nwhen supported by this map.\r\nHost Timer Sounds must be on.",
        "Choose where the match timer appears.\r\nThe host must enable the timer.",
        "Adjust timer size from 50% to 100%.\r\nThe host must enable the timer.",
        "Show the 13 original Xbox maps.\r\nKeep at least one pack on.",
        "Show other community maps.\r\nHidden maps still work when joining.",
        "Allow new players into running matches\r\nthat you host. Pregame lobbies stay\r\nopen when this option is off.",
        "Ignore small left-stick movements.\r\nXbox keeps the original deadzone.\r\nLower values may allow stick drift.",
        "Ignore small right-stick movements.\r\nXbox keeps the original deadzone.\r\nLower values may allow stick drift.",
        "Xbox builds horizontal turn speed.\r\nOff removes that held-stick speedup.\r\nBase turn speed stays the same.",
        "",
        "Choose original assets or upres\r\nHUD, fonts and menu artwork.\r\nApplies when accepted."
        ,
#if defined(HALO_MACOS)
        "Choose Native Metal render resolution.\r\nOriginal game assets stay the same.\r\nAccept applies the render height."
#elif defined(HALO_ANDROID)
        "Native uses the screen's pixels.\r\nLower heights reduce GPU load.\r\nAccept applies the render height."
#else
        "Set fullscreen or window resolution.\r\nAuto: native fullscreen, 480p window.\r\nAccept applies the render height."
#endif
        , "Limit frames drawn per second.\r\nSmooth Motion must be on.\r\nGame updates remain at 30 Hz."
#if defined(HALO_MACOS) && !defined(HALO_IOS)
        , "Smooth world edges with FXAA.\r\nOriginal HUD stays unchanged.\r\nRelaunch Halo to apply."
#endif
#if HALO_DEVICE_HAS_DIRECT_CAMERA
        , "Point the view where you aim now.\r\nOff follows Smooth Motion's blend.\r\nGame updates remain at 30 Hz."
#endif
        , "Show original built-in game types.\r\nCustom types and Pro presets\r\nstay visible when this option is off."
        , "Set turning speed on its own, 1 to 10.\r\nProfile uses each player's own\r\nLook Sensitivity, as on the Xbox."
        , "Set looking up and down, 1 to 10.\r\nProfile uses each player's own\r\nLook Sensitivity, as on the Xbox."
        , "Show the Digsite MP pack.\r\nIf no selected maps are installed,\r\nthe Xbox maps appear."
        };
    static char const *const heading_names[] = {"ui\\native_settings\\game_title", "ui\\native_settings\\audio_title", "ui\\native_settings\\video_title", "ui\\native_settings\\timer_title", "ui\\native_settings\\controller_title", "ui\\native_settings\\multiplayer_title", "ui\\native_settings\\map_packs_title"};
    static char const *const split_heading_names[] = {"ui\\native_settings\\split_game_title", "ui\\native_settings\\split_audio_title", "ui\\native_settings\\split_video_title", "ui\\native_settings\\split_timer_title", "ui\\native_settings\\split_controller_title", "ui\\native_settings\\split_multiplayer_title", "ui\\native_settings\\split_map_packs_title"};
    static char const *const footer_names[] = {"ui\\native_settings\\game_help", "ui\\native_settings\\audio_help", "ui\\native_settings\\video_help", "ui\\native_settings\\timer_help", "ui\\native_settings\\controller_help", "ui\\native_settings\\multiplayer_help", "ui\\native_settings\\map_packs_help"};
    struct ui_widget_definition const *bases[_ds_layout_count] = {0};
    struct ui_widget_definition const *style;
    long tag, strings, font, layout, page, page_count, row, i, profile_tag = NONE;
    long *heading_tags = device_settings.heading_tags;
    long column_tags[_ds_layout_count][_ds_page_count];
    long choice_tags[_ds_layout_count][DEVICE_SETTINGS_CHOICE_COUNT];
    void (*text_definition)(struct ui_widget_definition *, struct ui_widget_definition const *, long, short, boolean);
    boolean main_menu;
    device_settings.ready = FALSE;
    device_settings.native_pages = FALSE;
    device_settings.about_tag = NONE;
    device_settings_native.game_menu_tag = NONE;
    for (row = 0; row < NUMBER_OF_DEVICE_SETTINGS; row++) device_settings_native.spinner_tags[row] = NONE;
    for (layout = 0; layout < _ds_layout_count; layout++)
        for (page = 0; page < _ds_page_count; page++) device_settings.screen_tags[layout][page] = NONE;
    main_menu = main_menu_is_active();
    page_count = main_menu ? _ds_page_count : DEVICE_PAUSE_PAGE_COUNT;
    font = main_menu ? tag_loaded(FONT_GROUP_TAG, "ui\\small_ui") :
        native_pause_resident_tag(FONT_GROUP_TAG, "ui\\small_ui");
    if (font == NONE) return FALSE;
    if (main_menu)
    {
        tag = tag_loaded(UI_WIDGET_DEFINITION_TAG, DEVICE_OPTIONS_PREFIX "indicator_options_screen");
        if (tag == NONE) return FALSE;
        bases[_ds_main] = ui_widget_definition_get(tag);
        tag = tag_loaded(UI_WIDGET_DEFINITION_TAG, DEVICE_OPTIONS_PREFIX "indicator_options_players_on_radar_label");
        profile_tag = tag_loaded(UI_WIDGET_DEFINITION_TAG, DEVICE_PROFILE_PICKER);
        if (tag == NONE || profile_tag == NONE) return FALSE;
        style = ui_widget_definition_get(tag);
    }
    else
    {
        if (game_engine_running())
        {
            /* Imported map menus may have extra actions or editor tags. Use
             * the shared Xbox pause layout instead of their authored roots. */
            if (!native_multiplayer_pause_build()) return FALSE;
            for (layout = _ds_pause_1p; layout < _ds_solo; layout++)
            {
                bases[layout] = native_multiplayer_pause_root((short)(layout - _ds_pause_1p));
                if (!bases[layout]) return FALSE;
            }
            for (i = 0; i < NUMBER_OF_NATIVE_PAUSE_STYLES; i++)
            {
                style = native_multiplayer_pause_button_style((short)i);
                if (!style) return FALSE;
                device_settings.pause_styles[i] = *style;
            }
        }
        else
        {
            /* Campaign and co-op keep their authored Pause list. Their
             * settings pages are the same panels as multiplayer's. */
            for (layout = _ds_solo; layout < _ds_layout_count; layout++)
            {
                tag = tag_loaded(UI_WIDGET_DEFINITION_TAG, device_settings_campaign_roots[layout - _ds_solo]);
                if (tag == NONE) return FALSE;
                bases[layout] = ui_widget_definition_get(tag);
            }
            tag = tag_loaded(UI_WIDGET_DEFINITION_TAG, "ui\\shell\\solo_game\\pause_game\\resume_game_button");
            if (tag == NONE) return FALSE;
            for (i = 0; i < NUMBER_OF_NATIVE_PAUSE_STYLES; i++)
                if (!native_pause_row_definition(&device_settings.pause_styles[i], (short)i,
                    ui_widget_definition_get(tag)->background_bitmap.index)) return FALSE;
        }
        style = &device_settings.pause_styles[_native_pause_wide];
    }
    text_definition = main_menu ? device_settings_text_definition : device_settings_pause_text_definition;
    csmemset(device_settings_drafts, 0, sizeof(device_settings_drafts));
    for (i = 0; i < DEVICE_SETTINGS_STRING_COUNT; i++) device_settings_text((short)i, i < (long)NUMBEROF(captions) ? captions[i] : "");
#ifdef HALO_DESKTOP_STATS
    if (main_menu) device_settings_refresh_stats();
    for (i = 0; i < 2; i++)
        performance_pause_event_definition(&device_settings.stats_events[i], i ? _gamepad_binary_button_start : _gamepad_analog_button_a,
            _device_settings_link_stats, FLAG(_event_handler_run_function_bit), NONE);
#endif
    device_settings_text(_ds_about_heading, "Halo OG v" HALO_OG_VERSION " by @pfista");
    device_settings.about_page = 0;
    device_settings_refresh_about();
    for (i = 0; i < NUMBER_OF_DEVICE_SETTINGS; i++)
    {
        device_settings_text((short)(_ds_row_label_start + i), row_labels[i]);
        device_settings_text((short)(_ds_help_start + i), help[i]);
    }
    performance_pause_block(&device_settings.strings.strings, DEVICE_SETTINGS_STRING_COUNT, device_settings.string_entries);
    strings = cache_files_register_runtime_ui_tag(UNICODE_STRING_LIST_TAG, "ui\\native_settings\\strings", &device_settings.strings);
    if (strings == NONE) return FALSE;
    for (page = 0; page < page_count; page++)
    {
        text_definition(&device_settings.heading[page], style, strings, device_settings_page_titles[page], FALSE);
        if (main_menu) device_settings.heading[page].text_font.index = font;
        device_settings.heading[page].text_color = (real_argb_color){1, 1, 1, 1};
        heading_tags[page] = device_settings_register(heading_names[page], &device_settings.heading[page]);
        device_settings.split_heading_tags[page] = NONE;
        if (!main_menu)
        {
            /* One title style on every Pause page: the page's own font, in white. */
            text_definition(&device_settings.split_heading[page],
                &device_settings.pause_styles[page == _ds_game ? _native_pause_split_menu : _native_pause_split_options],
                strings, device_settings_page_titles[page], FALSE);
            device_settings.split_heading_tags[page] = device_settings_register(split_heading_names[page], &device_settings.split_heading[page]);
            if (device_settings.split_heading_tags[page] == NONE) return FALSE;
        }
        device_settings_text_definition(&device_settings.footer[page], style, strings, device_settings_page_help[page], FALSE);
        device_settings.footer[page].text_font.index = font;
        device_settings.footer[page].bounds.y1 = main_menu ? 40 : 60;
        device_settings.footer_tags[page] = device_settings_register(footer_names[page], &device_settings.footer[page]);
        if (heading_tags[page] == NONE || device_settings.footer_tags[page] == NONE) return FALSE;
    }
    performance_pause_event_definition(&device_settings.root_events[0], _widget_event_created,
        _device_settings_initialize, FLAG(_event_handler_run_function_bit), NONE);
    performance_pause_event_definition(&device_settings.root_events[1], _widget_event_b_button,
        _device_settings_cancel, FLAG(_event_handler_run_function_bit) | FLAG(_event_handler_go_back_to_previous_widget_bit), NONE);
    performance_pause_event_definition(&device_settings.root_events[2], _widget_event_back_button,
        _device_settings_cancel, FLAG(_event_handler_run_function_bit) | FLAG(_event_handler_go_back_to_previous_widget_bit), NONE);
    performance_pause_event_definition(&device_settings.accept_events[0], _gamepad_analog_button_a,
        _device_settings_accept, FLAG(_event_handler_run_function_bit) | FLAG(_event_handler_go_back_to_previous_widget_bit), NONE);
    performance_pause_event_definition(&device_settings.accept_events[1], _gamepad_binary_button_start,
        _device_settings_accept, FLAG(_event_handler_run_function_bit) | FLAG(_event_handler_go_back_to_previous_widget_bit), NONE);
    performance_pause_event_definition(&device_settings.row_events[0], _widget_event_dpad_left,
        _device_settings_previous, FLAG(_event_handler_run_function_bit), NONE);
    performance_pause_event_definition(&device_settings.row_events[1], _widget_event_dpad_right,
        _device_settings_next, FLAG(_event_handler_run_function_bit), NONE);
    performance_pause_event_definition(&device_settings.row_events[2], _gamepad_analog_button_a,
        _device_settings_next, FLAG(_event_handler_run_function_bit), NONE);
    performance_pause_event_definition(&device_settings.row_events[3], _widget_event_left_stick_left,
        _device_settings_previous, FLAG(_event_handler_run_function_bit), NONE);
    performance_pause_event_definition(&device_settings.row_events[4], _widget_event_left_stick_right,
        _device_settings_next, FLAG(_event_handler_run_function_bit), NONE);
    device_settings_native.option_input.function = _device_settings_option_help;
    for (row = 0; row < NUMBER_OF_DEVICE_SETTINGS; row++)
    {
        /* Every row of a Pause page uses its style's one font. */
        text_definition(&device_settings.row[row], style, strings, (short)(_ds_value_start + row), TRUE);
        if (main_menu) device_settings.row[row].text_font.index = font;
        else native_pause_setting_definition(&device_settings.row[row], _native_pause_wide);
        performance_pause_block(&device_settings.row[row].event_handlers, NUMBEROF(device_settings.row_events), device_settings.row_events);
        snprintf(device_settings.row_names[row], sizeof(device_settings.row_names[row]), "ui\\native_settings\\row_%ld", row);
        device_settings.row_tags[row] = device_settings_register(device_settings.row_names[row], &device_settings.row[row]);
        if (device_settings.row_tags[row] == NONE) return FALSE;
        device_settings.split_row_tags[row] = NONE;
        if (!main_menu)
        {
            text_definition(&device_settings.split_row[row], &device_settings.pause_styles[_native_pause_split_options],
                strings, (short)(_ds_value_start + row), TRUE);
            native_pause_setting_definition(&device_settings.split_row[row], _native_pause_split_options);
            performance_pause_block(&device_settings.split_row[row].event_handlers, NUMBEROF(device_settings.row_events), device_settings.row_events);
            snprintf(device_settings.split_row_names[row], sizeof(device_settings.split_row_names[row]), "ui\\native_settings\\split_row_%ld", row);
            device_settings.split_row_tags[row] = device_settings_register(device_settings.split_row_names[row], &device_settings.split_row[row]);
            if (device_settings.split_row_tags[row] == NONE) return FALSE;
        }
    }
    text_definition(&device_settings.accept, style, strings, _ds_accept_label, TRUE);
    if (main_menu) device_settings.accept.text_font.index = font;
    performance_pause_block(&device_settings.accept.event_handlers, 2, device_settings.accept_events);
    device_settings.accept_tag = device_settings_register("ui\\native_settings\\accept", &device_settings.accept);
    if (device_settings.accept_tag == NONE) return FALSE;
    device_settings.split_accept_tag = NONE;
    if (!main_menu)
    {
        text_definition(&device_settings.split_accept, &device_settings.pause_styles[_native_pause_split_options],
            strings, _ds_accept_label, TRUE);
        performance_pause_block(&device_settings.split_accept.event_handlers, 2, device_settings.accept_events);
        device_settings.split_accept_tag = device_settings_register("ui\\native_settings\\split_accept", &device_settings.split_accept);
        if (device_settings.split_accept_tag == NONE) return FALSE;
    }
    /* Register every root before wiring the Game choices. */
    for (layout = 0; layout < _ds_layout_count; layout++)
    {
        /* The viewport picks the style: one player's whole screen, or split screen. */
        short menu_style = NONE, options_style = NONE;
        boolean split = FALSE;
        if (!bases[layout]) continue;
        if (!main_menu)
        {
            menu_style = native_pause_style_for(&bases[layout]->bounds, FALSE);
            options_style = native_pause_style_for(&bases[layout]->bounds, TRUE);
            split = options_style != _native_pause_wide;
        }
        for (page = 0; page < page_count; page++)
        {
            snprintf(device_settings.screen_names[layout][page], sizeof(device_settings.screen_names[layout][page]), "ui\\native_settings\\screen_%ld_%ld", layout, page);
            device_settings.screen_tags[layout][page] = device_settings_register(device_settings.screen_names[layout][page], &device_settings.screen[layout][page]);
            snprintf(device_settings.column_names[layout][page], sizeof(device_settings.column_names[layout][page]), "ui\\native_settings\\column_%ld_%ld", layout, page);
            column_tags[layout][page] = device_settings_register(device_settings.column_names[layout][page], &device_settings.column[layout][page]);
            if (device_settings.screen_tags[layout][page] == NONE || column_tags[layout][page] == NONE) return FALSE;
        }
        text_definition(&device_settings.timer_link[layout],
            main_menu ? style : &device_settings.pause_styles[options_style], strings,
            main_menu ? _ds_timer_link_label : _ds_pause_timer_link_label, TRUE);
        if (main_menu) device_settings.timer_link[layout].text_font.index = font;
        else native_pause_setting_definition(&device_settings.timer_link[layout], options_style);
        for (i = 0; i < 2; i++)
            performance_pause_event_definition(&device_settings.timer_events[layout][i], i ? _gamepad_binary_button_start : _gamepad_analog_button_a,
                _device_settings_enter_timer, FLAG(_event_handler_run_function_bit) | FLAG(_event_handler_open_widget_bit),
                device_settings.screen_tags[layout][_ds_timer]);
        performance_pause_block(&device_settings.timer_link[layout].event_handlers, 2, device_settings.timer_events[layout]);
        snprintf(device_settings.timer_names[layout], sizeof(device_settings.timer_names[layout]), "ui\\native_settings\\timer_link_%ld", layout);
        device_settings.timer_tags[layout] = device_settings_register(device_settings.timer_names[layout], &device_settings.timer_link[layout]);
        if (device_settings.timer_tags[layout] == NONE) return FALSE;
#ifdef HALO_DESKTOP_STATS
        if (main_menu)
        {
            device_settings.stats_tag = device_settings_register("ui\\native_settings\\stats_link_0", &device_settings.stats_link);
            if (device_settings.stats_tag == NONE) return FALSE;
        }
#endif
        for (i = 0; i < device_settings_row_count(layout, _ds_game); i++)
        {
            text_definition(&device_settings.choice[layout][i],
                main_menu ? style : &device_settings.pause_styles[menu_style], strings,
                device_settings_page_titles[device_settings_choices[i]], TRUE);
            if (main_menu) device_settings.choice[layout][i].text_font.index = font;
            for (row = 0; row < 2; row++)
                performance_pause_event_definition(&device_settings.choice_events[layout][i][row], row ? _gamepad_binary_button_start : _gamepad_analog_button_a,
                    0, FLAG(_event_handler_open_widget_bit), device_settings.screen_tags[layout][device_settings_choices[i]]);
            performance_pause_block(&device_settings.choice[layout][i].event_handlers, 2, device_settings.choice_events[layout][i]);
            snprintf(device_settings.choice_names[layout][i], sizeof(device_settings.choice_names[layout][i]), "ui\\native_settings\\choice_%ld_%ld", layout, i);
            choice_tags[layout][i] = device_settings_register(device_settings.choice_names[layout][i], &device_settings.choice[layout][i]);
            if (choice_tags[layout][i] == NONE) return FALSE;
        }
        for (page = 0; page < page_count; page++)
        {
            struct ui_widget_definition *root = &device_settings.screen[layout][page];
            struct ui_widget_definition *column = &device_settings.column[layout][page];
            short const *settings = device_settings_rows(layout, page);
            short count = device_settings_row_count(layout, page);
            short rows = count + (page != _ds_game);
            boolean action = page != _ds_game;
            /* The main menu's own numbers; Pause takes its from the kit. */
            short pitch = 24, width = 284;
            short height = 28 + rows * pitch + 40;
            short x = (bases[layout]->bounds.x1 - bases[layout]->bounds.x0 - width) / 2;
            short y = (bases[layout]->bounds.y1 - bases[layout]->bounds.y0 - height) / 2;
            short column_y = 28;
            short pause_style = action ? options_style : menu_style;
            struct native_pause_panel panel = {0};
            if (!main_menu)
            {
                if (!native_pause_panel_place(&panel, pause_style, &bases[layout]->bounds, rows, TRUE, action)) return FALSE;
                width = native_pause_styles[pause_style].row_width;
            }
            performance_pause_clear_definition(root);
            root->type = _ui_widget_type_container;
            root->controller_index = _widget_controller_any;
            root->bounds = bases[layout]->bounds;
            root->background_bitmap = bases[layout]->background_bitmap;
            root->flags = FLAG(_widget_pass_unhandled_events_to_children_bit) |
                (bases[layout]->flags & FLAG(_widget_pause_game_time_bit));
            performance_pause_block(&root->event_handlers, 3, device_settings.root_events);
            performance_pause_clear_definition(column);
            column->type = _ui_widget_type_column_list;
            column->controller_index = _widget_controller_any;
            column->bounds = (rectangle2d){0, 0, main_menu ? (short)(rows * pitch) : panel.rows_height, width};
            column->flags = FLAG(_widget_pass_unhandled_events_to_children_bit) | FLAG(_widget_dpad_updown_tabs_thru_list_items_bit);
            if (page != _ds_game && (!main_menu || (page == _ds_multiplayer && DEVICE_STATS_LINK)))
                performance_pause_block(&column->game_data_inputs, 1, &device_settings_native.option_input);
            for (row = 0; row < count; row++)
                performance_pause_child(&device_settings.column_children[layout][page][row],
                    page == _ds_game ? choice_tags[layout][row] :
                    settings[row] == NONE ? device_settings_link_tag(layout, page) :
                    split ? device_settings.split_row_tags[settings[row]] :
                    device_settings.row_tags[settings[row]], 0,
                    main_menu ? (short)(row * pitch) : native_pause_row_y(pause_style, (short)row, rows, action));
            if (page != _ds_game)
                performance_pause_child(&device_settings.column_children[layout][page][count],
                    split ? device_settings.split_accept_tag : device_settings.accept_tag, 0,
                    main_menu ? count * pitch : native_pause_row_y(pause_style, count, rows, action));
            performance_pause_block(&column->child_widgets, rows, device_settings.column_children[layout][page]);
            if (main_menu)
            {
                performance_pause_child(&device_settings.screen_children[layout][page][0], column_tags[layout][page], x, y + column_y);
                performance_pause_child(&device_settings.screen_children[layout][page][1], heading_tags[page], x, y);
                performance_pause_child(&device_settings.screen_children[layout][page][2], device_settings.footer_tags[page], x, y + column_y + rows * pitch);
                performance_pause_block(&root->child_widgets, 3, device_settings.screen_children[layout][page]);
            }
            else
            {
                long legend = native_pause_legend_tag();
                short children = 4;
                if (legend == NONE) return FALSE;
                /* The frame renders first. The original legend uses its
                 * original inset and keeps Select/Back semantics. */
                performance_pause_child(&device_settings.screen_children[layout][page][0], panel.frame_tag,
                    panel.x - NATIVE_PAUSE_FRAME_MARGIN, panel.y);
                performance_pause_child(&device_settings.screen_children[layout][page][1], column_tags[layout][page],
                    panel.x, panel.y + panel.rows_y);
                performance_pause_child(&device_settings.screen_children[layout][page][2],
                    split ? device_settings.split_heading_tags[page] : heading_tags[page], panel.x, panel.y + panel.title_y);
                performance_pause_child(&device_settings.screen_children[layout][page][3], legend,
                    panel.x + native_pause_legend_x(pause_style), panel.y + panel.height - NATIVE_PAUSE_LEGEND_Y);
                /* Help for the focused row needs the whole screen. */
                if (page != _ds_game && pause_style == _native_pause_wide)
                {
                    performance_pause_child(&device_settings.screen_children[layout][page][4], device_settings.footer_tags[page],
                        panel.x + (width - NATIVE_PAUSE_HELP_WIDTH) / 2, panel.y + panel.height + NATIVE_PAUSE_HELP_GAP);
                    children++;
                }
                performance_pause_block(&root->child_widgets, children, device_settings.screen_children[layout][page]);
            }
        }
    }
    if (!main_menu) { device_settings.ready = TRUE; return TRUE; }
    tag = tag_loaded(UI_WIDGET_DEFINITION_TAG, DEVICE_SETTINGS_ENTRY);
    if (tag == NONE) return FALSE;
    device_settings.entry = *ui_widget_definition_get(tag);
    if (device_settings.entry.event_handlers.count != 2) return FALSE;
    if (!device_settings_build_chooser(strings, profile_tag)) return FALSE;
    if (!device_settings_build_native_pages(strings, heading_tags, column_tags[_ds_main])) return FALSE;
    csmemcpy(device_settings.entry_events, device_settings.entry.event_handlers.address, sizeof(device_settings.entry_events));
    for (i = 0; i < 2; i++) device_settings.entry_events[i].widget_tag = device_settings_reference(UI_WIDGET_DEFINITION_TAG, device_settings.settings_tag);
    device_settings.entry.event_handlers.address = device_settings.entry_events;
    /* This final marker is published only when the complete main-menu tree exists. */
    device_settings.entry_tag = device_settings_register("ui\\native_settings\\entry", &device_settings.entry);
    device_settings.ready = device_settings.entry_tag != NONE;
    return device_settings.ready;
}

static boolean device_settings_campaign_build(void)
{
    static char const *const list_names[2] = {
        "ui\\shell\\solo_game\\pause_game\\pause_list", "ui\\shell\\solo_game\\pause_game\\coop_pause_list"};
    static char const *const root_names[2] = {"ui\\native_settings\\campaign_pause", "ui\\native_settings\\coop_pause"};
    static char const *const native_lists[2] = {"ui\\native_settings\\campaign_list", "ui\\native_settings\\coop_list"};
    static char const *const entry_names[2] = {"ui\\native_settings\\campaign_entry", "ui\\native_settings\\coop_entry"};
    long layout, row, root_tag, list_tag, entry_tag, cloned_list, resume_tag;
    long settings_tag = tag_loaded(UI_WIDGET_DEFINITION_TAG, "ui\\native_settings\\screen_4_0");
    device_settings_campaign.ready = FALSE;
    /* A preceding UI or multiplayer map has no solo root, so both the name
     * lookup and its saved tag can be NONE. That is not a reusable tree. */
    if ((!device_settings.ready || settings_tag == NONE || settings_tag != device_settings.screen_tags[_ds_solo][_ds_game]) && !device_settings_build()) return FALSE;
    resume_tag = tag_loaded(UI_WIDGET_DEFINITION_TAG, "ui\\shell\\solo_game\\pause_game\\resume_game_button");
    if (resume_tag == NONE) return FALSE;
    for (layout = 0; layout < 2; layout++)
    {
        boolean found_list = FALSE;
        root_tag = tag_loaded(UI_WIDGET_DEFINITION_TAG, device_settings_campaign_roots[layout]);
        list_tag = tag_loaded(UI_WIDGET_DEFINITION_TAG, list_names[layout]);
        if (root_tag == NONE || list_tag == NONE) return FALSE;
        device_settings_campaign.root[layout] = *ui_widget_definition_get(root_tag);
        device_settings_campaign.list[layout] = *ui_widget_definition_get(list_tag);
        device_settings_campaign.entry[layout] = *ui_widget_definition_get(resume_tag);
        if (device_settings_campaign.root[layout].child_widgets.count != 5 ||
            device_settings_campaign.list[layout].child_widgets.count != 4) return FALSE;
        device_settings_campaign.entry[layout].text_label_string_list = device_settings.heading[_ds_game].text_label_string_list;
        device_settings_campaign.entry[layout].string_list_index = _ds_game_label;
        for (row = 0; row < 2; row++)
            performance_pause_event_definition(&device_settings_campaign.events[layout][row],
                row ? _gamepad_binary_button_start : _gamepad_analog_button_a, 0,
                FLAG(_event_handler_open_widget_bit), device_settings.screen_tags[_ds_solo + layout][_ds_game]);
        performance_pause_block(&device_settings_campaign.entry[layout].event_handlers, 2, device_settings_campaign.events[layout]);
        entry_tag = device_settings_register(entry_names[layout], &device_settings_campaign.entry[layout]);
        if (entry_tag == NONE) return FALSE;
        csmemcpy(device_settings_campaign.list_children[layout], device_settings_campaign.list[layout].child_widgets.address,
            4 * sizeof(struct ui_widget_child_reference));
        for (row = 0; row < 4; row++) device_settings_campaign.list_children[layout][row].vertical_offset = row * 24;
        performance_pause_child(&device_settings_campaign.list_children[layout][4], entry_tag, 0, 96);
        /* A network player cannot restart the level or rewind just their
         * machine. Keep Resume, Quit and Game Settings on the solo layout. */
        if (!layout && network_coop_active())
        {
            struct ui_widget_child_reference *children = device_settings_campaign.list_children[layout];
            children[1] = children[3];
            children[2] = children[4];
            children[1].vertical_offset = 24;
            children[2].vertical_offset = 48;
            performance_pause_block(&device_settings_campaign.list[layout].child_widgets, 3, children);
        }
        else
            performance_pause_block(&device_settings_campaign.list[layout].child_widgets, 5, device_settings_campaign.list_children[layout]);
        cloned_list = device_settings_register(native_lists[layout], &device_settings_campaign.list[layout]);
        if (cloned_list == NONE) return FALSE;
        csmemcpy(device_settings_campaign.root_children[layout], device_settings_campaign.root[layout].child_widgets.address,
            sizeof(device_settings_campaign.root_children[layout]));
        for (row = 0; row < 5; row++)
            if (device_settings_campaign.root_children[layout][row].widget_tag.index == list_tag)
            {
                device_settings_campaign.root_children[layout][row].widget_tag.index = cloned_list;
                /* Five 27px selectors at 24px pitch fit above the original
                 * divider when the list starts 6px below the frame top. */
                device_settings_campaign.root_children[layout][row].vertical_offset -= 3;
                found_list = TRUE;
            }
        if (!found_list) return FALSE;
        performance_pause_block(&device_settings_campaign.root[layout].child_widgets, 5, device_settings_campaign.root_children[layout]);
        device_settings_campaign.tags[layout] = device_settings_register(root_names[layout], &device_settings_campaign.root[layout]);
        if (device_settings_campaign.tags[layout] == NONE) return FALSE;
    }
    device_settings_campaign.ready = TRUE;
    return TRUE;
}

static long game_settings_remap_tag(long tag)
{
    short layout;
    char const *name = tag == NONE ? NULL : tag_get_name(tag);
    if (!name) return tag;
    for (layout = 0; layout < 2; layout++)
        if (!strcmp(name, device_settings_campaign_roots[layout]))
        {
            if ((!device_settings_campaign.ready || tag_loaded(UI_WIDGET_DEFINITION_TAG, "ui\\native_settings\\campaign_pause") != device_settings_campaign.tags[0]) &&
                !device_settings_campaign_build()) return tag;
            return device_settings_campaign.tags[layout];
        }
    if (strcmp(name, DEVICE_SETTINGS_ENTRY)) return tag;
    if ((!device_settings.ready || tag_loaded(UI_WIDGET_DEFINITION_TAG, "ui\\native_settings\\entry") != device_settings.entry_tag) && !device_settings_build()) return tag;
    return device_settings.entry_tag;
}

static long game_settings_pause_tag(short layout)
{
    long tag;
    if (layout < 0 || layout >= 3) return NONE;
    tag = tag_loaded(UI_WIDGET_DEFINITION_TAG, "ui\\native_settings\\screen_1_0");
    /* The pause builder calls us before publishing its finished root. */
    if (!device_settings.ready || tag == NONE || tag != device_settings.screen_tags[_ds_pause_1p][_ds_game])
        if (!device_settings_build()) return NONE;
    return device_settings.screen_tags[layout + 1][_ds_game];
}

static struct device_settings_draft *device_settings_draft_for(struct widget_instance *widget)
{
    short local;
    while (widget && widget->parent) widget = widget->parent;
    if (!widget) return NULL;
    local = widget->local_player_index;
    if (local == NONE) local = 0;
    if (local < 0 || local >= MAXIMUM_NUMBER_OF_LOCAL_PLAYERS) return NULL;
    return &device_settings_drafts[local];
}

/* The setting a row shows, in either Pause size or on the main menu. */
static short device_settings_row_setting(struct widget_instance const *widget)
{
    short row;
    if (!widget || widget->definition_tag_index == NONE) return NONE;
    for (row = 0; row < NUMBER_OF_DEVICE_SETTINGS; row++)
        if (widget->definition_tag_index == device_settings.row_tags[row] ||
            widget->definition_tag_index == device_settings.split_row_tags[row]) return row;
    return NONE;
}

static struct widget_instance *device_settings_find_row(struct widget_instance *root, short row)
{
    struct widget_instance *widget = widget_instance_find_by_tag_index_recursive(root, device_settings.row_tags[row]);
    if (!widget && device_settings.split_row_tags[row] != NONE)
        widget = widget_instance_find_by_tag_index_recursive(root, device_settings.split_row_tags[row]);
    return widget;
}

static struct widget_instance *device_settings_find_heading(struct widget_instance *root, short page)
{
    struct widget_instance *widget = widget_instance_find_by_tag_index_recursive(root, device_settings.heading_tags[page]);
    if (!widget && device_settings.split_heading_tags[page] != NONE)
        widget = widget_instance_find_by_tag_index_recursive(root, device_settings.split_heading_tags[page]);
    return widget;
}

static boolean game_settings_is_adjustable(struct widget_instance *widget)
{
    return device_settings.ready && device_settings_row_setting(widget) != NONE;
}

static boolean game_settings_is_native_spinner(struct widget_instance *widget)
{
    short row;
    if (!widget || widget->definition_tag_index == NONE || !device_settings.ready || !device_settings.native_pages) return FALSE;
    for (row = 0; row < NUMBER_OF_DEVICE_SETTINGS; row++)
        if (widget->definition_tag_index == device_settings_native.spinner_tags[row]) return TRUE;
    return FALSE;
}

static double device_settings_cycle_choice(double value, short function, short const *choices, short count)
{
    short index;
    for (index = 0; index < count; index++) if (value == choices[index]) break;
    if (index == count) return choices[function == _device_settings_next ? 0 : count - 1];
    return choices[(index + (function == _device_settings_next ? 1 : count - 1)) % count];
}

static boolean device_settings_is_stick_deadzone(short setting)
{
    return setting == _device_setting_left_stick_deadzone || setting == _device_setting_right_stick_deadzone;
}

static void device_settings_render_draft(struct device_settings_draft *draft)
{
    static char const *const names[NUMBER_OF_DEVICE_SETTINGS] = {
        "Master", "Music", "Effects", "Dialogue", "Volume",
        "Menu Music", "Fullscreen", "VSync", "Smooth Motion",
        "Countdown", "Beeps", "Minutes", "Item Cues", "Position", "Timer Size",
        "Original Xbox", "Community", "Join In Progress", "Left Deadzone", "Right Deadzone", "Look Acceleration", "Menu Repeat", "Asset Quality"
        , "Resolution"
        , "FPS Limit"
#if defined(HALO_MACOS) && !defined(HALO_IOS)
        , "Anti-Aliasing"
#endif
#if HALO_DEVICE_HAS_DIRECT_CAMERA
        , "Direct Camera"
#endif
        , "Default Game Types", "Look Horizontal", "Look Vertical", "Digsite MP"
        };
    short row, local = (short)(draft - device_settings_drafts);
    for (row = 0; row < NUMBER_OF_DEVICE_SETTINGS; row++)
    {
        struct widget_instance *widget = device_settings_find_row(draft->root, row);
        char text[128];
        short index = (short)(_ds_value_start + local * NUMBER_OF_DEVICE_SETTINGS + row);
        if (!widget) continue;
        char value[32];
        if (device_settings.native_pages)
        {
            widget = widget_instance_find_by_tag_index_recursive(widget, device_settings_native.spinner_tags[row]);
            if (!widget) continue;
        }
        if (row < _device_setting_menu_music || row == _device_setting_timer_scale)
            snprintf(value, sizeof(value), "%.4g%%", draft->values[row] * 100.0);
        else if (row == _device_setting_timer_position)
        {
            static char const *const positions[] = {"Top Center", "Bottom Center", "Bottom Right"};
            short position = (short)draft->values[row];
            snprintf(value, sizeof(value), "%s", positions[position >= 0 && position <= 2 ? position : 0]);
        }
#if defined(HALO_MACOS) && !defined(HALO_IOS)
        else if (row == _device_setting_anti_aliasing)
            snprintf(value, sizeof(value), "%s", draft->values[row] != 0.0 ? "FXAA" : device_settings.native_pages ? "OFF" : "Off");
#endif
        else if (row == _device_setting_frame_limit)
        {
            if (draft->values[row] == 0.0) snprintf(value, sizeof(value), "Uncapped");
            else snprintf(value, sizeof(value), "%.0f FPS", draft->values[row]);
        }
        else if (row == _device_setting_render_height)
        {
            if (draft->values[row] == -1.0) snprintf(value, sizeof(value), "Auto");
            else if (draft->values[row] == 0.0) snprintf(value, sizeof(value), "Native");
            else snprintf(value, sizeof(value), "%.0fp", draft->values[row]);
        }
        else if (device_settings_is_stick_deadzone(row))
        {
            short preset;
            for (preset = 0; preset < (short)NUMBEROF(device_settings_deadzone_presets); preset++)
                if (draft->values[row] == device_settings_deadzone_presets[preset]) break;
            if (preset < (short)NUMBEROF(device_settings_deadzone_presets))
                snprintf(value, sizeof(value), "%s", device_settings_deadzone_labels[preset]);
            else snprintf(value, sizeof(value), device_settings.native_pages ? "%.3g%%" : "%.2g%%",
                draft->values[row] * 100.0 / 32767.0);
        }
        else if (row == _device_setting_look_acceleration)
            snprintf(value, sizeof(value), "%s", draft->values[row] != 0.0 ? "Xbox" : "Off");
        else if (row == _device_setting_look_sensitivity_horizontal || row == _device_setting_look_sensitivity_vertical)
        {
            if (draft->values[row] == 0.0) snprintf(value, sizeof(value), "Profile");
            else snprintf(value, sizeof(value), "%.0f", draft->values[row]);
        }
        else if (row == _device_setting_fast_menu_repeat)
            snprintf(value, sizeof(value), "%s", draft->values[row] != 0.0 ? "Faster" : "Original");
        else if (row == _device_setting_asset_quality)
            snprintf(value, sizeof(value), "%s", draft->values[row] != 0.0 ? "Upres" : "Original");
        /* The main menu's capitals; Pause's values read as words, like Xbox and Original. */
        else if (device_settings.native_pages) snprintf(value, sizeof(value), "%s", draft->values[row] != 0.0 ? "ON" : "OFF");
        else snprintf(value, sizeof(value), "%s", draft->values[row] != 0.0 ? "On" : "Off");
        if (device_settings.native_pages) snprintf(text, sizeof(text), "%s", value);
        /* A Pause row: the name at the left, its value at the right. */
        else snprintf(text, sizeof(text), "%s\t< %s >", names[row], value);
        device_settings_text(index, text);
        if (device_settings.native_pages) widget->parameters.list.selected_index = index;
        else widget->parameters.text_box.string_list_index = index;
    }
}

/* Event dispatch copies this handler so the standard engine owns widget
 * deletion and history. Changing a shared definition would affect other users. */
static struct ui_widget_event_handler_reference *game_settings_route_handler(
    struct widget_instance **dispatch_widget, struct ui_widget_event_handler_reference *handler,
    struct ui_widget_event_handler_reference *copy)
{
    struct widget_instance *widget = *dispatch_widget;
    struct device_settings_draft *draft;
    struct widget_instance *column;
    if (!device_settings.ready || !device_settings.native_pages || !widget ||
        handler->function != _device_settings_accept || handler->event_type != _gamepad_analog_button_a)
        return handler;
    draft = device_settings_draft_for(widget);
    column = widget->child;
#ifdef HALO_DESKTOP_STATS
    if (draft && draft->root == widget && draft->page == _ds_multiplayer && column && column->focused_child &&
        column->focused_child->definition_tag_index == device_settings.stats_tag)
    {
        *copy = device_settings.stats_events[0];
        *dispatch_widget = column->focused_child;
        return copy;
    }
#endif
    if (draft && draft->root == widget && draft->page == _ds_audio &&
        column && column->focused_child &&
        column->focused_child->definition_tag_index == device_settings.timer_tags[_ds_main])
    {
        *copy = device_settings.timer_events[_ds_main][0];
        /* Launch from the focused link so history restores this row. */
        *dispatch_widget = column->focused_child;
        return copy;
    }
    return handler;
}

static boolean game_settings_event(struct widget_instance *widget, short function)
{
    struct widget_instance *root = widget, *footer, *heading;
    struct device_settings_draft *draft = device_settings_draft_for(widget);
    short layout, active_layout = NONE, page = NONE, row;
    if (!root) return FALSE;
    while (root->parent) root = root->parent;
    if (root->definition_tag_index != NONE && root->definition_tag_index == device_settings.about_tag)
    {
        unsigned pages = device_settings_about_page_count();
        if (function == _device_settings_cancel) return TRUE;
        if (function == _device_settings_about_initialize) device_settings.about_page = 0;
        else if (function == _device_settings_about_next)
            device_settings.about_page = (device_settings.about_page + 1) % pages;
        else if (function == _device_settings_about_previous)
            device_settings.about_page = (device_settings.about_page + pages - 1) % pages;
        else return FALSE;
        device_settings_refresh_about();
        return TRUE;
    }
    if (!draft) return FALSE;
    for (layout = 0; layout < _ds_layout_count; layout++)
        for (row = 0; row < _ds_page_count; row++)
            if (root->definition_tag_index != NONE && root->definition_tag_index == device_settings.screen_tags[layout][row])
            { page = row; active_layout = layout; }
    /* The outer Settings chooser also uses these Back events. */
    if (page == NONE) return function == _device_settings_cancel;
    if (function == _device_settings_initialize)
    {
        if (page == _ds_game)
        {
            draft->audio_session = draft->entering_timer = draft->resume_audio = FALSE;
            return TRUE;
        }
        if (!((page == _ds_audio && draft->audio_session && draft->resume_audio) ||
              (page == _ds_timer && draft->audio_session && draft->entering_timer)))
        {
            for (row = 0; row < NUMBER_OF_DEVICE_SETTINGS; row++)
                draft->original[row] = draft->values[row] = device_settings_get(row);
            if (page == _ds_timer)
                csmemcpy(draft->timer_snapshot, draft->values, sizeof(draft->timer_snapshot));
        }
        draft->root = root;
        draft->page = page;
        draft->layout = active_layout;
        draft->audio_session = page == _ds_audio || page == _ds_timer;
        draft->entering_timer = draft->resume_audio = FALSE;
        heading = device_settings_find_heading(root, page);
        if (heading) heading->parameters.text_box.string_list_index = device_settings_page_titles[page];
        device_settings_render_draft(draft);
        return TRUE;
    }
    if (function == _device_settings_cancel && page == _ds_game) return TRUE;
    if (draft->root != root || page == _ds_game) return FALSE;
#ifdef HALO_DESKTOP_STATS
    if (function == _device_settings_link_stats)
    {
        if (active_layout != _ds_main || page != _ds_multiplayer || widget->definition_tag_index != device_settings.stats_tag ||
            draft != &device_settings_drafts[0]) return FALSE;
        match_stats_toggle();
        device_settings_refresh_stats();
        return TRUE;
    }
#endif
    if (function == _device_settings_enter_timer)
    {
        if (page != _ds_audio || !draft->audio_session) return FALSE;
        csmemcpy(draft->timer_snapshot, draft->values, sizeof(draft->timer_snapshot));
        draft->entering_timer = TRUE;
        return TRUE;
    }
    if (function == _device_settings_cancel)
    {
        if (page == _ds_timer)
        {
            for (row = 0; row < device_settings_page_counts[_ds_timer]; row++)
            {
                short setting = device_settings_page_rows[_ds_timer][row];
                draft->values[setting] = draft->timer_snapshot[setting];
            }
            draft->resume_audio = TRUE;
        }
        else draft->audio_session = draft->resume_audio = FALSE;
        draft->entering_timer = FALSE;
        return TRUE;
    }
    footer = widget_instance_find_by_tag_index_recursive(root, device_settings.footer_tags[page]);
    heading = device_settings_find_heading(root, page);
    if (function == _device_settings_accept)
    {
        unsigned long changed = 0;
        int result;
        if (page == _ds_timer)
        {
            draft->resume_audio = TRUE;
            draft->entering_timer = FALSE;
            return TRUE;
        }
        for (row = 0; row < NUMBER_OF_DEVICE_SETTINGS; row++)
            if (draft->values[row] != draft->original[row]) changed |= 1UL << row;
        result = device_settings_apply(changed, draft->values);
        if (result <= 0)
        {
            if (result < 0)
            {
                for (row = 0; row < NUMBER_OF_DEVICE_SETTINGS; row++)
                    draft->original[row] = draft->values[row] = device_settings_get(row);
                device_settings_render_draft(draft);
            }
            if (footer) footer->parameters.text_box.string_list_index = result < 0 ? _ds_partial_failure_help : _ds_failure_help;
            else if (heading) heading->parameters.text_box.string_list_index = result < 0 ? _ds_partial_failure_brief : _ds_failure_brief;
            ui_play_audio_feedback_sound(_ui_audio_feedback_flag_failure);
            return FALSE;
        }
        for (row = 0; row < NUMBER_OF_DEVICE_SETTINGS; row++) draft->original[row] = draft->values[row];
        draft->audio_session = draft->entering_timer = draft->resume_audio = FALSE;
        return TRUE;
    }
    if (function != _device_settings_next && function != _device_settings_previous) return FALSE;
    row = device_settings_row_setting(widget);
    for (layout = 0; row == NONE && device_settings.native_pages && layout < NUMBER_OF_DEVICE_SETTINGS; layout++)
        if (widget->definition_tag_index == device_settings_native.spinner_tags[layout]) row = layout;
    if (row == NONE) return FALSE;
    if (row == _device_setting_render_height)
    {
        static short const choices[] = {
#if defined(HALO_IOS)
            /* An iPhone's Native is under 1440 lines, so the taller presets
             * would only draw pixels its display cannot show. */
            480, 720, 1080, 0
#else
#if !defined(HALO_MACOS) && !defined(HALO_ANDROID)
            -1,
#endif
            0, 480, 720, 1080, 1440, 2160
#endif
            };
        draft->values[row] = device_settings_cycle_choice(draft->values[row], function, choices, NUMBEROF(choices));
    }
    else
    if (row == _device_setting_frame_limit)
    {
        static short const choices[] = {0, 30, 60, 120};
        draft->values[row] = device_settings_cycle_choice(draft->values[row], function, choices, NUMBEROF(choices));
    }
    else
    if (row < _device_setting_menu_music || row == _device_setting_timer_scale)
    {
        /* Preserve exact off-step values until their row is edited. */
        double grid = row == _device_setting_timer_scale ? 20.0 : 10.0;
        double steps = draft->values[row] * grid;
        short step = (short)(steps + 0.000001);
        short minimum = row == _device_setting_timer_scale ? 10 : 0;
        short maximum = (short)grid;
        if (function == _device_settings_next) step++;
        else if (steps - step < 0.000001) step--;
        if (step < minimum) step = minimum;
        if (step > maximum) step = maximum;
        draft->values[row] = step / grid;
    }
    else if (row == _device_setting_timer_position)
        draft->values[row] = ((short)draft->values[row] + (function == _device_settings_next ? 1 : 2)) % 3;
    else if (row == _device_setting_look_sensitivity_horizontal || row == _device_setting_look_sensitivity_vertical)
    {
        /* Profile (0), then the original scale's 1 to 10; no wrap at either end. */
        short step = (short)draft->values[row] + (function == _device_settings_next ? 1 : -1);
        draft->values[row] = step < 0 ? 0 : step > HALO_CONTROLLER_LOOK_SENSITIVITY_MAX ?
            HALO_CONTROLLER_LOOK_SENSITIVITY_MAX : step;
    }
    else if (device_settings_is_stick_deadzone(row))
    {
        short preset;
        /* Keep custom raw values until this row is edited. Each direction
         * chooses its nearest preset, with no wrap at either endpoint. */
        if (function == _device_settings_next)
        {
            for (preset = 0; preset < (short)NUMBEROF(device_settings_deadzone_presets); preset++)
                if (device_settings_deadzone_presets[preset] > draft->values[row])
                { draft->values[row] = device_settings_deadzone_presets[preset]; break; }
        }
        else
        {
            for (preset = (short)NUMBEROF(device_settings_deadzone_presets) - 1; preset >= 0; preset--)
                if (device_settings_deadzone_presets[preset] < draft->values[row])
                { draft->values[row] = device_settings_deadzone_presets[preset]; break; }
        }
    }
    else draft->values[row] = draft->values[row] == 0.0 ? 1.0 : 0.0;
    if (footer) footer->parameters.text_box.string_list_index = device_settings_page_help[page];
    if (heading) heading->parameters.text_box.string_list_index = device_settings_page_titles[page];
    device_settings_render_draft(draft);
    if (game_settings_is_native_spinner(widget))
        widget->parameters.list.last_list_tab_direction = function == _device_settings_next ? 15 : -15;
    return TRUE;
}

static void game_settings_input(struct widget_instance *widget, short function)
{
    short index = widget->focused_child ? (short)widget_instance_get_child_index_from_parent(widget->focused_child) : 0;
    if (!device_settings.ready) return;
    if (function == _device_settings_chooser_preview && widget->definition_tag_index == device_settings_native.game_menu_tag)
    {
        struct widget_instance *preview = widget->parameters.list.extended_description;
        if (preview && preview->child && preview->child->next && preview->child->next->next)
        {
            preview->child->visible = index == 0 || index == 2;
            preview->child->animation.current_frame_index = index == 2 ? 1 : 2;
            preview->child->next->visible = index == 1 || index == 3 || index == 4;
            preview->child->next->animation.current_frame_index = 0;
            preview->child->next->next->parameters.text_box.string_list_index = index >= 0 && index < (short)DEVICE_SETTINGS_CHOICE_COUNT ? index : 0;
        }
    }
    else if (function == _device_settings_option_help)
    {
        struct device_settings_draft *draft = device_settings_draft_for(widget);
        struct widget_instance *footer;
        short count, setting;
        if (!draft || !draft->root || widget->parent != draft->root || draft->page <= _ds_game || draft->page >= _ds_page_count) return;
#ifdef HALO_DESKTOP_STATS
        if (draft->page == _ds_multiplayer) device_settings_refresh_stats();
#endif
        count = device_settings_row_count(draft->layout, draft->page);
        setting = index >= 0 && index < count ? device_settings_rows(draft->layout, draft->page)[index] : NONE;
        if (device_settings.native_pages && (draft->page == _ds_audio || (draft->page == _ds_multiplayer && DEVICE_STATS_LINK)))
        {
            struct widget_instance *caption = widget_instance_find_by_tag_index_recursive(draft->root, device_settings_native.audio_accept_tag);
            if (caption) caption->parameters.text_box.string_list_index = setting == NONE && index >= 0 && index < count ?
                _ds_select_key_label : _ds_accept_key_label;
        }
        footer = widget_instance_find_by_tag_index_recursive(draft->root, device_settings.footer_tags[draft->page]);
        if (!footer || footer->parameters.text_box.string_list_index == _ds_failure_help ||
            footer->parameters.text_box.string_list_index == _ds_partial_failure_help) return;
        if (index >= 0 && index < count)
        {
            footer->parameters.text_box.string_list_index = setting != NONE ? (short)(_ds_help_start + setting) :
                draft->page == _ds_multiplayer ? _ds_stats_help : _ds_timer_link_help;
        }
        else if (!device_settings.native_pages && index == count)
            footer->parameters.text_box.string_list_index = device_settings_page_help[draft->page];
    }
}
#undef DEVICE_SETTINGS_STRING_COUNT
#undef DEVICE_SETTINGS_CHOICE_COUNT
#undef DEVICE_SETTINGS_ENTRY
#undef DEVICE_PROFILE_PICKER
#undef DEVICE_OPTIONS_PREFIX
#undef DEVICE_CHOOSER_PREFIX
#undef DEVICE_CONTROLS_PREFIX
#undef DEVICE_SETTINGS_MAX_PAGE_ROWS
