"""Native game-settings navigation and real TOML persistence, using temporary files."""
import ast
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

from tools.test_input_bindings import PREFIX, PORT, ROOT, SDL
from tools.primary_checkout import PRIMARY
from tools.test_performance_ui import fixture_source


CONFIG_HARNESS = r'''
#include <assert.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <SDL3/SDL.h>
#include "port_config.h"
void platform_log(const char *format, ...) { (void)format; }
#ifndef HALO_ANDROID
const char *SDL_GetBasePath(void) {
    static char path[1024]; snprintf(path,sizeof(path),"%s/",getenv("HALO_SAVE_ROOT")); return path;
}
bool SDL_GetPathInfo(const char *path, SDL_PathInfo *info) {
    struct stat file;
    if (stat(path, &file)) return false;
    info->type = S_ISREG(file.st_mode) ? SDL_PATHTYPE_FILE : SDL_PATHTYPE_OTHER;
    return true;
}
void *SDL_LoadFile(const char *path,size_t *size) {
    FILE *file=fopen(path,"rb"); if(!file) return NULL;
    assert(!fseek(file,0,SEEK_END)); long length=ftell(file); assert(length>=0); rewind(file);
    void *data=malloc((size_t)length+1); assert(data);
    assert(fread(data,1,(size_t)length,file)==(size_t)length); fclose(file); *size=(size_t)length; return data;
}
bool SDL_SaveFile(const char *path,const void *data,size_t size) {
    FILE *file=fopen(path,"wb"); if(!file) return false;
    bool written=fwrite(data,1,size,file)==size; return fclose(file)==0 && written;
}
void SDL_free(void *data) { free(data); }
#endif
int main(int argc,char **argv) {
    assert(argc==5);
    int numeric=!strcmp(argv[2],"number") || !strcmp(argv[2],"number_failure");
    const char *read_setting=numeric || !strcmp(argv[3],"maps.show_og") || !strcmp(argv[3],"maps.show_community") || !strcmp(argv[3],"maps.show_digsite") ||
        !strcmp(argv[3],"network.join_in_progress") || !strcmp(argv[3],"input.look_acceleration") ||
        !strcmp(argv[3],"input.fast_menu_repeat") || !strcmp(argv[3],"display.high_res_hud") ? argv[3]:"audio.menu_music";
    int original=numeric ? (int)config_integer(read_setting):
        !strcmp(read_setting,"display.high_res_hud") ? asset_quality_upres():config_boolean(read_setting);
    if(!strcmp(argv[1],"read")) { printf("%d\n",original); return 0; }
    char path[1024]; snprintf(path,sizeof(path),"%s/config.toml",getenv("HALO_SAVE_ROOT"));
    FILE *input=fopen(argv[1],"rb"),*output=fopen(path,"wb"); assert(input && output);
    for(int c;(c=fgetc(input))!=EOF;) assert(fputc(c,output)!=EOF);
    assert(!fclose(input) && !fclose(output));
    if(!strcmp(argv[2],"asset")) {
        /* The game draws a whole frame with one Asset Quality. An accepted change is taken up between
         * frames, and counted once, so that a renderer's caches know what they hold is for the other choice. */
        int first=asset_quality_upres();
        assert(asset_quality_begin_frame()==0 && asset_quality_upres()==first);
        assert(config_write_boolean("display.high_res_hud",!first));
        assert(config_boolean("display.high_res_hud")==!first && asset_quality_upres()==first);
        assert(asset_quality_begin_frame()==1 && asset_quality_upres()==!first);
        assert(asset_quality_begin_frame()==1 && asset_quality_upres()==!first);
        assert(config_write_boolean("display.high_res_hud",first));
        assert(asset_quality_begin_frame()==2 && asset_quality_upres()==first);
        puts("asset quality applied between frames"); return 0;
    }
    if(!strcmp(argv[2],"failure") || !strcmp(argv[2],"number_failure")) assert(!chmod(path,0400));
    const char *names[]={argv[3]}; double values[]={strtod(argv[4],NULL)};
    int result=numeric ? config_write_numbers(names,values,1):config_write_boolean(argv[3],atoi(argv[4]));
    printf("%d %d %d\n",original,result,numeric ? (int)config_integer(read_setting):config_boolean(read_setting));
    assert(!chmod(path,0600)); return 0;
}
'''

UI_STUBS = r'''
#define csmemcpy memcpy
#define FLAG(n) (1L << (n))
#define MAXIMUM_NUMBER_OF_LOCAL_PLAYERS 4
enum { _ui_audio_feedback_flag_failure=7, _ui_audio_feedback_cursor=1, _ui_widget_type_bitmap=0 };
/* NATIVE PREVIEW CALLBACK */
enum { _gamepad_analog_button_a=0, _gamepad_analog_button_b=1,
 _gamepad_binary_button_dpad_up=8, _gamepad_binary_button_dpad_down,
 _gamepad_binary_button_dpad_left, _gamepad_binary_button_dpad_right,
 _gamepad_binary_button_start, _gamepad_binary_button_back, NUMBER_OF_GAMEPAD_BUTTONS=16 };
/* NATIVE ENUMS */
#define TEST_FLAG(flags,bit) (((flags) & FLAG(bit)) != 0)
static struct { short pause_game_time_count; boolean sound_paused;
    struct widget_instance *active_widgets[4]; int initialization_thread; } widget_globals;
static boolean settings_game_paused, settings_sound_paused, we_are_at_the_main_menu, settings_multiplayer;
static boolean main_menu_is_active(void) { return we_are_at_the_main_menu; }
static boolean game_engine_running(void) { return settings_multiplayer; }
static struct game_variant *game_engine_get_variant(void) { return &edited; }
static boolean playlist_profile_variant_is_locked(const struct game_variant *variant) { (void)variant; return locked; }
static boolean game_time_get_paused(void) { return settings_game_paused; }
static void game_time_set_paused(boolean paused) { settings_game_paused=paused; }
static void sound_pause(boolean paused) { settings_sound_paused=paused; }
static void main_menu_ensure_player_queues_exist(void) { assert(0); }
static void game_time_dispose_from_old_map(void) { assert(0); }
static void game_time_initialize_for_new_map(void) { assert(0); }
static void game_time_start(void) { assert(0); }
/* PRODUCTION WIDGET PAUSE LIFECYCLE */
struct event_record { int unused; };
static size_t ustrlen(const wchar_t *s) { return wcslen(s); }
static void *global_network_game_server_get(void) { return NULL; }
static int forge_can_edit(void) { return 0; }
static int forge_can_copy(void) { return 0; }
static int forge_copy_guest(void) { abort(); }
static void forge_enter(void) { abort(); }
static unsigned long performance_options_get_flags(void) { return 0; }
static boolean performance_options_set_host_flags(unsigned long flags) { (void)flags; return FALSE; }
static boolean widget_event_function_list_widget_goto_next_item(struct widget_instance *w,struct event_record *e,boolean *d) {
    (void)e; (void)d; w->parameters.list.selected_index=(w->parameters.list.selected_index+1)%w->parameters.list.number_of_items; return TRUE;
}
#include "game/device_settings.h"
#define HALO_CONTROLLER_LOOK_SENSITIVITY_MAX 10
static double settings_values[NUMBER_OF_DEVICE_SETTINGS];
static unsigned writes,errors;
static unsigned long applied_mask;
static boolean save_succeeds, rollback_incomplete;
static void ui_play_audio_feedback_sound(short sound) { assert(sound==7 || sound==1); if(sound==7) errors++; }
double device_settings_get(short setting) { assert(setting>=0 && setting<NUMBER_OF_DEVICE_SETTINGS); return settings_values[setting]; }
int device_settings_apply(unsigned long mask,const double values[NUMBER_OF_DEVICE_SETTINGS]) {
    if(!mask) return TRUE;
    writes++; applied_mask=mask; if(!save_succeeds) return FALSE;
    if(rollback_incomplete) { settings_values[_device_setting_fullscreen]=0; return -1; }
    for(unsigned i=0;i<NUMBER_OF_DEVICE_SETTINGS;i++) if(mask & (1UL<<i)) settings_values[i]=values[i];
    return TRUE;
}
/* The production Pause kit sizes every page; its renderer has its own
 * asset/UV fixture (tools/test_native_pause_frame.py). */
/* SHARED NATIVE PAUSE DEPENDENCIES */
#include "interface/native_multiplayer_pause.inc"
#include "interface/performance_pause_menu.inc"
#include "include/halo_og_version.h"
static int online_campaign;
static int network_coop_active(void) { return online_campaign; }
enum { _coop_lobby_update = 32045 };
static void ui_online_coop_lobby_update(struct widget_instance *w) { (void)w; assert(0); }
#include "src/match_stats.h"
#ifdef HALO_DESKTOP_STATS
static int test_stats_state;
static const char *test_stats_username;
int match_stats_state(char detail[STATS_USERNAME_MAX+1]) {
    strcpy(detail, test_stats_state==STATS_WAITING ? "ABC123" : test_stats_username ? test_stats_username : "");
    return test_stats_state;
}
void match_stats_toggle(void) { test_stats_state = test_stats_state == STATS_OFF ? STATS_WAITING : STATS_OFF; }
#endif
#include "interface/game_settings_menu.inc"
'''

UI_HARNESS = r'''
static struct cache_file_tag_instance settings_map[64];
static struct cache_file_tag_header settings_header;
static struct ui_widget_definition originals[12], originals_before[12];
static struct ui_widget_child_reference original_roots[3][5],original_lists[2][4];
static struct ui_widget_event_handler_reference original_entry_events[2], original_leave_event;
static long entry_id,profile_id,original_root_ids[3],original_list_ids[2],resume_id,quit_id;
static int settings_assets[5];
static long add_stock(long group,const char *name,void *definition) {
    assert(settings_header.tag_count < (long)NUMBEROF(settings_map));
    long id=stock_id(settings_header.tag_count);
    settings_map[settings_header.tag_count++]=(struct cache_file_tag_instance){group,{NONE,NONE},id,(char *)name,definition,{0,0}};
    return id;
}
/* Retail Multiplayer chooser geometry from the owned ui.map audit. The
 * full four-choice source stays intact while Settings borrows two rows. */
#define CHOOSER_PREFIX "ui\\shell\\main_menu\\multiplayer_type_select\\"
enum { CHOOSER_ROOT, CHOOSER_HEADER, CHOOSER_LIST, CHOOSER_PREVIEW,
    CHOOSER_MP_PICTURE, CHOOSER_DESCRIPTION, CHOOSER_COOP, CHOOSER_SPLIT,
    CHOOSER_CONNECTED, CHOOSER_GAMETYPES, CHOOSER_PROFILE_PICTURE,
    CHOOSER_BUTTON_KEY, CHOOSER_BLUE_LINE, CHOOSER_WIDGET_COUNT };
static const char *chooser_names[CHOOSER_WIDGET_COUNT]={
    CHOOSER_PREFIX "multiplayer_type_select_screen", CHOOSER_PREFIX "header_multiplayer",
    CHOOSER_PREFIX "multiplayer_type_select_list", CHOOSER_PREFIX "multiplayer_type_list_ext_desc",
    CHOOSER_PREFIX "multiplayer_options_pic", CHOOSER_PREFIX "multiplayer_options_txt",
    CHOOSER_PREFIX "multiplayer_type_coop_item", CHOOSER_PREFIX "multiplayer_type_split_item",
    CHOOSER_PREFIX "multiplayer_type_conn_item", CHOOSER_PREFIX "multiplayer_type_gametypes_item",
    "ui\\shell\\main_menu\\settings_select\\player_setup\\player_profile_edit\\profile_edit_extended_desc_pic",
    "ui\\shell\\main_menu\\button_key", "ui\\shell\\main_menu\\blueline"
};
static struct {
    struct ui_widget_definition defs[CHOOSER_WIDGET_COUNT];
    struct ui_widget_child_reference root[4], list[4], preview[2];
    struct ui_widget_event_handler_reference root_event, row_events[4][2];
    struct ui_widget_game_data_input_reference input;
} chooser,chooser_before;
static long chooser_ids[CHOOSER_WIDGET_COUNT];
static int chooser_assets[8];
static void chooser_setup(void) {
    memset(&chooser,0,sizeof(chooser));
    long large_font=add_stock(FONT_GROUP_TAG,"ui\\large_ui",&chooser_assets[0]);
    long gradient=add_stock('bitm',"ui\\shell\\bitmaps\\gradient",&chooser_assets[1]);
    long panel=add_stock('bitm',"ui\\shell\\bitmaps\\list_field",&chooser_assets[2]);
    long mp_picture=add_stock('bitm',CHOOSER_PREFIX "mp_options",&chooser_assets[3]);
    long profile_picture=add_stock('bitm',"ui\\shell\\main_menu\\settings_select\\player_setup\\player_profile_edit\\profile_options",&chooser_assets[4]);
    long row_top=add_stock('bitm',"ui\\shell\\bitmaps\\list_item_bkd_top",&chooser_assets[5]);
    long row_regular=add_stock('bitm',"ui\\shell\\bitmaps\\list_item_bkd",&chooser_assets[6]);
    long blue_line=add_stock('bitm',"ui\\shell\\bitmaps\\blue",&chooser_assets[7]);
    for(unsigned i=0;i<CHOOSER_WIDGET_COUNT;i++) {
        performance_pause_clear_definition(&chooser.defs[i]);
        chooser.defs[i].controller_index=0;
        chooser_ids[i]=add_stock('DeLa',chooser_names[i],&chooser.defs[i]);
    }
    chooser.defs[CHOOSER_ROOT].bounds=(rectangle2d){0,0,480,640};
    chooser.defs[CHOOSER_ROOT].controller_index=4;
    chooser.defs[CHOOSER_ROOT].flags=1;
    chooser.defs[CHOOSER_ROOT].background_bitmap=device_settings_reference('bitm',gradient);
    chooser.defs[CHOOSER_ROOT].child_widgets=(struct tag_block){4,chooser.root,NULL};
    chooser.root_event=(struct ui_widget_event_handler_reference){.flags=0x80,.event_type=24,.function=24,
        .widget_tag={'DeLa',NULL,0,NONE}};
    chooser.defs[CHOOSER_ROOT].event_handlers=(struct tag_block){1,&chooser.root_event,NULL};
    chooser.defs[CHOOSER_HEADER].bounds=(rectangle2d){11,35,70,298};
    chooser.defs[CHOOSER_LIST].bounds=chooser.defs[CHOOSER_ROOT].bounds;
    chooser.defs[CHOOSER_LIST].type=_ui_widget_type_column_list;
    chooser.defs[CHOOSER_LIST].controller_index=4;
    chooser.defs[CHOOSER_LIST].flags=0x21;
    chooser.defs[CHOOSER_LIST].child_widgets=(struct tag_block){4,chooser.list,NULL};
    chooser.defs[CHOOSER_LIST].extended_description_widget=device_settings_reference('DeLa',chooser_ids[CHOOSER_PREVIEW]);
    chooser.input.function=5;
    chooser.defs[CHOOSER_LIST].game_data_inputs=(struct tag_block){1,&chooser.input,NULL};
    chooser.defs[CHOOSER_PREVIEW].bounds=(rectangle2d){78,275,400,595};
    chooser.defs[CHOOSER_PREVIEW].background_bitmap=device_settings_reference('bitm',panel);
    chooser.defs[CHOOSER_PREVIEW].text_color=(real_argb_color){1,0,0.5f,1};
    chooser.defs[CHOOSER_PREVIEW].child_widgets=(struct tag_block){2,chooser.preview,NULL};
    chooser.defs[CHOOSER_MP_PICTURE].bounds=(rectangle2d){82,288,326,595};
    chooser.defs[CHOOSER_MP_PICTURE].background_bitmap=device_settings_reference('bitm',mp_picture);
    chooser.defs[CHOOSER_PROFILE_PICTURE].bounds=(rectangle2d){85,288,287,567};
    chooser.defs[CHOOSER_PROFILE_PICTURE].background_bitmap=device_settings_reference('bitm',profile_picture);
    chooser.defs[CHOOSER_DESCRIPTION].bounds=(rectangle2d){285,290,390,580};
    chooser.defs[CHOOSER_DESCRIPTION].type=_ui_widget_type_text_box;
    chooser.defs[CHOOSER_DESCRIPTION].text_font=device_settings_reference(FONT_GROUP_TAG,large_font);
    chooser.defs[CHOOSER_DESCRIPTION].text_color=(real_argb_color){1,0.156863f,0.588235f,1};
    chooser.defs[CHOOSER_DESCRIPTION].text_label_string_list=ref(STRINGS_TAG);
    chooser.defs[CHOOSER_BUTTON_KEY].bounds=(rectangle2d){414,371,440,577};
    chooser.defs[CHOOSER_BLUE_LINE].bounds=(rectangle2d){0,0,2,192};
    chooser.defs[CHOOSER_BLUE_LINE].background_bitmap=device_settings_reference('bitm',blue_line);
    unsigned root_children[4]={CHOOSER_HEADER,CHOOSER_LIST,CHOOSER_BUTTON_KEY,CHOOSER_BLUE_LINE};
    for(unsigned i=0;i<4;i++) {
        performance_pause_child(&chooser.root[i],chooser_ids[root_children[i]],i==3 ? 64:0,i==3 ? 186:0);
        struct ui_widget_definition *row=&chooser.defs[CHOOSER_COOP+i];
        row->type=_ui_widget_type_text_box; row->controller_index=4;
        row->bounds=(rectangle2d){111+33*i,51,143+33*i,283};
        row->background_bitmap=device_settings_reference('bitm',i ? row_regular:row_top);
        row->text_font=device_settings_reference(FONT_GROUP_TAG,large_font);
        row->text_color=chooser.defs[CHOOSER_DESCRIPTION].text_color;
        row->text_label_string_list=ref(STRINGS_TAG);
        row->string_list_index=(short)(i+1);
        row->horizontal_offset=13; row->vertical_offset=5;
        for(unsigned j=0;j<2;j++) chooser.row_events[i][j]=(struct ui_widget_event_handler_reference){
            .flags=8,.event_type=j ? 12:0,.widget_tag={'DeLa',NULL,0,profile_id},.sound_effect={'snd!',NULL,0,NONE}};
        row->event_handlers=(struct tag_block){2,chooser.row_events[i],NULL};
        performance_pause_child(&chooser.list[i],chooser_ids[CHOOSER_COOP+i],0,i==3 ? -11:-33);
    }
    performance_pause_child(&chooser.preview[0],chooser_ids[CHOOSER_MP_PICTURE],0,0);
    performance_pause_child(&chooser.preview[1],chooser_ids[CHOOSER_DESCRIPTION],0,37);
    chooser_before=chooser;
}

/* Advanced Controls supplies the retail option rows and A Accept/B Cancel
 * page shape. Keep a separate snapshot to catch changes to cached stock tags. */
#define ADV_PREFIX "ui\\shell\\main_menu\\settings_select\\player_setup\\player_profile_edit\\advanced_controls\\"
enum { ADV_ROOT, ADV_MENU, ADV_HELP, ADV_ROW, ADV_LABEL, ADV_SPINNER,
    ADV_HEADER, ADV_KEY, ADV_B_BUTTON, ADV_CANCEL_LABEL, ADV_A_BUTTON,
    ADV_ACCEPT_LABEL, ADV_WIDGET_COUNT };
static const char *advanced_names[ADV_WIDGET_COUNT]={
    ADV_PREFIX "advanced_controls_screen", ADV_PREFIX "advanced_controls_menu",
    ADV_PREFIX "advanced_controls_help", ADV_PREFIX "op_controller_sensitivity",
    ADV_PREFIX "controller_sensitivity_label", ADV_PREFIX "controller_sensitivity_spinner",
    ADV_PREFIX "header_advanced_controls", "ui\\shell\\main_menu\\button_key_options",
    "ui\\shell\\main_menu\\b_butn", "ui\\shell\\main_menu\\=cancel",
    "ui\\shell\\main_menu\\a_butn", "ui\\shell\\main_menu\\=accept_new"
};
static struct {
    struct ui_widget_definition defs[ADV_WIDGET_COUNT];
    struct ui_widget_child_reference root[3],menu[5],row[2],key[4];
    struct ui_widget_event_handler_reference menu_events[3];
    struct ui_widget_game_data_input_reference input;
} advanced,advanced_before;
static long advanced_ids[ADV_WIDGET_COUNT];
static int advanced_assets[4];
static void advanced_setup(void) {
    memset(&advanced,0,sizeof(advanced));
    long background=add_stock('bitm',"ui\\shell\\bitmaps\\option_bkds",&advanced_assets[0]);
    long left=add_stock('bitm',"ui\\shell\\bitmaps\\arrow_sm_left",&advanced_assets[1]);
    long right=add_stock('bitm',"ui\\shell\\bitmaps\\arrow_sm_right",&advanced_assets[2]);
    long header=add_stock('bitm',ADV_PREFIX "header_advanced_controls",&advanced_assets[3]);
    for(unsigned i=0;i<ADV_WIDGET_COUNT;i++) {
        performance_pause_clear_definition(&advanced.defs[i]);
        advanced_ids[i]=add_stock('DeLa',advanced_names[i],&advanced.defs[i]);
    }
    struct ui_widget_definition *root=&advanced.defs[ADV_ROOT],*menu=&advanced.defs[ADV_MENU];
    root->bounds=(rectangle2d){0,0,480,640}; root->controller_index=4; root->flags=1;
    root->background_bitmap=chooser.defs[CHOOSER_ROOT].background_bitmap;
    root->child_widgets=(struct tag_block){3,advanced.root,NULL};
    unsigned root_children[3]={ADV_MENU,ADV_HEADER,ADV_KEY};
    for(unsigned i=0;i<3;i++) performance_pause_child(&advanced.root[i],advanced_ids[root_children[i]],0,0);
    menu->type=_ui_widget_type_column_list; menu->bounds=root->bounds; menu->controller_index=4;
    menu->flags=9; menu->child_widgets=(struct tag_block){5,advanced.menu,NULL};
    menu->extended_description_widget=device_settings_reference('DeLa',advanced_ids[ADV_HELP]);
    advanced.input.function=17; menu->game_data_inputs=(struct tag_block){1,&advanced.input,NULL};
    for(unsigned i=0;i<5;i++) performance_pause_child(&advanced.menu[i],advanced_ids[ADV_ROW],54,73+30*i);
    for(unsigned i=0;i<3;i++) advanced.menu_events[i]=(struct ui_widget_event_handler_reference){
        .flags=i ? 0x280:0x80,.event_type=i==0 ? 24:i==1 ? 0:12,.function=i ? 71:69,
        .widget_tag={'DeLa',NULL,0,NONE},.sound_effect={'snd!',NULL,0,NONE}};
    menu->event_handlers=(struct tag_block){3,advanced.menu_events,NULL};
    struct ui_widget_definition *row=&advanced.defs[ADV_ROW],*label=&advanced.defs[ADV_LABEL],*spinner=&advanced.defs[ADV_SPINNER];
    row->bounds=(rectangle2d){0,0,28,512}; row->controller_index=4; row->flags=1;
    row->background_bitmap=device_settings_reference('bitm',background);
    row->text_color=chooser.defs[CHOOSER_DESCRIPTION].text_color;
    row->child_widgets=(struct tag_block){2,advanced.row,NULL};
    performance_pause_child(&advanced.row[0],advanced_ids[ADV_LABEL],0,0);
    performance_pause_child(&advanced.row[1],advanced_ids[ADV_SPINNER],373,1);
    label->type=_ui_widget_type_text_box; label->bounds=(rectangle2d){0,0,22,300};
    label->text_color=row->text_color; label->text_font=chooser.defs[CHOOSER_DESCRIPTION].text_font;
    label->text_label_string_list=ref(STRINGS_TAG); label->string_list_index=1;
    label->horizontal_offset=13; label->vertical_offset=4;
    spinner->type=_ui_widget_type_spinner_list; spinner->controller_index=4;
    spinner->bounds=(rectangle2d){2,3,22,36}; spinner->flags=0x41; spinner->list_flags=2;
    spinner->text_color=row->text_color; spinner->text_font=label->text_font;
    spinner->justification=_text_justification_center; spinner->vertical_offset=4;
    spinner->text_label_string_list=ref(STRINGS_TAG);
    spinner->list_header_bitmap=device_settings_reference('bitm',left);
    spinner->list_footer_bitmap=device_settings_reference('bitm',right);
    spinner->list_header_bounds=(rectangle2d){7,-6,19,0}; spinner->list_footer_bounds=(rectangle2d){7,36,19,40};
    struct ui_widget_definition *help=&advanced.defs[ADV_HELP];
    help->type=_ui_widget_type_text_box; help->bounds=(rectangle2d){321,68,400,550};
    help->text_font=label->text_font; help->text_color=(real_argb_color){1,1,1,1};
    help->text_label_string_list=ref(STRINGS_TAG);
    advanced.defs[ADV_HEADER].bounds=(rectangle2d){11,35,70,459};
    advanced.defs[ADV_HEADER].background_bitmap=device_settings_reference('bitm',header);
    advanced.defs[ADV_KEY].bounds=(rectangle2d){414,250,440,577};
    advanced.defs[ADV_KEY].child_widgets=(struct tag_block){4,advanced.key,NULL};
    const short key_x[4]={346,368,471,492};
    for(unsigned i=0;i<4;i++) {
        performance_pause_child(&advanced.key[i],advanced_ids[ADV_B_BUTTON+i],key_x[i],414);
        advanced.defs[ADV_B_BUTTON+i].bounds=(rectangle2d){0,0,22,i%2 ? 160:22};
        if(i%2) {
            advanced.defs[ADV_B_BUTTON+i].type=_ui_widget_type_text_box;
            advanced.defs[ADV_B_BUTTON+i].text_font=label->text_font;
            advanced.defs[ADV_B_BUTTON+i].text_label_string_list=ref(STRINGS_TAG);
        }
    }
    advanced_before=advanced;
}

static void settings_setup(short mode) {
    assert(!widget_globals.pause_game_time_count && !settings_game_paused && !settings_sound_paused);
    setup(); memset(&device_settings,0,sizeof(device_settings)); memset(&device_settings_campaign,0,sizeof(device_settings_campaign));
    performance_pause_ready=native_multiplayer_pause_ready=FALSE;
    we_are_at_the_main_menu=mode==0; settings_multiplayer=mode==1;
    memset(settings_map,0,sizeof(settings_map)); memset(originals,0,sizeof(originals));
    settings_header=(struct cache_file_tag_header){0,123};
    if(mode==0) {
        memcpy(settings_map,stock_tags,sizeof(stock_tags)); settings_header.tag_count=STOCK_WIDGET_COUNT+1;
        stock.defs[SCREEN_TAG].bounds=(rectangle2d){0,0,480,640};
    }
    add_stock(FONT_GROUP_TAG,"ui\\small_ui",&originals[11]);
    for(unsigned i=0;i<12;i++) performance_pause_clear_definition(&originals[i]);
    originals[6].type=originals[7].type=_ui_widget_type_text_box;
    originals[6].text_font.index=stock_id(settings_header.tag_count-1);
    originals[6].bounds=(rectangle2d){0,0,27,202};
    if(mode!=0) {
        originals[6].text_font.index=add_stock(FONT_GROUP_TAG,"ui\\large_ui",&settings_assets[0]);
        originals[6].background_bitmap=device_settings_reference('bitm',add_stock('bitm',"ui\\shell\\bitmaps\\menu_bkds",&settings_assets[1]));
        originals[6].vertical_offset=3;
        originals[6].text_color=(real_argb_color){1,0.156863f,0.588235f,1};
        originals[8].bounds=(rectangle2d){0,0,24,174};
        add_stock('DeLa',"ui\\shell\\main_menu\\button_key_sm",&originals[8]);
        add_stock('bitm',"ui\\shell\\bitmaps\\pausebox2_left",&settings_assets[2]);
        add_stock('bitm',"ui\\shell\\bitmaps\\pausebox2_center",&settings_assets[3]);
        add_stock('bitm',"ui\\shell\\bitmaps\\pausebox2_right",&settings_assets[4]);
    }
    if(mode==0) {
        profile_id=add_stock('DeLa',"ui\\shell\\main_menu\\settings_select\\player_setup\\player_profile_select_screen",&originals[1]);
        entry_id=add_stock('DeLa',"ui\\shell\\main_menu\\main_menu_item_settings",&originals[0]);
        for(unsigned i=0;i<2;i++) original_entry_events[i]=(struct ui_widget_event_handler_reference){.flags=i ? 0x408:8,.event_type=i ? 12:0,.widget_tag={'DeLa',NULL,0,profile_id}};
        originals[0].event_handlers=(struct tag_block){2,original_entry_events,NULL};
        chooser_setup();
        advanced_setup();
    } else if(mode==1) {
        for(unsigned i=0;i<3;i++) {
            original_root_ids[i]=add_stock('DeLa',performance_pause_original_names[i],&originals[i]);
            originals[i].bounds=(rectangle2d){0,0,i ? 240:480,i==2 ? 320:640};
            originals[i].flags=0x1; /* Retail multiplayer menus keep the game running. */
            originals[i].child_widgets=(struct tag_block){3,original_roots[i],NULL};
        }
        original_list_ids[0]=add_stock('DeLa',"ui\\shell\\multiplayer_game\\pause_game\\mp_pause_list",&originals[3]);
        resume_id=add_stock('DeLa',"ui\\shell\\multiplayer_game\\pause_game\\resume_game_button",&originals[6]);
        original_leave_event=(struct ui_widget_event_handler_reference){.flags=FLAG(_event_handler_run_function_bit),.function=72};
        originals[7].event_handlers=(struct tag_block){1,&original_leave_event,NULL};
        quit_id=add_stock('DeLa',"ui\\shell\\multiplayer_game\\pause_game\\quit_netgame_button",&originals[7]);
        originals[3].type=3; originals[3].child_widgets=(struct tag_block){2,original_lists[0],NULL};
        original_lists[0][0].widget_tag=device_settings_reference('DeLa',resume_id);
        original_lists[0][1].widget_tag=device_settings_reference('DeLa',quit_id);
        for(unsigned i=0;i<3;i++) {
            for(unsigned j=0;j<3;j++) performance_pause_child(&original_roots[i][j],resume_id,0,0);
            performance_pause_child(&original_roots[i][1],original_list_ids[0],i==2 ? 58:218,i ? 95:207);
            original_roots[i][2].vertical_offset=i==0 ? 298:i==1 ? 186:180;
        }
    } else {
        for(unsigned i=0;i<2;i++) {
            original_root_ids[i]=add_stock('DeLa',device_settings_campaign_roots[i],&originals[i]);
            originals[i].bounds=(rectangle2d){0,0,i ? 240:480,640};
            originals[i].flags=0x3; /* Retail solo/co-op menus pause time and audio. */
            originals[i].child_widgets=(struct tag_block){5,original_roots[i],NULL};
        }
        original_list_ids[0]=add_stock('DeLa',"ui\\shell\\solo_game\\pause_game\\pause_list",&originals[3]);
        original_list_ids[1]=add_stock('DeLa',"ui\\shell\\solo_game\\pause_game\\coop_pause_list",&originals[4]);
        resume_id=add_stock('DeLa',"ui\\shell\\solo_game\\pause_game\\resume_game_button",&originals[6]);
        quit_id=add_stock('DeLa',"quit",&originals[7]);
        for(unsigned i=0;i<2;i++) {
            originals[3+i].type=3; originals[3+i].child_widgets=(struct tag_block){4,original_lists[i],NULL};
            for(unsigned j=0;j<4;j++) performance_pause_child(&original_lists[i][j],j ? quit_id:resume_id,0,j*28);
            for(unsigned j=0;j<5;j++) performance_pause_child(&original_roots[i][j],resume_id,0,0);
            performance_pause_child(&original_roots[i][0],resume_id,64,i ? 42:162);
            performance_pause_child(&original_roots[i][1],original_list_ids[i],72,i ? 51:171);
            performance_pause_child(&original_roots[i][2],resume_id,302,i ? 75:195);
            performance_pause_child(&original_roots[i][3],resume_id,302,i ? 46:166);
            performance_pause_child(&original_roots[i][4],resume_id,87,i ? 176:296);
        }
    }
    snapshot=stock; /* Include this fixture's authored stock screen bounds. */
    memcpy(originals_before,originals,sizeof(originals));
    cache_file_globals.tag_header=&settings_header; global_tag_instances=settings_map;
    register_calls=0; writes=errors=applied_mask=0; save_succeeds=TRUE; rollback_incomplete=FALSE;
    for(unsigned i=0;i<NUMBER_OF_DEVICE_SETTINGS;i++) settings_values[i]=i<_device_setting_menu_music ? 0.5:1;
    settings_values[_device_setting_master_volume]=0.125;
    settings_values[_device_setting_timer_items]=0;
    settings_values[_device_setting_timer_position]=0;
    settings_values[_device_setting_left_stick_deadzone]=9000;
    settings_values[_device_setting_right_stick_deadzone]=9000;
    settings_values[_device_setting_fast_menu_repeat]=1;
    settings_values[_device_setting_asset_quality]=0;
}
static struct widget_instance *open_settings(short layout,short page,short local) {
    unsigned previous_unloads=unload_calls;
    struct widget_instance *root=instantiate(device_settings.screen_tags[layout][page],NULL);
    root->local_player_index=local;
    assert(game_settings_event(root,_device_settings_initialize));
    assert(unload_calls==previous_unloads);
    assert(!memcmp(&snapshot,&stock,sizeof(stock)));
    assert(root->pause_game_time==(layout>=_ds_solo));
    assert(settings_game_paused==(layout>=_ds_solo) && settings_sound_paused==(layout>=_ds_solo));
    return root;
}
static struct widget_instance *setting_control(struct widget_instance *root,short setting) {
    struct widget_instance *w=device_settings.native_pages ?
        widget_instance_find_by_tag_index_recursive(root,device_settings_native.spinner_tags[setting]):
        device_settings_find_row(root,setting);
    assert(w); return w;
}
/* A Pause page in either size: the frame follows its content, every row has
 * the page's one font and size, and no row reaches the next. */
static void settings_check_pause_page(short layout,short page,struct ui_widget_definition const *base) {
    boolean split=base->bounds.y1<480,action=page!=_ds_game;
    short index=!split ? _native_pause_wide:action ? _native_pause_split_options:_native_pause_split_menu;
    const struct native_pause_style *style=&native_pause_styles[index];
    long font=tag_loaded(FONT_GROUP_TAG,style->small_font ? "ui\\small_ui":"ui\\large_ui");
    struct ui_widget_definition *screen=&device_settings.screen[layout][page],*column=&device_settings.column[layout][page];
    struct ui_widget_child_reference *children=device_settings.screen_children[layout][page];
    struct ui_widget_definition *frame=ui_widget_definition_get(children[0].widget_tag.index);
    struct ui_widget_definition *heading=ui_widget_definition_get(children[2].widget_tag.index);
    short count=device_settings_row_count(layout,page),rows=count+action,height=frame->bounds.y1;
    assert(device_settings.screen_tags[layout][_ds_multiplayer]==NONE);
    assert(device_settings.screen_tags[layout][_ds_map_packs]==NONE);
    if(page==_ds_game) {
        const short choices[]={_ds_audio,_ds_video,_ds_controller};
        assert(count==3);
        for(int i=0;i<count;i++)
            assert(device_settings.choice_events[layout][i][0].widget_tag.index==device_settings.screen_tags[layout][choices[i]]);
    }
    if(page==_ds_audio) {
        const long *tags=split ? device_settings.split_row_tags:device_settings.row_tags;
        assert(count==3);
        assert(device_settings.column_children[layout][page][0].widget_tag.index==tags[_device_setting_master_volume]);
        assert(device_settings.column_children[layout][page][1].widget_tag.index==tags[_device_setting_effects_volume]);
        assert(device_settings.column_children[layout][page][2].widget_tag.index==device_settings.timer_tags[layout]);
    }
    assert(TEST_FLAG(frame->flags,_widget_native_pause_frame_bit));
    assert(frame->bounds.x0==0 && frame->bounds.x1==style->row_width+2*NATIVE_PAUSE_FRAME_MARGIN);
    assert(children[0].horizontal_offset==children[1].horizontal_offset-NATIVE_PAUSE_FRAME_MARGIN);
    assert(children[0].horizontal_offset*2+frame->bounds.x1==base->bounds.x1);
    assert(children[0].vertical_offset>=0 && children[0].vertical_offset+height<=base->bounds.y1);
    /* One title style: the page's font in white, the same space around it on every page. */
    assert(children[2].widget_tag.index==(split ? device_settings.split_heading_tags[page]:device_settings.heading_tags[page]));
    assert(heading->text_font.index==font && heading->background_bitmap.index==NONE && !heading->flags);
    assert(heading->text_color.red==1 && heading->text_color.green==1 && heading->text_color.blue==1);
    assert(heading->bounds.x1==style->row_width && heading->bounds.y1==style->row_height);
    assert(children[2].horizontal_offset==children[1].horizontal_offset);
    assert(children[2].vertical_offset==children[0].vertical_offset+style->top);
    assert(children[1].vertical_offset==children[2].vertical_offset+style->row_height+style->title_gap);
    assert(children[1].vertical_offset+column->bounds.y1+style->bottom==children[0].vertical_offset+height-NATIVE_PAUSE_FOOTER);
    assert(children[3].widget_tag.index==native_pause_legend_tag());
    assert(children[3].horizontal_offset==children[1].horizontal_offset+native_pause_legend_x(index));
    assert(children[3].vertical_offset==children[0].vertical_offset+height-NATIVE_PAUSE_LEGEND_Y);
    assert(screen->child_widgets.count==(!split && action ? 5:4));
    if(!split && action) {
        assert(children[4].widget_tag.index==device_settings.footer_tags[page]);
        assert(children[4].vertical_offset>=children[0].vertical_offset+height && children[4].vertical_offset+60<=base->bounds.y1);
    }
    assert(column->bounds.x1==style->row_width && column->child_widgets.count==rows && rows<=NATIVE_PAUSE_MAXIMUM_ROWS);
    for(short i=0;i<rows;i++) {
        struct ui_widget_child_reference *child=&device_settings.column_children[layout][page][i];
        struct ui_widget_definition *row=ui_widget_definition_get(child->widget_tag.index);
        short setting=i<count && action ? device_settings_rows(layout,page)[i]:NONE;
        if(setting!=NONE) assert(child->widget_tag.index==(split ? device_settings.split_row_tags[setting]:device_settings.row_tags[setting]));
        else if(action && i==count) assert(child->widget_tag.index==(split ? device_settings.split_accept_tag:device_settings.accept_tag));
        assert(row->text_font.index==font);
        assert(row->bounds.x0==0 && row->bounds.y0==0 && row->bounds.x1==style->row_width && row->bounds.y1==style->row_height);
        assert(TEST_FLAG(row->flags,_widget_native_pause_row_bit) && row->background_bitmap.index==originals[6].background_bitmap.index);
        assert(row->vertical_offset==style->text_y && !child->horizontal_offset);
        /* A setting, and the link to a sub-page among settings: the name at the
         * left end and the value at the right, the same distance in. ACCEPT
         * and a list's rows are centred. */
        assert(row->horizontal_offset==(action && i<count ? style->text_inset:style->text_trail));
        assert(row->justification==_text_justification_center);
        assert(child->vertical_offset==i*style->row_height+(action && i==rows-1 ? style->action_gap:0));
        assert(child->vertical_offset+style->row_height<=column->bounds.y1);
    }
}
static void settings_structure(void) {
    settings_setup(0); assert(game_settings_remap_tag(entry_id)!=entry_id);
    assert(device_settings.settings_menu.child_widgets.count==3);
    assert(device_settings.column[0][_ds_game].child_widgets.count==5);
    assert(device_settings.column[0][_ds_audio].child_widgets.count==6);
    assert(device_settings.column[0][_ds_video].child_widgets.count==(HALO_DEVICE_MOBILE ? 7:6));
    assert(device_settings.column[0][_ds_timer].child_widgets.count==(HALO_DEVICE_MOBILE ? 5:7));
    assert(device_settings.column[0][_ds_controller].child_widgets.count==5);
    assert(device_settings.column[0][_ds_multiplayer].child_widgets.count==DEVICE_MULTIPLAYER_ROWS);
    assert(device_settings.column[0][_ds_map_packs].child_widgets.count==3);
    assert(!game_settings_is_adjustable(NULL));
    struct widget_instance item={0};
    for(unsigned i=0;i<NUMBER_OF_DEVICE_SETTINGS;i++) {
        item.definition_tag_index=device_settings.row_tags[i];
        assert(game_settings_is_adjustable(&item));
    }
    device_settings.ready=FALSE; assert(!game_settings_is_adjustable(&item)); device_settings.ready=TRUE;
    item.definition_tag_index=device_settings.entry_tag; assert(!game_settings_is_adjustable(&item));
    item.definition_tag_index=device_settings.accept_tag; assert(!game_settings_is_adjustable(&item));
    item.definition_tag_index=device_settings.footer_tags[_ds_audio]; assert(!game_settings_is_adjustable(&item));
    assert(device_settings.settings_events[0][0].widget_tag.index==profile_id);
    assert(game_settings_remap_tag(profile_id)==profile_id && game_settings_remap_tag(NONE)==NONE);
    for(unsigned i=0;i<2;i++) {
        assert(device_settings.entry_events[i].flags==(i ? 0x408:8));
        assert(device_settings.settings_events[0][i].sound_effect.index==NONE);
        assert(device_settings.settings_events[1][i].widget_tag.index==device_settings.screen_tags[0][_ds_game]);
        assert(device_settings.choice_events[0][i][0].widget_tag.index==device_settings.screen_tags[0][i+1]);
    }
    assert(!wcscmp(device_settings.text[_ds_audio_help],L"Effects includes announcer.\r\nLeft/Right: Adjust    B: Cancel"));
    assert(!memcmp(originals,originals_before,sizeof(originals)));
    assert(!memcmp(&chooser,&chooser_before,sizeof(chooser)));
    assert(!memcmp(&advanced,&advanced_before,sizeof(advanced)));
    assert(pb_editor_build()); assert(register_calls<MAXIMUM_RUNTIME_UI_TAGS);
    long old=device_settings.entry_tag; scenario_tags_unload();
    cache_file_globals.tags_loaded=TRUE; global_tag_instances=settings_map;
    assert(!tag_index_is_group(old,'DeLa'));
    assert(game_settings_remap_tag(entry_id)!=old);
}
static void settings_native_chooser(void) {
    settings_setup(0); assert(device_settings_build());
    struct ui_widget_definition *root=&device_settings.settings_screen,*menu=&device_settings.settings_menu;
    assert(root->type==chooser.defs[CHOOSER_ROOT].type && root->child_widgets.count==4);
    assert(!memcmp(&root->bounds,&chooser.defs[CHOOSER_ROOT].bounds,sizeof(root->bounds)));
    assert(root->background_bitmap.index==chooser.defs[CHOOSER_ROOT].background_bitmap.index);
    assert(menu->type==_ui_widget_type_column_list && menu->child_widgets.count==3);
    assert(menu->flags==chooser.defs[CHOOSER_LIST].flags);
    assert(!memcmp(&menu->bounds,&chooser.defs[CHOOSER_LIST].bounds,sizeof(menu->bounds)));
    assert(menu->game_data_inputs.count==1);
    assert(((struct ui_widget_game_data_input_reference *)menu->game_data_inputs.address)->function==1);
    assert(chooser.input.function==5); /* The source Multiplayer callback is untouched. */
    struct ui_widget_child_reference *children=root->child_widgets.address,*rows=menu->child_widgets.address;
    assert(ui_widget_definition_get(children[0].widget_tag.index)==&device_settings.settings_title);
    assert(ui_widget_definition_get(children[1].widget_tag.index)==menu);
    assert(!memcmp(&children[2],&chooser.root[2],sizeof(children[2]))); /* Native button legend. */
    assert(children[3].widget_tag.index==chooser.root[3].widget_tag.index);
    assert(children[3].horizontal_offset==chooser.root[3].horizontal_offset);
    assert(children[3].vertical_offset==chooser.root[3].vertical_offset); /* Separator follows all three rows. */
    assert(!wcscmp(string_at(&device_settings.settings_title,device_settings.settings_title.string_list_index),L"SETTINGS"));
    assert(device_settings.settings_title.justification==_text_justification_left);
    for(unsigned i=0;i<3;i++) {
        struct ui_widget_definition *choice=ui_widget_definition_get(rows[i].widget_tag.index),*original=&chooser.defs[CHOOSER_COOP+i];
        struct ui_widget_child_reference expected_child=chooser.list[i];
        expected_child.widget_tag=rows[i].widget_tag;
        assert(!memcmp(&rows[i],&expected_child,sizeof(expected_child)));
        assert(!memcmp(&choice->bounds,&original->bounds,sizeof(choice->bounds)));
        assert(choice->text_font.index==original->text_font.index);
        assert(choice->background_bitmap.index==original->background_bitmap.index);
        assert(!memcmp(&choice->text_color,&original->text_color,sizeof(choice->text_color)));
        assert(choice->horizontal_offset==13 && choice->vertical_offset==5 && choice->justification==_text_justification_left);
        assert(!wcscmp(string_at(choice,choice->string_list_index),i==2 ? L"ABOUT":i ? L"GAME SETTINGS":L"PROFILE SETTINGS"));
        assert(choice->event_handlers.count==2);
        struct ui_widget_event_handler_reference *events=choice->event_handlers.address;
        for(unsigned j=0;j<2;j++) {
            assert(events[j].event_type==(j ? 12:0) && events[j].flags==FLAG(_event_handler_open_widget_bit));
            assert(events[j].widget_tag.index==(i==2 ? device_settings.about_tag:i ? device_settings.screen_tags[_ds_main][_ds_game]:profile_id));
        }
    }
    struct ui_widget_definition *preview=ui_widget_definition_get(menu->extended_description_widget.index);
    assert(preview->child_widgets.count==2);
    assert(!memcmp(&preview->bounds,&chooser.defs[CHOOSER_PREVIEW].bounds,sizeof(preview->bounds)));
    assert(preview->background_bitmap.index==chooser.defs[CHOOSER_PREVIEW].background_bitmap.index);
    struct ui_widget_child_reference *parts=preview->child_widgets.address;
    for(unsigned i=0;i<2;i++) {
        struct ui_widget_child_reference expected_child=chooser.preview[i];
        expected_child.widget_tag=parts[i].widget_tag;
        assert(!memcmp(&parts[i],&expected_child,sizeof(expected_child)));
    }
    struct ui_widget_definition *picture=ui_widget_definition_get(parts[0].widget_tag.index);
    struct ui_widget_definition *description=ui_widget_definition_get(parts[1].widget_tag.index);
    assert(!strcmp(tag_get_name(parts[0].widget_tag.index),"ui\\native_settings\\preview_pic"));
    assert(picture->background_bitmap.index==chooser.defs[CHOOSER_PROFILE_PICTURE].background_bitmap.index);
    assert(!memcmp(&picture->bounds,&chooser.defs[CHOOSER_PROFILE_PICTURE].bounds,sizeof(picture->bounds)));
    assert(description->text_font.index==chooser.defs[CHOOSER_DESCRIPTION].text_font.index);
    assert(!memcmp(&description->text_color,&chooser.defs[CHOOSER_DESCRIPTION].text_color,sizeof(description->text_color)));
    assert(!memcmp(&description->bounds,&chooser.defs[CHOOSER_DESCRIPTION].bounds,sizeof(description->bounds)));
    assert(unicode_string_list_definition_get(description->text_label_string_list.index)->strings.count==3);
    assert(wcsstr(string_at(description,0),L"profile") && wcsstr(string_at(description,0),L"controls"));
    assert(wcsstr(string_at(description,1),L"audio") && wcsstr(string_at(description,1),L"video"));
    assert(wcsstr(string_at(description,2),L"historical"));
    struct widget_instance *screen=instantiate(device_settings.settings_tag,NULL),*list=screen->child->next;
    struct widget_instance *entry=list->child,*extended=list->parameters.list.extended_description;
    for(unsigned i=0;i<3;i++,entry=entry->next) {
        list->focused_child=entry; settings_menu_update_extended_description(list);
        assert(extended->child->animation.current_frame_index==(i ? 1:3));
        assert(extended->child->next->parameters.text_box.string_list_index==(short)i);
    }
    /* Moving back to Profile refreshes both picture and description. */
    list->focused_child=list->child; settings_menu_update_extended_description(list);
    assert(extended->child->animation.current_frame_index==3);
    assert(extended->child->next->parameters.text_box.string_list_index==0);
    dispose(screen);
    list=instantiate(chooser_ids[CHOOSER_LIST],NULL); entry=list->child;
    for(unsigned i=0;i<4;i++,entry=entry->next) {
        list->focused_child=entry; settings_menu_update_extended_description(list);
        assert(list->parameters.list.extended_description->child->animation.current_frame_index==(short)i);
        assert(list->parameters.list.extended_description->child->next->parameters.text_box.string_list_index==(short)i);
    }
    dispose(list);
    assert(!memcmp(&chooser,&chooser_before,sizeof(chooser)));
    assert(!memcmp(originals,originals_before,sizeof(originals)));
}
static unsigned about_back_calls;
static void widget_instance_go_back_to_previous(struct widget_instance *widget) {
    while(widget->parent) widget=widget->parent;
    assert(widget->definition_tag_index==device_settings.about_tag);
    about_back_calls++;
}
static boolean settings_about_send(struct widget_instance *widget,short event_type) {
    while(widget) {
        struct ui_widget_definition *definition=ui_widget_definition_get(widget->definition_tag_index);
        struct ui_widget_event_handler_reference *handlers=definition->event_handlers.address;
        for(long i=0;i<definition->event_handlers.count;i++) {
            struct ui_widget_event_handler_reference *handler=&handlers[i];
            if(handler->event_type!=event_type) continue;
            if(TEST_FLAG(handler->flags,_event_handler_run_function_bit)) assert(game_settings_event(widget,handler->function));
            enum { _ui_audio_feedback_none, _ui_audio_feedback_back };
            long audio_feedback=_ui_audio_feedback_none; boolean widget_deleted=FALSE;
            /* PRODUCTION ABOUT BACK DISPATCH */
            return widget_deleted ? audio_feedback==_ui_audio_feedback_back : TEST_FLAG(handler->flags,_event_handler_run_function_bit);
        }
        widget=widget->focused_child;
    }
    return FALSE;
}
#define SETTINGS_WIDE_(value) L##value
#define SETTINGS_WIDE(value) SETTINGS_WIDE_(value)
static rectangle2d settings_rendered_text_bounds(struct widget_instance *widget) {
    struct ui_widget_definition *definition=ui_widget_definition_get(widget->definition_tag_index);
    rectangle2d bounds=definition->bounds;
    struct { short x,y; } offset={0};
    for(struct widget_instance *parent=widget;parent;parent=parent->parent) {
        struct widget_instance *widget=parent;
        /* PRODUCTION RENDER OFFSET */
    }
    /* PRODUCTION TEXT BOUNDS */
    return bounds;
}
static boolean settings_about_line_matches(const wchar_t *line,size_t length,const char *expected) {
    if(length!=strlen(expected)) return FALSE;
    for(size_t i=0;i<length;i++) if(line[i]!=(unsigned char)expected[i]) return FALSE;
    return TRUE;
}
static void settings_about(void) {
    settings_setup(0); assert(device_settings_build());
    struct device_settings_draft before[4]; memcpy(before,device_settings_drafts,sizeof(before));
    double values[NUMBER_OF_DEVICE_SETTINGS]; memcpy(values,settings_values,sizeof(values));
    struct widget_instance *root=instantiate(device_settings.about_tag,NULL);
    struct widget_instance *legend=root->child->next->next;
    assert(!widget_instance_can_handle_events(root->child));
    assert(!widget_instance_can_handle_events(root->child->next));
    assert(root->definition_tag_index==device_settings.about_tag && root->type==_ui_widget_type_container);
    assert(device_settings.about_screen.event_handlers.count==7 && !device_settings.about_screen.game_data_inputs.count);
    assert(device_settings.about_body.text_font.index==tag_loaded(FONT_GROUP_TAG,"ui\\small_ui"));
    assert(device_settings.about_title.text_font.index==device_settings.settings_title.text_font.index);
    wchar_t *title=string_at(&device_settings.about_title,_ds_about_heading);
    assert(!wcscmp(title,L"Halo OG v" SETTINGS_WIDE(HALO_OG_VERSION) L" by @pfista"));
    assert(!memcmp(&device_settings.about_children[2],&chooser.root[2],sizeof(chooser.root[2])));
    assert(legend->definition_tag_index==chooser_ids[CHOOSER_BUTTON_KEY] && !legend->next);
    rectangle2d legend_bounds=settings_rendered_text_bounds(legend);
    assert(legend_bounds.y0==414 && legend_bounds.y1==440 && legend_bounds.x0==371 && legend_bounds.x1==577);
    rectangle2d body_bounds=settings_rendered_text_bounds(root->child->next);
    assert(body_bounds.y0==90 && body_bounds.y1==400 && body_bounds.x0==64 && body_bounds.x1==595);
    assert(settings_about_send(root,_widget_event_created) && !device_settings.about_page);
    wchar_t *body=string_at(&device_settings.about_body,_ds_about_info);
    assert(wcsstr(body,L"Based on Xbox build ") && wcsstr(body,SETTINGS_WIDE(HALO_OG_ENGINE_BUILD_NUMBER)));
    assert(wcsstr(body,L"Original Xbox NTSC gameplay target") && wcsstr(body,L"30 Hz simulation"));
    assert(wcsstr(body,L"https://oghalo.com") && wcsstr(body,L"Contributors (1/"));
    assert(wcsstr(body,L"Select: Next page") && wcsstr(body,L"Left/Right: Page"));
    about_back_calls=0;
    unsigned seen[HALO_OG_CONTRIBUTOR_COUNT]={0},pages=device_settings_about_page_count();
    unsigned contributor_pages=device_settings_about_contributor_page_count();
    unsigned original_section=0,original_name=0,original_names=0,expected_names=0;
    unsigned original_headings[HALO_OG_ORIGINAL_CREDIT_SECTION_COUNT]={0};
    assert(HALO_OG_ORIGINAL_CREDIT_SECTION_COUNT && HALO_OG_ORIGINAL_CREDIT_PAGE_COUNT);
    assert(contributor_pages==(HALO_OG_CONTRIBUTOR_COUNT+DEVICE_ABOUT_CREDITS_PER_PAGE-1)/DEVICE_ABOUT_CREDITS_PER_PAGE);
    assert(pages==contributor_pages+HALO_OG_ORIGINAL_CREDIT_PAGE_COUNT);
    for(unsigned i=0;i<HALO_OG_ORIGINAL_CREDIT_SECTION_COUNT;i++) {
        assert(halo_original_credit_sections[i].count);
        expected_names+=halo_original_credit_sections[i].count;
    }
    for(unsigned page=0;page<pages;page++) {
        assert(device_settings.about_page==page);
        body=string_at(&device_settings.about_body,_ds_about_info);
        assert(wcslen(body)<NUMBEROF(device_settings.about_text));
        const wchar_t *cursor=body;
        if(page<contributor_pages) {
            char heading[64]; wchar_t wide_heading[64];
            int length=snprintf(heading,sizeof(heading),"Contributors (%u/%u)",page+1,contributor_pages);
            assert(length>=0 && length<(int)NUMBEROF(wide_heading));
            for(int j=0;j<=length;j++) wide_heading[j]=(unsigned char)heading[j];
            assert(wcsstr(body,wide_heading) && !wcsstr(body,L"Xbox (2001) - Credits"));
            unsigned first=page*DEVICE_ABOUT_CREDITS_PER_PAGE,last=first+DEVICE_ABOUT_CREDITS_PER_PAGE;
            if(last>HALO_OG_CONTRIBUTOR_COUNT) last=HALO_OG_CONTRIBUTOR_COUNT;
            for(unsigned i=first;i<last;i++) {
                const struct halo_contributor_credit *credit=&halo_contributor_credits[i];
                char entry[256]; wchar_t wide[256];
                length=snprintf(entry,sizeof(entry),"\r\n%s%s - %u %s, %u LOC added",
                    credit->github ? "@":"",credit->github ? credit->github:credit->name,
                    credit->commits,credit->commits==1 ? "commit":"commits",credit->added_lines);
                assert(length>=0 && length<(int)NUMBEROF(wide));
                for(int j=0;j<=length;j++) wide[j]=(unsigned char)entry[j];
                cursor=wcsstr(cursor,wide); assert(cursor); cursor+=wcslen(wide); seen[i]++;
            }
        } else {
            char heading[128];
            int length=snprintf(heading,sizeof(heading),"Original Halo: Combat Evolved\r\nXbox (2001) - Credits (%u/%u)\r\n\r\n",
                page-contributor_pages+1,HALO_OG_ORIGINAL_CREDIT_PAGE_COUNT);
            assert(length>=0 && length<(int)sizeof(heading));
            assert(settings_about_line_matches(body,(size_t)length,heading));
            cursor+=length;
            const wchar_t *footer=wcsstr(cursor,L"\r\nSelect: Next page    Left/Right: Page");
            assert(footer && !wcscmp(footer,L"\r\nSelect: Next page    Left/Right: Page"));
            unsigned lines=0,page_names=0;
            boolean has_heading=FALSE,last_was_heading=FALSE;
            /* Compare the rendered line stream with the section roster, so
             * dropped, duplicated, reordered, or orphaned credits fail even
             * when the generated page table contains the same mistake. */
            while(cursor<footer) {
                const wchar_t *end=wcsstr(cursor,L"\r\n");
                if(!end || end>footer) end=footer;
                size_t line_length=(size_t)(end-cursor); lines++;
                if(line_length) {
                    assert(original_section<HALO_OG_ORIGINAL_CREDIT_SECTION_COUNT);
                    const struct halo_original_credit_section *section=&halo_original_credit_sections[original_section];
                    if(!has_heading) {
                        char role[256];
                        int role_length=snprintf(role,sizeof(role),"%s:",section->role);
                        assert(role_length>=0 && role_length<(int)sizeof(role));
                        assert(settings_about_line_matches(cursor,line_length,role));
                        original_headings[original_section]++; has_heading=TRUE; last_was_heading=TRUE;
                    } else {
                        assert(original_name<section->count);
                        assert(settings_about_line_matches(cursor,line_length,section->names[original_name]));
                        original_name++; original_names++; page_names++; last_was_heading=FALSE;
                        if(original_name==section->count) { original_section++; original_name=0; has_heading=FALSE; }
                    }
                }
                cursor=end<footer ? end+2:footer;
            }
            assert(lines<=8 && page_names && !last_was_heading);
        }
        assert(settings_about_send(root,_gamepad_analog_button_a));
        assert(!about_back_calls);
    }
    for(unsigned i=0;i<HALO_OG_CONTRIBUTOR_COUNT;i++) assert(seen[i]==1);
    assert(original_section==HALO_OG_ORIGINAL_CREDIT_SECTION_COUNT && !original_name && original_names==expected_names);
    for(unsigned i=0;i<HALO_OG_ORIGINAL_CREDIT_SECTION_COUNT;i++) assert(original_headings[i]);
    assert(!device_settings.about_page); /* Select wraps after the last page. */
    assert(settings_about_send(root,_gamepad_binary_button_dpad_left) && device_settings.about_page==pages-1);
    assert(wcsstr(string_at(&device_settings.about_body,_ds_about_info),L"Xbox (2001) - Credits"));
    assert(settings_about_send(root,_gamepad_binary_button_dpad_right) && !device_settings.about_page);
    assert(wcsstr(string_at(&device_settings.about_body,_ds_about_info),L"Contributors (1/"));
    /* Reverse navigation crosses the original/contributor boundary and wraps
     * exactly once, with each cursor position rendered as the right section. */
    for(unsigned step=1;step<=pages;step++) {
        assert(settings_about_send(root,_gamepad_binary_button_dpad_left));
        unsigned page=(pages-step)%pages;
        assert(device_settings.about_page==page);
        body=string_at(&device_settings.about_body,_ds_about_info);
        assert(wcsstr(body,page<contributor_pages ? L"Contributors (":L"Xbox (2001) - Credits ("));
    }
    assert(settings_about_send(root,_gamepad_binary_button_start) && device_settings.about_page==1%pages);
    assert(settings_about_send(root,_widget_event_created) && !device_settings.about_page); /* Reopening resets the cursor. */
    assert(!settings_about_send(root,_gamepad_binary_button_dpad_up));
    assert(!game_settings_event(root,_device_settings_accept));
    assert(settings_about_send(root,_widget_event_b_button) && about_back_calls==1);
    assert(settings_about_send(root,_widget_event_back_button) && about_back_calls==2);
    assert(!writes && !errors);
    assert(!memcmp(before,device_settings_drafts,sizeof(before)) && !memcmp(values,settings_values,sizeof(values)));
    assert(!settings_game_paused && !settings_sound_paused && !widget_globals.pause_game_time_count);
    dispose(root);
}
static void settings_native_options(void) {
    static const wchar_t *labels[NUMBER_OF_DEVICE_SETTINGS]={
        L"MASTER VOLUME:",L"MUSIC VOLUME:",L"EFFECTS VOLUME:",L"DIALOGUE VOLUME:",L"TIMER VOLUME:",
        L"MENU MUSIC:",L"FULLSCREEN:",L"VSYNC:",L"SMOOTH MOTION:",L"COUNTDOWN:",L"BEEPS:",
        L"MINUTE ANNOUNCEMENTS:",L"ITEM CUES:",L"TIMER POSITION:",L"TIMER SIZE:",
        L"ORIGINAL XBOX:",L"COMMUNITY:",L"JOIN IN PROGRESS:",L"LEFT STICK DEADZONE:",L"RIGHT STICK DEADZONE:",L"LOOK ACCELERATION:",L"",L"ASSET QUALITY:"
        ,L"RESOLUTION:"
        ,L"FPS LIMIT:"
#if defined(HALO_MACOS) && !defined(HALO_IOS)
        ,L"ANTI-ALIASING:"
#endif
#if HALO_DEVICE_HAS_DIRECT_CAMERA
        ,L"DIRECT CAMERA:"
#endif
        ,L"DEFAULT GAME TYPES:",L"HORIZONTAL SENSITIVITY:",L"VERTICAL SENSITIVITY:",L"DIGSITE MP:"};
    static const short rows_by_page[6][7]={
        {0,1,2,3,NONE,5},
#if defined(HALO_IOS)
        /* The iPhone lists only what it can change: no Fullscreen or VSync. */
        {8,_device_setting_direct_camera,_device_setting_frame_limit,_device_setting_render_height,22,13,14},
#elif defined(HALO_ANDROID) && !defined(HALO_MACOS)
        {7,8,_device_setting_frame_limit,_device_setting_render_height,22,13,14},
#else
        {6,7,8,22,_device_setting_render_height,_device_setting_frame_limit},
#endif
        {4,9,10,11,12,13,14},
        {_device_setting_look_sensitivity_horizontal,_device_setting_look_sensitivity_vertical,20,18,19
#if defined(HALO_MACOS) && !defined(HALO_IOS)
        ,_device_setting_direct_camera
#endif
        },
        {17,_device_setting_show_default_game_types,NONE},
        {15,16,_device_setting_show_digsite_maps}};
#if defined(HALO_MACOS) && !defined(HALO_IOS)
    static const short counts[6]={6,7,5,6,DEVICE_MULTIPLAYER_ROWS,3};
#else
    static const short counts[6]={6,HALO_DEVICE_MOBILE ? 7:6,HALO_DEVICE_MOBILE ? 5:7,5,DEVICE_MULTIPLAYER_ROWS,3};
#endif
    settings_setup(0); assert(device_settings_build());
    assert(device_settings.native_pages && !game_settings_is_native_spinner(NULL));
    for(short page=_ds_audio;page<_ds_page_count;page++) {
        struct ui_widget_definition *screen=&device_settings.screen[_ds_main][page];
        struct ui_widget_definition *column=&device_settings.column[_ds_main][page];
        struct ui_widget_definition *footer=&device_settings.footer[page];
        short count=counts[page-_ds_audio];
        assert(!memcmp(&screen->bounds,&advanced.defs[ADV_ROOT].bounds,sizeof(screen->bounds)));
        assert(screen->background_bitmap.index==advanced.defs[ADV_ROOT].background_bitmap.index);
        assert(screen->controller_index==_widget_controller_any && screen->child_widgets.count==4);
        struct ui_widget_child_reference *children=screen->child_widgets.address;
        assert(ui_widget_definition_get(children[0].widget_tag.index)==column);
        assert(ui_widget_definition_get(children[1].widget_tag.index)==&device_settings.heading[page]);
        if(page==_ds_audio || (page==_ds_multiplayer && count==3)) {
            assert(children[2].widget_tag.index==device_settings_native.audio_key_tag);
            struct ui_widget_child_reference *key=device_settings_native.audio_key.child_widgets.address;
            assert(device_settings_native.audio_key.child_widgets.count==4);
            for(unsigned i=0;i<3;i++) assert(!memcmp(&key[i],&advanced.key[i],sizeof(key[i])));
            assert(key[3].widget_tag.index==device_settings_native.audio_accept_tag);
            assert(!wcscmp(string_at(&device_settings_native.audio_accept_label,
                device_settings_native.audio_accept_label.string_list_index),L"=ACCEPT"));
        } else assert(!memcmp(&children[2],&advanced.root[2],sizeof(children[2])));
        assert(children[3].widget_tag.index==device_settings.footer_tags[page]);
        assert(column->type==_ui_widget_type_column_list && column->child_widgets.count==count);
        assert(column->extended_description_widget.index==NONE); /* Error/help is in the root tree. */
        assert(column->event_handlers.count==0); /* Stock profile save/init callbacks cannot run. */
        assert(column->game_data_inputs.count==1);
        assert(((struct ui_widget_game_data_input_reference *)column->game_data_inputs.address)->function==31981);
        assert(!memcmp(&footer->bounds,&advanced.defs[ADV_HELP].bounds,sizeof(footer->bounds)));
        assert(footer->text_font.index==advanced.defs[ADV_HELP].text_font.index);
        assert(footer->justification==_text_justification_left);
        assert(device_settings.heading[page].text_font.index==advanced.defs[ADV_LABEL].text_font.index);
        assert(device_settings.heading[page].justification==_text_justification_left);
        unsigned accept_events=0,cancel_events=0,created_events=0;
        for(long i=0;i<screen->event_handlers.count;i++) {
            struct ui_widget_event_handler_reference *event=(struct ui_widget_event_handler_reference *)screen->event_handlers.address+i;
            if(event->event_type==_gamepad_analog_button_a || event->event_type==_gamepad_binary_button_start) {
                assert(event->function==_device_settings_accept);
                assert(event->flags==(FLAG(_event_handler_run_function_bit)|FLAG(_event_handler_go_back_to_previous_widget_bit)));
                accept_events++;
            } else if(event->event_type==_widget_event_b_button || event->event_type==_widget_event_back_button) {
                assert(event->function==_device_settings_cancel);
                assert(event->flags==(FLAG(_event_handler_run_function_bit)|FLAG(_event_handler_go_back_to_previous_widget_bit))); cancel_events++;
            } else if(event->event_type==_widget_event_created) {
                assert(event->function==_device_settings_initialize && event->flags==FLAG(_event_handler_run_function_bit)); created_events++;
            } else assert(0);
        }
        assert(accept_events==2 && cancel_events==2 && created_events==1);
        struct ui_widget_child_reference *rows=column->child_widgets.address;
        for(short i=0;i<count;i++) {
            short setting=rows_by_page[page-_ds_audio][i];
            assert(rows[i].horizontal_offset==54 && rows[i].vertical_offset==73+30*i);
            struct ui_widget_definition *row=ui_widget_definition_get(rows[i].widget_tag.index);
            if(setting==NONE) {
                if(page==_ds_multiplayer) {
                    assert(rows[i].widget_tag.index==device_settings.stats_tag);
                    assert(!wcscmp(string_at(row,row->string_list_index),L"LINK DISCORD..."));
                    assert(row->event_handlers.count==2);
                    assert(((struct ui_widget_event_handler_reference *)row->event_handlers.address)->function==_device_settings_link_stats);
                    continue;
                }
                assert(rows[i].widget_tag.index==device_settings.timer_tags[_ds_main]);
                assert(row->type==_ui_widget_type_text_box && !row->child_widgets.count);
                assert(!wcscmp(string_at(row,row->string_list_index),L"TIMER AUDIO..."));
                assert(row->event_handlers.count==2);
                struct ui_widget_event_handler_reference *events=row->event_handlers.address;
                for(unsigned j=0;j<2;j++) {
                    assert(events[j].function==_device_settings_enter_timer);
                    assert(events[j].widget_tag.index==device_settings.screen_tags[_ds_main][_ds_timer]);
                }
                continue;
            }
            assert(rows[i].widget_tag.index==device_settings.row_tags[setting]);
            assert(row->type==_ui_widget_type_container && row->child_widgets.count==2);
            assert(row->background_bitmap.index==advanced.defs[ADV_ROW].background_bitmap.index);
            assert(!memcmp(&row->bounds,&advanced.defs[ADV_ROW].bounds,sizeof(row->bounds)));
            assert(row->event_handlers.count==0 && row->flags==FLAG(_widget_pass_unhandled_events_to_children_bit));
            struct ui_widget_child_reference *parts=row->child_widgets.address;
            struct ui_widget_definition *label=ui_widget_definition_get(parts[0].widget_tag.index);
            struct ui_widget_definition *spinner=ui_widget_definition_get(parts[1].widget_tag.index);
            assert(label->type==_ui_widget_type_text_box && !label->event_handlers.count && !label->flags);
            assert(label->horizontal_offset==13 && label->vertical_offset==4 && label->justification==_text_justification_left);
            assert(label->text_font.index==advanced.defs[ADV_LABEL].text_font.index);
            assert(!wcscmp(string_at(label,label->string_list_index),labels[setting]));
            assert(spinner->type==_ui_widget_type_spinner_list && parts[1].widget_tag.index==device_settings_native.spinner_tags[setting]);
            assert(!spinner->flags && !spinner->list_flags && !spinner->child_widgets.count);
            assert(spinner->bounds.x1-spinner->bounds.x0>=64); /* 12.5% fits without rounding. */
            assert(spinner->list_header_bitmap.index==advanced.defs[ADV_SPINNER].list_header_bitmap.index);
            assert(spinner->list_footer_bitmap.index==advanced.defs[ADV_SPINNER].list_footer_bitmap.index);
            assert(spinner->event_handlers.count==4 && spinner->justification==_text_justification_center);
            for(long event_index=0;event_index<spinner->event_handlers.count;event_index++) {
                struct ui_widget_event_handler_reference *event=(struct ui_widget_event_handler_reference *)spinner->event_handlers.address+event_index;
                assert(event->event_type!=_gamepad_analog_button_a && event->event_type!=_gamepad_binary_button_start);
            }
            struct widget_instance probe={.definition_tag_index=parts[1].widget_tag.index};
            assert(game_settings_is_native_spinner(&probe));
        }
        struct widget_instance *root=open_settings(_ds_main,page,0),*list=root->child;
        struct widget_instance *help=widget_instance_find_by_tag_index_recursive(root,device_settings.footer_tags[page]);
        for(short i=0;i<count;i++) {
            short setting=rows_by_page[page-_ds_audio][i];
            struct widget_instance *row=list->child;
            for(short j=0;j<i;j++) row=row->next;
            list->focused_child=row; list->parameters.list.selected_index=i;
            settings_render_inputs(list);
            short help_index=setting!=NONE ? _ds_help_start+setting:page==_ds_multiplayer ? _ds_stats_help:_ds_timer_link_help;
            assert(help->parameters.text_box.string_list_index==help_index);
            assert(wcslen(device_settings.text[help_index])>10);
            if(page==_ds_audio || (page==_ds_multiplayer && DEVICE_STATS_LINK)) {
                struct widget_instance *caption=widget_instance_find_by_tag_index_recursive(root,device_settings_native.audio_accept_tag);
                assert(caption && caption->parameters.text_box.string_list_index==(setting==NONE ? _ds_select_key_label:_ds_accept_key_label));
            }
            if(setting!=NONE) {
                struct widget_instance *spinner=setting_control(root,setting);
                assert(!spinner->child && spinner->parameters.list.selected_index==_ds_value_start+setting);
            }
        }
        assert(!writes); dispose(root);
    }
    /* Main settings also retain separate exact values if multiple controllers
     * open a page. Rendering one draft cannot overwrite another's string slot. */
    struct widget_instance *one=open_settings(_ds_main,_ds_audio,0),*two=open_settings(_ds_main,_ds_audio,3);
    assert(game_settings_event(setting_control(two,_device_setting_master_volume),_device_settings_next));
    assert(!wcscmp(device_settings.text[_ds_value_start],L"12.5%"));
    assert(!wcscmp(device_settings.text[_ds_value_start+3*NUMBER_OF_DEVICE_SETTINGS],L"20%"));
    assert(device_settings_drafts[0].values[_device_setting_master_volume]==0.125);
    assert(!writes); dispose(one); dispose(two);
    assert(!memcmp(&advanced,&advanced_before,sizeof(advanced)));
    assert(!memcmp(&chooser,&chooser_before,sizeof(chooser)));
}
static void settings_game_chooser(void) {
    settings_setup(0); assert(device_settings_build());
    struct ui_widget_definition *screen=&device_settings.screen[_ds_main][_ds_game];
    struct ui_widget_definition *column=&device_settings.column[_ds_main][_ds_game];
    assert(screen->child_widgets.count==4 && column->child_widgets.count==5);
    assert(!memcmp(&screen->bounds,&chooser.defs[CHOOSER_ROOT].bounds,sizeof(screen->bounds)));
    struct ui_widget_child_reference *children=screen->child_widgets.address,*rows=column->child_widgets.address;
    assert(!memcmp(&children[2],&chooser.root[2],sizeof(children[2])));
    assert(children[3].vertical_offset==252 && children[3].vertical_offset==chooser.root[3].vertical_offset+66);
    assert(column->game_data_inputs.count==1);
    assert(((struct ui_widget_game_data_input_reference *)column->game_data_inputs.address)->function==31980);
    static const wchar_t *names[]={L"AUDIO",L"VIDEO",L"CONTROLLER",L"MULTIPLAYER",L"MAP PACKS"};
    static const short pages[]={_ds_audio,_ds_video,_ds_controller,_ds_multiplayer,_ds_map_packs};
    for(unsigned i=0;i<5;i++) {
        struct ui_widget_definition *row=ui_widget_definition_get(rows[i].widget_tag.index);
        assert(row->background_bitmap.index==chooser.defs[CHOOSER_COOP+(i<4 ? i:3)].background_bitmap.index);
        assert(row->text_font.index==chooser.defs[CHOOSER_COOP+(i<4 ? i:3)].text_font.index);
        assert(row->horizontal_offset==13 && row->vertical_offset==5);
        assert(rows[i].vertical_offset==(i==4 ? 0:-33));
        assert(row->bounds.y0+rows[i].vertical_offset==78+33*(int)i);
        assert(row->bounds.y1+rows[i].vertical_offset==110+33*(int)i);
        assert(!wcscmp(string_at(row,row->string_list_index),names[i]));
        assert(row->event_handlers.count==2);
        struct ui_widget_event_handler_reference *events=row->event_handlers.address;
        for(unsigned j=0;j<2;j++) assert(events[j].widget_tag.index==device_settings.screen_tags[_ds_main][pages[i]]);
    }
    struct ui_widget_definition *preview=ui_widget_definition_get(column->extended_description_widget.index);
    assert(preview->child_widgets.count==3);
    struct ui_widget_child_reference *parts=preview->child_widgets.address;
    struct ui_widget_definition *audio=ui_widget_definition_get(parts[0].widget_tag.index);
    struct ui_widget_definition *video=ui_widget_definition_get(parts[1].widget_tag.index);
    struct ui_widget_definition *description=ui_widget_definition_get(parts[2].widget_tag.index);
    assert(audio->background_bitmap.index==chooser.defs[CHOOSER_PROFILE_PICTURE].background_bitmap.index);
    assert(video->background_bitmap.index==chooser.defs[CHOOSER_MP_PICTURE].background_bitmap.index);
    assert(unicode_string_list_definition_get(description->text_label_string_list.index)->strings.count==5);
    struct widget_instance *root=open_settings(_ds_main,_ds_game,0);
    struct widget_instance *list=widget_instance_find_by_tag_index_recursive(root,children[1].widget_tag.index);
    struct widget_instance *extended=list->parameters.list.extended_description;
    assert(extended && extended->child && extended->child->next && extended->child->next->next);
    for(unsigned turn=0;turn<6;turn++) {
        short selected=turn==5 ? 0:turn;
        list->focused_child=list->child;
        for(short i=0;i<selected;i++) list->focused_child=list->focused_child->next;
        list->parameters.list.selected_index=(short)selected;
        settings_render_inputs(list);
        assert(extended->child->visible==(selected==0 || selected==2) && extended->child->next->visible==(selected==1 || selected==3 || selected==4));
        assert(extended->child->animation.current_frame_index==(selected==2 ? 1:2));
        assert(extended->child->next->animation.current_frame_index==0);
        assert(extended->child->next->next->parameters.text_box.string_list_index==(short)selected);
    }
    assert(!writes); dispose(root);
    assert(!memcmp(&chooser,&chooser_before,sizeof(chooser)));
}
static void settings_staging(void) {
    settings_setup(0); assert(device_settings_build());
    struct widget_instance *root=open_settings(0,_ds_audio,0),*music=setting_control(root,_device_setting_music_volume);
    assert(!wcscmp(device_settings.text[_ds_value_start],L"12.5%"));
    assert(game_settings_event(music,_device_settings_next));
    assert(music->parameters.list.last_list_tab_direction==15);
    assert(!writes && settings_values[_device_setting_music_volume]==0.5);
    dispose(root); root=open_settings(0,_ds_audio,0); /* Back discards all draft edits. */
    assert(device_settings_drafts[0].values[_device_setting_music_volume]==0.5);
    music=setting_control(root,_device_setting_music_volume);
    assert(game_settings_event(music,_device_settings_next));
    save_succeeds=FALSE; assert(!game_settings_event(root,_device_settings_accept));
    assert(writes==1 && errors==1 && settings_values[_device_setting_music_volume]==0.5);
    assert(widget_instance_find_by_tag_index_recursive(root,device_settings.footer_tags[_ds_audio])->parameters.text_box.string_list_index==_ds_failure_help);
    root->child->focused_child=root->child->child->next->next;
    settings_render_inputs(root->child);
    assert(widget_instance_find_by_tag_index_recursive(root,device_settings.footer_tags[_ds_audio])->parameters.text_box.string_list_index==_ds_failure_help);
    save_succeeds=TRUE; assert(game_settings_event(root,_device_settings_accept));
    assert(writes==2 && applied_mask==(1UL<<_device_setting_music_volume));
    assert(settings_values[_device_setting_master_volume]==0.125 && settings_values[_device_setting_music_volume]==0.6);
    assert(game_settings_event(root,_device_settings_accept) && writes==2);
    struct widget_instance *master=setting_control(root,_device_setting_master_volume);
    assert(game_settings_event(master,_device_settings_previous));
    assert(master->parameters.list.last_list_tab_direction==-15);
    assert(device_settings_drafts[0].values[_device_setting_master_volume]==0.1);
    assert(widget_instance_find_by_tag_index_recursive(root,device_settings.footer_tags[_ds_audio])->parameters.text_box.string_list_index!=_ds_failure_help);
    for(unsigned i=0;i<20;i++) assert(game_settings_event(master,_device_settings_previous));
    assert(device_settings_drafts[0].values[_device_setting_master_volume]==0);
    for(unsigned i=0;i<20;i++) assert(game_settings_event(master,_device_settings_next));
    assert(device_settings_drafts[0].values[_device_setting_master_volume]==1);
    dispose(root); root=open_settings(0,_ds_video,0);
    assert(game_settings_event(setting_control(root,_device_setting_interpolation),_device_settings_next));
    assert(game_settings_event(root,_device_settings_accept));
    assert(applied_mask==(1UL<<_device_setting_interpolation) && !settings_values[_device_setting_interpolation]);
    {
        /* A live Video row every platform shows: the iPhone has no VSync row. */
#if defined(HALO_IOS)
        const short live=_device_setting_direct_camera;
#else
        const short live=_device_setting_vsync;
#endif
        const double saved=settings_values[live];
        assert(game_settings_event(setting_control(root,live),_device_settings_next));
        rollback_incomplete=TRUE; assert(!game_settings_event(root,_device_settings_accept));
        assert(!device_settings_drafts[0].values[_device_setting_fullscreen]);
        assert(device_settings_drafts[0].values[live]==saved);
    }
    assert(widget_instance_find_by_tag_index_recursive(root,device_settings.footer_tags[_ds_video])->parameters.text_box.string_list_index==_ds_partial_failure_help);
    settings_render_inputs(root->child);
    assert(widget_instance_find_by_tag_index_recursive(root,device_settings.footer_tags[_ds_video])->parameters.text_box.string_list_index==_ds_partial_failure_help);
    rollback_incomplete=FALSE;
    assert(!game_settings_event(root,17)); dispose(root);
}
static void settings_multiplayer_staging(void) {
    const short layout=_ds_main,local=0;
    settings_setup(0);
    assert(device_settings_build());
    struct widget_instance *root=open_settings(layout,_ds_multiplayer,local);
#ifdef HALO_DESKTOP_STATS
    struct widget_instance *link=widget_instance_find_by_tag_index_recursive(root,device_settings.stats_tag);
    assert(link && test_stats_state==STATS_OFF);
    {
        root->child->focused_child=link;
        struct widget_instance *dispatch=root;
        struct ui_widget_event_handler_reference copy;
        assert(game_settings_route_handler(&dispatch,&device_settings_native.detail_events[3],&copy)==&copy);
        assert(dispatch==link && copy.function==_device_settings_link_stats);
    }
    assert(game_settings_event(link,_device_settings_link_stats));
    {
        assert(!wcscmp(device_settings.text[_ds_stats_label],L"CANCEL ABC123"));
        test_stats_username="pilot.1";
        test_stats_state=STATS_LINKED;
        device_settings_refresh_stats();
        assert(!wcscmp(device_settings.text[_ds_stats_help],L"Linked as @pilot.1\r\nSelect to stop sharing."));
        test_stats_state=STATS_TEST;
        device_settings_refresh_stats();
        assert(wcsstr(device_settings.text[_ds_stats_help],L"@pilot.1") && wcsstr(device_settings.text[_ds_stats_help],L"Private test"));
        test_stats_state=STATS_PASSED;
        test_stats_username="abcdefghijklmnop1234567890_.abcd";
        device_settings_refresh_stats();
        assert(wcsstr(device_settings.text[_ds_stats_help],L"@abcdefghijklmnop\r\n1234567890_.abcd"));
        assert(wcsstr(device_settings.text[_ds_stats_help],L"Test passed"));
        test_stats_username=NULL;
        assert(game_settings_event(link,_device_settings_link_stats));
        assert(!wcsstr(device_settings.text[_ds_stats_help],L"@"));
    }
    assert(!writes && test_stats_state==STATS_OFF);
#else
    assert(DEVICE_MULTIPLAYER_ROWS==2);
#endif
    assert(game_settings_event(root,_device_settings_cancel)); dispose(root);
    settings_values[_device_setting_show_digsite_maps]=1;
    root=open_settings(layout,_ds_map_packs,local);
    assert(device_settings_drafts[local].values[_device_setting_show_og_maps]==1 &&
        device_settings_drafts[local].values[_device_setting_show_community_maps]==1 &&
        device_settings_drafts[local].values[_device_setting_show_digsite_maps]==1);
    assert(game_settings_event(setting_control(root,_device_setting_show_community_maps),_device_settings_next));
    assert(game_settings_event(setting_control(root,_device_setting_show_digsite_maps),_device_settings_previous));
    assert(!writes && settings_values[_device_setting_show_community_maps]==1 &&
        settings_values[_device_setting_show_digsite_maps]==1);
    assert(game_settings_event(root,_device_settings_cancel)); dispose(root);
    root=open_settings(layout,_ds_map_packs,local);
    assert(device_settings_drafts[local].values[_device_setting_show_community_maps]==1 &&
        device_settings_drafts[local].values[_device_setting_show_digsite_maps]==1);
    assert(game_settings_event(setting_control(root,_device_setting_show_community_maps),_device_settings_next));
    assert(game_settings_event(setting_control(root,_device_setting_show_digsite_maps),_device_settings_next));
    save_succeeds=FALSE;
    assert(!game_settings_event(root,_device_settings_accept));
    assert(settings_values[_device_setting_show_community_maps]==1 && settings_values[_device_setting_show_digsite_maps]==1);
    save_succeeds=TRUE; assert(game_settings_event(root,_device_settings_accept));
    assert(writes==2 && applied_mask==((1UL<<_device_setting_show_community_maps)|(1UL<<_device_setting_show_digsite_maps)));
    assert(settings_values[_device_setting_show_og_maps]==1 && settings_values[_device_setting_show_community_maps]==0 &&
        settings_values[_device_setting_show_digsite_maps]==0 && settings_values[_device_setting_master_volume]==0.125);
    assert(game_settings_event(root,_device_settings_accept) && writes==2);
    dispose(root);
    root=open_settings(layout,_ds_multiplayer,local);
    assert(game_settings_event(setting_control(root,_device_setting_join_in_progress),_device_settings_next));
    assert(game_settings_event(root,_device_settings_accept));
    assert(!settings_values[_device_setting_join_in_progress] && writes==3);
    dispose(root);
}
static struct widget_instance *enter_timer(struct widget_instance *audio,short layout,short local) {
    struct widget_instance *link=widget_instance_find_by_tag_index_recursive(audio,device_settings.timer_tags[layout]);
    assert(link && !game_settings_is_adjustable(link));
    if(layout==_ds_main) {
        struct ui_widget_event_handler_reference copy,original=device_settings_native.detail_events[3];
        struct widget_instance *dispatch=audio;
        audio->child->focused_child=link;
        struct ui_widget_event_handler_reference *routed=game_settings_route_handler(&dispatch,&device_settings_native.detail_events[3],&copy);
        assert(routed==&copy && routed->function==_device_settings_enter_timer);
        assert(dispatch==link); /* Engine history records the parent Audio row. */
        assert(routed->flags==(FLAG(_event_handler_run_function_bit)|FLAG(_event_handler_open_widget_bit)));
        assert(routed->widget_tag.index==device_settings.screen_tags[layout][_ds_timer]);
        assert(!memcmp(&original,&device_settings_native.detail_events[3],sizeof(original)));
        /* Start still accepts the parent page, including when Timer Audio has focus. */
        dispatch=audio;
        assert(game_settings_route_handler(&dispatch,&device_settings_native.detail_events[4],&copy)==&device_settings_native.detail_events[4]);
        assert(dispatch==audio);
        dispatch=link;
        assert(game_settings_route_handler(&dispatch,&device_settings_native.detail_events[3],&copy)==&device_settings_native.detail_events[3]);
        assert(dispatch==link);
        audio->child->focused_child=audio->child->child;
        dispatch=audio;
        assert(game_settings_route_handler(&dispatch,&device_settings_native.detail_events[3],&copy)==&device_settings_native.detail_events[3]);
        assert(dispatch==audio);
    }
    assert(game_settings_event(link,_device_settings_enter_timer));
    dispose(audio); return open_settings(layout,_ds_timer,local);
}
static void settings_timer_staging(void) {
    const short layouts[]={_ds_main,_ds_pause_1p,_ds_pause_4p,_ds_solo,_ds_coop};
    for(unsigned i=0;i<NUMBEROF(layouts);i++) {
        short layout=layouts[i],local=layout==_ds_pause_4p ? 3:0;
        settings_setup(layout==_ds_main ? 0:layout<=_ds_pause_4p ? 1:2);
        assert(device_settings_build());
        struct widget_instance *root=open_settings(layout,_ds_audio,local);
        assert(game_settings_event(setting_control(root,_device_setting_effects_volume),_device_settings_next));
        root=enter_timer(root,layout,local);
        assert(device_settings_drafts[local].values[_device_setting_effects_volume]==0.6);
        assert(game_settings_event(setting_control(root,_device_setting_timer_volume),_device_settings_next));
        assert(game_settings_event(setting_control(root,_device_setting_timer_countdown),_device_settings_next));
        assert(game_settings_event(root,_device_settings_accept) && !writes);
        assert(settings_values[_device_setting_timer_volume]==0.5 && settings_values[_device_setting_timer_countdown]==1);
        dispose(root); root=open_settings(layout,_ds_audio,local);
        assert(device_settings_drafts[local].values[_device_setting_effects_volume]==0.6);
        assert(device_settings_drafts[local].values[_device_setting_timer_volume]==0.6);
        assert(device_settings_drafts[local].values[_device_setting_timer_countdown]==0);
        /* Cancel in the child restores its entry snapshot, including a timer
         * draft accepted on an earlier visit, without losing parent edits. */
        root=enter_timer(root,layout,local);
        assert(game_settings_event(setting_control(root,_device_setting_timer_volume),_device_settings_next));
        assert(game_settings_event(setting_control(root,_device_setting_timer_countdown),_device_settings_next));
        assert(game_settings_event(setting_control(root,_device_setting_timer_beeps),_device_settings_next));
        assert(game_settings_event(setting_control(root,_device_setting_timer_items),_device_settings_next));
        assert(game_settings_event(root,_device_settings_cancel) && !writes);
        dispose(root); root=open_settings(layout,_ds_audio,local);
        assert(device_settings_drafts[local].values[_device_setting_effects_volume]==0.6);
        assert(device_settings_drafts[local].values[_device_setting_timer_volume]==0.6);
        assert(device_settings_drafts[local].values[_device_setting_timer_countdown]==0);
        assert(device_settings_drafts[local].values[_device_setting_timer_beeps]==1);
        assert(device_settings_drafts[local].values[_device_setting_timer_items]==0);
        /* Parent Cancel discards both kinds of draft. A fresh entry reloads
         * saved values; only parent Accept writes the combined dirty mask. */
        assert(game_settings_event(root,_device_settings_cancel)); dispose(root);
        root=open_settings(layout,_ds_audio,local);
        assert(device_settings_drafts[local].values[_device_setting_effects_volume]==0.5);
        assert(device_settings_drafts[local].values[_device_setting_timer_volume]==0.5);
        assert(device_settings_drafts[local].values[_device_setting_timer_countdown]==1);
        assert(game_settings_event(setting_control(root,_device_setting_effects_volume),_device_settings_next));
        root=enter_timer(root,layout,local);
        assert(game_settings_event(setting_control(root,_device_setting_timer_volume),_device_settings_next));
        assert(game_settings_event(setting_control(root,_device_setting_timer_minutes),_device_settings_previous));
        assert(game_settings_event(root,_device_settings_accept) && !writes);
        dispose(root); root=open_settings(layout,_ds_audio,local);
        save_succeeds=FALSE; assert(!game_settings_event(root,_device_settings_accept));
        assert(writes==1 && settings_values[_device_setting_timer_volume]==0.5);
        assert(device_settings_drafts[local].values[_device_setting_timer_volume]==0.6);
        struct widget_instance *failure_footer=widget_instance_find_by_tag_index_recursive(root,device_settings.footer_tags[_ds_audio]);
        struct widget_instance *failure_title=device_settings_find_heading(root,_ds_audio);
        assert(failure_title);
        if(layout==_ds_pause_4p || layout==_ds_coop) {
            assert(!failure_footer && failure_title->parameters.text_box.string_list_index==_ds_failure_brief);
        } else assert(failure_footer && failure_footer->parameters.text_box.string_list_index==_ds_failure_help);
        save_succeeds=TRUE; assert(game_settings_event(root,_device_settings_accept));
        assert(writes==2 && applied_mask==((1UL<<_device_setting_effects_volume)|
            (1UL<<_device_setting_timer_volume)|(1UL<<_device_setting_timer_minutes)));
        assert(settings_values[_device_setting_effects_volume]==0.6 && settings_values[_device_setting_timer_volume]==0.6);
        assert(settings_values[_device_setting_timer_minutes]==0);
        assert(settings_values[_device_setting_master_volume]==0.125);
        assert(game_settings_event(root,_device_settings_accept) && writes==2);
        dispose(root);
    }
}
static void settings_timer_video(void) {
    settings_setup(0); assert(device_settings_build());
#if HALO_DEVICE_MOBILE
    struct widget_instance *root=open_settings(_ds_main,_ds_video,0);
#else
    struct widget_instance *root=enter_timer(open_settings(_ds_main,_ds_audio,0),_ds_main,0);
#endif
    struct widget_instance *position=setting_control(root,_device_setting_timer_position),*scale=setting_control(root,_device_setting_timer_scale);
    assert(!wcscmp(device_settings.text[_ds_value_start+_device_setting_timer_position],L"Top Center"));
    assert(game_settings_event(position,_device_settings_previous));
    assert(!wcscmp(device_settings.text[_ds_value_start+_device_setting_timer_position],L"Bottom Right"));
    assert(game_settings_event(position,_device_settings_previous));
    assert(!wcscmp(device_settings.text[_ds_value_start+_device_setting_timer_position],L"Bottom Center"));
    assert(game_settings_event(scale,_device_settings_previous));
    assert(device_settings_drafts[0].values[_device_setting_timer_scale]==0.95);
    for(unsigned i=0;i<20;i++) assert(game_settings_event(scale,_device_settings_previous));
    assert(device_settings_drafts[0].values[_device_setting_timer_scale]==0.5);
    assert(!wcscmp(device_settings.text[_ds_value_start+_device_setting_timer_scale],L"50%"));
    for(unsigned i=0;i<20;i++) assert(game_settings_event(scale,_device_settings_next));
    assert(device_settings_drafts[0].values[_device_setting_timer_scale]==1);
    assert(game_settings_event(scale,_device_settings_previous));
    assert(!writes && game_settings_event(root,_device_settings_accept));
#if !HALO_DEVICE_MOBILE
    dispose(root); root=open_settings(_ds_main,_ds_audio,0);
    assert(!writes && game_settings_event(root,_device_settings_accept));
#endif
    assert(writes==1 && applied_mask==((1UL<<_device_setting_timer_position)|(1UL<<_device_setting_timer_scale)));
    dispose(root);
}
static void settings_controller_staging(void) {
    const short layouts[]={_ds_main,_ds_pause_1p,_ds_pause_2p,_ds_pause_4p,_ds_solo,_ds_coop};
    const short modes[]={0,1,1,1,2,2}, locals[]={0,0,1,3,0,1};
    const short presets[]={0,3277,6553,9000,9830,13107,16000};
    const wchar_t *values[]={L"0%",L"10%",L"20%",L"Xbox",L"30%",L"40%",L"49%"};
    for(unsigned layout=0;layout<NUMBEROF(layouts);layout++) {
        short local=locals[layout]; settings_setup(modes[layout]); assert(device_settings_build());
        struct widget_instance *root=open_settings(layouts[layout],_ds_controller,local);
        struct widget_instance *left=setting_control(root,_device_setting_left_stick_deadzone);
        short index=_ds_value_start+local*NUMBER_OF_DEVICE_SETTINGS+_device_setting_left_stick_deadzone;
        assert(device_settings_drafts[local].values[_device_setting_left_stick_deadzone]==9000);
        assert(!wcscmp(device_settings.text[index],device_settings.native_pages ? L"Xbox":L"Left Deadzone\t< Xbox >"));
        for(unsigned i=0;i<3;i++) assert(game_settings_event(left,_device_settings_previous));
        assert(device_settings_drafts[local].values[_device_setting_left_stick_deadzone]==0);
        assert(game_settings_event(left,_device_settings_previous));
        assert(device_settings_drafts[local].values[_device_setting_left_stick_deadzone]==0);
        for(unsigned i=1;i<NUMBEROF(presets);i++) {
            assert(game_settings_event(left,_device_settings_next));
            assert(device_settings_drafts[local].values[_device_setting_left_stick_deadzone]==presets[i]);
            assert(wcsstr(device_settings.text[index],values[i]));
            assert(device_settings_drafts[local].values[_device_setting_right_stick_deadzone]==9000);
        }
        assert(game_settings_event(left,_device_settings_next));
        assert(device_settings_drafts[local].values[_device_setting_left_stick_deadzone]==16000);
        assert(!writes && settings_values[_device_setting_left_stick_deadzone]==9000);
        assert(game_settings_event(root,_device_settings_cancel)); dispose(root);
        root=open_settings(layouts[layout],_ds_controller,local);
        assert(device_settings_drafts[local].values[_device_setting_left_stick_deadzone]==9000);
        left=setting_control(root,_device_setting_left_stick_deadzone);
        struct widget_instance *right=setting_control(root,_device_setting_right_stick_deadzone);
        assert(game_settings_event(left,_device_settings_previous));
        assert(game_settings_event(right,_device_settings_next));
        save_succeeds=FALSE; assert(!game_settings_event(root,_device_settings_accept));
        assert(writes==1 && settings_values[_device_setting_left_stick_deadzone]==9000 && settings_values[_device_setting_right_stick_deadzone]==9000);
        assert(device_settings_drafts[local].values[_device_setting_left_stick_deadzone]==6553);
        assert(device_settings_drafts[local].values[_device_setting_right_stick_deadzone]==9830);
        save_succeeds=TRUE; assert(game_settings_event(root,_device_settings_accept));
        assert(writes==2 && applied_mask==((1UL<<_device_setting_left_stick_deadzone)|(1UL<<_device_setting_right_stick_deadzone)));
        assert(settings_values[_device_setting_left_stick_deadzone]==6553 && settings_values[_device_setting_right_stick_deadzone]==9830);
        assert(game_settings_event(root,_device_settings_accept) && writes==2); dispose(root);
        /* A hand-edited raw value must survive opening/canceling. Editing
         * selects its nearest preset in the requested direction. */
        settings_values[_device_setting_left_stick_deadzone]=4000;
        root=open_settings(layouts[layout],_ds_controller,local);
        assert(device_settings_drafts[local].values[_device_setting_left_stick_deadzone]==4000);
        assert(wcsstr(device_settings.text[index],device_settings.native_pages ? L"12.2%":L"12%"));
        assert(game_settings_event(root,_device_settings_cancel)); dispose(root);
        assert(settings_values[_device_setting_left_stick_deadzone]==4000 && writes==2);
        root=open_settings(layouts[layout],_ds_controller,local); left=setting_control(root,_device_setting_left_stick_deadzone);
        assert(game_settings_event(left,_device_settings_previous));
        assert(device_settings_drafts[local].values[_device_setting_left_stick_deadzone]==3277);
        assert(game_settings_event(root,_device_settings_cancel)); dispose(root);
        root=open_settings(layouts[layout],_ds_controller,local); left=setting_control(root,_device_setting_left_stick_deadzone);
        assert(game_settings_event(left,_device_settings_next));
        assert(device_settings_drafts[local].values[_device_setting_left_stick_deadzone]==6553);
        assert(game_settings_event(root,_device_settings_cancel)); dispose(root);
    }
}

static void settings_acceleration_staging(void) {
    const short layouts[]={_ds_main,_ds_pause_1p,_ds_pause_2p,_ds_pause_4p,_ds_solo,_ds_coop};
    const short modes[]={0,1,1,1,2,2}, locals[]={0,0,1,3,0,1};
    for(unsigned layout=0;layout<NUMBEROF(layouts);layout++) {
        short local=locals[layout]; settings_setup(modes[layout]); assert(device_settings_build());
        struct widget_instance *root=open_settings(layouts[layout],_ds_controller,local);
        struct widget_instance *acceleration=setting_control(root,_device_setting_look_acceleration);
        short index=_ds_value_start+local*NUMBER_OF_DEVICE_SETTINGS+_device_setting_look_acceleration;
        assert(device_settings_drafts[local].values[_device_setting_look_acceleration]==1);
        assert(!wcscmp(device_settings.text[index],device_settings.native_pages ? L"Xbox":L"Look Acceleration\t< Xbox >"));
        assert(game_settings_event(acceleration,_device_settings_next));
        assert(!wcscmp(device_settings.text[index],device_settings.native_pages ? L"Off":L"Look Acceleration\t< Off >"));
        assert(device_settings_drafts[local].values[_device_setting_look_acceleration]==0);
        assert(!writes && settings_values[_device_setting_look_acceleration]==1);
        assert(settings_values[_device_setting_left_stick_deadzone]==9000 && settings_values[_device_setting_right_stick_deadzone]==9000);
        assert(game_settings_event(root,_device_settings_cancel)); dispose(root);
        root=open_settings(layouts[layout],_ds_controller,local);
        assert(device_settings_drafts[local].values[_device_setting_look_acceleration]==1);
        acceleration=setting_control(root,_device_setting_look_acceleration);
        assert(game_settings_event(acceleration,_device_settings_previous));
        save_succeeds=FALSE; assert(!game_settings_event(root,_device_settings_accept));
        assert(writes==1 && errors==1 && settings_values[_device_setting_look_acceleration]==1);
        assert(device_settings_drafts[local].values[_device_setting_look_acceleration]==0);
        save_succeeds=TRUE; assert(game_settings_event(root,_device_settings_accept));
        assert(writes==2 && applied_mask==(1UL<<_device_setting_look_acceleration));
        assert(settings_values[_device_setting_look_acceleration]==0);
        assert(game_settings_event(root,_device_settings_accept) && writes==2); dispose(root);
        root=open_settings(layouts[layout],_ds_controller,local);
        assert(device_settings_drafts[local].values[_device_setting_look_acceleration]==0);
        assert(!wcscmp(device_settings.text[index],device_settings.native_pages ? L"Off":L"Look Acceleration\t< Off >"));
        acceleration=setting_control(root,_device_setting_look_acceleration);
        assert(game_settings_event(acceleration,_device_settings_next));
        assert(game_settings_event(root,_device_settings_cancel)); dispose(root);
        assert(settings_values[_device_setting_look_acceleration]==0 && writes==2);
        root=open_settings(layouts[layout],_ds_controller,local);
        acceleration=setting_control(root,_device_setting_look_acceleration);
        assert(game_settings_event(acceleration,_device_settings_previous));
        assert(game_settings_event(root,_device_settings_accept));
        assert(writes==3 && applied_mask==(1UL<<_device_setting_look_acceleration));
        assert(settings_values[_device_setting_look_acceleration]==1);
        assert(settings_values[_device_setting_left_stick_deadzone]==9000 && settings_values[_device_setting_right_stick_deadzone]==9000);
        dispose(root);
    }
}

static void settings_look_sensitivity_staging(void) {
    /* Each look axis is Profile (the Xbox's one profile value) or 1 to 10, set from
     * the main menu and from Pause in a match, and saved only on Accept. */
    const short layouts[]={_ds_main,_ds_pause_1p,_ds_pause_4p,_ds_solo};
    const short modes[]={0,1,1,2}, locals[]={0,0,3,0};
    for(unsigned layout=0;layout<NUMBEROF(layouts);layout++) {
        short local=locals[layout]; settings_setup(modes[layout]); assert(device_settings_build());
        settings_values[_device_setting_look_sensitivity_horizontal]=0;
        settings_values[_device_setting_look_sensitivity_vertical]=0;
        struct widget_instance *root=open_settings(layouts[layout],_ds_controller,local);
        short horizontal=_ds_value_start+local*NUMBER_OF_DEVICE_SETTINGS+_device_setting_look_sensitivity_horizontal;
        short vertical=_ds_value_start+local*NUMBER_OF_DEVICE_SETTINGS+_device_setting_look_sensitivity_vertical;
        assert(!wcscmp(device_settings.text[horizontal],device_settings.native_pages ? L"Profile":L"Look Horizontal\t< Profile >"));
        assert(!wcscmp(device_settings.text[vertical],device_settings.native_pages ? L"Profile":L"Look Vertical\t< Profile >"));
        /* Profile is the lower end: Previous stays there. */
        assert(game_settings_event(setting_control(root,_device_setting_look_sensitivity_vertical),_device_settings_previous));
        assert(device_settings_drafts[local].values[_device_setting_look_sensitivity_vertical]==0);
        for(unsigned step=0;step<12;step++)
            assert(game_settings_event(setting_control(root,_device_setting_look_sensitivity_horizontal),_device_settings_next));
        assert(device_settings_drafts[local].values[_device_setting_look_sensitivity_horizontal]==10);
        assert(!wcscmp(device_settings.text[horizontal],device_settings.native_pages ? L"10":L"Look Horizontal\t< 10 >"));
        for(unsigned step=0;step<3;step++)
            assert(game_settings_event(setting_control(root,_device_setting_look_sensitivity_vertical),_device_settings_next));
        assert(!wcscmp(device_settings.text[vertical],device_settings.native_pages ? L"3":L"Look Vertical\t< 3 >"));
        assert(!writes && settings_values[_device_setting_look_sensitivity_horizontal]==0);
        assert(game_settings_event(root,_device_settings_accept));
        assert(writes==1 && applied_mask==((1UL<<_device_setting_look_sensitivity_horizontal)|
            (1UL<<_device_setting_look_sensitivity_vertical)));
        assert(settings_values[_device_setting_look_sensitivity_horizontal]==10 &&
            settings_values[_device_setting_look_sensitivity_vertical]==3);
        assert(settings_values[_device_setting_look_acceleration]==1);
        dispose(root);
    }
}

static void settings_menu_repeat_staging(void) {
    /* Menu cadence is fixed; no page may expose or save the retired row. */
    for(short layout=_ds_main;layout<_ds_layout_count;layout++) {
        settings_setup(layout==_ds_main ? 0:layout<=_ds_pause_4p ? 1:2);
        assert(device_settings_build());
        struct widget_instance *root=open_settings(layout,_ds_controller,0);
        long tag=device_settings.native_pages ? device_settings_native.spinner_tags[_device_setting_fast_menu_repeat]:
            device_settings.row_tags[_device_setting_fast_menu_repeat];
        assert(!widget_instance_find_by_tag_index_recursive(root,tag));
        assert(game_settings_event(root,_device_settings_accept) && !writes);
        assert(settings_values[_device_setting_fast_menu_repeat]==1);
        dispose(root);
    }
}

static void settings_hud_staging(void) {
    for(short layout=_ds_main;layout<_ds_layout_count;layout++) {
        short local=layout==_ds_pause_4p ? 3:0;
        settings_setup(layout==_ds_main ? 0:layout<=_ds_pause_4p ? 1:2);
        assert(device_settings_build());
        struct widget_instance *root=open_settings(layout,_ds_video,local);
        struct widget_instance *hud=setting_control(root,_device_setting_asset_quality);
        short index=_ds_value_start+local*NUMBER_OF_DEVICE_SETTINGS+_device_setting_asset_quality;
        assert(hud && hud->visible && !hud->disabled);
        assert(wcsstr(device_settings.text[index],L"Original"));
        assert(wcsstr(device_settings.text[_ds_help_start+_device_setting_asset_quality],L"Applies when accepted."));
        assert(game_settings_event(hud,_device_settings_next));
        assert(wcsstr(device_settings.text[index],L"Upres"));
        assert(!writes && settings_values[_device_setting_asset_quality]==0);
        assert(game_settings_event(root,_device_settings_cancel));dispose(root);
        root=open_settings(layout,_ds_video,local);hud=setting_control(root,_device_setting_asset_quality);
        assert(device_settings_drafts[local].values[_device_setting_asset_quality]==0);
        assert(game_settings_event(hud,_device_settings_next));
        save_succeeds=FALSE;
        assert(!game_settings_event(root,_device_settings_accept));
        assert(writes==1 && errors==1 && settings_values[_device_setting_asset_quality]==0);
        save_succeeds=TRUE;
        assert(game_settings_event(root,_device_settings_accept));
        assert(writes==2 && applied_mask==(1UL<<_device_setting_asset_quality));
        assert(settings_values[_device_setting_asset_quality]==1);
        assert(game_settings_event(root,_device_settings_accept) && writes==2);dispose(root);
        root=open_settings(layout,_ds_video,local);hud=setting_control(root,_device_setting_asset_quality);
        assert(wcsstr(device_settings.text[index],L"Upres"));
        assert(game_settings_event(hud,_device_settings_previous));
        assert(game_settings_event(root,_device_settings_accept));
        assert(writes==3 && settings_values[_device_setting_asset_quality]==0);
        assert(settings_values[_device_setting_master_volume]==0.125);dispose(root);
    }
}
static void settings_pause_and_campaign(void) {
    settings_setup(1); assert(performance_pause_remap_tag(original_root_ids[0])!=original_root_ids[0]);
    assert(!device_settings.native_pages);
    for(unsigned i=0;i<NUMBER_OF_DEVICE_SETTINGS;i++) assert(device_settings_native.spinner_tags[i]==NONE);
    assert(register_calls<MAXIMUM_RUNTIME_UI_TAGS && !memcmp(originals,originals_before,sizeof(originals)));
    for(unsigned i=0;i<3;i++) {
        short menu_style=i ? _native_pause_split_menu:_native_pause_wide;
        assert(performance_pause_list_children[i][0].widget_tag.index==native_multiplayer_pause_resume_tag(menu_style));
        assert(performance_pause_list_children[i][3].widget_tag.index==native_multiplayer_pause_leave_tag(menu_style));
        assert(performance_pause_settings_events[i][0].widget_tag.index==device_settings.screen_tags[i+1][_ds_game]);
        /* The Pause list and every Game Settings page share one panel width. */
        assert(ui_widget_definition_get(performance_pause_children[i][0].widget_tag.index)->bounds.x1==
            ui_widget_definition_get(device_settings.screen_children[i+1][_ds_video][0].widget_tag.index)->bounds.x1);
        assert(performance_pause_children[i][0].horizontal_offset==device_settings.screen_children[i+1][_ds_video][0].horizontal_offset);
        for(unsigned page=0;page<DEVICE_PAUSE_PAGE_COUNT;page++) {
            assert(device_settings.screen[i+1][page].controller_index==_widget_controller_any);
            assert(!TEST_FLAG(device_settings.screen[i+1][page].flags,_widget_pause_game_time_bit));
            settings_check_pause_page((short)(i+1),(short)page,&originals[i]);
        }
    }
    /* One player: the original 27-pixel rows in the large font, 284 wide. */
    assert(device_settings.row[_device_setting_show_default_game_types].bounds.x1==284);
    assert(device_settings.split_row[_device_setting_show_default_game_types].bounds.x1==250);
    assert(device_settings.accept.text_font.index==originals[6].text_font.index && device_settings.accept.vertical_offset==3);
    assert(device_settings.choice[_ds_pause_1p][0].text_font.index==originals[6].text_font.index);
    assert(device_settings.heading[_ds_audio].text_font.index==originals[6].text_font.index);
    assert(device_settings.split_accept.text_font.index==tag_loaded(FONT_GROUP_TAG,"ui\\small_ui"));
    assert(device_settings.choice[_ds_pause_4p][0].text_font.index==originals[6].text_font.index);
    /* The sub-page's link lines up with the names; it has no value. */
    assert(!wcscmp(string_at(&device_settings.timer_link[_ds_pause_1p],device_settings.timer_link[_ds_pause_1p].string_list_index),L"Timer Audio...\t"));
    struct widget_instance *one=open_settings(_ds_pause_1p,_ds_audio,0),*two=open_settings(_ds_pause_4p,_ds_audio,3);
    assert(!game_settings_is_native_spinner(setting_control(one,_device_setting_master_volume)));
    assert(device_settings.column[_ds_pause_1p][_ds_audio].child_widgets.count==4);
    assert(device_settings.column[_ds_pause_4p][_ds_video].child_widgets.count==(HALO_DEVICE_MOBILE ? 8:7));
    assert(device_settings.column[_ds_pause_4p][_ds_timer].child_widgets.count==(HALO_DEVICE_MOBILE ? 6:8));
    assert(device_settings.column[_ds_pause_4p][_ds_controller].child_widgets.count==6);
    assert(game_settings_event(setting_control(two,_device_setting_master_volume),_device_settings_next));
    assert(device_settings_drafts[3].values[_device_setting_master_volume]==0.2 && device_settings_drafts[0].values[_device_setting_master_volume]==0.125);
    assert(!wcscmp(device_settings.text[_ds_value_start+3*NUMBER_OF_DEVICE_SETTINGS],L"Master\t< 20% >"));
    assert(!wcscmp(device_settings.text[_ds_value_start],L"Master\t< 12.5% >"));
    struct widget_instance *column=one->child->next,*help=widget_instance_find_by_tag_index_recursive(one,device_settings.footer_tags[_ds_audio]);
    assert(column->type==_ui_widget_type_column_list && help);
    column->focused_child=column->child->next;
    settings_render_inputs(column);
    assert(help->parameters.text_box.string_list_index==_ds_help_start+_device_setting_effects_volume);
    column->focused_child=column->focused_child->next;
    settings_render_inputs(column);
    assert(help->parameters.text_box.string_list_index==_ds_timer_link_help);
    column->focused_child=column->focused_child->next;
    settings_render_inputs(column);
    assert(help->parameters.text_box.string_list_index==_ds_audio_help);
    save_succeeds=FALSE;
    assert(!game_settings_event(two,_device_settings_accept));
    struct widget_instance *heading=device_settings_find_heading(two,_ds_audio);
    assert(heading && heading->definition_tag_index==device_settings.split_heading_tags[_ds_audio]);
    assert(heading->parameters.text_box.string_list_index==_ds_failure_brief);
    assert(game_settings_event(setting_control(two,_device_setting_master_volume),_device_settings_next));
    assert(heading->parameters.text_box.string_list_index==_ds_audio_label);
    save_succeeds=TRUE;
    dispose(one); dispose(two);
    long old=performance_pause_tags[_pp_pause_1p]; scenario_tags_unload(); cache_file_globals.tags_loaded=TRUE; global_tag_instances=settings_map;
    assert(performance_pause_remap_tag(original_root_ids[0])!=old);
    settings_setup(2);
    for(unsigned i=0;i<2;i++) {
        assert(game_settings_remap_tag(original_root_ids[i])!=original_root_ids[i]);
        assert(device_settings_campaign.list[i].child_widgets.count==5);
        for(unsigned j=0;j<4;j++) assert(device_settings_campaign.list_children[i][j].widget_tag.index==original_lists[i][j].widget_tag.index);
        struct ui_widget_child_reference *children=device_settings_campaign.root_children[i];
        assert(children[1].horizontal_offset==72 && children[1].vertical_offset==(i ? 48:168));
        assert(children[1].vertical_offset-children[0].vertical_offset==6);
        assert(children[1].vertical_offset+device_settings_campaign.list_children[i][4].vertical_offset+27==children[0].vertical_offset+129);
        for(unsigned j=0;j<5;j++) if(j!=1) assert(!memcmp(&children[j],&original_roots[i][j],sizeof(children[j])));
        assert(device_settings_campaign.events[i][0].widget_tag.index==device_settings.screen_tags[_ds_solo+i][_ds_game]);
        assert(device_settings.screen[_ds_solo+i][_ds_game].child_widgets.count==4);
        for(unsigned page=0;page<DEVICE_PAUSE_PAGE_COUNT;page++) {
            assert(TEST_FLAG(device_settings.screen[_ds_solo+i][page].flags,_widget_pause_game_time_bit));
            /* Campaign and co-op settings pages are the same panels as multiplayer's. */
            settings_check_pause_page((short)(_ds_solo+i),(short)page,&originals[i]);
            one=open_settings(_ds_solo+i,page,i);
            assert(widget_globals.pause_game_time_count==1);
            dispose(one);
            assert(!settings_game_paused && !settings_sound_paused && !widget_globals.pause_game_time_count);
        }
        assert(!memcmp(originals,originals_before,sizeof(originals)));
        one=open_settings(_ds_solo+i,_ds_audio,i); dispose(one);
    }
    assert(register_calls<MAXIMUM_RUNTIME_UI_TAGS);
    settings_setup(2);
    online_campaign=1;
    assert(game_settings_remap_tag(original_root_ids[0])!=original_root_ids[0]);
    assert(device_settings_campaign.list[0].child_widgets.count==3);
    assert(device_settings_campaign.list_children[0][0].widget_tag.index==original_lists[0][0].widget_tag.index);
    assert(device_settings_campaign.list_children[0][1].widget_tag.index==original_lists[0][3].widget_tag.index);
    assert(device_settings_campaign.list_children[0][2].vertical_offset==48);
    assert(device_settings_campaign.list[1].child_widgets.count==5);
    assert(!memcmp(originals,originals_before,sizeof(originals)));
    online_campaign=0;
}
static void settings_registration_failure(void) {
    settings_setup(0); assert(device_settings_build()); unsigned count=register_calls;
    for(unsigned fail=1;fail<=count;fail++) {
        settings_setup(0); fail_registration=fail;
        assert(game_settings_remap_tag(entry_id)==entry_id);
        fail_registration=0; assert(game_settings_remap_tag(entry_id)!=entry_id);
        assert(!memcmp(originals,originals_before,sizeof(originals)));
        assert(!memcmp(&chooser,&chooser_before,sizeof(chooser)));
        assert(!memcmp(&advanced,&advanced_before,sizeof(advanced)));
    }
    settings_setup(1); assert(performance_pause_build()); count=register_calls;
    for(unsigned fail=1;fail<=count;fail++) {
        settings_setup(1); fail_registration=fail;
        assert(performance_pause_remap_tag(original_root_ids[0])==original_root_ids[0]);
        fail_registration=0; assert(performance_pause_remap_tag(original_root_ids[0])!=original_root_ids[0]);
        assert(!memcmp(originals,originals_before,sizeof(originals)));
    }
    settings_setup(2); assert(device_settings_campaign_build()); count=register_calls;
    for(unsigned fail=1;fail<=count;fail++) {
        settings_setup(2); fail_registration=fail;
        assert(game_settings_remap_tag(original_root_ids[0])==original_root_ids[0]);
        fail_registration=0; assert(game_settings_remap_tag(original_root_ids[0])!=original_root_ids[0]);
        assert(!memcmp(originals,originals_before,sizeof(originals)));
    }
}
static void settings_cross_map_rebuild(void) {
    /* Keep the process's authored definitions alive across real registry
     * unloads, unlike the isolated map fixtures above. A missing solo root
     * and a saved NONE must never reuse the preceding map's string tags. */
    for(short mode=0;mode<2;mode++) {
        settings_setup(mode);
        assert(mode ? performance_pause_build() : device_settings_build());
        long old_strings=device_settings.heading[_ds_game].text_label_string_list.index;
        assert(device_settings.ready && device_settings.screen_tags[_ds_solo][_ds_game]==NONE);
        unsigned char preceding_state[sizeof(device_settings)];
        memcpy(preceding_state,&device_settings,sizeof(device_settings));
        settings_setup(2);
        memcpy(&device_settings,preceding_state,sizeof(device_settings));
        assert(!tag_index_is_group(old_strings,'ustr'));
        assert(game_settings_remap_tag(original_root_ids[0])!=original_root_ids[0]);
        long strings=device_settings_campaign.entry[0].text_label_string_list.index;
        assert(strings!=old_strings && tag_index_is_group(strings,'ustr'));
        assert(device_settings_campaign.events[0][0].widget_tag.index!=NONE);
        struct widget_instance *audio=open_settings(_ds_solo,_ds_audio,0);
        assert(!wcscmp(device_settings.text[_ds_value_start],L"Master\t< 12.5% >"));
        dispose(audio);
    }
}
static void settings_about_metrics(void) {
    settings_setup(0); assert(device_settings_build());
    struct ui_widget_definition *definitions[]={&device_settings.about_title,&device_settings.about_body};
    for(unsigned part=0;part<NUMBEROF(definitions);part++) {
        unsigned pages=part ? device_settings_about_page_count():1;
        for(unsigned page=0;page<pages;page++) {
            device_settings.about_page=page; device_settings_refresh_about();
            struct ui_widget_definition *definition=definitions[part];
            wchar_t *text=string_at(definition,definition->string_list_index);
            printf("%s %d %d",part ? "BODY":"TITLE",definition->bounds.x1-definition->bounds.x0,
                definition->bounds.y1-definition->bounds.y0);
            for(unsigned i=0;text[i];i++) printf(" %u",(unsigned)text[i]);
            puts("");
        }
    }
}
static void settings_text_metrics(struct ui_widget_definition *definition,wchar_t *text) {
    /* A Pause setting is drawn inside both insets: its name from the left,
     * its value to the right. The Python side puts two spaces between them. */
    boolean setting=wcschr(text,L'\t')!=NULL;
    printf("%s %d",tag_get_name(definition->text_font.index),
        definition->bounds.x1-definition->bounds.x0-definition->horizontal_offset-(setting ? native_pause_value_inset(definition):0));
    for(unsigned i=0;text[i];i++) printf(" %u",(unsigned)text[i]);
    puts("");
}
/* Every row of every Pause page, with each value the player can reach. */
static void settings_pause_metrics(void) {
    for(short split=0;split<2;split++) {
        short layout=split ? _ds_pause_4p:_ds_pause_1p;
        settings_setup(1); assert(performance_pause_build());
        for(short page=0;page<DEVICE_PAUSE_PAGE_COUNT;page++) {
            struct ui_widget_definition *heading=split ? &device_settings.split_heading[page]:&device_settings.heading[page];
            settings_text_metrics(heading,string_at(heading,heading->string_list_index));
            if(page==_ds_game) {
                for(unsigned i=0;i<DEVICE_PAUSE_CHOICE_COUNT;i++)
                    settings_text_metrics(&device_settings.choice[layout][i],
                        string_at(&device_settings.choice[layout][i],device_settings.choice[layout][i].string_list_index));
                continue;
            }
            struct widget_instance *root=open_settings(layout,page,0);
            struct ui_widget_definition *accept=split ? &device_settings.split_accept:&device_settings.accept;
            settings_text_metrics(accept,string_at(accept,accept->string_list_index));
            for(short i=0;i<device_settings_row_count(layout,page);i++) {
                short setting=device_settings_rows(layout,page)[i];
                if(setting==NONE) {
                    settings_text_metrics(&device_settings.timer_link[layout],
                        string_at(&device_settings.timer_link[layout],device_settings.timer_link[layout].string_list_index));
                    continue;
                }
                struct widget_instance *row=setting_control(root,setting);
                struct ui_widget_definition *definition=ui_widget_definition_get(row->definition_tag_index);
                for(short direction=0;direction<2;direction++) for(short step=0;step<24;step++) {
                    settings_text_metrics(definition,device_settings.text[_ds_value_start+setting]);
                    assert(game_settings_event(row,direction ? _device_settings_previous:_device_settings_next));
                }
            }
            dispose(root);
        }
    }
}
static void settings_controller_metrics(void) {
    /* The main menu, one player's Pause and split screen's. */
    for(short mode=0;mode<3;mode++) {
        settings_setup(mode ? 1:0); assert(device_settings_build());
        struct widget_instance *root=open_settings(mode==0 ? _ds_main:mode==1 ? _ds_pause_1p:_ds_pause_4p,_ds_controller,0);
        struct ui_widget_definition *heading=mode==2 ? &device_settings.split_heading[_ds_controller]:&device_settings.heading[_ds_controller];
        struct ui_widget_definition *rows=mode==2 ? device_settings.split_row:device_settings.row;
        settings_text_metrics(heading,string_at(heading,heading->string_list_index));
        for(short setting=_device_setting_left_stick_deadzone;setting<=_device_setting_right_stick_deadzone;setting++) {
            struct ui_widget_definition *definition;
            if(!mode) {
                definition=&device_settings_native.row_labels[setting];
                settings_text_metrics(definition,string_at(definition,definition->string_list_index));
            }
            definition=!mode ? &device_settings_native.spinners[setting]:&rows[setting];
            /* Check every valid raw value through production rendering. Tiny
             * custom percentages are wider than the normal preset labels. */
            for(long raw=0;raw<=16000;raw++) {
                device_settings_drafts[0].values[setting]=raw;
                device_settings_render_draft(&device_settings_drafts[0]);
                settings_text_metrics(definition,device_settings.text[_ds_value_start+setting]);
            }
        }
        struct ui_widget_definition *definition;
        if(!mode) {
            definition=&device_settings_native.row_labels[_device_setting_look_acceleration];
            settings_text_metrics(definition,string_at(definition,definition->string_list_index));
        }
        definition=!mode ? &device_settings_native.spinners[_device_setting_look_acceleration]:&rows[_device_setting_look_acceleration];
        for(short state=0;state<=1;state++) {
            device_settings_drafts[0].values[_device_setting_look_acceleration]=state;
            device_settings_render_draft(&device_settings_drafts[0]);
            settings_text_metrics(definition,device_settings.text[_ds_value_start+_device_setting_look_acceleration]);
        }
        dispose(root);
    }
}
int main(int argc,char **argv) {
    if(argc==2 && !strcmp(argv[1],"--about-metrics")) { settings_about_metrics(); return 0; }
    if(argc==2 && !strcmp(argv[1],"--controller-metrics")) { settings_controller_metrics(); return 0; }
    if(argc==2 && !strcmp(argv[1],"--pause-metrics")) { settings_pause_metrics(); return 0; }
    settings_structure(); settings_native_chooser(); settings_about(); settings_native_options(); settings_game_chooser(); settings_staging();
    settings_timer_staging(); settings_timer_video(); settings_multiplayer_staging(); settings_controller_staging(); settings_acceleration_staging(); settings_look_sensitivity_staging();
    settings_menu_repeat_staging(); settings_hud_staging();
    settings_pause_and_campaign(); settings_registration_failure(); settings_cross_map_rebuild();
    puts("native game settings tests passed"); return 0;
}
'''

MAC_UI_TESTS = r'''
static struct widget_instance *mac_video_column(struct widget_instance *root) {
    struct widget_instance *column=root->child;
    while(column && column->type!=_ui_widget_type_column_list) column=column->next;
    assert(column); return column;
}
static unsigned mac_visible_rows(struct widget_instance *column) {
    unsigned count=0;
    for(struct widget_instance *row=column->child;row;row=row->next) {
        assert(row->visible==!row->disabled);
        if(row->visible) count++;
    }
    return count;
}
static void mac_settings_video(void) {
    settings_setup(0); assert(device_settings_build());
    assert(NUMBER_OF_DEVICE_SETTINGS==31 && device_settings_page_counts[_ds_video]==7 && device_settings_page_counts[_ds_timer]==7);
    /* Direct Camera has the Controller page's sixth row; Video is full. */
    assert(device_settings_page_counts[_ds_controller]==6 &&
        device_settings_page_rows[_ds_controller][5]==_device_setting_direct_camera);
    assert(wcsstr(device_settings.text[_ds_help_start+_device_setting_direct_camera],L"where you aim"));
    for(unsigned i=0;i<7;i++) assert(device_settings.column_children[_ds_main][_ds_video][i].vertical_offset+28<321);
    assert(wcsstr(device_settings.text[_ds_help_start+_device_setting_render_height],L"Accept applies"));
    assert(wcsstr(device_settings.text[_ds_help_start+_device_setting_anti_aliasing],L"Relaunch"));
    settings_values[_device_setting_render_height]=720;
    settings_values[_device_setting_frame_limit]=60;
    settings_values[_device_setting_anti_aliasing]=0;
    struct widget_instance *root=open_settings(_ds_main,_ds_video,0),*column=mac_video_column(root);
    struct widget_instance *resolution=setting_control(root,_device_setting_render_height);
    struct widget_instance *limit=setting_control(root,_device_setting_frame_limit);
    struct widget_instance *aa=setting_control(root,_device_setting_anti_aliasing);
    assert(mac_visible_rows(column)==7 && !writes);
    assert(resolution->parent->visible && limit->parent->visible && aa->parent->visible);
    assert(column->focused_child==column->child);
    assert(device_settings_drafts[0].values[_device_setting_render_height]==720);
    assert(!wcscmp(device_settings.text[resolution->parameters.list.selected_index],L"720p"));
    const short heights[]={1080,1440,2160,0,480,720};
    for(unsigned i=0;i<sizeof(heights)/sizeof(heights[0]);i++) {
        assert(game_settings_event(resolution,_device_settings_next));
        assert(device_settings_drafts[0].values[_device_setting_render_height]==heights[i]);
    }
    assert(game_settings_event(resolution,_device_settings_previous));
    assert(device_settings_drafts[0].values[_device_setting_render_height]==480);
    assert(game_settings_event(resolution,_device_settings_previous));
    assert(device_settings_drafts[0].values[_device_setting_render_height]==0);
    assert(!wcscmp(device_settings.text[resolution->parameters.list.selected_index],L"Native"));
    assert(game_settings_event(resolution,_device_settings_previous));
    assert(device_settings_drafts[0].values[_device_setting_render_height]==2160);
    assert(game_settings_event(resolution,_device_settings_previous));
    assert(device_settings_drafts[0].values[_device_setting_render_height]==1440);
    assert(game_settings_event(limit,_device_settings_next));
    assert(device_settings_drafts[0].values[_device_setting_frame_limit]==120);
    assert(game_settings_event(limit,_device_settings_next));
    assert(device_settings_drafts[0].values[_device_setting_frame_limit]==0);
    assert(game_settings_event(limit,_device_settings_next));
    assert(device_settings_drafts[0].values[_device_setting_frame_limit]==30);
    assert(game_settings_event(limit,_device_settings_previous));
    assert(device_settings_drafts[0].values[_device_setting_frame_limit]==0);
    assert(game_settings_event(aa,_device_settings_next));
    assert(device_settings_drafts[0].values[_device_setting_anti_aliasing]==1);
    assert(!wcscmp(device_settings.text[aa->parameters.list.selected_index],L"FXAA"));
    assert(device_settings_drafts[0].values[_device_setting_render_height]==1440);
    assert(device_settings_drafts[0].values[_device_setting_anti_aliasing]==1);
    assert(game_settings_event(root,_device_settings_cancel));
    assert(!writes && settings_values[_device_setting_anti_aliasing]==0 && settings_values[_device_setting_render_height]==720);
    dispose(root); root=open_settings(_ds_main,_ds_video,0);
    aa=setting_control(root,_device_setting_anti_aliasing);
    assert(device_settings_drafts[0].values[_device_setting_frame_limit]==60);
    assert(game_settings_event(aa,_device_settings_next));
    assert(game_settings_event(root,_device_settings_accept));
    assert(writes==1 && applied_mask==(1UL<<_device_setting_anti_aliasing));
    assert(settings_values[_device_setting_anti_aliasing]==1 && settings_values[_device_setting_render_height]==720);
    dispose(root);
    /* Legacy sizes stay untouched and format truthfully until edited. */
    const short legacy[]={480,720,1080};
    for(unsigned i=0;i<3;i++) {
        settings_values[_device_setting_render_height]=legacy[i];
        root=open_settings(_ds_main,_ds_video,0);
        assert(device_settings_drafts[0].values[_device_setting_render_height]==legacy[i]);
        assert(game_settings_event(root,_device_settings_accept));
        assert(writes==1);
        dispose(root);
    }
}
static void mac_settings_pause_layouts(void) {
    for(short layout=_ds_pause_1p;layout<_ds_layout_count;layout++) {
        settings_setup(layout<=_ds_pause_4p ? 1:2); assert(device_settings_build());
        assert(!memcmp(originals,originals_before,sizeof(originals)));
        /* Video and Timer Audio are the fullest pages: seven settings and
         * ACCEPT, at the page's one pitch, inside every viewport. */
        for(short page=_ds_video;page<=_ds_timer;page++) {
            assert(device_settings_page_counts[page]==7);
            settings_check_pause_page(layout,page,&originals[layout<=_ds_pause_4p ? layout-_ds_pause_1p:layout-_ds_solo]);
        }
        settings_values[_device_setting_anti_aliasing]=0;
        struct widget_instance *one=open_settings(layout,_ds_video,0),*column=mac_video_column(one);
        struct widget_instance *accept=column->child;
        while(accept->next) accept=accept->next;
        assert(accept->definition_tag_index==device_settings.accept_tag || accept->definition_tag_index==device_settings.split_accept_tag);
        assert(mac_visible_rows(column)==8 && accept->visible && !accept->disabled);
        assert(TEST_FLAG(device_settings.column[layout][_ds_video].flags,_widget_dpad_updown_tabs_thru_list_items_bit));
        struct widget_instance *two=open_settings(layout,_ds_video,3);
        assert(game_settings_event(setting_control(two,_device_setting_anti_aliasing),_device_settings_next));
        assert(mac_visible_rows(mac_video_column(two))==8 && mac_visible_rows(column)==8);
        assert(device_settings_drafts[0].values[_device_setting_anti_aliasing]==0 &&
            device_settings_drafts[3].values[_device_setting_anti_aliasing]==1);
        assert(!writes && !memcmp(originals,originals_before,sizeof(originals)));
        dispose(one); dispose(two);
        /* Both original timer appearance controls remain available. */
        struct widget_instance *timer=open_settings(layout,_ds_timer,0);
        assert(setting_control(timer,_device_setting_timer_position));
        assert(setting_control(timer,_device_setting_timer_scale));
        dispose(timer);
    }
}
'''


def game_settings_fixture_source(*, mac_video=False):
    """Shared native widgets, including the renderer's actual input dispatch."""
    from tools.test_runtime_ui_tags import c_block
    source = fixture_source().split("static void shapes_and_preservation(void)", 1)[0]
    ui = (ROOT / "source/interface/ui_widget.c").read_text()
    initialize_pause = c_block(ui[ui.index("widget->pause_game_time = TEST_FLAG"):],
                              "if (widget->pause_game_time == TRUE)")
    delete_pause = c_block(ui, "if (widget->pause_game_time == TRUE)")
    pause_lifecycle = """static void settings_widget_pause_initialize(struct widget_instance *widget, struct ui_widget_definition *definition) {
    widget->pause_game_time = TEST_FLAG(definition->flags, _widget_pause_game_time_bit);
""" + initialize_pause + "\n}\nstatic void settings_widget_pause_delete(struct widget_instance *widget) {\n" + delete_pause + "\n}\n"
    focus = c_block(ui, "if (!TEST_FLAG(definition->flags, _widget_dont_focus_a_specific_child_bit))")
    focus_lifecycle = c_block(ui, "static __inline boolean widget_instance_can_handle_events(\n\tstruct widget_instance *widget)\n{")
    focus_lifecycle += "\nstatic void settings_widget_focus_initialize(struct widget_instance *widget, struct ui_widget_definition *definition) {\n" + focus + "\n}\n"
    source = source.replace("static struct widget_instance *instantiate(",
        "static void settings_widget_pause_initialize(struct widget_instance *,struct ui_widget_definition *);\n"
        "static void settings_widget_pause_delete(struct widget_instance *);\n"
        "static void settings_widget_focus_initialize(struct widget_instance *,struct ui_widget_definition *);\n"
        "static struct widget_instance *instantiate(", 1)
    source = source.replace("w->focused_child=w->child;", "w->visible=TRUE; settings_widget_focus_initialize(w,d);", 1)
    child_offsets = re.search(r"child->horizontal_offset = reference->horizontal_offset \+ widget->horizontal_offset;\s*child->vertical_offset = reference->vertical_offset \+ widget->vertical_offset;", ui)[0]
    child_offsets = child_offsets.replace("reference->", "c->").replace("widget->", "w->")
    source = source.replace("child->previous=last; last=child;", "child->previous=last; last=child;\n" + child_offsets, 1)
    source = source.replace("    return w;\n}", "    settings_widget_pause_initialize(w,d);\n    return w;\n}", 1)
    source = source.replace("static void dispose(struct widget_instance *w) {",
                            "static void dispose(struct widget_instance *w) {\n    settings_widget_pause_delete(w);", 1)
    enums = []
    for member in ("_widget_controller0", "_widget_pass_unhandled_events_to_children_bit =", "_event_handler_close_current_widget_bit", "_list_items_generated_in_code", "_text_justification_left", "_widget_event_b_button ="):
        start = ui.rfind("enum\n{", 0, ui.index(member))
        enums.append(c_block(ui[start:], "enum\n{") + ";")
    data = (ROOT / "source/interface/ui_widget_game_data_input_functions.c").read_text()
    preview = c_block(data, "static void settings_menu_update_extended_description(\n\tstruct widget_instance *list_widget)\n{")
    preview = preview.replace("description_definition->child_count", "description_definition->child_widgets.count")
    cache = (ROOT / "source/cache/cache_files.c").read_text()
    cache_header = (ROOT / "source/cache/cache_files.h").read_text()
    pause = (ROOT / "source/interface/native_pause_frame.inc").read_text()
    pause_dependencies = "typedef struct {short x,y;} point2d;\n"
    pause_dependencies += c_block(cache_header, "struct tag_iterator\n{") + ";\n"
    pause_dependencies += c_block(cache, "void tag_iterator_new(\n") + "\n"
    pause_dependencies += c_block(cache, "long tag_iterator_next(\n") + "\n"
    pause_dependencies += pause + "\n"
    source += UI_STUBS.replace("/* NATIVE ENUMS */", "\n".join(enums)).replace("/* NATIVE PREVIEW CALLBACK */", preview).replace(
        "/* PRODUCTION WIDGET PAUSE LIFECYCLE */", pause_lifecycle + focus_lifecycle).replace(
        "/* SHARED NATIVE PAUSE DEPENDENCIES */", pause_dependencies)
    # The renderer updates teammate rules for every data input. Keep its real
    # tag guard so Settings exercises the production path for unrelated menus.
    teammate = (ROOT / "source/interface/teammate_view_menu.inc").read_text()
    source += c_block(teammate, "enum { TEAM_VIEW_MENU_COUNT") + ";\n"
    source += re.search(r"static short const team_view_rule_rows[^;]+;", teammate)[0] + "\n"
    source += c_block(teammate, "static struct\n{") + " team_view_menus[TEAM_VIEW_MENU_COUNT];\n"
    source += c_block(ui, "void widget_instance_set_visibility_recursive(\n") + "\n"
    for signature in ("static short teammate_view_menu_mode(", "static struct widget_instance *teammate_view_rule_spinner(",
                      "static void teammate_view_menu_update("):
        source += c_block(teammate, signature) + "\n"
    renderer = ui[ui.index("static void widget_instance_render_recursive(\n", ui.index("#define UI_MOUSE_MAXIMUM_TARGETS")):]
    dispatch = c_block(renderer, "for (input_index = 0;")
    source += """static void settings_render_inputs(struct widget_instance *widget) {
    struct ui_widget_definition *definition=ui_widget_definition_get(widget->definition_tag_index);
    long input_index;
""" + dispatch + "\n}\n"
    back_dispatch = c_block(ui, "if (TEST_FLAG(handler->flags, _event_handler_go_back_to_previous_widget_bit))")
    render_offsets = re.search(r"offset.x \+= widget->horizontal_offset;\s*offset.y \+= widget->vertical_offset;", renderer)[0]
    text_bounds = re.search(r"bounds.x1 \+= offset.x;\s*bounds.y1 \+= offset.y;\s*bounds.x0 \+= offset.x;\s*bounds.y0 \+= offset.y;\s*bounds.x0 \+= definition->horizontal_offset;\s*bounds.y0 \+= definition->vertical_offset;", ui)[0]
    harness = UI_HARNESS
    if mac_video:
        start = harness.index("int main(int argc,char **argv) {")
        harness = harness[:start] + MAC_UI_TESTS + '''
int main(int argc,char **argv) {
    if(argc==2 && !strcmp(argv[1],"--about-metrics")) { settings_about_metrics(); return 0; }
    if(argc==2 && !strcmp(argv[1],"--controller-metrics")) { settings_controller_metrics(); return 0; }
    if(argc==2 && !strcmp(argv[1],"--pause-metrics")) { settings_pause_metrics(); return 0; }
    mac_settings_video(); mac_settings_pause_layouts(); settings_about();
    settings_native_chooser(); settings_game_chooser(); settings_staging();
    settings_timer_staging(); settings_multiplayer_staging(); settings_controller_staging();
    settings_acceleration_staging(); settings_menu_repeat_staging(); settings_hud_staging();
    settings_registration_failure(); settings_cross_map_rebuild();
    puts("native game settings tests passed"); return 0;
}
'''
    return source + harness.replace("/* PRODUCTION ABOUT BACK DISPATCH */", back_dispatch).replace(
        "/* PRODUCTION RENDER OFFSET */", render_offsets).replace("/* PRODUCTION TEXT BOUNDS */", text_bounds)


class NativeGameSettingsTests(unittest.TestCase):
    def verify_pause_font_metrics(self, binary):
        """Every Pause row, with each value a player can step to, fits its row in the page's font."""
        strings = self.verify_font_metrics(binary, "--pause-metrics", 1000)
        if strings is None:
            return
        rows = {(font, value) for font, _, value in strings}
        # One player's pages are all in the large font; split screen's settings in the small one.
        self.assertFalse(any(value.startswith(("Default Game Types\t", "Music\t", "Menu Music\t", "Dialogue\t"))
                             for _, value in rows))
        for value in ("Effects\t< 100% >", "Position\t< Bottom Center >", "Anti-Aliasing\t< FXAA >",
                      "Timer Audio...\t", "Master\t< 100% >", "FPS Limit\t< Uncapped >"):
            self.assertIn((r"ui\large_ui", value), rows)
            self.assertIn((r"ui\small_ui", value), rows)
        self.assertIn((r"ui\large_ui", "ACCEPT"), rows)
        self.assertIn((r"ui\small_ui", "ACCEPT"), rows)
        # One font per page: one player's rows (281 for centred text, 267
        # between a setting's insets) are never small, and split screen's
        # settings (230) are never large.
        self.assertEqual({font for font, width, _ in strings if width in (281, 267)}, {r"ui\large_ui"})
        self.assertEqual({font for font, width, _ in strings if width == 230}, {r"ui\small_ui"})
        self.assertEqual({width for _, width, _ in strings}, {281, 267, 247, 250, 230})

    def verify_controller_font_metrics(self, binary):
        """Measure deadzones and Controller choices with owned Xbox fonts."""
        strings = self.verify_font_metrics(binary, "--controller-metrics", 64000)
        if strings is not None:
            self.assertEqual({font for font, _, _ in strings}, {r"ui\large_ui", r"ui\small_ui"})

    def verify_font_metrics(self, binary, mode, at_least):
        """Measure what the fixture prints (font, room, text) with owned Xbox fonts."""
        from tools.verify_performance_sound_samples import Cache
        paths = [next((root / f"assets/maps/{name}.map" for root in (ROOT, PRIMARY)
                       if (root / f"assets/maps/{name}.map").exists()), None) for name in ("ui", "bloodgulch")]
        paths = [path for path in paths if path is not None]
        if not paths:
            return None
        output = subprocess.run([str(binary), mode], check=True,
                                text=True, capture_output=True).stdout
        strings = []
        for value in output.splitlines():
            font, width, *codes = value.split()
            strings.append((font, int(width), "".join(chr(int(code)) for code in codes)))
        self.assertGreater(len(strings), at_least)
        for path in paths:
            cache = Cache(path)
            fonts = {}
            for name in (r"ui\large_ui", r"ui\small_ui"):
                font = cache.by_path[name]
                _, _, _, inset = cache.unpack("<4h", font["address"] + 4)
                count, address, _ = cache.unpack("<3I", font["address"] + 0x7C)
                glyphs = {}
                for index in range(count):
                    code, advance, ink_width, _, origin_x = cache.unpack("<H4h", address + index * 0x14)
                    glyphs[chr(code)] = (advance, ink_width, origin_x)
                fonts[name] = (inset, glyphs)
            measured = {}
            for name, width, value in strings:
                key = (name, value)
                if key not in measured:
                    cursor, glyphs = fonts[name]
                    ink_right = cursor
                    # A Pause setting: its name, at least two spaces, its value.
                    for character in value.replace("\t", "  "):
                        advance, ink_width, origin_x = glyphs[character]
                        ink_right = max(ink_right, cursor + origin_x + ink_width)
                        cursor += advance
                    measured[key] = max(cursor, ink_right)
                self.assertLessEqual(measured[key], width, f"{path.stem}: {value!r} clips in {name}")
        return strings

    def verify_about_font_metrics(self, binary):
        """Measure every production page with the owned UI font, including long names/counts."""
        from tools.verify_performance_sound_samples import Cache
        path = next((root / "assets/maps/ui.map" for root in (ROOT, PRIMARY)
                     if (root / "assets/maps/ui.map").exists()), None)
        if path is None:
            return
        cache = Cache(path)
        fonts = {}
        for part, font_path in (("TITLE", r"ui\large_ui"), ("BODY", r"ui\small_ui")):
            font = cache.by_path[font_path]
            ascending, descending, leading, inset = cache.unpack("<4h", font["address"] + 4)
            count, address, _ = cache.unpack("<3I", font["address"] + 0x7C)
            glyphs = {}
            for index in range(count):
                code, advance, width, _, origin_x = cache.unpack("<H4h", address + index * 0x14)
                glyphs[chr(code)] = (advance, width, origin_x)
            fonts[part] = (ascending + descending + leading, inset, glyphs)
        output = subprocess.run([str(binary), "--about-metrics"], check=True, text=True, capture_output=True).stdout
        pages = output.splitlines()
        self.assertEqual(pages[0].split()[0], "TITLE")
        self.assertGreater(len(pages), 1)
        for page, value in enumerate(pages):
            part, width, height, *codes = value.split()
            line_height, inset, glyphs = fonts[part]
            lines = "".join(chr(int(code)) for code in codes).splitlines()
            self.assertLessEqual(len(lines) * line_height, int(height), f"About {part} page {page} clips vertically")
            for line in lines:
                with self.subTest(part=part, page=page, line=line):
                    cursor = ink_right = inset
                    for character in line:
                        self.assertIn(character, glyphs)
                        advance, ink_width, origin_x = glyphs[character]
                        ink_right = max(ink_right, cursor + origin_x + ink_width)
                        cursor += advance
                    self.assertLessEqual(max(cursor, ink_right), int(width))

    def test_resident_help_widths(self):
        """Use the shipped font advances to catch clipping that C layout mocks cannot."""
        from tools.verify_performance_sound_samples import Cache
        paths = [next((root / f"assets/maps/{name}.map" for root in (ROOT, PRIMARY)
                       if (root / f"assets/maps/{name}.map").exists()), None) for name in ("bloodgulch", "ui")]
        paths = [path for path in paths if path is not None]
        if not paths:
            self.skipTest("owned Xbox cache assets required for font metrics")
        source = (ROOT / "source/interface/game_settings_menu.inc").read_text()
        strings = []
        for name in ("captions", "help"):
            array = source.split(f"static char const *const {name}[] = {{", 1)[1].split("};", 1)[0]
            strings.extend(ast.literal_eval(value) for value in re.findall(r'"(?:\\.|[^"\\])*"', array))
        for path in paths:
            cache = Cache(path)
            font = cache.by_path[r"ui\small_ui"]
            self.assertEqual(font["group"], "font")
            # font_header.characters follows the four 16-byte style references.
            count, address, _ = cache.unpack("<3I", font["address"] + 0x7C)
            glyphs = {}
            for index in range(count):
                code, advance, width, _, origin_x = cache.unpack("<H4h", address + index * 0x14)
                glyphs[chr(code)] = (advance, width, origin_x)
            # Pause's own row texts (a name, a tab and a value) are measured
            # in their rows by verify_pause_font_metrics.
            widths = [(value, 276) for value in strings if "\t" not in value]
            widths.append(("Original", 112))
            for value, available in widths:
                lines = value.splitlines()
                self.assertLessEqual(len(lines), 3, value)
                for line in lines:
                    with self.subTest(map=path.stem, line=line):
                        cursor = ink_right = 0
                        for character in line:
                            advance, width, origin_x = glyphs[character]
                            ink_right = max(ink_right, cursor + origin_x + width)
                            cursor += advance
                        self.assertLessEqual(max(cursor, ink_right), available)

    def test_native_menu(self):
        with tempfile.TemporaryDirectory(prefix="halo-native-settings-") as folder:
            directory = Path(folder)
            for platform in ("HALO_MACOS", "HALO_LINUX", "HALO_WINDOWS", "HALO_ANDROID", "HALO_IOS"):
                with self.subTest(platform=platform):
                    (directory / "fixture.c").write_text(game_settings_fixture_source(mac_video=platform == "HALO_MACOS"))
                    binary = directory / (platform + (".exe" if sys.platform == "win32" else ""))
                    defines = [f"-D{platform}=1"]
                    if platform == "HALO_IOS":
                        defines.append("-DHALO_MACOS=1")
                    subprocess.run(["clang", "-std=c99", "-Wall", "-Wextra", "-Werror", "-Wno-multichar", "-Wno-format",
                                    "-Wno-unused-function", "-D_CRT_SECURE_NO_WARNINGS", *defines, "-I", str(ROOT / "source"), "-I", str(ROOT / "port/linux"), str(directory / "fixture.c"),
                                    "-o", str(binary)], check=True)
                    result = subprocess.run([str(binary)], text=True, capture_output=True)
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                    self.assertEqual(result.stdout.strip(), "native game settings tests passed")
                    if platform == "HALO_MACOS":
                        self.verify_about_font_metrics(binary)
                        self.verify_controller_font_metrics(binary)
                        self.verify_pause_font_metrics(binary)


@unittest.skipUnless(shutil.which("clang") and (SDL / "include/SDL3/SDL.h").exists(), "clang and SDL3 headers required")
class ConfigBooleanPersistenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory(prefix="halo-game-settings-config-")
        cls.directory = Path(cls.temporary.name)
        (cls.directory / "prefix.h").write_text(PREFIX)
        (cls.directory / "probe.c").write_text(CONFIG_HARNESS)
        cls.executables = {}
        for target, defines in (("mac", ["-DHALO_ANDROID=1", "-DHALO_MACOS=1"]),
                                ("other", ["-DHALO_ANDROID=1"]), ("desktop", [])):
            executable = cls.directory / target
            subprocess.run(["clang", "-std=gnu11", "-O2", "-Wall", "-Wextra", "-Werror", "-pthread",
                            *defines, "-include", str(cls.directory / "prefix.h"), f"-I{PORT}",
                            f"-I{SDL / 'include'}", f"-I{ROOT / 'port/third_party/tomlc17'}",
                            str(cls.directory / "probe.c"), str(PORT / "port_config.c"),
                            str(ROOT / "port/third_party/tomlc17/tomlc17.c"), "-o", str(executable)], check=True)
            cls.executables[target] = executable

    @classmethod
    def tearDownClass(cls):
        cls.temporary.cleanup()

    def run_save(self, original, expected, *, mode="save", success=True, value=0, setting="audio.menu_music", original_value=1):
        for target, executable in self.executables.items():
            with self.subTest(target=target), tempfile.TemporaryDirectory(dir=self.directory) as folder:
                directory = Path(folder)
                fixture = directory / "existing.toml"
                fixture.write_bytes(original.encode())
                environment = {k: v for k, v in os.environ.items() if not k.startswith("HALO_")}
                environment.update(HALO_SAVE_ROOT=folder, HALO_DATA_ROOT=folder)
                result = subprocess.run([str(executable), str(fixture), mode, setting, str(value)],
                                        env=environment, text=True, capture_output=True)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual(result.stdout.strip(), f"{original_value} {int(success)} {value if success else original_value}")
                self.assertEqual((directory / "config.toml").read_bytes(), expected.encode())
                if success:
                    reload = subprocess.run([str(executable), "read", mode, setting, str(value)],
                                            env=environment, text=True, capture_output=True)
                    self.assertEqual(reload.returncode, 0, reload.stderr)
                    self.assertEqual(reload.stdout.strip(), str(value))

    def test_comments_unknown_values_and_multiline_text_preserved(self):
        original = '# custom\n[unknown]\ntext = """\n[audio]\nmenu_music = false\n"""\n[ audio ] # note\n  menu_music\t= true # keep this\nenabled = true\nvolume = 0.125\ncustom = "keep"\n'
        self.run_save(original, original.replace('= true # keep this', '= false # keep this'))

    def test_existing_boolean_spelling_and_layout(self):
        for original in ('[audio]\r\nmenu_music = true\r\n', 'audio.menu_music=true # comment\n',
                         '["audio"]\n"menu_music" = true', 'audio={menu_music=true, custom="é"}\n'):
            with self.subTest(original=original):
                self.run_save(original, original.replace('true', 'false'))

    def test_enabling_false_value(self):
        self.run_save('[audio]\nmenu_music = false # no\n', '[audio]\nmenu_music = true # no\n', value=1)

    def test_missing_boolean_added_without_removing_existing_text(self):
        self.run_save('[audio] # note\nvolume = 0.5\n', '[audio] # note\nmenu_music = false\nvolume = 0.5\n')
        self.run_save('# comments only', '# comments only\n[audio]\nmenu_music = false\n')
        self.run_save('audio.volume=0.5\n', 'audio.menu_music = false\naudio.volume=0.5\n')

    def test_invalid_type_or_invalid_document_left_untouched(self):
        for original in ('[audio]\nmenu_music = "true"\n', '[audio]\nmenu_music = tru\n',
                         'audio={volume=0.5}\n'):
            with self.subTest(original=original):
                self.run_save(original, original, success=False)

    def test_save_failure_keeps_running_value_and_file(self):
        original = '[audio]\nmenu_music = true # preserve\n'
        self.run_save(original, original, mode="failure", success=False)

    def test_unknown_or_non_boolean_setting_is_rejected(self):
        original = '[audio]\nmenu_music = true\n'
        for setting in ('audio.unknown', 'audio.volume'):
            self.run_save(original, original, setting=setting, success=False)

    def test_multiplayer_preferences_save_and_reload_with_existing_comments(self):
        for setting in ("maps.show_og", "maps.show_community", "network.join_in_progress"):
            table, key = setting.split(".")
            original = f'# player preferences\n[{table}]\n{key} = true # retain\n'
            self.run_save(original, original.replace('= true # retain', '= false # retain'), setting=setting)

    def test_digsite_is_shown_by_default_and_can_be_hidden_independently(self):
        source = '[maps]\nshow_og = true\nshow_community = true\nshow_digsite = true # retain\n'
        self.run_save(source, source.replace('true # retain', 'false # retain'), setting='maps.show_digsite')

    def test_deadzone_raw_integers_save_reload_and_failure(self):
        for setting in ("input.left_stick_deadzone", "input.right_stick_deadzone"):
            _, key = setting.split(".")
            original = f'# controller preferences\n[input]\n{key} = 9000 # Xbox default\ncustom = "keep"\n'
            for value in (0, 3277, 6553, 9000, 9830, 13107, 16000, 4000, 1):
                self.run_save(original, original.replace('= 9000 # Xbox', f'= {value} # Xbox'),
                              setting=setting, mode="number", value=value, original_value=9000)
            self.run_save(original, original, setting=setting, mode="number_failure", value=4000,
                          original_value=9000, success=False)

    def test_look_acceleration_boolean_save_reload_and_failure(self):
        setting = "input.look_acceleration"
        original = '# controller preferences\n[input]\nlook_acceleration = true # Xbox\nleft_stick_deadzone = 4000 # manual value\n'
        disabled = original.replace('= true # Xbox', '= false # Xbox')
        self.run_save(original, disabled, setting=setting)
        self.run_save(disabled, original, setting=setting, value=1)
        self.run_save(original, original, setting=setting, mode="failure", success=False)
        malformed = original.replace('= true # Xbox', '= "Xbox" # Xbox')
        self.run_save(malformed, malformed, setting=setting, success=False)

    def test_hud_boolean_save_reload_and_failure(self):
        setting = "display.high_res_hud"
        # original_value is read before the file exists: the default, Upres since 0.7.
        original = '# video preferences\n[display]\nhigh_res_hud = false # original artwork\nvsync = true\n'
        high_res = original.replace('= false # original', '= true # original')
        self.run_save(original, high_res, setting=setting, value=1, original_value=1)
        self.run_save(high_res, original, setting=setting, original_value=1)
        self.run_save(original, original, setting=setting, mode="failure", value=1,
                      original_value=1, success=False)
        malformed = original.replace('= false # original', '= "Original" # original')
        self.run_save(malformed, malformed, setting=setting, value=1,
                      original_value=1, success=False)
        missing = '# video preferences\n[display]\nvsync = true\n'
        self.run_save(missing, missing.replace('[display]\n', '[display]\nhigh_res_hud = true\n'),
                      setting=setting, value=1, original_value=1)

    def test_accepted_asset_quality_is_taken_up_between_frames(self):
        for target, executable in self.executables.items():
            for start in ("true", "false"):
                with self.subTest(target=target, start=start), tempfile.TemporaryDirectory(dir=self.directory) as folder:
                    fixture = Path(folder) / "existing.toml"
                    fixture.write_text(f"[display]\nhigh_res_hud = {start}\n")
                    environment = {k: v for k, v in os.environ.items() if not k.startswith("HALO_")}
                    environment.update(HALO_SAVE_ROOT=folder, HALO_DATA_ROOT=folder)
                    result = subprocess.run([str(executable), str(fixture), "asset", "display.high_res_hud", "0"],
                                            env=environment, text=True, capture_output=True)
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                    self.assertEqual(result.stdout.strip(), "asset quality applied between frames")

    def test_retired_menu_repeat_setting_is_rejected_without_changing_file(self):
        setting = "input.fast_menu_repeat"
        original = '# controller preferences\n[input]\nfast_menu_repeat = false # legacy\nleft_stick_deadzone = 4000 # manual value\n'
        for existing in (original, original.replace('= false # legacy', '= true # legacy'),
                         original.replace('= false # legacy', '= "Original" # legacy'),
                         '# controller preferences\n[input]\nleft_stick_deadzone = 4000\n'):
            for value in (0, 1):
                self.run_save(existing, existing, setting=setting, value=value, original_value=0, success=False)


if __name__ == "__main__":
    unittest.main()
