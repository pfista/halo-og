#include "memory/zlib/zlib.h"
#include "networking/network_game_manager.h"
/* The fourth row in the Xbox shell is a dormant demo launcher. Keep its
   navigation and bounds. Forge owns a separate copy of the map chooser so
   backing out never configures a multiplayer lobby. */
#define FORGE_HOME_PREFIX "ui\\shell\\main_menu\\"
#define FORGE_HOME_ENTRY "ui\\forge\\home"
#define FORGE_HOME_PICKER "ui\\forge\\select_map"
enum { _forge_select_map = 32040 };

static struct
{
	struct ui_widget_definition entry, picker;
	struct ui_widget_event_handler_reference open[2], choose[2];
} forge_home;

static long forge_home_remap_tag(long tag)
{
	long picker, entry;
	int i;
	if (csstrcmp(tag_get_name(tag), FORGE_HOME_PREFIX "main_menu_item_game_demos")) return tag;
	entry = tag_loaded(UI_WIDGET_DEFINITION_TAG, FORGE_HOME_ENTRY);
	if (entry != NONE) return entry;
	if (!pb_editor_clone(&forge_home.entry, FORGE_HOME_PREFIX "main_menu_item_multiplayer") ||
		!pb_editor_clone(&forge_home.picker, FORGE_HOME_PREFIX "multiplayer_type_select\\split_screen\\splitscreen_map_select_wrapper") ||
		forge_home.entry.event_handlers.count != 2 || forge_home.picker.child_widgets.count != 1)
		return tag;
	for (i = 0; i < 2; ++i)
		performance_pause_event_definition(&forge_home.choose[i],
			i ? _gamepad_binary_button_start : _gamepad_analog_button_a,
			_forge_select_map, FLAG(_event_handler_run_function_bit), NONE);
	performance_pause_block(&forge_home.picker.event_handlers, 2, forge_home.choose);
	picker = pb_editor_register(FORGE_HOME_PICKER, &forge_home.picker);
	if (picker == NONE) return tag;
	memcpy(forge_home.open, forge_home.entry.event_handlers.address, sizeof(forge_home.open));
	for (i = 0; i < 2; ++i)
	{
		forge_home.open[i].widget_tag.index = picker;
		SET_FLAG(forge_home.open[i].flags, _event_handler_run_scenario_script_bit, FALSE);
		SET_FLAG(forge_home.open[i].flags, _event_handler_run_function_bit, FALSE);
	}
	csstrcpy(forge_home.entry.name, "forge_item");
	csstrcpy(forge_home.picker.name, "forge_map_select");
	forge_home.entry.event_handlers.address = forge_home.open;
	forge_home.entry.background_bitmap.index = NONE;
	forge_home.entry.text_label_string_list.index = NONE;
	forge_home.entry.string_list_index = NONE;
	entry = pb_editor_register(FORGE_HOME_ENTRY, &forge_home.entry);
	return entry == NONE ? tag : entry;
}

/* The title tool renders both states in the home menu typeface. This is a
   new label, independent of the language or pixels of the demo bitmap. */
extern unsigned int const forge_title_0[], forge_title_1[];
extern unsigned int const forge_title_size_0, forge_title_size_1;
static struct bitmap_data *forge_title;

static void forge_home_release(void)
{
	if (forge_title) bitmap_delete(forge_title);
	forge_title = NULL;
}

static struct bitmap_data *forge_home_bitmap(void)
{
	enum { title_argb8 = 11 };
	boolean upres = asset_quality_upres();
	short width = upres ? 512 : 128;
	unsigned long size = width * width * 2, length = size;
	if (forge_title && forge_title->width != width) forge_home_release();
	if (!forge_title)
	{
		forge_title = bitmap_2d_new(width, width / 2, 0, title_argb8);
		if (!forge_title || !forge_title->base_address ||
			uncompress(forge_title->base_address, &length,
				(Bytef const *)(upres ? forge_title_1 : forge_title_0),
				upres ? forge_title_size_1 : forge_title_size_0) != Z_OK || length != size)
		{
			forge_home_release();
			return NULL;
		}
		bitmap_rebuild(forge_title);
	}
	return forge_title;
}

static struct
{
	struct network_game_server *server;
	short controller;
	boolean requested, restore;
	unsigned long began;
	struct game_variant previous_variant;
	char previous_stage[64], previous_map[256];
} forge_launch;

static void forge_home_restore(void)
{
	forge_launch.server = NULL;
	if (!forge_launch.restore) return;
	forge_launch.restore = FALSE;
	game_engine_override_map_name(forge_launch.previous_stage);
	game_engine_override_game_variant(&forge_launch.previous_variant);
	main_set_multiplayer_map_name(forge_launch.previous_map);
}

static boolean forge_home_choose(struct widget_instance *wrapper, struct event_record *event)
{
	struct widget_instance *list = wrapper->child ? wrapper->child->child : NULL;
	struct game_variant variant;
	char const *name;
	if (!list || list->type != _ui_widget_type_spinner_list || !list->parameters.list.list_items ||
		!VALID_INDEX(list->parameters.list.selected_index, list->parameters.list.number_of_items) ||
		global_network_game_server_get() || global_network_game_client_get()) return FALSE;
	name = ((char **)list->parameters.list.list_items)[list->parameters.list.selected_index];
	if (!name || !name[0]) return FALSE;
	/* Local split-screen transport supplies the normal game tick and physics
	   with no LAN advertisement, public listing, invite, or second player. */
	game_engine_get_current_stage(&forge_launch.previous_variant, forge_launch.previous_stage);
	csstrcpy(forge_launch.previous_map, main_get_multiplayer_map_name());
	forge_launch.restore = TRUE;
	game_engine_get_variant_by_name(&variant, "slayer");
	game_engine_override_map_name(name);
	game_engine_override_game_variant(&variant);
	network_game_accept_remote_connections(FALSE);
	if (!create_global_network_game_server() || !create_global_network_game_client())
	{
		dispose_global_network_game_client();
		dispose_global_network_game_server();
		forge_home_restore();
		return FALSE;
	}
	game_engine_playlist_begin();
	game_connection_set(_game_connection_network_server);
	forge_launch.server = global_network_game_server_get();
	forge_launch.controller = VALID_INDEX(event->controller_index, MAXIMUM_NUMBER_OF_LOCAL_PLAYERS) ?
		event->controller_index : 0;
	forge_launch.began = system_milliseconds();
	forge_launch.requested = FALSE;
	return TRUE;
}

static boolean forge_home_update(void)
{
	struct network_game_client *client;
	struct network_game *game;
	if (!forge_launch.server) return FALSE;
	client = global_network_game_client_get();
	if (global_network_game_server_get() != forge_launch.server || !client || !network_game_is_splitscreen_local())
	{
		forge_home_restore();
		return FALSE;
	}
	if (!main_menu_is_active() && game_in_progress() && game_engine_running() && local_player_count() == 1)
	{
		forge_launch.server = NULL;
		forge_enter();
		if (!forge_editing()) network_game_abort();
		return FALSE;
	}
	if (system_milliseconds() - forge_launch.began > 30000)
	{
		forge_launch.server = NULL;
		network_game_abort();
		return FALSE;
	}
	if (!forge_launch.requested)
	{
		game = network_game_client_get_game(client);
		if (game && game->player_count)
			forge_launch.requested = network_game_client_request_start_time_change(client, 3);
		else if (network_game_client_get_machine_index(client) != NONE)
			network_game_client_add_player(client, forge_launch.controller);
	}
	return TRUE;
}
