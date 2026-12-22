/*
PORT_CONFIG.C

The native ports' settings (port_config.h), parsed with tomlc17
(port/third_party/tomlc17). Every setting is in the table below with its
type, default, the HALO_* environment variable that overrides it and the
comment written into a new file. The file is read once, on the first
question; unknown keys and values of the wrong type are reported in the log
and the defaults used instead. Missing defaults and explicitly saved settings
preserve the player's other values, edits and comments.
*/

#include "platform.h"
#include "port_config.h"
#include "tomlc17.h"

#include <SDL3/SDL.h>
#include <ctype.h>
#include <limits.h>
#include <math.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#ifndef _WIN32
#include <sys/stat.h>
#include <unistd.h>
#endif

/* ---------- the settings */

enum config_type
{
	_config_boolean,
	_config_integer,
	_config_real,
	_config_string,
};

/* how the setting's environment variable sets it */
enum config_environment
{
	/* the variable's text is the value ("0", "false", "no" and "off" are
	false for a boolean) */
	_environment_value,
	/* the variable being set (not empty, "0", "false", "no" or "off") makes it true */
	_environment_set_is_true,
	/* the variable being set (not empty, "0", "false", "no" or "off") makes it false */
	_environment_set_is_false,
};

/* the builds a setting means something in, and is written for */
enum
{
	_platform_desktop = 1,
	_platform_android = 2,
	_platform_all = _platform_desktop | _platform_android,
};

struct config_setting
{
	const char *name;
	enum config_type type;
	/* as it is written in the file */
	const char *default_value;
	const char *environment;
	enum config_environment environment_style;
	unsigned platforms;
	const char *comment;
};

/* All platforms start at native resolution with a 60 FPS presentation cap.
   On iPhone, overlap Metal work with the next frame. */
#define NATIVE_RENDER_HEIGHT_DEFAULT "0"
#define NATIVE_FRAME_LIMIT_DEFAULT "60"
#if defined(HALO_IOS)
#define NATIVE_ANTI_ALIASING_DEFAULT "\"off\""
#define METAL_ASYNC_SUBMIT_DEFAULT "true"
#else
#define NATIVE_ANTI_ALIASING_DEFAULT "\"fxaa\""
#define METAL_ASYNC_SUBMIT_DEFAULT "false"
#endif

/* Direct Camera is a desktop config.toml choice, off by default. The iPhone
shows it in Video and starts with it on (the player's request): with Smooth
Motion the view otherwise trails the sticks by up to two ticks. */
#if defined(HALO_IOS)
#define DIRECT_CAMERA_DEFAULT "true"
#define DIRECT_CAMERA_PLATFORMS _platform_all
#else
#define DIRECT_CAMERA_DEFAULT "false"
#define DIRECT_CAMERA_PLATFORMS _platform_desktop
#endif

static const struct config_setting config_settings[] =
{
	{ "display.fullscreen", _config_boolean, "false", "HALO_FULLSCREEN", _environment_value, _platform_desktop,
		"Start fullscreen with the display's shape; false starts in an Xbox 4:3\n"
		"window. Auto resolution uses native fullscreen pixels or 640x480 in a\n"
		"window. F11 switches; render_height can override the render resolution." },
	{ "display.window_scale", _config_integer, "2", "HALO_WINDOW_SCALE", _environment_value, _platform_desktop,
		"The window's size as a multiple of 640x480 (it can be resized)." },
	{ "display.screen_width", _config_integer, "0", "HALO_SCREEN_WIDTH", _environment_value, _platform_android,
		"Columns of the 480-line picture: 0 for the display's shape, 640 for the\n"
		"Xbox's 4:3." },
	{ "display.vsync", _config_boolean, "true", "HALO_NO_VSYNC", _environment_set_is_false, _platform_all,
		"Wait for the display between frames. The FPS limit applies either way." },
#if !defined(HALO_ANDROID) && !defined(HALO_MACOS)
	{ "display.frames_in_flight", _config_integer, "3", NULL, _environment_value, _platform_desktop,
		"Limit queued desktop OpenGL frames (1 to 8). Set 0 to leave pacing to the driver." },
	{ "display.shader_cache", _config_boolean, "true", NULL, _environment_value, _platform_desktop,
		"Reuse linked OpenGL programs from a driver-specific cache in the save directory." },
#endif
	/* Since 0.7 a new installation draws at the display's resolution
	with the Upres assets. The original Xbox picture stays one
	setting away: 480 lines, the original artwork and 30 frames a second.
	The simulation is 30 ticks a second either way. */
	{ "display.interpolation", _config_boolean, "true", "HALO_INTERPOLATION", _environment_value, _platform_all,
		"Smooth Motion: draw up to the FPS limit, blending between\n"
		"the game's 30 ticks a second; false keeps the original 30 frames a second." },
#if defined(HALO_MACOS)
	{ "display.stats_log", _config_boolean, "false", NULL, _environment_value, _platform_all,
		"Write frame rate, game mode, map, renderer and view dimensions to the local log once per second." },
	{ "display.frame_limit", _config_integer, NATIVE_FRAME_LIMIT_DEFAULT, NULL, _environment_value, _platform_all,
		"Native Metal render cap: 0 is uncapped, or choose 30, 60 or 120.\n"
		"Higher rates require interpolation; VSync can limit the achieved rate.\n"
		"Simulation remains 30 ticks a second." },
	{ "display.anisotropic_filtering", _config_integer, "0", NULL, _environment_value, _platform_all,
		"Texture filtering at grazing angles: 0 for Xbox filtering, or 2, 4, 8 or 16." },
	{ "display.anti_aliasing", _config_string, NATIVE_ANTI_ALIASING_DEFAULT, NULL, _environment_value, _platform_all,
		"Native Metal world smoothing: off preserves the original picture; fxaa\n"
		"smooths world edges before drawing the original HUD. Original assets\n"
		"and the game's 30 ticks a second stay unchanged. Restart to apply." },
	{ "display.render_height", _config_integer, NATIVE_RENDER_HEIGHT_DEFAULT, NULL, _environment_value, _platform_all,
		"Native Metal render height: 0 for the native drawable, or 480, 720,\n"
		"1080, 1440 or 2160 pixels. Native mode uses actual Retina pixels;\n"
		"480 is the original Xbox picture. Width follows the startup aspect.\n"
		"Accept applies between frames." },
#else
	{ "display.frame_limit", _config_integer, NATIVE_FRAME_LIMIT_DEFAULT, "HALO_FRAME_LIMIT", _environment_value, _platform_all,
		"Smooth Motion FPS limit: 0 is uncapped, or choose 30, 60 or 120.\n"
		"VSync can lower the achieved rate. Simulation remains 30 ticks a second." },
	{ "display.render_height", _config_integer, NATIVE_RENDER_HEIGHT_DEFAULT, NULL, _environment_value, _platform_all,
#if defined(HALO_ANDROID)
		"Render height: 0 fits the Android surface. Use 480, 720, 1080, 1440 or\n"
		"2160 for a fixed height. The game keeps its 480-line coordinates." },
#else
		"Render height in fullscreen or a window: 0 fits the native drawable;\n"
		"-1 is Auto (native fullscreen, Xbox 480p window); 480, 720, 1080,\n"
		"1440 or 2160 select a fixed height. 480 is the original Xbox picture.\n"
		"Applies between frames; game coordinates and the 30 Hz simulation\n"
		"stay unchanged." },
#endif
#endif
	{ "display.timer_position", _config_integer, "0", NULL, _environment_value, _platform_all,
		"PB timer position: 0 is top center, 1 bottom center, 2 bottom right." },
	{ "display.timer_scale", _config_real, "1.0", NULL, _environment_value, _platform_all,
		"PB timer size, 0.5 to 1.0. These preferences do not enable the timer." },
	{ "display.direct_camera", _config_boolean, DIRECT_CAMERA_DEFAULT, "HALO_DIRECT_CAMERA", _environment_value,
		DIRECT_CAMERA_PLATFORMS,
		"In first person, point the view where the player aims now instead of\n"
		"where the last tick left it: the view turns the frame the mouse or\n"
		"stick moves, not up to two ticks (66 ms) later." },
	{ "display.high_res_hud", _config_boolean, "true", "HALO_HIGH_RES_HUD", _environment_value, _platform_all,
		"Asset Quality: true enables Upres HUD, font glyphs and faithful menu\n"
		"title redraws; false keeps the Original artwork. Layout and gameplay\n"
		"stay the same. This legacy key preserves existing HUD preferences." },
	{ "display.detail_distance", _config_integer, "0", NULL, _environment_value, _platform_all,
		"How far away models keep their detail and their shadows, and particles\n"
		"are drawn, as a multiple of the Xbox's distances. 0 follows the\n"
		"resolution: the lines drawn for each of the Xbox's 480, up to 3, so\n"
		"480 lines is exactly the Xbox's. 1 is the Xbox's at any resolution;\n"
		"2 and 3 are fixed. Only what is drawn changes." },
	{ "display.defaults_revision", _config_integer, "1", NULL, _environment_value, _platform_all,
		"Written by the game: which display defaults this file has been offered.\n"
		"A file from 0.6 or earlier has no such line; if it never changed the\n"
		"display settings it moves once to the current defaults." },

	{ "audio.enabled", _config_boolean, "true", "HALO_NO_AUDIO", _environment_set_is_false, _platform_all,
		"Play sound." },
	{ "audio.channels", _config_string, "\"stereo\"", NULL, _environment_value, _platform_desktop,
		"Speaker layout at startup: stereo or 5.1. Auto detects surround on Linux and Windows." },
	{ "audio.volume", _config_real, "1.0", "HALO_VOLUME", _environment_value, _platform_all,
		"The volume of everything, 0.0 to 1.0." },
	{ "audio.music_volume", _config_real, "1.0", NULL, _environment_value, _platform_all,
		"Music volume, 0.0 to 1.0, in addition to the master volume." },
	{ "audio.effects_volume", _config_real, "1.0", NULL, _environment_value, _platform_all,
		"Sound effects and multiplayer announcer volume, 0.0 to 1.0." },
	{ "audio.dialogue_volume", _config_real, "1.0", NULL, _environment_value, _platform_all,
		"Unit and scripted dialogue volume, 0.0 to 1.0." },
	{ "audio.stereo_doppler", _config_boolean, "false", NULL, _environment_value, _platform_all,
		"Also shift positioned stereo sounds when Xbox spatial audio is enabled." },
	{ "audio.xbox_spatial", _config_boolean, "false", NULL, _environment_value, _platform_all,
		"Enable Xbox spatial audio processing." },
	{ "audio.reverb", _config_boolean, "false", "HALO_REVERB", _environment_value, _platform_all,
		"Reverberate the world's sounds as the place the player is in does (the\n"
		"maps' sound environments). The Xbox ran such a reverb; this one is\n"
		"modelled, not measured against it, so false, the default, keeps the\n"
		"sounds dry as before." },
	{ "audio.muffling", _config_boolean, "false", "HALO_MUFFLING", _environment_value, _platform_all,
		"Dull a sound that is behind a wall as well as making it quieter.\n"
		"false, the default, only makes it quieter, as before." },
	{ "audio.buffer_frames", _config_integer, "512", NULL, _environment_value, _platform_desktop,
		"Desktop playback buffer in sample frames (64 to 8192)." },
	{ "audio.resampler", _config_string, "\"sinc\"", "HALO_AUDIO_RESAMPLER", _environment_value, _platform_all,
		"How sounds are converted to the output's sample rate: \"sinc\" (the\n"
		"default) for band-limited interpolation, or \"linear\" for the\n"
		"earlier, brighter conversion. Choose \"xbox\" for the measured console filter." },
	{ "audio.timer_volume", _config_real, "1.0", NULL, _environment_value, _platform_all,
		"Optional Performance Build timer recordings volume, 0.0 to 1.0." },
	{ "audio.timer_countdown", _config_boolean, "true", NULL, _environment_value, _platform_all,
		"Play countdown announcements when the host enables PB Timer Sounds." },
	{ "audio.timer_beeps", _config_boolean, "true", NULL, _environment_value, _platform_all,
		"Play countdown beeps when the host enables PB Timer Sounds." },
	{ "audio.timer_minutes", _config_boolean, "true", NULL, _environment_value, _platform_all,
		"Announce elapsed minutes when the host enables PB Timer Sounds." },
	{ "audio.timer_items", _config_boolean, "false", NULL, _environment_value, _platform_all,
		"Announce scheduled rockets and powerups on supported maps when the\n"
		"host enables PB Timer Sounds. Off preserves the existing timer audio." },
	{ "audio.menu_music", _config_boolean, "true", NULL, _environment_value, _platform_all,
		"Play the main menu title music. False keeps menu effects and gameplay\n"
		"audio enabled. In-game audio settings apply immediately when accepted." },

	{ "input.mouse_sensitivity", _config_real, "1.0", "HALO_MOUSE_SENSITIVITY", _environment_value, _platform_desktop,
		"How far the view turns for the mouse's movement." },
	{ "input.invert_mouse", _config_boolean, "false", "HALO_MOUSE_INVERT", _environment_set_is_true, _platform_desktop,
		"Moving the mouse forward looks down." },
	{ "input.mouse_aim_assist", _config_boolean, "false", "HALO_MOUSE_AIM_ASSIST", _environment_value, _platform_desktop,
		"Magnetism while aiming with the mouse, as with a controller: the view\n"
		"slowed and dragged along by a target. The last of the mouse and the\n"
		"controller look axes to move decides. The bullets' autoaim (bent toward the\n"
		"target) stays either way." },
#if defined(__linux__) && !defined(HALO_ANDROID) && !defined(HALO_MACOS)
	{ "input.playstation_kernel_driver", _config_boolean, "false", NULL, _environment_value, _platform_desktop,
		"Use available Linux kernel PlayStation controller drivers at startup." },
#endif
	{ "input.left_stick_deadzone", _config_integer, "9000", NULL, _environment_value, _platform_all,
		"Left-stick axial dead zone, 0 to 16000 in the signed stick range.\n"
		"9000 preserves the original Xbox filter; in-game Controller settings\n"
		"offer Xbox and lower/higher presets. Applies to every local controller." },
	{ "input.right_stick_deadzone", _config_integer, "9000", NULL, _environment_value, _platform_all,
		"Right-stick axial dead zone, 0 to 16000 in the signed stick range.\n"
		"9000 preserves the original Xbox filter. These are local preferences,\n"
		"independent of player profiles and host-selected game rules." },
	{ "input.look_acceleration", _config_boolean, "true", NULL, _environment_value, _platform_all,
		"Keep the original map-authored held-stick horizontal turning boost.\n"
		"Controller settings call this Xbox; Off removes only this timed boost.\n"
		"Sensitivity, pitch response and direct mouse aiming stay separate." },
	{ "input.look_sensitivity_horizontal", _config_integer, "0", NULL, _environment_value, _platform_all,
		"Controller turning speed, 1 to 10 on the original Look Sensitivity\n"
		"scale (80 to 260 degrees a second); 0 uses each player profile's own\n"
		"Look Sensitivity, as on the Xbox. Applies to every local controller." },
	{ "input.look_sensitivity_vertical", _config_integer, "0", NULL, _environment_value, _platform_all,
		"Controller up and down looking speed, 1 to 10 on the original scale\n"
		"(40 to 130 degrees a second); 0 uses the player profile's own." },
	/* Bindings are config-only: they do not need application environment variables. */
#if defined(HALO_MACOS) && !defined(HALO_IOS)
#define BINDING(name, mac, other, comment) { "bindings." #name, _config_string, "\"" mac "\"", NULL, _environment_value, _platform_all, comment },
#else
#define BINDING(name, mac, other, comment) { "bindings." #name, _config_string, "\"" other "\"", NULL, _environment_value, _platform_all, comment },
#endif
#include "input_bindings.def"
#undef BINDING

	{ "game.console_log", _config_string, "\"important\"", NULL, _environment_value, _platform_all,
		"What the game's console shows on screen of what it logs: \"important\"\n"
		"(bans, players dropped for cheating, what refuses a command, and the\n"
		"asserts that stop the game), \"all\" (every line, the game's own\n"
		"chatter too), or \"none\" (the asserts that stop the game only). What\n"
		"a command prints shows whatever this is, and debug.txt has every line." },

	{ "game.language", _config_string, "\"\"", "HALO_LANGUAGE", _environment_value, _platform_all,
		"The language the game asks the Xbox for: \"ja\", \"de\", \"fr\", \"es\" or \"it\";\n"
		"empty for English. The game data decides what is translated." },
	{ "game.show_default_game_types", _config_boolean, "false", NULL, _environment_value, _platform_all,
		"Show the original built-in game types in game-type menus. Custom game\n"
		"types and locked Pro presets remain visible when this is false." },

	{ "maps.show_og", _config_boolean, "true", NULL, _environment_value, _platform_all,
		"Show original Xbox maps in the host map-selection menu. Keep at least\n"
		"one set enabled; an empty selection falls back to original maps.\n"
		"Map visibility does not prevent joining a host using a hidden map." },
	{ "maps.show_community", _config_boolean, "true", NULL, _environment_value, _platform_all,
		"Show installed community maps in the host map-selection menu.\n"
		"Includes alternate and refined imports; their caches remain available\n"
		"for joining games and automatic map downloads when this is false." },

	{ "maps.show_digsite", _config_boolean, "true", NULL, _environment_value, _platform_all,
		"Show installed Digsite MP maps in multiplayer and Forge map lists.\n"
		"Hidden maps remain available when joining a game." },

	{ "paths.data", _config_string, "\"\"", "HALO_DATA_ROOT", _environment_value, _platform_desktop,
		"The folder holding the game data's maps folder; empty looks in the\n"
		"working directory and its assets folder. Windows paths are easiest in\n"
		"single quotes: 'C:\\Games\\Halo'." },
	{ "paths.saves", _config_string, "\"\"", "HALO_SAVE_ROOT", _environment_value, _platform_desktop,
		"Where saved games and profiles go; empty for the usual place\n"
		"(~/.local/share/halo-og, or %APPDATA%\\Halo OG on Windows).\n"
		"Legacy default saves are copied without replacing existing files;\n"
		"if migration fails, the game reports it and keeps the legacy folder." },

	{ "network.address", _config_string, "\"\"", "HALO_NET_ADDRESS", _environment_value, _platform_all,
		"This machine's IPv4 address for system link, for a machine on several\n"
		"networks; empty chooses one." },
	{ "network.broadcast", _config_string, "\"\"", "HALO_NET_BROADCAST", _environment_value, _platform_all,
		"Comma-separated IPv4 addresses system link sends its announcements to\n"
		"instead of the local network's broadcast address (for VPNs); empty for\n"
		"the local network." },
	{ "network.online", _config_boolean, "true", "HALO_NET_ONLINE", _environment_value, _platform_all,
		"Internet play: hosting makes an invite link (logged, and put on the\n"
		"clipboard) that lets whoever has it join over the internet; opening a\n"
		"link (or copying one before switching to the game) joins. Only people\n"
		"with the invite can join. Off keeps system link to the local network." },
	{ "network.join_in_progress", _config_boolean, "true", NULL, _environment_value, _platform_all,
		"Allow new players to join a hosted match after it starts. False closes\n"
		"only running matches; players may still join the pregame lobby." },
	{ "network.experimental_powerup_sync", _config_boolean, "false", NULL, _environment_value, _platform_all,
		"Experimental camo/overshield replication repair. Enable on the host\n"
		"and test clients, then restart. False retains the previous receive\n"
		"behavior and resting-object refresh order; see\n"
		"docs/experimental-powerup-sync.md for testing and rollback." },
	{ "network.join_from_clipboard", _config_boolean, "true", "HALO_NET_JOIN_FROM_CLIPBOARD", _environment_value,
		_platform_all,
		"Join the game of an invite link found on the clipboard when the game\n"
		"comes to the front. The iPhone never reads or writes the clipboard." },
	{ "network.tunnel_port", _config_integer, "0", "HALO_NET_TUNNEL_PORT", _environment_value, _platform_all,
		"The UDP port internet play uses; 0 picks one. A fixed one can be\n"
		"forwarded on the router, for networks whose NAT stops connections." },
	{ "network.allow_upnp", _config_boolean, "true", "HALO_NET_ALLOW_UPNP", _environment_value, _platform_all,
		"Let internet play ask the router (UPnP) to forward its port, for\n"
		"networks whose NAT stops connections: when a player joins this\n"
		"machine's game, and when joining a game takes too long. False never\n"
		"asks." },
	{ "network.directory_url", _config_string, "\"https://games.oghalo.com\"", NULL,
		_environment_value, _platform_desktop,
		"Public System Link directory. HTTPS only; empty disables directory\n"
		"discovery and advertising. A different compatible service may be used.\n"
		"Restart after changing the URL. LAN and private invites stay available." },
	{ "network.public_games", _config_boolean, "true", NULL, _environment_value, _platform_desktop,
		"Advertise hosted System Link games in the public directory. False\n"
		"keeps hosting private to the LAN and people with your invite; you can\n"
		"still browse public games. network.online=false disables Internet play." },
	{ "network.signalling_brokers", _config_string,
		"\"broker.emqx.io:1883,broker.hivemq.com:1883,test.mosquitto.org:1883\"",
		"HALO_NET_BROKERS", _environment_value, _platform_all,
		"Public MQTT brokers through which the machines of an invite find each\n"
		"other (its messages are encrypted); comma-separated host:port." },
	{ "network.stun_servers", _config_string, "\"stun.l.google.com:19302,stun.cloudflare.com:3478\"",
		"HALO_NET_STUN", _environment_value, _platform_all,
		"Public STUN servers that tell this machine its internet address;\n"
		"comma-separated host:port." },
	{ "discord.application_id", _config_string, "\"1556496882329460736\"", "HALO_DISCORD_APPLICATION",
		_environment_value, _platform_desktop,
		"The Discord application for game activity and internet play invites\n"
		"while the Discord desktop client runs, including offline play.\n"
		"Its registered name is the game title Discord shows; empty disables Discord." },

	{ "update.auto", _config_boolean, "true", "HALO_UPDATE_AUTO", _environment_value, _platform_all,
		"Look for a new version when the game starts, and offer to update to it;\n"
		"false never looks (the game's \"Do not ask again\" writes false here)." },

#if !defined(HALO_MACOS) && !defined(HALO_ANDROID)
	{ "community_maps.auto_download", _config_boolean, "true", NULL, _environment_value, _platform_desktop,
		"Download verified community maps from dl.oghalo.com in the background\n"
		"after original NTSC Xbox data is available (about 4.5 GB for all maps).\n"
		"Restart after downloads complete to refresh the map list; false disables\n"
		"network downloads while preserving already downloaded maps." },
#endif

	/* Preserve existing settings for players sharing saves with older builds. */
#if !defined(HALO_MACOS)
	{ "timer_audio.auto_download", _config_boolean, "true", NULL, _environment_value, _platform_all,
		"Legacy setting. Timer recordings are included and no download is needed." },
#endif

	{ "debug.log_addresses", _config_boolean, "false", NULL, _environment_value, _platform_all,
		"Include full public IP addresses in network logs for private debugging. "
		"By default public addresses appear as tags unique to this run." },
	{ "debug.network_test", _config_string, "\"\"", "HALO_NETWORK_TEST", _environment_value, _platform_all,
		"Automated system link sessions for testing (port/linux/game/network_test.c):\n"
		"\"host:<map>\" hosts a game on that map, \"join\" joins the first game found;\n"
		"empty for none." },
	{ "debug.network_test_start", _config_real, "15.0", "HALO_NETWORK_TEST_START", _environment_value, _platform_all,
		"Seconds after hosting that an automated test game starts." },
	{ "debug.network_test_team", _config_integer, "-1", NULL, _environment_value, _platform_all,
		"Automated network test team: 0 Red, 1 Blue, -1 keeps the existing host\n"
		"team and puts joining players opposite another machine's team." },
	{ "debug.network_test_team_view", _config_boolean, "false", NULL, _environment_value, _platform_all,
		"Enable the host's Team View prototype in an automated team-game test.\n"
		"Uses the ordinary saved variant option; replication stays unchanged." },
	{ "debug.network_test_layout", _config_integer, "0", NULL, _environment_value, _platform_all,
		"The saved Forge layout, 1 to 6, an automated test host plays its map\n"
		"with, as picked in the map list; 0 the map as it is." },
	{ "debug.network_test_kill", _config_real, "0.0", "HALO_NETWORK_TEST_KILL", _environment_value, _platform_all,
		"Every this many seconds an automated test host kills its last player; 0 never." },
	{ "debug.network_test_score", _config_integer, "0", "HALO_NETWORK_TEST_SCORE", _environment_value, _platform_all,
		"The score an automated test host's game type plays to (a short game, to\n"
		"test the next); 0 the game type's own." },
	{ "debug.network_test_shoot", _config_real, "0.0", "HALO_NETWORK_TEST_SHOOT", _environment_value, _platform_all,
		"Every this many seconds each automated test player hits the next with\n"
		"their weapon, within its reach (the host brings far players near the\n"
		"first a second before); 0 never." },
	{ "debug.network_test_vehicle", _config_real, "0.0", "HALO_NETWORK_TEST_VEHICLE", _environment_value, _platform_all,
		"This many seconds into an automated test game the host seats its last\n"
		"player as a vehicle's driver (and out 15 seconds on); 0 never." },
	{ "debug.network_test_pickup", _config_real, "0.0", "HALO_NETWORK_TEST_PICKUP", _environment_value, _platform_all,
		"This many seconds into an automated test game the host stands its last\n"
		"player on a weapon, which a joining player then picks up; 0 never." },
	{ "debug.network_test_pickup_weapon", _config_string, "\"\"", "HALO_NETWORK_TEST_PICKUP_WEAPON", _environment_value,
		_platform_all,
		"The weapon network_test_pickup stands the player on: the first whose tag\n"
		"name has this in it (\"sniper\", say); empty any. In a solo host test,\n"
		"\"overshield\" moves the map's overshield into reach instead." },
	{ "debug.telnet_console", _config_boolean, "false", "HALO_TELNET_CONSOLE", _environment_set_is_true, _platform_all,
		"Listen on 127.0.0.1 (port telnet_console_port) for a script console that\n"
		"runs what it is sent as the game's console does, with no password; false\n"
		"none." },
	{ "debug.telnet_console_port", _config_integer, "2323", NULL, _environment_value,
		_platform_all,
		"The port of the script console (telnet_console); the Xbox's was 23, which\n"
		"only the administrator can listen on." },
	{ "debug.network_latency", _config_real, "0.0", "HALO_NETWORK_LATENCY", _environment_value, _platform_all,
		"Milliseconds everything received is held back (a round trip between two\n"
		"machines of twice it), to test the netcode as over the internet; 0 none." },
	{ "debug.network_loss", _config_real, "0.0", "HALO_NETWORK_LOSS", _environment_value, _platform_all,
		"Percent of datagrams received that are dropped, for the same; 0 none." },
	{ "debug.ui_layout_check", _config_boolean, "false", NULL, _environment_value, _platform_all,
		"Log each menu text that does not fit its box, once, with the box and\n"
		"the size the text needs, and each pair of rows in a list whose boxes\n"
		"overlap (tools/menu_layout_check.py)." },
	{ "debug.pause_layout", _config_integer, "0", NULL, _environment_value, _platform_all,
		"Show the multiplayer Pause menus as split screen does, with one\n"
		"controller: 2 for two players' half screen, 4 for a quarter screen\n"
		"(tools/menu_layout_check.py); 0 follows the players." },
	{ "debug.test_input", _config_string, "\"\"", "HALO_TEST_INPUT", _environment_value, _platform_all,
		"\"bot:<seed>\" plays controller 1 with a scripted pattern (automated\n"
		"network tests); \"look:<seed>\" stands still, only turning and looking\n"
		"up and down; \"press:<seconds>=<button>,...\" presses each button (up,\n"
		"down, left, right, start, back, a, b, x, y) that many seconds after the\n"
		"game started; empty for none." },
	{ "debug.update_answer", _config_string, "\"\"", "HALO_UPDATE_ANSWER", _environment_value, _platform_desktop,
		"The answer to the new version question, for automated tests: \"yes\",\n"
		"\"no\" or \"never\" (do not ask again, confirmed); empty asks." },
	{ "debug.exit_after", _config_real, "0.0", "HALO_EXIT_AFTER", _environment_value, _platform_all,
		"Quit this many seconds after the window opens or headless event processing begins. Zero disables the timer." },
	{ "debug.hidden_window", _config_boolean, "false", "HALO_HIDDEN_WINDOW", _environment_set_is_true, _platform_desktop,
		"Keep the window hidden (and never fullscreen)." },
	{ "debug.null_renderer", _config_boolean, "false", "HALO_NULL_RENDERER", _environment_set_is_true, _platform_all,
		"Run without a window, drawing nothing." },
	{ "debug.gl_debug", _config_boolean, "false", "HALO_GL_DEBUG", _environment_set_is_true, _platform_all,
		"Report OpenGL errors in the log." },
	{ "debug.gpu_stats", _config_boolean, "false", "HALO_GPU_STATS", _environment_set_is_true, _platform_all,
		"Log the renderer's draw counts once a second." },
	{ "debug.metal_gpu_vertex_decode", _config_boolean, "true", NULL, _environment_value, _platform_all,
		"Decode native Metal vertex input on the GPU. Restart after\n"
		"changing; false retains the CPU comparison path." },
	{ "debug.metal_geometry_cache", _config_boolean, "true", NULL, _environment_value, _platform_all,
		"Reuse byte-verified native Metal geometry. Restart after changing." },
	{ "debug.metal_cache_bindings", _config_boolean, "true", NULL, _environment_value, _platform_all,
		"Reuse unchanged native Metal encoder bindings. Restart after changing." },
	{ "debug.metal_texture_cache", _config_boolean, "true", NULL, _environment_value, _platform_all,
		"Cache native Metal texture lookup and immutable layouts. Restart after changing." },
	{ "debug.metal_uniform_cache", _config_boolean, "true", NULL, _environment_value, _platform_all,
		"Share byte-identical native Metal shader constants within each packet. Restart after changing." },
	{ "debug.metal_async_submit", _config_boolean, METAL_ASYNC_SUBMIT_DEFAULT, NULL, _environment_value, _platform_all,
		"Overlap native Metal submission with GPU execution when interpolation\n"
		"is enabled. Bounded to two pending presentations; restart after changing." },
	{ "debug.gpu_trace_frame", _config_integer, "-1", "HALO_GPU_TRACE", _environment_value, _platform_all,
		"Log every draw of this frame; -1 none." },
	{ "debug.gpu_trace_constants", _config_boolean, "false", "HALO_GPU_TRACE_CONSTANTS", _environment_set_is_true, _platform_all,
		"With gpu_trace_frame, also the vertex shader constants." },
	{ "debug.gpu_skip_vertex_shaders", _config_string, "\"\"", "HALO_GPU_SKIP_VS", _environment_value, _platform_all,
		"Comma-separated ids of vertex shaders not to draw with." },
	{ "debug.gpu_dump_shaders", _config_string, "\"\"", "HALO_GPU_DUMP_SHADERS", _environment_value, _platform_all,
		"A folder to write the generated GLSL to; empty none." },
	{ "debug.gpu_debug_expression", _config_string, "\"\"", "HALO_GPU_DEBUG_EXPR", _environment_value, _platform_all,
		"A GLSL expression every pixel shader shows instead of its result." },
	{ "debug.gpu_debug_texture0", _config_boolean, "false", "HALO_GPU_DEBUG_T0", _environment_set_is_true, _platform_all,
		"Pixel shaders show their first texture." },
	{ "debug.gpu_debug_flat", _config_boolean, "false", "HALO_GPU_DEBUG_FLAT", _environment_set_is_true, _platform_all,
		"Pixel shaders show their vertex colour." },
	{ "debug.screenshot_directory", _config_string, "\"\"", "HALO_SCREENSHOT_DIR", _environment_value, _platform_all,
		"A folder to save frames to (with screenshot_every); empty none." },
	{ "debug.screenshot_every", _config_integer, "0", "HALO_SCREENSHOT_EVERY", _environment_value, _platform_all,
		"Save every this many frames to screenshot_directory; 0 none." },
	{ "debug.texture_dump_directory", _config_string, "\"\"", "HALO_TEXTURE_DUMP", _environment_value, _platform_all,
		"A folder to write every texture to as it is uploaded; empty none." },
	{ "debug.texture_log", _config_boolean, "false", "HALO_TEXTURE_LOG", _environment_set_is_true, _platform_all,
		"Log texture uploads." },
	{ "debug.texture_no_cache", _config_boolean, "false", "HALO_TEXTURE_NO_CACHE", _environment_set_is_true, _platform_all,
		"Upload textures again every time they are used." },
	{ "debug.sample_seconds", _config_real, "0.0", "HALO_SAMPLE", _environment_value, _platform_android,
		"Log where every game thread is this often, in seconds (read by the\n"
		"app, port/android/host/host_debug.c); 0 never." },
};

#define NUMBER_OF_CONFIG_SETTINGS (sizeof(config_settings) / sizeof(config_settings[0]))

#if defined(HALO_MACOS) && !defined(HALO_IOS)
#define CONFIG_PLATFORM _platform_desktop
#elif defined(HALO_ANDROID)
#define CONFIG_PLATFORM _platform_android
#else
#define CONFIG_PLATFORM _platform_desktop
#endif

struct config_value
{
	int boolean;
	long integer;
	double real;
	char *string;
};

static struct config_value config_values[NUMBER_OF_CONFIG_SETTINGS];
static int config_loaded = 0;
/* Published after loading or saving settings. Renderers adopt it at frame boundaries. */
static int pending_asset_quality = -1;
static unsigned int world_texture_anisotropy;

static void config_publish_anisotropy(long level)
{
	unsigned int samples = level == 2 || level == 4 || level == 8 || level == 16 ? (unsigned int)level : 1;
	__atomic_store_n(&world_texture_anisotropy, samples, __ATOMIC_RELAXED);
}

unsigned int config_world_texture_anisotropy(void)
{
	return __atomic_load_n(&world_texture_anisotropy, __ATOMIC_RELAXED);
}
static pthread_mutex_t config_lock = PTHREAD_MUTEX_INITIALIZER;

/* ---------- the file */

static void config_path(char *path, size_t size)
{
#ifdef HALO_MACOS
	/* Apple app bundles are read-only on iOS. Keep settings with the saves
	in the writable Application Support directory selected by the host. */
	const char *root = getenv("HALO_SAVE_ROOT");

	snprintf(path, size, "%s/config.toml", root && *root ? root : ".");
#elif defined(HALO_ANDROID)
	/* the data folder, which the app names (port/android/host/host_main.c) */
	const char *root = getenv("HALO_DATA_ROOT");

	snprintf(path, size, "%s/config.toml", root && *root ? root : ".");
#else
	/* the executable's folder, with its separator */
	const char *base = SDL_GetBasePath();

	snprintf(path, size, "%sconfig.toml", base ? base : "");
#endif
}

/* the whole file, NUL terminated, or NULL; free() it */
static char *config_read_file(const char *path, size_t *size)
{
#ifdef HALO_ANDROID
	FILE *file = fopen(path, "rb");
	char *text = NULL;
	long length;

	if (!file)
		return NULL;
	if (fseek(file, 0, SEEK_END) == 0 && (length = ftell(file)) >= 0 && fseek(file, 0, SEEK_SET) == 0)
	{
		text = malloc((size_t)length + 1);
		if (text && fread(text, 1, (size_t)length, file) == (size_t)length)
		{
			text[length] = 0;
			*size = (size_t)length;
		}
		else
		{
			free(text);
			text = NULL;
		}
	}
	fclose(file);
	return text;
#else
	/* SDL's, for UTF-8 paths on Windows */
	void *data = SDL_LoadFile(path, size);
	char *text;

	if (!data)
		return NULL;
	text = malloc(*size + 1);
	if (text)
	{
		memcpy(text, data, *size);
		text[*size] = 0;
	}
	SDL_free(data);
	return text;
#endif
}

static int config_write_file(const char *path, const char *text)
{
#ifdef HALO_ANDROID
	FILE *file = fopen(path, "wb");
	int written;

	if (!file)
		return 0;
	written = fwrite(text, 1, strlen(text), file) == strlen(text);
	return fclose(file) == 0 && written;
#else
	return SDL_SaveFile(path, text, strlen(text));
#endif
}

struct config_text
{
	char *buffer;
	size_t length, capacity;
};

static void config_append(struct config_text *text, const char *string)
{
	size_t length = strlen(string);

	if (text->length + length + 1 > text->capacity)
	{
		size_t capacity = (text->capacity ? text->capacity : 4096) * 2 + length;
		char *buffer = realloc(text->buffer, capacity);

		if (!buffer)
			return;
		text->buffer = buffer;
		text->capacity = capacity;
	}
	memcpy(text->buffer + text->length, string, length + 1);
	text->length += length;
}

/* the first length characters of text, as a string of their own */
static char *config_copy(const char *text, size_t length)
{
	char *copy = malloc(length + 1);

	if (copy)
	{
		memcpy(copy, text, length);
		copy[length] = 0;
	}
	return copy;
}

/* one setting as the file holds it: its comment, and its key at the
default */
static void config_append_setting(struct config_text *text, const struct config_setting *setting)
{
	const char *dot = strchr(setting->name, '.');
	const char *line;
	char buffer[256];

	config_append(text, "\n");
	for (line = setting->comment; *line;)
	{
		size_t length = strcspn(line, "\n");

		snprintf(buffer, sizeof(buffer), "# %.*s\n", (int)length, line);
		config_append(text, buffer);
		line += length;
		if (*line)
			line++;
	}
#ifndef HALO_ANDROID
	/* (Android apps have no environment to set) */
	if (setting->environment)
	{
		switch (setting->environment_style)
		{
		case _environment_value:
			snprintf(buffer, sizeof(buffer), "# (for one run: %s=<value>)\n", setting->environment);
			break;
		case _environment_set_is_true:
			snprintf(buffer, sizeof(buffer), "# (for one run: %s=1 makes it true)\n", setting->environment);
			break;
		case _environment_set_is_false:
			snprintf(buffer, sizeof(buffer), "# (for one run: %s=1 makes it false)\n", setting->environment);
			break;
		}
		config_append(text, buffer);
	}
#endif
	snprintf(buffer, sizeof(buffer), "%s = %s\n", dot + 1, setting->default_value);
	config_append(text, buffer);
}

/* the file with every setting of this build at its default */
static char *config_default_text(void)
{
	struct config_text text = { NULL, 0, 0 };
	char section[32] = "";
	size_t index;

#ifdef HALO_ANDROID
	config_append(&text,
		"# Halo settings\n"
		"#\n"
		"# The game writes this file with the defaults when it is missing: delete\n"
		"# it to go back to them.\n");
#else
	config_append(&text,
		"# Halo settings\n"
		"#\n"
		"# The game writes this file with the defaults when it is missing: delete\n"
		"# it to go back to them. Each setting can also be set for one run with\n"
		"# the environment variable named with it, which wins over this file.\n");
#endif
	for (index = 0; index < NUMBER_OF_CONFIG_SETTINGS; index++)
	{
		const struct config_setting *setting = &config_settings[index];
		const char *dot = strchr(setting->name, '.');
		char buffer[64];

		if (!(setting->platforms & CONFIG_PLATFORM) || !dot)
			continue;
		if (strncmp(section, setting->name, (size_t)(dot - setting->name)) ||
			section[dot - setting->name] != 0)
		{
			snprintf(section, sizeof(section), "%.*s", (int)(dot - setting->name), setting->name);
			snprintf(buffer, sizeof(buffer), "\n[%s]\n", section);
			config_append(&text, buffer);
		}
		config_append_setting(&text, setting);
	}
	return text.buffer;
}

/* the settings of this build that text (the file, parsed as table) lacks,
added to it in their sections, keeping the rest as it is: a newer version's
settings appear in an older file. Returns the new text, or NULL if nothing
was missing */
static char *config_add_missing(const char *text, toml_datum_t table)
{
	char *result = NULL;
	size_t index;

	for (index = 0; index < NUMBER_OF_CONFIG_SETTINGS; index++)
	{
		const struct config_setting *setting = &config_settings[index];
		const char *dot = strchr(setting->name, '.');
		const char *current = result ? result : text;
		struct config_text block = { NULL, 0, 0 };
		struct config_text updated = { NULL, 0, 0 };
		char header[40];
		const char *line;
		const char *insert = NULL;

		if (!(setting->platforms & CONFIG_PLATFORM) || !dot || toml_seek(table, setting->name).type != TOML_UNKNOWN)
			continue;
		snprintf(header, sizeof(header), "[%.*s]", (int)(dot - setting->name), setting->name);
		/* the end of the section's last line that is not blank */
		for (line = current; *line; )
		{
			const char *start = line;
			size_t length = strcspn(line, "\n");

			while (*start == ' ' || *start == '\t')
				start++;
			if (insert && *start == '[')
				break;
			if (!insert && !strncmp(start, header, strlen(header)))
				insert = line + length;
			else if (insert && start < line + length && *start != '\r')
				insert = line + length;
			line += length;
			if (*line)
				line++;
		}
		if (insert)
		{
			if (*insert)
				insert++;
			config_append_setting(&block, setting);
		}
		else
		{
			/* no such section: a new one at the end */
			insert = current + strlen(current);
			config_append(&block, current[0] && insert[-1] != '\n' ? "\n\n" : "\n");
			config_append(&block, header);
			config_append(&block, "\n");
			config_append_setting(&block, setting);
		}
		if (!block.buffer)
			continue;
		{
			char *before = config_copy(current, (size_t)(insert - current));

			if (before)
				config_append(&updated, before);
			free(before);
		}
		if (insert > current && insert[-1] != '\n')
			config_append(&updated, "\n");
		config_append(&updated, block.buffer);
		config_append(&updated, insert);
		free(block.buffer);
		if (updated.buffer)
		{
			free(result);
			result = updated.buffer;
			platform_log("settings: added %s (new in this version) at its default", setting->name);
		}
	}
	return result;
}

/* ---------- values */

static char *config_offer_display_defaults(const char *text, size_t size, toml_datum_t table);

static int config_text_is_false(const char *text)
{
	char lower[8];
	size_t index;

	for (index = 0; index + 1 < sizeof(lower) && text[index]; index++)
		lower[index] = (char)tolower((unsigned char)text[index]);
	lower[index] = 0;
	return !strcmp(lower, "0") || !strcmp(lower, "false") || !strcmp(lower, "no") || !strcmp(lower, "off");
}

/* whether a variable that only has to be set (_environment_set_is_true or
_environment_set_is_false) is: empty, "0", "false", "no" or "off" is not */
static int config_environment_set(const char *text)
{
	return text[0] && !config_text_is_false(text);
}

static void config_set_from_text(struct config_value *value, enum config_type type, const char *text)
{
	switch (type)
	{
	case _config_boolean:
		value->boolean = !config_text_is_false(text);
		break;
	case _config_integer:
		value->integer = strtol(text, NULL, 10);
		break;
	case _config_real:
		value->real = strtod(text, NULL);
		break;
	case _config_string:
		free(value->string);
		value->string = strdup(text);
		break;
	}
}

/* the value in the file, if it is there and of the setting's type */
static void config_set_from_file(struct config_value *value, const struct config_setting *setting,
	toml_datum_t table)
{
	toml_datum_t datum = toml_seek(table, setting->name);
	int wrong_type = 0;

	if (datum.type == TOML_UNKNOWN)
		return;
	switch (setting->type)
	{
	case _config_boolean:
		if (datum.type == TOML_BOOLEAN)
			value->boolean = datum.u.boolean;
		else
			wrong_type = 1;
		break;
	case _config_integer:
		if (datum.type == TOML_INT64)
			value->integer = (long)datum.u.int64;
		else
			wrong_type = 1;
		break;
	case _config_real:
		if (datum.type == TOML_FP64)
			value->real = datum.u.fp64;
		else if (datum.type == TOML_INT64)
			value->real = (double)datum.u.int64;
		else
			wrong_type = 1;
		break;
	case _config_string:
		if (datum.type == TOML_STRING)
		{
			free(value->string);
			/* Older generated files saved the bundled Halo CE application.
			Use Halo OG's current application without rewriting the file or
			changing custom/disabled choices. Environment overrides apply later. */
			if (!strcmp(setting->name, "discord.application_id") &&
				!strcmp(datum.u.s, "1553978809840050229"))
			{
				value->string = config_copy(setting->default_value + 1,
					strlen(setting->default_value) - 2);
				platform_log("settings: using Halo OG's Discord application for the previous bundled ID");
			}
			else
				value->string = strdup(datum.u.s);
		}
		else
		{
			wrong_type = 1;
		}
		break;
	}
	if (wrong_type)
	{
		static const char *const expected[] = { "true or false", "a whole number", "a number", "a quoted string" };

		platform_log("config.toml line %d: %s should be %s; using %s", datum.lineno, setting->name,
			expected[setting->type], setting->default_value);
	}
}

static long config_setting_index(const char *name)
{
	size_t index;

	for (index = 0; index < NUMBER_OF_CONFIG_SETTINGS; index++)
	{
		if (!strcmp(config_settings[index].name, name))
			return (long)index;
	}
	return -1;
}

/* a key in the file that is no setting, likely misspelt or in the wrong
section: said in the log, with the section of a setting of that name */
static void config_report_unknown_key(int line, const char *name)
{
	const char *key = strrchr(name, '.');
	const char *found = NULL;
	size_t index, count = 0;

	key = key ? key + 1 : name;
	for (index = 0; index < NUMBER_OF_CONFIG_SETTINGS; index++)
	{
		const char *dot = strchr(config_settings[index].name, '.');

		if (dot && !strcmp(dot + 1, key))
		{
			found = config_settings[index].name;
			count++;
		}
	}
	/* (only a name one setting has: the section is then sure) */
	if (count == 1)
	{
		platform_log("config.toml line %d: unknown setting %s, ignored (%s goes under [%.*s])", line, name, key,
			(int)(strchr(found, '.') - found), found);
	}
	else
	{
		platform_log("config.toml line %d: unknown setting %s, ignored", line, name);
	}
}

/* keys in the file that are no setting, likely misspelt */
static void config_report_unknown_keys(toml_datum_t table)
{
	int section_index;

	for (section_index = 0; section_index < table.u.tab.size; section_index++)
	{
		toml_datum_t section = table.u.tab.value[section_index];
		int key_index;

		if (section.type != TOML_TABLE)
		{
			config_report_unknown_key(section.lineno, table.u.tab.key[section_index]);
			continue;
		}
		for (key_index = 0; key_index < section.u.tab.size; key_index++)
		{
			char name[128];

			snprintf(name, sizeof(name), "%s.%s", table.u.tab.key[section_index], section.u.tab.key[key_index]);
#if defined(HALO_MACOS) && !defined(HALO_IOS)
			if (!strcmp(name, "display.renderer"))
			{
				toml_datum_t renderer = section.u.tab.value[key_index];
				if (renderer.type == TOML_STRING && !strcmp(renderer.u.s, "angle"))
					platform_log("config.toml: using native Metal for legacy display.renderer = \"angle\"");
				continue;
			}
#endif
			/* Older installations saved this retired preference. Navigation is
			always fast now; accept the legacy key without exposing a setting. */
			if (config_setting_index(name) < 0 && strcmp(name, "input.fast_menu_repeat"))
				config_report_unknown_key(section.u.tab.value[key_index].lineno, name);
		}
	}
}

#if !defined(HALO_ANDROID) && !defined(HALO_MACOS)
static void config_report_unread(const char *path)
{
	char other[1100];
#ifndef _WIN32
	struct stat active, candidate;
	char folder[1024];
	if (getcwd(folder, sizeof(folder)) && stat("config.toml", &candidate) == 0 &&
		S_ISREG(candidate.st_mode) && (stat(path, &active) != 0 ||
		active.st_dev != candidate.st_dev || active.st_ino != candidate.st_ino))
		platform_log("settings: %s/config.toml is ignored. Edit %s", folder, path);
#endif
	snprintf(other, sizeof(other), "%s.txt", path);
	SDL_PathInfo info;
	if (SDL_GetPathInfo(other, &info) && info.type == SDL_PATHTYPE_FILE)
		platform_log("settings: %s has an extra .txt extension. The game reads %s", other, path);
}
#endif

static int config_skip_invalid_line(char *text, const char *message)
{
	const char *location = strstr(message, "(line ");
	char *line = text;
	int number;
	if (!location || sscanf(location, "(line %d)", &number) != 1 || number < 1)
		return 0;
	while (--number > 0)
	{
		line = strchr(line, '\n');
		if (!line)
			return 0;
		line++;
	}
	size_t width = strcspn(line, "\n");
	if (!width || strspn(line, " \t\r") >= width)
		return 0;
	const char *hint = "";
	const char *equals = memchr(line, '=', width);
	if (equals)
	{
		const char *value = equals + 1;
		value += strspn(value, " \t");
		size_t length = strcspn(value, " \t\r\n#");
		const char *word = length == 4 ? "true" : length == 5 ? "false" : "";
		size_t matched = 0;
		while (word[matched] && tolower((unsigned char)value[matched]) == word[matched])
			matched++;
		if (matched && matched == length)
			hint = ". TOML booleans use lowercase true or false";
		else if (isalpha((unsigned char)*value))
			hint = ". Put text values in quotes";
	}
	platform_log("config.toml: skipping invalid line %s%s", message, hint);
	memset(line, ' ', width);
	return 1;
}

/* Canonicalize recognized words in the in-memory copy. Free-form strings
   such as key bindings and paths retain their spelling. */
static void config_normalize_word(const char *name, char *value)
{
	static const struct {
		const char *name;
		const char *words[7];
		const char *choices;
	} settings[] = {
		{ "display.anti_aliasing", { "off", "fxaa" }, "off or fxaa" },
		{ "audio.channels", { "stereo", "5.1", "auto" }, "stereo, 5.1 or auto" },
		{ "audio.resampler", { "sinc", "linear", "xbox" }, "sinc, linear or xbox" },
		{ "game.console_log", { "important", "all", "none" }, "important, all or none" },
		{ "game.language", { "", "ja", "de", "fr", "es", "it" }, "empty for English, ja, de, fr, es or it" },
	};
	size_t index, word;
	if (!value)
		return;
	for (index = 0; index < sizeof(settings) / sizeof(settings[0]); index++)
	{
		if (strcmp(name, settings[index].name))
			continue;
		for (word = 0; settings[index].words[word]; word++)
		{
			const char *candidate = settings[index].words[word];
			size_t length = 0;
			while (candidate[length] && tolower((unsigned char)value[length]) == candidate[length])
				length++;
			if (!candidate[length] && !value[length])
			{
				memcpy(value, candidate, length);
				return;
			}
		}
		platform_log("settings: unknown value for %s. Expected %s", name, settings[index].choices);
		return;
	}
}

static void config_load(int complete_file)
{
	char path[1024];
	size_t size = 0;
	char *text;
	size_t index;

	for (index = 0; index < NUMBER_OF_CONFIG_SETTINGS; index++)
	{
		const char *default_value = config_settings[index].default_value;

		if (config_settings[index].type == _config_string)
		{
			/* written as a TOML basic string without escapes */
			size_t length = strlen(default_value);

			config_values[index].string = length >= 2 ? config_copy(default_value + 1, length - 2) : strdup("");
		}
		else
		{
			config_set_from_text(&config_values[index], config_settings[index].type, default_value);
		}
	}

	config_path(path, sizeof(path));
#if !defined(HALO_ANDROID) && !defined(HALO_MACOS)
	config_report_unread(path);
#endif
	text = config_read_file(path, &size);
	if (text)
	{
		toml_result_t result = toml_parse(text, (int)size);
		int skipped = 0;
		while (!result.ok && skipped < 16 && config_skip_invalid_line(text, result.errmsg))
		{
			toml_free(result);
			result = toml_parse(text, (int)size);
			skipped++;
		}
		if (skipped)
			complete_file = 0;

		if (result.ok)
		{
			char *offered;
			char *completed;

			for (index = 0; index < NUMBER_OF_CONFIG_SETTINGS; index++)
				config_set_from_file(&config_values[index], &config_settings[index], result.toptab);
			config_report_unknown_keys(result.toptab);
			platform_log("settings: %s", path);
			offered = complete_file ? config_offer_display_defaults(text, size, result.toptab) : NULL;
			completed = complete_file ? config_add_missing(offered ? offered : text, result.toptab) : NULL;
			if ((completed || offered) && !config_write_file(path, completed ? completed : offered))
				platform_log("settings: cannot write %s", path);
			free(completed);
			free(offered);
		}
		else
		{
			platform_log("config.toml: %s; using the defaults", result.errmsg);
		}
		toml_free(result);
		free(text);
	}
	else if (complete_file)
	{
		char *defaults = config_default_text();

		if (defaults && config_write_file(path, defaults))
			platform_log("settings: wrote the defaults to %s", path);
		else
			platform_log("settings: cannot write %s; using the defaults", path);
		free(defaults);
	}

	for (index = 0; index < NUMBER_OF_CONFIG_SETTINGS; index++)
	{
		const struct config_setting *setting = &config_settings[index];
		const char *environment = setting->environment ? getenv(setting->environment) : NULL;

		if (!environment || (setting->environment_style != _environment_value && !config_environment_set(environment)))
			continue;
		switch (setting->environment_style)
		{
		case _environment_value:
			config_set_from_text(&config_values[index], setting->type, environment);
			break;
		case _environment_set_is_true:
			config_values[index].boolean = 1;
			break;
		case _environment_set_is_false:
			config_values[index].boolean = 0;
			break;
		}
	}
	for (index = 0; index < NUMBER_OF_CONFIG_SETTINGS; index++)
		if (config_settings[index].type == _config_string)
			config_normalize_word(config_settings[index].name, config_values[index].string);
	/* The Metal texture setting is absent from other desktop builds. */
	long filtering = config_setting_index("display.anisotropic_filtering");
	config_publish_anisotropy(filtering >= 0 ? config_values[filtering].integer : 0);
	__atomic_store_n(&pending_asset_quality,
		config_values[config_setting_index("display.high_res_hud")].boolean != 0, __ATOMIC_RELAXED);
}

static struct config_value config_value(const char *name, enum config_type type)
{
	struct config_value result = { 0, 0, 0.0, "" };
	long index = config_setting_index(name);

	pthread_mutex_lock(&config_lock);
	if (!config_loaded)
	{
		config_load(1);
		config_loaded = 1;
	}
	if (index >= 0 && config_settings[index].type == type)
		result = config_values[index];
	else
		platform_log("settings: no %s setting %s", type == _config_string ? "string" : "such", name);
	pthread_mutex_unlock(&config_lock);
	/* Scalar reads are copied while locked. Saved strings retain all prior
	storage so callers may continue using a pointer obtained before a save. */
	return result;
}

/* ---------- writing a setting */

/* Source locations come from the parsed TOML, so comments, quoted keys and
inline tables are preserved rather than recognized by a line-shaped guess. */
static const char *config_source_line(const char *text, int number)
{
	if (number < 1)
		return NULL;
	while (--number)
	{
		text = strchr(text, '\n');
		if (!text)
			return NULL;
		text++;
	}
	return text;
}

static char *config_replace_text(const char *text, size_t size, size_t offset, size_t length, const char *replacement)
{
	size_t added = strlen(replacement);
	char *updated;

	if (offset > size || length > size - offset || added > SIZE_MAX - size - 1)
		return NULL;
	updated = malloc(size - length + added + 1);
	if (!updated)
		return NULL;
	memcpy(updated, text, offset);
	memcpy(updated + offset, replacement, added);
	memcpy(updated + offset + added, text + offset + length, size - offset - length);
	updated[size - length + added] = 0;
	return updated;
}

/* Replace the complete file only after its temporary sibling has been written
and closed successfully. A failed write must leave the original file intact. */
static int config_write_file_atomic(const char *path, const char *text)
{
	char temporary[1100];
	int succeeded = 0;
#ifdef _WIN32
	SDL_IOStream *file;
	size_t size = strlen(text);

	snprintf(temporary, sizeof(temporary), "%s.%llu.tmp", path,
		(unsigned long long)SDL_GetPerformanceCounter());
	file = SDL_IOFromFile(temporary, "wbx");
	if (!file)
		return 0;
	succeeded = SDL_WriteIO(file, text, size) == size;
	if (!SDL_CloseIO(file))
		succeeded = 0;
	if (succeeded)
		succeeded = SDL_RenamePath(temporary, path);
	if (!succeeded)
		SDL_RemovePath(temporary);
#else
	struct stat attributes;
	FILE *file;
	int descriptor;

	/* Respect a deliberately read-only config, even though replacing a file
	would otherwise require only write access to its parent directory. */
	if (stat(path, &attributes) || !S_ISREG(attributes.st_mode) || access(path, W_OK))
		return 0;
	snprintf(temporary, sizeof(temporary), "%s.XXXXXX", path);
	descriptor = mkstemp(temporary);
	if (descriptor < 0)
		return 0;
	file = fdopen(descriptor, "wb");
	if (file)
	{
		size_t size = strlen(text);

		succeeded = !fchmod(descriptor, attributes.st_mode & 0777) &&
			fwrite(text, 1, size, file) == size && !fflush(file) && !fsync(descriptor);
		if (fclose(file))
			succeeded = 0;
	}
	else
		close(descriptor);
	if (succeeded)
		succeeded = !rename(temporary, path);
	if (!succeeded)
		unlink(temporary);
#endif
	return succeeded;
}

static int config_number_matches(toml_datum_t datum, enum config_type type, double value)
{
	switch (type)
	{
	case _config_boolean:
		return datum.type == TOML_BOOLEAN && datum.u.boolean == (value != 0.0);
	case _config_integer:
		return datum.type == TOML_INT64 && datum.u.int64 == (long)value;
	case _config_real:
		return (datum.type == TOML_FP64 && datum.u.fp64 == value) ||
			(datum.type == TOML_INT64 && (double)datum.u.int64 == value);
	default:
		return 0;
	}
}

/* Source locations come from TOML, including dotted/quoted keys and inline
 tables. Only the value token is replaced; all surrounding text is retained. */
static size_t config_value_token_length(const char *token, const char *end, enum config_type type)
{
	const char *cursor = token;
	char quote;
	int multiline;

	if (type != _config_string)
		return strcspn(token, " \t\r\n,#}]");
	if (token == end || (*token != '"' && *token != '\''))
		return 0;
	quote = *token;
	multiline = end - token >= 3 && token[1] == quote && token[2] == quote;
	cursor += multiline ? 3 : 1;
	while (cursor < end)
	{
		if (quote == '"' && *cursor == '\\')
		{
			if (end - cursor < 2) return 0;
			cursor += 2;
		}
		else if (*cursor == quote)
		{
			const char *after = cursor + 1;
			if (!multiline) return (size_t)(after - token);
			while (after < end && *after == quote) after++;
			if (after - cursor >= 3) return (size_t)(after - token);
			cursor = after;
		}
		else cursor++;
	}
	return 0;
}

static char *config_string_token(const char *value)
{
	size_t length = strlen(value), used = 0;
	char *token;
	const unsigned char *cursor = (const unsigned char *)value;

	if (length > (SIZE_MAX - 3) / 6) return NULL;
	token = malloc(length * 6 + 3);
	if (!token) return NULL;
	token[used++] = '"';
	for (; *cursor; cursor++)
	{
		if (*cursor == '"' || *cursor == '\\')
		{
			token[used++] = '\\';token[used++] = (char)*cursor;
		}
		else if (*cursor < 0x20 || *cursor == 0x7f)
		{
			snprintf(token + used, 7, "\\u%04x", *cursor);
			used += 6;
		}
		else token[used++] = (char)*cursor;
	}
	token[used++] = '"';token[used] = 0;
	return token;
}

static char *config_edit_value(const char *text, size_t size, const struct config_setting *setting, const char *token)
{
	const char *name = setting->name, *dot = strchr(name, '.');
	char section[64];
	size_t capacity = strlen(token) + strlen(name) + 80;
	char *addition = NULL;
	char *updated = NULL;
	toml_result_t parsed = toml_parse(text, (int)size);
	toml_datum_t datum;

	if (!parsed.ok)
	{
		platform_log("settings: fix config.toml before saving changes (%s)", parsed.errmsg);
		goto done;
	}
	if (!dot || (size_t)(dot - name) >= sizeof(section))
		goto done;
	addition = malloc(capacity);
	if (!addition) goto done;
	datum = toml_seek(parsed.toptab, name);
	if ((setting->type == _config_boolean && datum.type == TOML_BOOLEAN) ||
		(setting->type == _config_integer && datum.type == TOML_INT64) ||
		(setting->type == _config_real && (datum.type == TOML_FP64 || datum.type == TOML_INT64)) ||
		(setting->type == _config_string && datum.type == TOML_STRING))
	{
		const char *line = config_source_line(text, datum.lineno);

		if (line && datum.colno > 0 && (size_t)(datum.colno - 1) <= strcspn(line, "\r\n"))
		{
			const char *previous = line + datum.colno - 1;
			size_t length;

			/* tomlc17 locates string contents, after the opening delimiter and
			   the optional first multiline newline, rather than the full token. */
			if (setting->type == _config_string)
			{
				if (previous > text && previous[-1] == '\n')
				{
					previous--;
					if (previous > text && previous[-1] == '\r') previous--;
				}
				if (previous - text >= 3 && (previous[-1] == '"' || previous[-1] == '\'') &&
					previous[-2] == previous[-1] && previous[-3] == previous[-1]) previous -= 3;
				else if (previous > text && (previous[-1] == '"' || previous[-1] == '\'')) previous--;
			}
			length = config_value_token_length(previous, text + size, setting->type);

			if (length)
				updated = config_replace_text(text, size, (size_t)(previous - text), length, token);
		}
	}
	else if (datum.type == TOML_UNKNOWN)
	{
		toml_datum_t table;
		const char *line;

		snprintf(section, sizeof(section), "%.*s", (int)(dot - name), name);
		table = toml_get(parsed.toptab, section);
		line = config_source_line(text, table.lineno);
		if (line)
			while (*line == ' ' || *line == '\t') line++;
		if (table.type == TOML_UNKNOWN)
		{
			snprintf(addition, capacity, "%s[%s]\n%s = %s\n",
				size && text[size - 1] != '\n' ? "\n" : "", section, dot + 1, token);
			updated = config_replace_text(text, size, size, 0, addition);
		}
		else if (table.type == TOML_TABLE && line && *line == '[' && line[1] != '[')
		{
			const char *end = strchr(line, '\n');
			size_t offset = end ? (size_t)(end + 1 - text) : size;

			snprintf(addition, capacity, "%s%s = %s\n", end ? "" : "\n", dot + 1, token);
			updated = config_replace_text(text, size, offset, 0, addition);
		}
		else if (table.type == TOML_TABLE)
		{
			/* Dotted-key tables can be extended at top level. Inline tables
			are closed; the final parse rejects extending them. */
			snprintf(addition, capacity, "%s = %s\n", name, token);
			updated = config_replace_text(text, size, 0, 0, addition);
		}
	}
 done:
	free(addition);
	toml_free(parsed);
	return updated;
}

/* ---------- display defaults */

/* Halo OG 0.7 changed what a new installation looks like: the display's own
resolution, the Upres assets and a frame for every display refresh. The game
writes every setting into the file at its default, so a file from 0.6 or
earlier still names the old defaults and a changed default would never reach
it. Such a file has no display.defaults_revision. When it holds every one of
these settings exactly as 0.6 wrote them, the player made no display choice
and the settings move to the current defaults. A file that changed any of
them, or that names only some of them (a test or tool profile), keeps what it
says. Returns the new text, or NULL when nothing moves. */
static char *config_offer_display_defaults(const char *text, size_t size, toml_datum_t table)
{
	/* what 0.6 wrote for each setting, then its name */
	static const struct
	{
		double previous;
		const char *name;
	} offered[] =
	{
		{ 0.0, "display.interpolation" },
		{ 0.0, "display.high_res_hud" },
#if defined(HALO_MACOS) && !defined(HALO_IOS)
		{ 480.0, "display.render_height" },
		{ 0.0, "display.frame_limit" },
#elif !defined(HALO_ANDROID) && !defined(HALO_IOS)
		{ -1.0, "display.render_height" },
#endif
	};
	char *result = NULL;
	size_t index;

	if (toml_seek(table, "display.defaults_revision").type != TOML_UNKNOWN)
		return NULL;
	for (index = 0; index < sizeof(offered) / sizeof(offered[0]); index++)
	{
		long setting = config_setting_index(offered[index].name);

		if (setting < 0 || !config_number_matches(toml_seek(table, offered[index].name),
			config_settings[setting].type, offered[index].previous))
			return NULL;
	}
	for (index = 0; index < sizeof(offered) / sizeof(offered[0]); index++)
	{
		const struct config_setting *setting = &config_settings[config_setting_index(offered[index].name)];
		const char *current = result ? result : text;
		char *updated = config_edit_value(current, result ? strlen(result) : size, setting, setting->default_value);

		if (!updated)
		{
			free(result);
			return NULL;
		}
		free(result);
		result = updated;
	}
	for (index = 0; index < sizeof(offered) / sizeof(offered[0]); index++)
	{
		long setting = config_setting_index(offered[index].name);

		config_set_from_text(&config_values[setting], config_settings[setting].type,
			config_settings[setting].default_value);
	}
	platform_log("settings: no display choice had been made, so Resolution, Asset Quality and Smooth Motion "
		"move to this version's defaults");
	return result;
}

struct config_retired_string
{
	struct config_retired_string *next;
	char *string;
};
static struct config_retired_string *config_retired_strings;

int config_write_values(const struct config_update *updates, unsigned count)
{
	long indices[NUMBER_OF_CONFIG_SETTINGS];
	char *strings[NUMBER_OF_CONFIG_SETTINGS] = { 0 };
	struct config_retired_string *retired[NUMBER_OF_CONFIG_SETTINGS] = { 0 };
	char path[1024], *text = NULL;
	size_t size = 0;
	unsigned item;
	int succeeded = 0;

	if (count > NUMBER_OF_CONFIG_SETTINGS || (count && !updates))
		return 0;
	if (!count)
		return 1;
	for (item = 0; item < count; item++)
	{
		long index = updates[item].name ? config_setting_index(updates[item].name) : -1;
		double value = updates[item].number;
		unsigned previous;

		if (index < 0 || (updates[item].type != _config_update_number && updates[item].type != _config_update_string))
			return 0;
		if (updates[item].type == _config_update_string)
		{
			if (config_settings[index].type != _config_string || !updates[item].string) return 0;
		}
		else
		{
			if (config_settings[index].type == _config_string || !isfinite(value)) return 0;
			if (config_settings[index].type == _config_boolean && value != 0.0 && value != 1.0) return 0;
			if (config_settings[index].type == _config_integer &&
				(value < (double)LONG_MIN || value >= -(double)LONG_MIN || (double)(long)value != value)) return 0;
		}
		for (previous = 0; previous < item; previous++)
			if (indices[previous] == index)
				return 0;
		indices[item] = index;
	}
	pthread_mutex_lock(&config_lock);
	if (!config_loaded)
	{
		/* A save as the first config operation must not rewrite missing
		defaults before the requested batch has been validated and committed. */
		config_load(0);
		config_loaded = 1;
	}
	config_path(path, sizeof(path));
	text = config_read_file(path, &size);
	if (!text || size > INT_MAX)
		goto done;
	for (item = 0; item < count; item++)
	{
		char number[64], *token, *updated;
		const struct config_setting *setting = &config_settings[indices[item]];

		if (setting->type == _config_string)
		{
			token = config_string_token(updates[item].string);
			strings[item] = strdup(updates[item].string);
			retired[item] = malloc(sizeof(*retired[item]));
			if (!token || !strings[item] || !retired[item]) { free(token);goto done; }
		}
		else
		{
			if (setting->type == _config_boolean) snprintf(number, sizeof(number), "%s", updates[item].number ? "true" : "false");
			else if (setting->type == _config_integer) snprintf(number, sizeof(number), "%ld", (long)updates[item].number);
			else
			{
				snprintf(number, sizeof(number), "%.17g", updates[item].number);
				if (!strpbrk(number, ".eE")) strcat(number, ".0");
			}
			token = strdup(number);
			if (!token) goto done;
		}
		updated = config_edit_value(text, size, setting, token);
		free(token);

		if (!updated)
			goto done;
		free(text);
		text = updated;
		size = strlen(text);
		if (size > INT_MAX)
			goto done;
	}
	{
		toml_result_t check = toml_parse(text, (int)size);
		int valid = check.ok;

		for (item = 0; valid && item < count; item++)
		{
			toml_datum_t datum = toml_seek(check.toptab, updates[item].name);
			valid = updates[item].type == _config_update_string ?
				datum.type == TOML_STRING && !strcmp(datum.u.s, updates[item].string) :
				config_number_matches(datum, config_settings[indices[item]].type, updates[item].number);
		}
		toml_free(check);
		if (valid)
			succeeded = config_write_file_atomic(path, text);
	}
	if (succeeded)
	{
		for (item = 0; item < count; item++)
		{
			struct config_value *saved = &config_values[indices[item]];

			switch (config_settings[indices[item]].type)
			{
			case _config_boolean: saved->boolean = updates[item].number != 0.0; break;
			case _config_integer: saved->integer = (long)updates[item].number; break;
			case _config_real: saved->real = updates[item].number; break;
			case _config_string:
				retired[item]->string = saved->string;
				retired[item]->next = config_retired_strings;
				config_retired_strings = retired[item];retired[item] = NULL;
				saved->string = strings[item];strings[item] = NULL;
				config_normalize_word(config_settings[indices[item]].name, saved->string);
				break;
			default: break;
			}
			if (!strcmp(updates[item].name, "display.anisotropic_filtering"))
				config_publish_anisotropy(saved->integer);
			if (!strcmp(updates[item].name, "display.high_res_hud"))
				__atomic_store_n(&pending_asset_quality, saved->boolean != 0, __ATOMIC_RELAXED);
		}
	}
 done:
	pthread_mutex_unlock(&config_lock);
	free(text);
	for (item = 0; item < count; item++) { free(strings[item]);free(retired[item]); }
	return succeeded;
}

int config_write_numbers(const char *const *names, const double *values, unsigned count)
{
	struct config_update updates[NUMBER_OF_CONFIG_SETTINGS];
	unsigned item;
	if (count > NUMBER_OF_CONFIG_SETTINGS || (count && (!names || !values))) return 0;
	for (item = 0; item < count; item++)
	{
		updates[item].name = names[item];updates[item].type = _config_update_number;
		updates[item].number = values[item];updates[item].string = NULL;
	}
	return config_write_values(updates, count);
}

int config_write_boolean(const char *name, int value)
{
	long index = name ? config_setting_index(name) : -1;
	double number = value != 0;

	if (index < 0 || config_settings[index].type != _config_boolean)
		return 0;
	return config_write_numbers(&name, &number, 1);
}

/* ---------- public code */

int config_boolean(const char *name)
{
	return config_value(name, _config_boolean).boolean;
}

/* Renderers and font caches share one choice, which changes only between
 * frames: text and the HUD of one frame are all drawn with it. */
static int asset_quality = -1;
static unsigned long asset_quality_changes;

int asset_quality_upres(void)
{
	if (asset_quality < 0)
		asset_quality = config_boolean("display.high_res_hud") != 0;
	return asset_quality;
}

unsigned long asset_quality_begin_frame(void)
{
	int accepted = __atomic_load_n(&pending_asset_quality, __ATOMIC_RELAXED);
	if (accepted < 0)
		accepted = config_boolean("display.high_res_hud") != 0;

	if (asset_quality >= 0 && accepted != asset_quality)
		asset_quality_changes++;
	asset_quality = accepted;
	return asset_quality_changes;
}

long config_integer(const char *name)
{
	return config_value(name, _config_integer).integer;
}

double config_real(const char *name)
{
	return config_value(name, _config_real).real;
}

const char *config_string(const char *name)
{
	const char *string = config_value(name, _config_string).string;

	return string ? string : "";
}
