/* The campaign and competitive paths share System Link discovery, profiles
 * and the connected pregame. Clone the menu tags so Settings can still use
 * the stock four-row list and its original description frame numbers. */
#define COOP_UI "ui\\online_coop\\"
#define COOP_PREFIX "ui\\shell\\main_menu\\multiplayer_type_select\\"
#define COOP_LINK COOP_PREFIX "connected\\"
#define COOP_LEVELS "ui\\shell\\main_menu\\solo_level_select\\"
#define COOP_DIFFICULTY "ui\\shell\\main_menu\\difficulty_select\\"
#define COOP_SPLIT COOP_PREFIX "split_screen\\pregame\\"

enum { _coop_label, _coop_toggle, _coop_empty, _coop_string_count };

static struct
{
	struct ui_widget_definition root, list, online, difficulty, choices;
	struct ui_widget_definition details, lobby, panel, summary, image, emblem, caption, line, legend, guest_keys;
	rectangle2d emblem_source;
	struct ui_widget_child_reference root_children[4], menu_children[5], difficulty_children[3];
	struct ui_widget_child_reference lobby_children[2], summary_children[6], details_children[7];
	struct ui_widget_game_data_input_reference lobby_updates[2];
	struct ui_widget_event_handler_reference find[2], choose[3];
	struct string_list strings;
	struct string_list_entry entries[_coop_string_count];
	long root_tag, create_tag, difficulty_tag, lobby_tag, legend_tag, details_tag, guest_keys_tag;
	short level;
	boolean browsing;
} online_coop;

short ui_online_coop_level(void)
{
	return online_coop.level;
}

boolean ui_online_coop_browsing(void)
{
	return online_coop.browsing;
}

static void online_coop_initialize_labels(struct string_list_entry *entries)
{
	/* unicode_string_list_get_string writes the trailing NUL on every lookup. */
	static wchar_t labels[_coop_string_count][32] = { L"ONLINE CO-OP", L"=VIEW", L"" };
	short row;

	for (row = 0; row < _coop_string_count; row++)
	{
		entries[row].string.address = labels[row];
		entries[row].string.size = (ustrlen(labels[row]) + 1) * sizeof(wchar_t);
	}
}

/* Use the split-screen pregame's console, controllers, nameplates, game
   description frame and text. Keep System Link's status, timing and keys. */
static boolean online_coop_build_lobby(long strings)
{
	enum
	{
		map_width = 140, shield_width = 108, art_height = 114, art_gap = 26,
		caption_width = 144, caption_height = 48, caption_gap = 8,
		line_width = 292, line_height = 26, line_pitch = 29, status_gap = 10,
		content_height = art_height + caption_gap + caption_height + status_gap + line_pitch + line_height
	};
	long caption = tag_loaded(UI_WIDGET_DEFINITION_TAG, COOP_SPLIT "split_game_description_labels");
	long panel = tag_loaded(UI_WIDGET_DEFINITION_TAG, COOP_SPLIT "local_machine_status");
	long summary = tag_loaded(UI_WIDGET_DEFINITION_TAG, COOP_SPLIT "splitscreen_game_description");
	long line = tag_loaded(UI_WIDGET_DEFINITION_TAG, COOP_SPLIT "map_name_text_box");
	long image = tag_loaded(UI_WIDGET_DEFINITION_TAG, COOP_LEVELS "replay_level_center_pic");
	long emblem = tag_loaded(UI_WIDGET_DEFINITION_TAG, COOP_DIFFICULTY "difficulty_options");
	long keys = tag_loaded(UI_WIDGET_DEFINITION_TAG, COOP_LINK "pregame\\mp_button_key");
	long toggle = tag_loaded(UI_WIDGET_DEFINITION_TAG, "ui\\shell\\main_menu\\=delay_game");
	long details = tag_loaded(UI_WIDGET_DEFINITION_TAG, COOP_LINK "server_list\\server_list_extended_desc");
	short i;
	if (panel == NONE || summary == NONE || line == NONE || caption == NONE || image == NONE || emblem == NONE ||
		keys == NONE || toggle == NONE || details == NONE)
		return FALSE;
	online_coop.panel = *ui_widget_definition_get(panel);
	if (online_coop.panel.child_widgets.count != 6) return FALSE;
	online_coop.panel.child_widgets.count = 4; /* machine name, Xbox and two controller rows */
	panel = device_settings_register(COOP_UI "panel", &online_coop.panel);
	online_coop.summary = *ui_widget_definition_get(summary);
	online_coop.details = *ui_widget_definition_get(details);
	online_coop.image = *ui_widget_definition_get(image);
	online_coop.image.bounds = (rectangle2d){0, 0, art_height, map_width};
	online_coop.emblem = *ui_widget_definition_get(emblem);
	/* The stock difficulty widget frames the shield in the upper left of
	   a padded texture. Scale that visible region to match the map height. */
	online_coop.emblem_source = online_coop.emblem.bounds;
	online_coop.emblem.bounds = (rectangle2d){0, 0, art_height, shield_width};
	image = device_settings_register(COOP_UI "mission", &online_coop.image);
	emblem = device_settings_register(COOP_UI "emblem", &online_coop.emblem);
	device_settings_text_definition(&online_coop.line, ui_widget_definition_get(line), strings, _coop_empty, FALSE);
	online_coop.line.bounds = (rectangle2d){0, 0, line_height, line_width};
	device_settings_text_definition(&online_coop.caption, ui_widget_definition_get(caption), strings, _coop_empty, FALSE);
	online_coop.caption.bounds = (rectangle2d){0, 0, caption_height, caption_width};
	caption = device_settings_register(COOP_UI "caption", &online_coop.caption);
	line = device_settings_register(COOP_UI "description", &online_coop.line);
	if (panel == NONE || line == NONE || caption == NONE || image == NONE || emblem == NONE) return FALSE;
	for (i = 0; i < 2; i++)
	{
		struct ui_widget_child_reference *rows = i ? online_coop.summary_children : online_coop.details_children;
		rectangle2d bounds = i ? online_coop.summary.bounds : online_coop.details.bounds;
		short center = (bounds.x0 + bounds.x1) / 2;
		short top = (bounds.y0 + bounds.y1 - content_height) / 2;
		/* Center the unequal-width pair as a unit. Each caption shares
		   its picture's center and has space for two lines. */
		short map_center = center - (shield_width + art_gap) / 2;
		short shield_center = center + (map_width + art_gap) / 2;
		short caption_y = top + art_height + caption_gap;
		short status_y = caption_y + caption_height + status_gap;
		short line_x = center - line_width / 2;

		performance_pause_child(&rows[0], image, map_center - map_width / 2, top);
		performance_pause_child(&rows[1], emblem, shield_center - shield_width / 2, top);
		performance_pause_child(&rows[2], caption, map_center - caption_width / 2, caption_y);
		performance_pause_child(&rows[3], caption, shield_center - caption_width / 2, caption_y);
		performance_pause_child(&rows[4], line, line_x, status_y);
		performance_pause_child(&rows[5], line, line_x, status_y + line_pitch);
		if (!i) /* Empty game list */
			performance_pause_child(&rows[6], line, line_x, (bounds.y0 + bounds.y1 - line_height) / 2);
	}
	performance_pause_block(&online_coop.summary.child_widgets, NUMBEROF(online_coop.summary_children), online_coop.summary_children);
	performance_pause_block(&online_coop.details.child_widgets, NUMBEROF(online_coop.details_children), online_coop.details_children);
	online_coop.details_tag = device_settings_register(COOP_UI "details", &online_coop.details);
	summary = device_settings_register(COOP_UI "summary", &online_coop.summary);
	if (summary == NONE) return FALSE;
	performance_pause_child(&online_coop.lobby_children[0], panel, 56, 115);
	performance_pause_child(&online_coop.lobby_children[1], summary, 0, 0);
	performance_pause_clear_definition(&online_coop.lobby);
	online_coop.lobby.type = _ui_widget_type_container;
	online_coop.lobby.bounds = (rectangle2d){0, 0, 480, 640};
	online_coop.lobby_updates[0].function = 12; /* netgame_prejoin_players */
	online_coop.lobby_updates[1].function = _coop_lobby_update;
	performance_pause_block(&online_coop.lobby.game_data_inputs, 2, online_coop.lobby_updates);
	performance_pause_block(&online_coop.lobby.child_widgets, 2, online_coop.lobby_children);
	online_coop.lobby_tag = device_settings_register(COOP_UI "players", &online_coop.lobby);

	online_coop.legend = *ui_widget_definition_get(toggle);
	online_coop.legend.text_label_string_list = device_settings_reference(UNICODE_STRING_LIST_TAG, strings);
	online_coop.legend.string_list_index = _coop_toggle;
	online_coop.legend_tag = device_settings_register(COOP_UI "view_key", &online_coop.legend);
	online_coop.guest_keys = *ui_widget_definition_get(keys);
	if (online_coop.guest_keys.child_widgets.count != 6) return FALSE;
	/* X and B for the guest. Only the host gets A to start the game. */
	performance_pause_block(&online_coop.guest_keys.child_widgets, 4,
		(struct ui_widget_child_reference *)online_coop.guest_keys.child_widgets.address + 2);
	online_coop.guest_keys_tag = device_settings_register(COOP_UI "guest_keys", &online_coop.guest_keys);
	return online_coop.lobby_tag != NONE && online_coop.legend_tag != NONE &&
		online_coop.details_tag != NONE && online_coop.guest_keys_tag != NONE;
}

static boolean online_coop_build(struct ui_widget_definition const *stock)
{
	static short const buttons[] = { _gamepad_analog_button_a, _gamepad_binary_button_start };
	struct ui_widget_child_reference const *children;
	long levels = tag_loaded(UI_WIDGET_DEFINITION_TAG, COOP_LEVELS "solo_level_select_screen");
	long difficulty = tag_loaded(UI_WIDGET_DEFINITION_TAG, COOP_DIFFICULTY "difficulty_select_list_screen");
	long servers = tag_loaded(UI_WIDGET_DEFINITION_TAG, COOP_LINK "server_list\\server_list_screen");
	long lobby = tag_loaded(UI_WIDGET_DEFINITION_TAG, COOP_LINK "pregame\\connected_pregame_screen");
	long tag, strings;
	short i;

	if (stock->child_widgets.count != 4 || levels == NONE || difficulty == NONE || servers == NONE || lobby == NONE)
		return FALSE;
	csmemset(&online_coop, 0, sizeof(online_coop));
	online_coop.create_tag = levels;
	online_coop.root = *stock;
	csmemcpy(online_coop.root_children, stock->child_widgets.address, sizeof(online_coop.root_children));
	online_coop.list = *ui_widget_definition_get(online_coop.root_children[1].widget_tag.index);
	if (online_coop.list.child_widgets.count != 4)
		return FALSE;
	children = online_coop.list.child_widgets.address;
	online_coop_initialize_labels(online_coop.entries);
	performance_pause_block(&online_coop.strings.strings, _coop_string_count, online_coop.entries);
	strings = cache_files_register_runtime_ui_tag(UNICODE_STRING_LIST_TAG, COOP_UI "strings", &online_coop.strings);
	if (strings == NONE) return FALSE;
	online_coop.online = *ui_widget_definition_get(children[2].widget_tag.index);
	online_coop.online.text_label_string_list = device_settings_reference(UNICODE_STRING_LIST_TAG, strings);
	online_coop.online.string_list_index = _coop_label;
	for (i = 0; i < 2; i++)
		performance_pause_event_definition(&online_coop.find[i], buttons[i], _coop_find,
			FLAG(_event_handler_run_function_bit) | FLAG(_event_handler_open_widget_bit), servers);
	performance_pause_block(&online_coop.online.event_handlers, 2, online_coop.find);
	tag = device_settings_register(COOP_UI "entry", &online_coop.online);
	if (tag == NONE) return FALSE;
	online_coop.menu_children[0] = children[0];
	online_coop.menu_children[1] = children[2];
	online_coop.menu_children[1].widget_tag.index = tag;
	online_coop.menu_children[1].vertical_offset -= 33;
	for (i = 1; i < 4; i++)
	{
		online_coop.menu_children[i + 1] = children[i];
		online_coop.menu_children[i + 1].vertical_offset += 33;
	}
	online_coop.root_children[3].vertical_offset += 33;
	performance_pause_block(&online_coop.list.child_widgets, 5, online_coop.menu_children);
	tag = device_settings_register(COOP_UI "types", &online_coop.list);
	if (tag == NONE) return FALSE;
	online_coop.root_children[1].widget_tag.index = tag;
	performance_pause_block(&online_coop.root.child_widgets, 4, online_coop.root_children);

	/* Create Game opens the same three-wide level spinner as local co-op.
	   Preserve the campaign difficulty rows, emblems and descriptions. Only
	   replace the confirmation action and omit the solo overwrite warning. */
	online_coop.difficulty = *ui_widget_definition_get(difficulty);
	performance_pause_block(&online_coop.difficulty.game_data_inputs, 0, NULL); /* solo save warning */
	if (online_coop.difficulty.child_widgets.count != 4) return FALSE;
	children = online_coop.difficulty.child_widgets.address;
	online_coop.choices = *ui_widget_definition_get(children[0].widget_tag.index);
	if (online_coop.choices.event_handlers.count != 5) return FALSE;
	online_coop.choose[0] = *(struct ui_widget_event_handler_reference *)online_coop.choices.event_handlers.address;
	for (i = 0; i < 2; i++)
		performance_pause_event_definition(&online_coop.choose[i+1], buttons[i], _coop_host,
			FLAG(_event_handler_run_function_bit) | FLAG(_event_handler_open_widget_bit), lobby);
	performance_pause_block(&online_coop.choices.event_handlers, 3, online_coop.choose);
	tag = device_settings_register(COOP_UI "difficulty", &online_coop.choices);
	if (tag == NONE) return FALSE;
	online_coop.difficulty_children[0] = children[0];
	online_coop.difficulty_children[0].widget_tag.index = tag;
	online_coop.difficulty_children[1] = children[2];
	online_coop.difficulty_children[2] = children[3];
	performance_pause_block(&online_coop.difficulty.child_widgets, 3, online_coop.difficulty_children);
	online_coop.difficulty_tag = device_settings_register(COOP_UI "difficulty_select_list_screen", &online_coop.difficulty);
	if (online_coop.difficulty_tag == NONE || !online_coop_build_lobby(strings)) return FALSE;
	online_coop.root_tag = device_settings_register(COOP_UI "multiplayer_type_select_screen", &online_coop.root);
	return online_coop.root_tag != NONE && online_coop.create_tag != NONE;
}

static long online_coop_remap_tag(long tag)
{
	char const *name = tag_get_name(tag);
	if (!name) return tag;
	if (!csstrcmp(name, COOP_UI "multiplayer_type_select_screen") ||
		!csstrcmp(name, "ui\\shell\\main_menu\\main_menu"))
		online_coop.browsing = FALSE;
	if (!csstrcmp(name, COOP_PREFIX "multiplayer_type_select_screen"))
		online_coop.browsing = FALSE;
	else if (!csstrcmp(name, COOP_LINK "pregame\\connected_pregame_screen") &&
		network_coop_session(network_game_get_game()))
		online_coop.browsing = TRUE;
	else if (!online_coop.browsing)
		return tag;
	else
	{
		if (!csstrcmp(name, COOP_LINK "server_list\\server_list_extended_desc")) return online_coop.details_tag;
		if (!csstrcmp(name, COOP_LINK "pregame\\connected_pregame_list")) return online_coop.lobby_tag;
		if (!csstrcmp(name, "ui\\shell\\main_menu\\=delay_game")) return online_coop.legend_tag;
		if (!csstrcmp(name, COOP_LINK "pregame\\mp_button_key") && !global_network_game_server_get())
			return online_coop.guest_keys_tag;
		return tag;
	}
	if (online_coop.root_tag == NONE || online_coop.root_tag == 0 ||
		tag_loaded(UI_WIDGET_DEFINITION_TAG, COOP_UI "multiplayer_type_select_screen") != online_coop.root_tag)
	{
		boolean browsing = online_coop.browsing;
		long root = tag_loaded(UI_WIDGET_DEFINITION_TAG, COOP_PREFIX "multiplayer_type_select_screen");
		if (root == NONE || !online_coop_build(ui_widget_definition_get(root))) return tag;
		online_coop.browsing = browsing;
	}
	return online_coop.browsing ? tag : online_coop.root_tag;
}

static boolean online_coop_event(struct widget_instance *widget, struct event_record *event,
	short function, boolean *deleted)
{
	switch (function)
	{
	case _coop_find:
		/* Reuse the System Link cable check and the active player profile.
		   A second controller cannot join this session. */
		if (!ui_widget_event_handler_function_invoke(widget, event, 91, deleted))
			return FALSE;
		player_ui_clear_multiplayer_joins();
		player_ui_local_player_joined_multiplayer_game(0);
		online_coop.browsing = TRUE;
		break;
	case _coop_create:
		return TRUE;
	case _coop_pick_level:
		online_coop.level = widget->parameters.list.selected_index;
		return VALID_INDEX(online_coop.level, 10);
	case _coop_view:
		network_coop_partner_view = !network_coop_partner_view;
		break;
	case _coop_host:
		/* Start the existing server only on confirmation. Until then the
		   player may back out without publishing a provisional lobby. */
		if (!ui_widget_event_handler_function_invoke(widget, event, 17, deleted))
			return FALSE;
		if (!network_game_server_set_coop(global_network_game_server_get(), online_coop.level, widget->parameters.list.selected_index))
		{
			dispose_global_network_game_server();
			dispose_global_network_game_client();
			network_game_accept_remote_connections(FALSE);
			display_error_deferred(_error_network_failed_to_join_game, NONE, TRUE, FALSE);
			return FALSE;
		}
		player_ui_local_player_joined_multiplayer_game(0);
		break;
	default:
		return FALSE;
	}
	return TRUE;
}

/* Only substitute the Create Game destination on the campaign list. Leave
   the lobby search, async directory join, selected game and Back intact. */
static struct ui_widget_event_handler_reference *online_coop_route_handler(
	struct widget_instance *widget, struct ui_widget_event_handler_reference *handler,
	struct ui_widget_event_handler_reference *copy)
{
	if (!online_coop.browsing || !TEST_FLAG(handler->flags, _event_handler_run_function_bit))
		return handler;
	if ((handler->function == 17 || (handler->function == 92 && !widget->parameters.list.number_of_items)) &&
		!csstrcmp(tag_get_name(widget->definition_tag_index), COOP_LINK "server_list\\server_list"))
	{
		*copy = *handler;
		copy->function = _coop_create;
		copy->widget_tag.index = online_coop.create_tag;
		return copy;
	}
	if (handler->function == 8 &&
		!csstrcmp(tag_get_name(widget->definition_tag_index), COOP_LEVELS "level_select_list"))
	{
		*copy = *handler;
		copy->function = _coop_pick_level;
		copy->widget_tag.index = online_coop.difficulty_tag;
		return copy;
	}
	if (handler->function == 82 && network_coop_session(network_game_get_game()))
	{
		*copy = *handler;
		copy->function = _coop_view;
		return copy;
	}
	return handler;
}
