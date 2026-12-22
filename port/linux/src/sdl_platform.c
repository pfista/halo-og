/*
SDL_PLATFORM.C

The SDL3 window, OpenGL context and event loop behind the Linux build.

The window is created with the Direct3D device (d3d8_gl.c) on the game's
main thread, which is also the only thread that pumps events. Keyboard and
mouse state gathered here feeds the controller emulation in xinput_sdl.c
and the debug keyboard that the game's console reads.
*/

#include "platform.h"
#include "sdl_platform.h"
#if !defined(HALO_MACOS_NATIVE_METAL)
#include "gl.h"
#endif
#include "port_config.h"
#include "input_bindings.h"
#include "p2p.h"
#include "game_directory.h"
#include "match_stats.h"
#include "xiso.h"
#include "posix.h"
#include "community_maps_download.h"
#include "native_video.h"
#include "native_input_events.h"
#if defined(HALO_MACOS) && !defined(HALO_IOS)
#include "guest_host.h"
#endif
extern unsigned char console_is_active(void);

#include <SDL3/SDL.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#if !defined(_WIN32) && !defined(HALO_ANDROID)
#include <signal.h>
#endif
#if defined(__linux__) && !defined(HALO_ARM64_GUEST) && !defined(HALO_ANDROID)
#include <dlfcn.h>
#include <unistd.h>
#endif

static SDL_Window *platform_window;
#if defined(HALO_DESKTOP_STATS) && !defined(HALO_MACOS)
void platform_show_stats_window(void)
{
	if (!platform_window) return;
	if (SDL_GetWindowFlags(platform_window) & SDL_WINDOW_MINIMIZED)
		SDL_RestoreWindow(platform_window);
	SDL_RaiseWindow(platform_window);
}
#endif
#if !defined(HALO_MACOS_NATIVE_METAL)
static SDL_GLContext platform_gl_context;
#endif
static SDL_ThreadID platform_event_thread;
static BOOL platform_sdl_started = FALSE;
static BOOL platform_video_tried;

/* Discovery is useful only while the game window can be seen and used.
   Public-host lease renewal is independent of this foreground gate. */
static void platform_directory_foreground_update(void)
{
	Uint64 flags = platform_window ? SDL_GetWindowFlags(platform_window) : 0;
	game_directory_set_foreground((flags & SDL_WINDOW_INPUT_FOCUS) &&
		!(flags & (SDL_WINDOW_HIDDEN | SDL_WINDOW_MINIMIZED)));
}

static struct platform_input_state input_state;
/* keys pressed since the last read, so a press and release between two
reads still counts as a press (input injected on Android, or a slow frame) */
static unsigned char keys_pressed[SDL_SCANCODE_COUNT];
#if !defined(HALO_ANDROID) || (defined(HALO_MACOS) && !defined(HALO_IOS))
/* the menus' pointer (platform_ui_pointer_set_active), under input_lock */
static struct platform_ui_pointer ui_pointer;
static float ui_pointer_wheel;
#endif
static pthread_mutex_t input_lock = PTHREAD_MUTEX_INITIALIZER;

/* Menu key edges are independent of keys_pressed: several distinct taps in
 * one frame must remain several presses, and a released key is never held. */
static unsigned char menu_keyboard_keys[SDL_SCANCODE_COUNT];
static struct halo_menu_keyboard_event *menu_keyboard_events;
static size_t menu_keyboard_head, menu_keyboard_count, menu_keyboard_capacity;

static void menu_keyboard_reset(void)
{
	memset(menu_keyboard_keys, 0, sizeof(menu_keyboard_keys));
	menu_keyboard_head = menu_keyboard_count = 0;
}

static BOOL menu_keyboard_allowed(void)
{
	if (!input_state.focused || console_is_active())
		return FALSE;
#if defined(HALO_MACOS) && !defined(HALO_IOS)
	if (input_state.mouse_released && !input_state.ui_pointer)
		return FALSE;
#endif
	return TRUE;
}

static unsigned menu_keyboard_key_directions(SDL_Scancode key)
{
	unsigned directions = 0;

	if (input_binding_matches_key(_binding_console, key) ||
		input_binding_matches_key(_binding_release_mouse, key))
		return 0;
#if defined(HALO_MACOS) && !defined(HALO_IOS)
	if (key == SDL_SCANCODE_ESCAPE)
		return 0;
#endif
#ifndef HALO_ANDROID
	if (key == SDL_SCANCODE_F11)
		return 0;
#endif
#define DIRECTION(binding, direction, shift) \
	if (input_binding_matches_key(_binding_##binding, key)) directions |= HALO_MENU_DIRECTION_##direction << shift
	DIRECTION(dpad_up, UP, 0);
	DIRECTION(dpad_down, DOWN, 0);
	DIRECTION(dpad_left, LEFT, 0);
	DIRECTION(dpad_right, RIGHT, 0);
	DIRECTION(move_forward, UP, HALO_MENU_KEYBOARD_MOVE_SHIFT);
	DIRECTION(move_back, DOWN, HALO_MENU_KEYBOARD_MOVE_SHIFT);
	DIRECTION(move_left, LEFT, HALO_MENU_KEYBOARD_MOVE_SHIFT);
	DIRECTION(move_right, RIGHT, HALO_MENU_KEYBOARD_MOVE_SHIFT);
#undef DIRECTION
	return directions;
}

static unsigned menu_keyboard_held_directions(void)
{
	unsigned directions = 0;
	int scancode;

	for (scancode = 1; scancode < SDL_SCANCODE_COUNT; scancode++)
		if (menu_keyboard_keys[scancode])
			directions |= menu_keyboard_key_directions((SDL_Scancode)scancode);
	/* Opposing movement keys cancel just as the synthetic left stick does. */
	if ((directions & ((HALO_MENU_DIRECTION_LEFT | HALO_MENU_DIRECTION_RIGHT) << HALO_MENU_KEYBOARD_MOVE_SHIFT)) ==
		((HALO_MENU_DIRECTION_LEFT | HALO_MENU_DIRECTION_RIGHT) << HALO_MENU_KEYBOARD_MOVE_SHIFT))
		directions &= ~((HALO_MENU_DIRECTION_LEFT | HALO_MENU_DIRECTION_RIGHT) << HALO_MENU_KEYBOARD_MOVE_SHIFT);
	if ((directions & ((HALO_MENU_DIRECTION_UP | HALO_MENU_DIRECTION_DOWN) << HALO_MENU_KEYBOARD_MOVE_SHIFT)) ==
		((HALO_MENU_DIRECTION_UP | HALO_MENU_DIRECTION_DOWN) << HALO_MENU_KEYBOARD_MOVE_SHIFT))
		directions &= ~((HALO_MENU_DIRECTION_UP | HALO_MENU_DIRECTION_DOWN) << HALO_MENU_KEYBOARD_MOVE_SHIFT);
	return directions;
}

/* Called under input_lock for physical SDL key transitions. */
static void menu_keyboard_event(const SDL_KeyboardEvent *key)
{
	unsigned directions;
	struct halo_menu_keyboard_event *event;

	if (!menu_keyboard_allowed())
	{
		menu_keyboard_reset();
		return;
	}
	if (key->scancode <= 0 || key->scancode >= SDL_SCANCODE_COUNT ||
		(key->down && key->repeat))
		return;
	directions = menu_keyboard_key_directions(key->scancode);
	if (!directions || (menu_keyboard_keys[key->scancode] != 0) == (key->down != 0))
		return;
	menu_keyboard_keys[key->scancode] = key->down;
	if (menu_keyboard_head + menu_keyboard_count == menu_keyboard_capacity)
	{
		if (menu_keyboard_head)
		{
			memmove(menu_keyboard_events, menu_keyboard_events + menu_keyboard_head,
				menu_keyboard_count * sizeof(*menu_keyboard_events));
			menu_keyboard_head = 0;
		}
		else
		{
			size_t capacity = menu_keyboard_capacity ? menu_keyboard_capacity * 2 : 64;
			struct halo_menu_keyboard_event *events;

			if (capacity < menu_keyboard_capacity || capacity > (size_t)-1 / sizeof(*events))
				return;
			events = realloc(menu_keyboard_events, capacity * sizeof(*events));
			if (!events)
				return;
			menu_keyboard_events = events;
			menu_keyboard_capacity = capacity;
		}
	}
	event = &menu_keyboard_events[menu_keyboard_head + menu_keyboard_count++];
	event->pressed = key->down ? directions : 0;
	event->released = key->down ? 0 : directions;
	event->held = menu_keyboard_held_directions();
}

int halo_menu_keyboard_next(struct halo_menu_keyboard_event *event)
{
	int result = FALSE;

	pthread_mutex_lock(&input_lock);
	if (!menu_keyboard_allowed())
		menu_keyboard_reset();
	if (menu_keyboard_count)
	{
		*event = menu_keyboard_events[menu_keyboard_head++];
		if (!--menu_keyboard_count)
			menu_keyboard_head = 0;
		result = TRUE;
	}
	pthread_mutex_unlock(&input_lock);
	return result;
}

unsigned halo_menu_keyboard_held(void)
{
	unsigned held;

	pthread_mutex_lock(&input_lock);
	if (!menu_keyboard_allowed())
		menu_keyboard_reset();
	held = menu_keyboard_held_directions();
	pthread_mutex_unlock(&input_lock);
	return held;
}

void halo_menu_keyboard_clear(void)
{
	pthread_mutex_lock(&input_lock);
	menu_keyboard_head = menu_keyboard_count = 0;
	pthread_mutex_unlock(&input_lock);
}

/* debug keyboard queue */
#define KEYSTROKE_QUEUE_SIZE 64
static struct platform_keystroke keystroke_queue[KEYSTROKE_QUEUE_SIZE];
static unsigned long keystroke_head, keystroke_count;

#ifndef HALO_ANDROID
/* updater.c's: the desktop self-updater */
void updater_start(void);
void updater_poll(SDL_Window *window);
#endif

/* Normal SDL exits must not discard a complete queued native command. */
static void platform_exit_success(void)
{
#if defined(HALO_MACOS_NATIVE_METAL)
    extern void halo_metal_flush_pending(void);
    halo_metal_flush_pending();
#endif
    exit(EXIT_SUCCESS);
}

#if defined(__linux__) && !defined(HALO_ARM64_GUEST) && !defined(HALO_ANDROID)
/* NVIDIA's driver draws into a Wayland window through its egl-wayland
library, which distributions ship 64-bit only (Arch has no lib32 package
of it). In this 32-bit game, OpenGL on Wayland (EGL) then falls back to
Mesa's llvmpipe, drawn on the processor, while on X11 (XWayland, GLX) the
32-bit driver draws it. So with NVIDIA's module loaded and no 32-bit
egl-wayland, SDL tries X11 before Wayland; SDL_VIDEO_DRIVER still decides */
static void platform_choose_video_driver(void)
{
	static const char *const egl_wayland[] = { "libnvidia-egl-wayland.so.1", "libnvidia-egl-wayland2.so.1" };
	size_t index;

	if (getenv("SDL_VIDEO_DRIVER") || !getenv("WAYLAND_DISPLAY") || access("/sys/module/nvidia", F_OK) != 0)
		return;
	for (index = 0; index < sizeof(egl_wayland) / sizeof(egl_wayland[0]); index++)
	{
		void *library = dlopen(egl_wayland[index], RTLD_LAZY | RTLD_LOCAL);

		if (library)
		{
			dlclose(library);
			return;
		}
	}
	platform_log("video: NVIDIA's driver has no 32-bit egl-wayland here: X11 (XWayland) before Wayland, "
		"where OpenGL would be drawn on the processor (SDL_VIDEO_DRIVER=wayland chooses Wayland)");
	SDL_SetHint(SDL_HINT_VIDEO_DRIVER, "x11,wayland");
}
#endif

BOOL platform_sdl_initialize(void)
{
	if (platform_sdl_started)
		return TRUE;
#if !defined(_WIN32) && !defined(HALO_ANDROID)
	/* a write to a connection the other end closed fails instead of ending
	the game (the game's sockets and Discord's pass MSG_NOSIGNAL, but UPnP's
	miniupnpc does not, nor does a write to a closed pipe's standard error) */
	signal(SIGPIPE, SIG_IGN);
#endif
	/* a copy of the game started to open an invite link hands it to the
	one already running, and goes */
	if (p2p_hand_off_invite())
		platform_exit_success();
#if defined(__linux__) && !defined(HALO_ANDROID) && !defined(HALO_MACOS)
	if (config_boolean("input.playstation_kernel_driver"))
	{
		if (SDL_GetPathInfo("/sys/bus/hid/drivers/playstation", NULL))
			SDL_SetHint(SDL_HINT_JOYSTICK_HIDAPI_PS5, "0");
		if (SDL_GetPathInfo("/sys/bus/hid/drivers/sony", NULL))
			SDL_SetHint(SDL_HINT_JOYSTICK_HIDAPI_PS4, "0");
	}
#endif
#if defined(__linux__) && !defined(HALO_ARM64_GUEST) && !defined(HALO_ANDROID) && !defined(HALO_MACOS)
	platform_choose_video_driver();
#endif
	SDL_SetHint(SDL_HINT_APP_NAME, "Halo OG");
#ifdef HALO_ANDROID
	/* landscape only; the back key arrives as a key event (xinput_sdl.c)
	instead of closing the activity */
	SDL_SetHint(SDL_HINT_ORIENTATIONS, "LandscapeLeft LandscapeRight");
	SDL_SetHint(SDL_HINT_ANDROID_TRAP_BACK_BUTTON, "1");
	/* touching the screen must not aim or fire (the mouse drives the
	controller emulation in xinput_sdl.c) */
	SDL_SetHint(SDL_HINT_TOUCH_MOUSE_EVENTS, "0");
#endif
	if (!SDL_Init(SDL_INIT_VIDEO | SDL_INIT_AUDIO | SDL_INIT_GAMEPAD | SDL_INIT_EVENTS))
	{
		/* (tried again by each caller that needs SDL, some of them every
		frame: a failure is logged once, and again only when its reason
		changes, not tens of thousands of times without a display) */
		static char last_failure[256];
		const char *error = SDL_GetError();

		if (strncmp(error, last_failure, sizeof(last_failure) - 1))
		{
			snprintf(last_failure, sizeof(last_failure), "%s", error);
			platform_log("SDL_Init failed: %s", error);
		}
		return FALSE;
	}
	platform_sdl_started = TRUE;
#ifndef HALO_ANDROID
	/* found (or offered to the player, platform_offer_game_data) before the
	game's window opens */
	platform_data_root();
	/* (a new version looked for meanwhile, updater_poll asking about it) */
	updater_start();
#if !defined(HALO_MACOS)
	community_maps_download_start();
#endif
#endif
	return TRUE;
}

#ifndef HALO_ANDROID
/* ---------- first start without game data (xbox_files.c) */

struct data_extraction
{
	pthread_mutex_t lock;
	char image[1024];
	char destination[1024];
	char file[256];
	unsigned long long done;
	unsigned long long total;
	BOOL finished;
	BOOL succeeded;
	char error[512];
};

static void data_extraction_progress(void *context, const char *file, unsigned long long done,
	unsigned long long total)
{
	struct data_extraction *extraction = context;

	pthread_mutex_lock(&extraction->lock);
	snprintf(extraction->file, sizeof(extraction->file), "%s", file);
	extraction->done = done;
	extraction->total = total;
	pthread_mutex_unlock(&extraction->lock);
}

static void *data_extraction_thread(void *context)
{
	struct data_extraction *extraction = context;
	BOOL succeeded = xiso_extract_maps(extraction->image, extraction->destination, data_extraction_progress,
		extraction, extraction->error, sizeof(extraction->error)) != 0;

	pthread_mutex_lock(&extraction->lock);
	extraction->succeeded = succeeded;
	extraction->finished = TRUE;
	pthread_mutex_unlock(&extraction->lock);
	return NULL;
}

/* copies the maps, showing how far it has got; closing the window quits */
static BOOL data_extract(const char *image, const char *destination, char *error, int error_size)
{
	static struct data_extraction extraction;
	SDL_Window *window;
	SDL_Renderer *renderer = NULL;
	pthread_t thread;
	BOOL finished = FALSE;

	memset(&extraction, 0, sizeof(extraction));
	pthread_mutex_init(&extraction.lock, NULL);
	snprintf(extraction.image, sizeof(extraction.image), "%s", image);
	snprintf(extraction.destination, sizeof(extraction.destination), "%s", destination);
	if (pthread_create(&thread, NULL, data_extraction_thread, &extraction) != 0)
	{
		snprintf(error, (size_t)error_size, "Could not start the extraction.");
		return FALSE;
	}
	/* (waited for through extraction.finished; the Windows port's threads
	cannot be joined) */
	pthread_detach(thread);
	window = SDL_CreateWindow("Halo OG", 640, 150, 0);
	if (window)
	{
		renderer = SDL_CreateRenderer(window, NULL);
		if (renderer)
			SDL_SetRenderVSync(renderer, 1);
	}
	while (!finished)
	{
		SDL_Event event;
		char file[256];
		unsigned long long done, total;

		while (SDL_PollEvent(&event))
		{
			if (event.type == SDL_EVENT_QUIT || event.type == SDL_EVENT_WINDOW_CLOSE_REQUESTED)
			{
				platform_log("extraction cancelled");
				platform_exit_success();
			}
		}
		pthread_mutex_lock(&extraction.lock);
		finished = extraction.finished;
		snprintf(file, sizeof(file), "%s", extraction.file);
		done = extraction.done;
		total = extraction.total;
		pthread_mutex_unlock(&extraction.lock);
		if (renderer)
		{
			char line[320];
			SDL_FRect bar = { 20.0f, 100.0f, 600.0f, 24.0f };
			float fraction = total ? (float)((double)done / (double)total) : 0.0f;

			SDL_SetRenderDrawColor(renderer, 12, 16, 20, 255);
			SDL_RenderClear(renderer);
			SDL_SetRenderDrawColor(renderer, 230, 230, 230, 255);
			SDL_SetRenderScale(renderer, 2.0f, 2.0f);
			SDL_RenderDebugText(renderer, 10.0f, 10.0f, "Extracting the maps folder...");
			SDL_SetRenderScale(renderer, 1.0f, 1.0f);
			snprintf(line, sizeof(line), "%s  (%llu of %llu MB)", file, done >> 20, total >> 20);
			SDL_RenderDebugText(renderer, 20.0f, 70.0f, line);
			SDL_SetRenderDrawColor(renderer, 60, 66, 72, 255);
			SDL_RenderFillRect(renderer, &bar);
			bar.w *= fraction;
			SDL_SetRenderDrawColor(renderer, 90, 160, 90, 255);
			SDL_RenderFillRect(renderer, &bar);
			SDL_RenderPresent(renderer);
		}
		SDL_Delay(16);
	}
	if (renderer)
		SDL_DestroyRenderer(renderer);
	if (window)
		SDL_DestroyWindow(window);
	if (!extraction.succeeded)
		snprintf(error, (size_t)error_size, "%s", extraction.error);
	return extraction.succeeded;
}

struct data_image_choice
{
	SDL_AtomicInt done;
	char path[1024];
	char error[512];
};

static void SDLCALL data_image_chosen(void *userdata, const char * const *files, int filter)
{
	struct data_image_choice *choice = userdata;

	(void)filter;
	if (!files)
		snprintf(choice->error, sizeof(choice->error), "File picker unavailable (%s)", SDL_GetError());
	else if (files[0])
		snprintf(choice->path, sizeof(choice->path), "%s", files[0]);
	SDL_SetAtomicInt(&choice->done, 1);
}

/* the disc image the player picks; FALSE if they pick none */
static BOOL data_choose_image(char *path, int size, char *error, size_t error_size)
{
	static const SDL_DialogFileFilter filters[] =
	{
		{ "Xbox disc images", "iso;xiso" },
		{ "All files", "*" },
	};
	static struct data_image_choice choice;

	memset(&choice, 0, sizeof(choice));
	SDL_ShowOpenFileDialog(data_image_chosen, &choice, NULL, filters, 2, NULL, false);
	/* the dialog answers through events (and on some systems another
	thread) */
	while (!SDL_GetAtomicInt(&choice.done))
	{
		SDL_PumpEvents();
		SDL_Delay(50);
	}
	snprintf(error, error_size, "%s", choice.error);
	if (!choice.path[0])
		return FALSE;
	snprintf(path, (size_t)size, "%s", choice.path);
	return TRUE;
}

/* One supported image beside the executable is enough for an unattended
first import. Multiple supported images need a deliberate picker choice;
the directory's enumeration order must never choose the player's data. */
static int data_find_adjacent_image(const char *directory, char *image, int image_size,
	char *explanation, int explanation_size)
{
	void *entries = posix_directory_open(directory);
	char name[256], candidate[1024], error[512];
	int supported = 0, candidates = 0;

	image[0] = '\0';
	explanation[0] = '\0';
	if (!entries)
		return 0;
	while (posix_directory_next(entries, name, sizeof(name)))
	{
		const char *extension = strrchr(name, '.');
		struct posix_file_information information;
		int length;

		if (!extension || (SDL_strcasecmp(extension, ".iso") && SDL_strcasecmp(extension, ".xiso")))
			continue;
		length = snprintf(candidate, sizeof(candidate), "%s/%s", directory, name);
		if (length < 0 || length >= (int)sizeof(candidate) ||
			posix_stat(candidate, &information) != 0 || (information.flags & _posix_file_is_directory))
			continue;
		candidates++;
		if (!xiso_probe_maps(candidate, error, sizeof(error)))
			continue;
		if (++supported == 1)
			snprintf(image, (size_t)image_size, "%s", candidate);
	}
	posix_directory_close(entries);
	if (supported > 1)
	{
		image[0] = '\0';
		snprintf(explanation, (size_t)explanation_size,
			"More than one Halo Xbox disc image was found beside Halo OG. Choose which one to import.\n\n");
		return -1;
	}
	if (!supported && candidates)
		snprintf(explanation, (size_t)explanation_size,
			"The .iso/.xiso files beside Halo OG do not contain a readable Halo Xbox maps folder. Choose a complete Xbox disc image.\n\n");
	return supported;
}

BOOL platform_offer_game_data(const char *destination)
{
	static const SDL_MessageBoxButtonData buttons[] =
	{
		{ SDL_MESSAGEBOX_BUTTON_RETURNKEY_DEFAULT, 1, "Yes" },
		{ SDL_MESSAGEBOX_BUTTON_ESCAPEKEY_DEFAULT, 0, "No" },
	};
	char message[2000], explanation[512], image[1024], error[512], maps[1100], on_disk[256];
	struct posix_file_information information;

	/* not for runs nobody is watching */
	if (config_boolean("debug.hidden_window") || config_real("debug.exit_after") > 0.0 ||
		!SDL_Init(SDL_INIT_VIDEO))
	{
		return FALSE;
	}
	/* A community-only or incomplete maps directory is not original game
	data. Never import over it or silently consider it sufficient. */
	if (posix_find_entry_case_insensitive(destination, "maps", on_disk, sizeof(on_disk)))
	{
		snprintf(maps, sizeof(maps), "%s/%s", destination, on_disk);
		if (posix_stat(maps, &information) == 0)
		{
			snprintf(message, sizeof(message),
				"Halo OG found %s, but it does not contain the original game's ui.map.\n\n"
				"Your files were preserved. Move or rename that maps folder, place one complete Halo Xbox .iso/.xiso beside Halo OG, and start again. "
				"You can also set paths.data in config.toml to a folder containing complete original game data.", maps);
			platform_log("incomplete existing game data: %s", maps);
			SDL_ShowSimpleMessageBox(SDL_MESSAGEBOX_ERROR, "Halo OG", message, NULL);
			platform_exit_success();
		}
	}
	if (data_find_adjacent_image(destination, image, sizeof(image), explanation, sizeof(explanation)) == 1)
	{
		platform_log("importing adjacent Xbox disc image %s", image);
		if (data_extract(image, destination, error, sizeof(error)))
			return TRUE;
		platform_log("automatic extraction failed: %s", error);
		SDL_ShowSimpleMessageBox(SDL_MESSAGEBOX_ERROR, "Halo OG", error, NULL);
		snprintf(explanation, sizeof(explanation), "Automatic import could not finish. Choose an Xbox disc image to retry.\n\n");
	}
	snprintf(message, sizeof(message),
		"%sHalo OG's game data (its maps folder) was not found.\n\n"
		"Extract the maps folder from an Xbox disc image (.iso) of Halo: Combat Evolved? "
		"It is copied to %s/maps (about 2 GB).\n\n"
		"(Or put the maps folder there yourself, or set paths.data in config.toml.)",
		explanation, destination);
	for (;;)
	{
		SDL_MessageBoxData question = { SDL_MESSAGEBOX_INFORMATION, NULL, "Halo OG", message, 2, buttons, NULL };
		int answer = 0;

		if (!SDL_ShowMessageBox(&question, &answer) || answer != 1)
		{
			platform_log("no game data: quitting");
			platform_exit_success();
		}
		/* no image picked: ask again */
		if (!data_choose_image(image, sizeof(image), error, sizeof(error)))
		{
			if (!error[0])
				continue;
			platform_log("%s", error);
			snprintf(message, sizeof(message),
				"%s. Place one supported Xbox disc image in %s and restart Halo OG."
#if defined(__linux__) && !defined(HALO_ANDROID)
				" You can also install zenity to enable the file picker."
#endif
				, error, destination);
			SDL_ShowSimpleMessageBox(SDL_MESSAGEBOX_ERROR, "Halo OG", message, NULL);
			platform_exit_success();
			return FALSE;
		}
		platform_log("extracting the maps folder from %s to %s", image, destination);
		if (data_extract(image, destination, error, sizeof(error)))
		{
			platform_log("extracted the maps folder");
			return TRUE;
		}
		platform_log("extraction failed: %s", error);
		SDL_ShowSimpleMessageBox(SDL_MESSAGEBOX_ERROR, "Halo OG", error, NULL);
	}
}
#endif

int halo_interpolation_enabled(void)
{
	return config_boolean("display.interpolation");
}

int halo_video_fullscreen_get(void)
{
#if defined(HALO_MACOS) && !defined(HALO_IOS)
	return platform_window && host_sdl_video_fullscreen((unsigned int)platform_window, -1);
#elif !defined(HALO_ANDROID)
	return platform_window && (SDL_GetWindowFlags(platform_window) & SDL_WINDOW_FULLSCREEN) != 0;
#else
	return 1;
#endif
}

int halo_video_fullscreen_set(int enabled)
{
#if defined(HALO_MACOS) && !defined(HALO_IOS)
	return platform_window && host_sdl_video_fullscreen((unsigned int)platform_window, enabled != 0);
#elif !defined(HALO_ANDROID)
	if (!platform_window || !SDL_SetWindowFullscreen(platform_window, enabled != 0))
		return 0;
	if (!config_boolean("debug.hidden_window"))
		SDL_SyncWindow(platform_window);
	return 1;
#else
	return enabled != 0;
#endif
}

#if !defined(HALO_MACOS_NATIVE_METAL)
#ifndef HALO_ANDROID
static BOOL desktop_vsync;
static BOOL desktop_background;
static Uint64 background_period, background_deadline;

static BOOL window_in_background(void)
{
	SDL_WindowFlags flags = SDL_GetWindowFlags(platform_window);
	return !(flags & SDL_WINDOW_INPUT_FOCUS) || (flags & (SDL_WINDOW_MINIMIZED | SDL_WINDOW_HIDDEN));
}
#endif

static BOOL apply_gl_swap_interval(void)
{
	BOOL vsync = config_boolean("display.vsync");
#ifndef HALO_ANDROID
	desktop_vsync = vsync;
	desktop_background = window_in_background();
	background_deadline = 0;
	if (desktop_background && vsync)
	{
		const SDL_DisplayMode *mode = SDL_GetCurrentDisplayMode(SDL_GetDisplayForWindow(platform_window));
		background_period = (Uint64)(1e9 / (mode && mode->refresh_rate > 0 ? mode->refresh_rate : 60.0));
		vsync = FALSE;
	}
#endif
	return SDL_GL_SetSwapInterval(vsync ? 1 : 0);
}
#endif

int halo_video_apply_settings(void)
{
	extern void render_interpolation_reset(void);
#if defined(HALO_MACOS_NATIVE_METAL)
	extern int halo_metal_apply_video_settings(void);
	if (!platform_window || !halo_metal_apply_video_settings())
#else
	if (!platform_gl_context || !apply_gl_swap_interval())
#endif
		return 0;
	/* Previous snapshots can be minutes old when interpolation is re-enabled. */
	render_interpolation_reset();
	return 1;
}

#ifndef HALO_ANDROID
/* whether the window opens fullscreen (display.fullscreen), never when it
is hidden */
static BOOL platform_fullscreen_setting(void)
{
	return !config_boolean("debug.hidden_window") && config_boolean("display.fullscreen");
}

/* whether the game is, or is to be, fullscreen, and if so the size in
pixels of the display it fills (d3d8_gl.c draws at that resolution) */
BOOL platform_screen_mode(long *width, long *height)
{
	SDL_DisplayID display;
	const SDL_DisplayMode *mode;

	if (platform_window ? !(SDL_GetWindowFlags(platform_window) & SDL_WINDOW_FULLSCREEN) :
		!platform_fullscreen_setting() || !platform_sdl_initialize())
	{
		return FALSE;
	}
	display = platform_window ? SDL_GetDisplayForWindow(platform_window) : SDL_GetPrimaryDisplay();
	mode = display ? SDL_GetDesktopDisplayMode(display) : NULL;
	if (!mode)
		return FALSE;
	*width = (long)(mode->w * mode->pixel_density + 0.5f);
	*height = (long)(mode->h * mode->pixel_density + 0.5f);
	return TRUE;
}

#endif
BOOL platform_video_initialize(unsigned long width, unsigned long height)
{
	int scale = (int)config_integer("display.window_scale");

	if (platform_window)
		return TRUE;
	platform_video_tried = TRUE;
	if (!platform_sdl_initialize())
		return FALSE;
	if (scale < 1)
		scale = 1;

#if !defined(HALO_MACOS_NATIVE_METAL)
#ifdef HALO_ANDROID
	SDL_GL_SetAttribute(SDL_GL_CONTEXT_PROFILE_MASK, SDL_GL_CONTEXT_PROFILE_ES);
	SDL_GL_SetAttribute(SDL_GL_CONTEXT_MAJOR_VERSION, 3);
	SDL_GL_SetAttribute(SDL_GL_CONTEXT_MINOR_VERSION, 2);
#else
	SDL_GL_SetAttribute(SDL_GL_CONTEXT_PROFILE_MASK, SDL_GL_CONTEXT_PROFILE_CORE);
	SDL_GL_SetAttribute(SDL_GL_CONTEXT_MAJOR_VERSION, 4);
	SDL_GL_SetAttribute(SDL_GL_CONTEXT_MINOR_VERSION, 5);
#endif
	SDL_GL_SetAttribute(SDL_GL_DOUBLEBUFFER, 1);
	SDL_GL_SetAttribute(SDL_GL_DEPTH_SIZE, 0);
	SDL_GL_SetAttribute(SDL_GL_STENCIL_SIZE, 0);
	if (config_boolean("debug.gl_debug"))
		SDL_GL_SetAttribute(SDL_GL_CONTEXT_FLAGS, SDL_GL_CONTEXT_DEBUG_FLAG);
#if !defined(HALO_ANDROID) && !defined(_WIN32)
	/* Mesa's GL thread: the renderer makes thousands of GL calls a frame
	and never waits for their results, so handing them to a thread of
	their own takes a fifth of the main thread's time off it. It leaves an
	explicit mesa_glthread setting alone and other drivers ignore it. */
	setenv("mesa_glthread", "true", 0);
#endif
#endif

#ifdef HALO_ANDROID
	platform_window = SDL_CreateWindow("Halo OG", (int)(width * scale), (int)(height * scale),
		SDL_WINDOW_FULLSCREEN |
#if defined(HALO_MACOS_NATIVE_METAL)
		SDL_WINDOW_METAL
#else
		SDL_WINDOW_OPENGL
#endif
#ifdef HALO_MACOS
		| (config_boolean("debug.hidden_window") ? SDL_WINDOW_HIDDEN : 0)
#endif
		);
#else
	/* fullscreen at the desktop's resolution unless display.fullscreen is
	false, where the game draws the display's shape at its resolution
	(d3d8_gl.c); the window size is the windowed mode F11 switches to and
	from, where it draws 640x480 */
	platform_window = SDL_CreateWindow("Halo OG", (int)(width * scale), (int)(height * scale),
		SDL_WINDOW_OPENGL | SDL_WINDOW_RESIZABLE | SDL_WINDOW_HIGH_PIXEL_DENSITY |
		(config_boolean("debug.hidden_window") ? SDL_WINDOW_HIDDEN : 0) |
		(platform_fullscreen_setting() ? SDL_WINDOW_FULLSCREEN : 0));
#endif
	if (!platform_window)
	{
		platform_log("SDL_CreateWindow failed: %s", SDL_GetError());
		return FALSE;
	}
#ifndef HALO_ANDROID
	if (!config_boolean("debug.hidden_window"))
		SDL_SyncWindow(platform_window);
#endif
	platform_directory_foreground_update();
#if !defined(HALO_MACOS_NATIVE_METAL)
	platform_gl_context = SDL_GL_CreateContext(platform_window);
#ifdef HALO_ANDROID
	/* ES 3.2 where the driver has it, otherwise the renderer makes do with
	3.0 plus extensions */
	if (!platform_gl_context)
	{
		SDL_GL_SetAttribute(SDL_GL_CONTEXT_MINOR_VERSION, 0);
		platform_gl_context = SDL_GL_CreateContext(platform_window);
	}
#endif
	if (!platform_gl_context)
	{
		platform_log("cannot create an OpenGL context: %s", SDL_GetError());
		return FALSE;
	}
	SDL_GL_MakeCurrent(platform_window, platform_gl_context);
	if (!gl_functions_load())
		return FALSE;
	apply_gl_swap_interval();
#endif
	platform_event_thread = SDL_GetCurrentThreadID();
#if !defined(HALO_MACOS_NATIVE_METAL)
	platform_log("OpenGL %s on %s", (const char *)glGetString(GL_VERSION), (const char *)glGetString(GL_RENDERER));
#endif
#if !defined(HALO_ANDROID) || defined(HALO_MACOS)
#if defined(HALO_MACOS) && !defined(HALO_IOS)
	input_state.mouse_released = TRUE;
	platform_mouse_capture(FALSE);
#else
	platform_mouse_capture(TRUE);
#endif
#endif
	return TRUE;
}

void platform_video_drawable_size(int *width, int *height)
{
	if (!platform_window || !SDL_GetWindowSizeInPixels(platform_window, width, height))
	{
		if (width) *width = 0;
		if (height) *height = 0;
	}
}

#if defined(HALO_MACOS_NATIVE_METAL)
unsigned int platform_video_native_window(void)
{
	return (unsigned int)platform_window;
}
#endif

void platform_video_swap(void)
{
#if !defined(HALO_MACOS_NATIVE_METAL)
	Uint64 started = SDL_GetTicks();
	Uint64 elapsed;
#ifndef HALO_ANDROID
	if (window_in_background() != desktop_background)
		apply_gl_swap_interval();
	if (desktop_background && desktop_vsync && !background_deadline)
		background_deadline = SDL_GetTicksNS() + background_period;
#endif
	SDL_GL_SwapWindow(platform_window);
	elapsed = SDL_GetTicks() - started;
	if (elapsed >= 2000)
		platform_log("display: OpenGL buffer swap took %.1f s", (double)elapsed / 1000.0);
#ifndef HALO_ANDROID
	if (desktop_background && desktop_vsync)
	{
		Uint64 now = SDL_GetTicksNS();
		if (now < background_deadline)
			SDL_DelayNS(background_deadline - now);
		background_deadline = (now > background_deadline ? now : background_deadline) + background_period;
	}
#endif
#endif
	/* Native Metal presents from the Direct3D device after command submission. */
}

#if defined(__linux__) && !defined(HALO_ANDROID)
static BOOL mouse_warp_capture;
static int mouse_center_x, mouse_center_y;

static void platform_center_mouse(void)
{
	int width, height;
	if (SDL_GetWindowSize(platform_window, &width, &height) && width > 0 && height > 0)
	{
		mouse_center_x = width / 2;
		mouse_center_y = height / 2;
		SDL_WarpMouseInWindow(platform_window, (float)mouse_center_x, (float)mouse_center_y);
	}
}
#endif

void platform_mouse_capture(BOOL capture)
{
#if defined(__linux__) && !defined(HALO_ANDROID)
	if (!platform_window)
		return;
	if (!capture || SDL_GetKeyboardFocus() != platform_window)
	{
		SDL_SetWindowRelativeMouseMode(platform_window, false);
		if (mouse_warp_capture)
		{
			SDL_SetWindowMouseGrab(platform_window, false);
			SDL_ShowCursor();
			mouse_warp_capture = FALSE;
		}
		return;
	}
	if (SDL_SetWindowRelativeMouseMode(platform_window, true))
	{
		if (mouse_warp_capture)
		{
			SDL_SetWindowMouseGrab(platform_window, false);
			SDL_ShowCursor();
			mouse_warp_capture = FALSE;
		}
		return;
	}
	const char *driver = SDL_GetCurrentVideoDriver();
	if (driver && strcmp(driver, "x11") == 0 && SDL_SetWindowMouseGrab(platform_window, true))
	{
		mouse_warp_capture = TRUE;
		SDL_HideCursor();
		platform_center_mouse();
	}
	else
		platform_log("mouse capture failed: %s", SDL_GetError());
#else
	if (platform_window)
	{
		if (!SDL_SetWindowRelativeMouseMode(platform_window, capture ? true : false) && capture)
		{
#if defined(HALO_MACOS) && !defined(HALO_IOS)
			input_state.mouse_released = TRUE;
#endif
			platform_log("mouse capture failed: %s", SDL_GetError());
		}
	}
#endif
}

/* Called with input_lock held; discard both held and queued input so a
   native panel or Resume click cannot leak movement/fire into gameplay. */
static void platform_input_clear(void)
{
	menu_keyboard_reset();
	memset(input_state.keys, 0, sizeof(input_state.keys));
	memset(keys_pressed, 0, sizeof(keys_pressed));
	memset(input_state.mouse_buttons, 0, sizeof(input_state.mouse_buttons));
	input_state.mouse_dx = input_state.mouse_dy = input_state.mouse_wheel = 0.0f;
	input_state.pause_pressed = input_state.menu_back_pressed = FALSE;
	keystroke_head = keystroke_count = 0;
}

static void platform_mouse_released_set(BOOL released)
{
	platform_input_clear();
	input_state.mouse_released = released;
	platform_mouse_capture(!released && !input_state.ui_pointer);
}

void platform_mouse_release_gameplay(void)
{
	pthread_mutex_lock(&input_lock);
	platform_mouse_released_set(TRUE);
	pthread_mutex_unlock(&input_lock);
}

void platform_mouse_resume_gameplay(void)
{
	pthread_mutex_lock(&input_lock);
	platform_mouse_released_set(FALSE);
	pthread_mutex_unlock(&input_lock);
}

/* ---------- keyboard translation */

/* Windows virtual key code for an SDL scancode (the Xbox debug keyboard
reports virtual keys) */
static BYTE virtual_key_from_scancode(SDL_Scancode scancode)
{
	if (scancode >= SDL_SCANCODE_A && scancode <= SDL_SCANCODE_Z)
		return (BYTE)('A' + (scancode - SDL_SCANCODE_A));
	if (scancode >= SDL_SCANCODE_1 && scancode <= SDL_SCANCODE_9)
		return (BYTE)('1' + (scancode - SDL_SCANCODE_1));
	if (scancode >= SDL_SCANCODE_F1 && scancode <= SDL_SCANCODE_F12)
		return (BYTE)(0x70 + (scancode - SDL_SCANCODE_F1));
	if (scancode >= SDL_SCANCODE_KP_1 && scancode <= SDL_SCANCODE_KP_9)
		return (BYTE)(0x61 + (scancode - SDL_SCANCODE_KP_1));
	switch (scancode)
	{
	case SDL_SCANCODE_0: return '0';
	case SDL_SCANCODE_KP_0: return 0x60;
	case SDL_SCANCODE_RETURN: case SDL_SCANCODE_KP_ENTER: return 0x0d;
	case SDL_SCANCODE_ESCAPE: return 0x1b;
	case SDL_SCANCODE_BACKSPACE: return 0x08;
	case SDL_SCANCODE_TAB: return 0x09;
	case SDL_SCANCODE_SPACE: return 0x20;
	case SDL_SCANCODE_MINUS: return 0xbd;
	case SDL_SCANCODE_EQUALS: return 0xbb;
	case SDL_SCANCODE_LEFTBRACKET: return 0xdb;
	case SDL_SCANCODE_RIGHTBRACKET: return 0xdd;
	case SDL_SCANCODE_BACKSLASH: return 0xdc;
	case SDL_SCANCODE_SEMICOLON: return 0xba;
	case SDL_SCANCODE_APOSTROPHE: return 0xde;
	case SDL_SCANCODE_GRAVE: return 0xc0;
	case SDL_SCANCODE_COMMA: return 0xbc;
	case SDL_SCANCODE_PERIOD: return 0xbe;
	case SDL_SCANCODE_SLASH: return 0xbf;
	case SDL_SCANCODE_CAPSLOCK: return 0x14;
	case SDL_SCANCODE_PRINTSCREEN: return 0x2c;
	case SDL_SCANCODE_SCROLLLOCK: return 0x91;
	case SDL_SCANCODE_PAUSE: return 0x13;
	case SDL_SCANCODE_INSERT: return 0x2d;
	case SDL_SCANCODE_HOME: return 0x24;
	case SDL_SCANCODE_PAGEUP: return 0x21;
	case SDL_SCANCODE_DELETE: return 0x2e;
	case SDL_SCANCODE_END: return 0x23;
	case SDL_SCANCODE_PAGEDOWN: return 0x22;
	case SDL_SCANCODE_RIGHT: return 0x27;
	case SDL_SCANCODE_LEFT: return 0x25;
	case SDL_SCANCODE_DOWN: return 0x28;
	case SDL_SCANCODE_UP: return 0x26;
	case SDL_SCANCODE_NUMLOCKCLEAR: return 0x90;
	case SDL_SCANCODE_KP_DIVIDE: return 0x6f;
	case SDL_SCANCODE_KP_MULTIPLY: return 0x6a;
	case SDL_SCANCODE_KP_MINUS: return 0x6d;
	case SDL_SCANCODE_KP_PLUS: return 0x6b;
	case SDL_SCANCODE_KP_PERIOD: return 0x6e;
	case SDL_SCANCODE_LCTRL: return 0xa2;
	case SDL_SCANCODE_RCTRL: return 0xa3;
	case SDL_SCANCODE_LSHIFT: return 0xa0;
	case SDL_SCANCODE_RSHIFT: return 0xa1;
	case SDL_SCANCODE_LALT: return 0xa4;
	case SDL_SCANCODE_RALT: return 0xa5;
	default: return 0;
	}
}

static CHAR ascii_from_key(SDL_Keycode key, SDL_Keymod modifiers)
{
	BOOL shift = (modifiers & SDL_KMOD_SHIFT) != 0;
	static const char shifted_digits[] = ")!@#$%^&*(";

	if (key >= 'a' && key <= 'z')
		return (CHAR)((shift ^ ((modifiers & SDL_KMOD_CAPS) != 0)) ? key - 32 : key);
	if (key >= '0' && key <= '9')
		return (CHAR)(shift ? shifted_digits[key - '0'] : key);
	if (key == SDLK_RETURN || key == SDLK_KP_ENTER)
		return '\r';
	if (key == SDLK_BACKSPACE)
		return '\b';
	if (key == SDLK_TAB)
		return '\t';
	if (key == SDLK_ESCAPE)
		return 0x1b;
	if (key >= 32 && key < 127)
	{
		if (!shift)
			return (CHAR)key;
		switch (key)
		{
		case '-': return '_';
		case '=': return '+';
		case '[': return '{';
		case ']': return '}';
		case '\\': return '|';
		case ';': return ':';
		case '\'': return '"';
		case ',': return '<';
		case '.': return '>';
		case '/': return '?';
		case '`': return '~';
		default: return (CHAR)key;
		}
	}
	return 0;
}

static void queue_keystroke(const SDL_KeyboardEvent *event)
{
	struct platform_keystroke *keystroke;
	BYTE flags = 0;

	if (keystroke_count == KEYSTROKE_QUEUE_SIZE)
	{
		keystroke_head = (keystroke_head + 1) % KEYSTROKE_QUEUE_SIZE;
		keystroke_count--;
	}
	keystroke = &keystroke_queue[(keystroke_head + keystroke_count) % KEYSTROKE_QUEUE_SIZE];
	if (event->mod & SDL_KMOD_CTRL) flags |= 0x01;
	if (event->mod & SDL_KMOD_SHIFT) flags |= 0x02;
	if (event->mod & SDL_KMOD_ALT) flags |= 0x04;
	if (event->mod & SDL_KMOD_CAPS) flags |= 0x08;
	if (event->mod & SDL_KMOD_NUM) flags |= 0x10;
	if (!event->down) flags |= 0x40;
	if (event->repeat) flags |= 0x80;
	keystroke->virtual_key = input_binding_console_key(event->scancode,
		virtual_key_from_scancode(event->scancode));
	keystroke->ascii = event->down ? ascii_from_key(event->key, event->mod) : 0;
	keystroke->flags = flags;
	keystroke_count++;
}

BOOL platform_next_keystroke(struct platform_keystroke *keystroke)
{
	BOOL result = FALSE;

	pthread_mutex_lock(&input_lock);
	if (keystroke_count)
	{
		*keystroke = keystroke_queue[keystroke_head];
		keystroke_head = (keystroke_head + 1) % KEYSTROKE_QUEUE_SIZE;
		keystroke_count--;
		result = TRUE;
	}
	pthread_mutex_unlock(&input_lock);
	return result;
}

/* ---------- internet play's invite links (p2p.c) */

#ifdef HALO_ANDROID
/* SDL declares it for Android builds only, which the guest is not
(guest/runtime/guest_sdl.c passes it to the host) */
bool SDL_ShowAndroidToast(const char *message, int duration, int gravity, int xoffset, int yoffset);
#endif

#if !defined(HALO_IOS)
/* whether the text has an invite link in it (its prefix, in any case) */
static BOOL platform_text_has_invite_link(const char *text)
{
	for (; *text; text++)
	{
		if (p2p_invite_prefix_length(text))
			return TRUE;
	}
	return FALSE;
}
#endif

/* puts a new invite on the clipboard, and joins one found there when the
game comes to the front */
static void platform_invite_clipboard(BOOL look)
{
#if defined(HALO_IOS)
	/* The iPhone leaves the clipboard alone. iOS asks the player's leave for
	every paste (and names the Mac a Universal Clipboard text came from), so
	looking for an invite prompted at each launch and return to the game; and
	a hosting phone's own invite, copied here, was joined again at its next
	launch, long after that game ended. A phone finds games in the System Link
	directory and opens halo-og:// links. */
	(void)look;
	(void)p2p_take_clipboard_text();
#else
	/* the last clipboard text looked at, so each invite is joined once */
	static char seen[256];
	const char *invite = p2p_take_clipboard_text();

#ifdef HALO_MACOS
	/* The local multiplayer harness creates this owner-only file in its isolated
	save directory before launch. A regular game never creates it. */
	if (invite && *config_string("debug.network_test"))
	{
		char path[1200];
		int length = snprintf(path, sizeof(path), "%s/test-host.invite", platform_save_root());
		if (length > 0 && (size_t)length < sizeof(path))
		{
			FILE *output = fopen(path, "r+b");
			if (output)
			{
				fputs(invite, output);
				fclose(output);
			}
		}
	}
#endif
	/* Automated sessions use isolated saves and logs; leave the player's
	clipboard alone rather than handing a test room to their running game. */
	if (invite && !*config_string("debug.network_test"))
	{
		if (SDL_SetClipboardText(invite))
		{
			snprintf(seen, sizeof(seen), "%s", invite);
			platform_log("Internet play: the invite link is on the clipboard");
#ifdef HALO_ANDROID
			SDL_ShowAndroidToast("Hosting: the invite link is on the clipboard", 1, -1, 0, 0);
#endif
		}
	}
	if (look && config_boolean("network.join_from_clipboard"))
	{
		char *text = SDL_GetClipboardText();

		if (text && strcmp(text, seen) && strlen(text) < sizeof(seen))
		{
			snprintf(seen, sizeof(seen), "%s", text);
			/* (a link, not a bare code: 64 hex digits alone are as often a
			checksum copied for something else) */
			if (platform_text_has_invite_link(text) && p2p_join_invite(text))
			{
#ifdef HALO_ANDROID
				SDL_ShowAndroidToast("Joining the invite on the clipboard", 1, -1, 0, 0);
#endif
			}
		}
		SDL_free(text);
	}
#endif
}

/* ---------- messages for the player */

/* a message waiting for the event pump to show it (on the window's thread,
between frames) */
static pthread_mutex_t platform_message_lock = PTHREAD_MUTEX_INITIALIZER;
static char platform_message_title[80];
static char platform_message_text[600];
static BOOL platform_message_pending;

/* shows the player a message in a box of its own (the network code's: a
host of another version), and logs it */
void platform_show_message(const char *title, const char *message)
{
	platform_log("%s: %s", title, message);
	/* (a run nobody watches: the log only) */
	if (config_boolean("debug.hidden_window") || config_boolean("debug.null_renderer"))
		return;
	pthread_mutex_lock(&platform_message_lock);
	snprintf(platform_message_title, sizeof(platform_message_title), "%s", title);
	snprintf(platform_message_text, sizeof(platform_message_text), "%s", message);
	platform_message_pending = TRUE;
	pthread_mutex_unlock(&platform_message_lock);
}

static void platform_show_pending_message(void)
{
	char title[sizeof(platform_message_title)];
	char text[sizeof(platform_message_text)];
	BOOL pending;

	pthread_mutex_lock(&platform_message_lock);
	pending = platform_message_pending;
	platform_message_pending = FALSE;
	memcpy(title, platform_message_title, sizeof(title));
	memcpy(text, platform_message_text, sizeof(text));
	pthread_mutex_unlock(&platform_message_lock);
	if (!pending)
		return;
#ifdef HALO_ANDROID
	SDL_ShowSimpleMessageBox(SDL_MESSAGEBOX_WARNING, title, text, NULL);
#else
	{
		/* (a box cannot show above a fullscreen game) */
		int fullscreen = (SDL_GetWindowFlags(platform_window) & SDL_WINDOW_FULLSCREEN) != 0;

		if (fullscreen)
			SDL_SetWindowFullscreen(platform_window, false);
		SDL_ShowSimpleMessageBox(SDL_MESSAGEBOX_WARNING, title, text, platform_window);
		if (fullscreen)
			SDL_SetWindowFullscreen(platform_window, true);
	}
#endif
}

/* ---------- events */

static void platform_check_exit_timer(void)
{
	static Uint64 exit_ticks = (Uint64)-1;
	if (exit_ticks == (Uint64)-1)
	{
		double seconds = config_real("debug.exit_after");
		exit_ticks = seconds > 0.0 ? SDL_GetTicks() + (Uint64)(seconds * 1000.0) : 0;
	}
	if (exit_ticks && SDL_GetTicks() >= exit_ticks)
	{
		platform_log("exiting after debug.exit_after");
		platform_exit_success();
	}
}

void platform_pump_events(void)
{
	SDL_Event event;
	static BOOL looked_at_clipboard;
	BOOL look_at_clipboard = !looked_at_clipboard;
#if defined(__linux__) && !defined(HALO_ANDROID)
	BOOL recenter_mouse = FALSE;
#endif

	if (!platform_window)
	{
		static SDL_ThreadID headless_thread;
		SDL_ThreadID current = SDL_GetCurrentThreadID(), owner;
		if (!platform_sdl_started || (!platform_video_tried && !config_boolean("debug.null_renderer")))
			return;
		owner = __sync_val_compare_and_swap(&headless_thread, 0, current);
		if (owner && owner != current)
			return;
		platform_check_exit_timer();
		while (SDL_PollEvent(&event))
		{
			if (event.type == SDL_EVENT_QUIT)
			{
				platform_log("quit requested while running without a window");
				platform_exit_success();
			}
		}
		return;
	}
	if (SDL_GetCurrentThreadID() != platform_event_thread)
		return;
	platform_check_exit_timer();
	platform_show_pending_message();
#ifndef HALO_ANDROID
	updater_poll(platform_window);
#endif
	pthread_mutex_lock(&input_lock);
	while (SDL_PollEvent(&event))
	{
		switch (event.type)
		{
		case SDL_EVENT_QUIT:
			pthread_mutex_unlock(&input_lock);
			platform_log("window closed");
			platform_exit_success();
		case SDL_EVENT_KEY_DOWN:
		case SDL_EVENT_KEY_UP:
#if defined(HALO_MACOS) && !defined(HALO_IOS)
			/* Escape has context, even when an older config still binds it to
			melee. The console receives Escape for its own close operation. */
			if (event.key.scancode == SDL_SCANCODE_ESCAPE && !console_is_active())
			{
				if (event.key.down && !event.key.repeat)
				{
					BOOL menu = input_state.ui_pointer;
					platform_mouse_released_set(TRUE);
					input_state.menu_back_pressed = menu;
					input_state.pause_pressed = !menu;
				}
				break;
			}
			if (event.key.down && !event.key.repeat && !input_state.ui_pointer &&
				!console_is_active() && input_binding_matches_key(_binding_start, event.key.scancode))
			{
				platform_mouse_released_set(TRUE);
				input_state.pause_pressed = TRUE;
				break;
			}
			if (event.key.down && !event.key.repeat &&
				(input_binding_matches_key(_binding_console, event.key.scancode) ||
				(event.key.scancode == SDL_SCANCODE_ESCAPE && console_is_active())))
				platform_mouse_released_set(TRUE);
#endif
			if (event.key.scancode < SDL_SCANCODE_COUNT && (!event.key.down || !event.key.repeat))
			{
				input_state.keys[event.key.scancode] = event.key.down;
				if (event.key.down)
					keys_pressed[event.key.scancode] = 1;
			}
			menu_keyboard_event(&event.key);
			queue_keystroke(&event.key);
			/* The configured mouse-release key releases or recaptures it. */
			if (event.key.down && !event.key.repeat && input_binding_matches_key(_binding_release_mouse, event.key.scancode))
			{
#if defined(HALO_MACOS) && !defined(HALO_IOS)
				platform_mouse_released_set(input_state.ui_pointer || !input_state.mouse_released);
#else
				input_state.mouse_released = !input_state.mouse_released;
				platform_mouse_capture(!input_state.mouse_released && !input_state.ui_pointer);
#endif
			}
#ifndef HALO_ANDROID
			/* F11 switches between fullscreen and the window (SDL keeps the
			window's size and place while fullscreen) */
			if (event.key.down && !event.key.repeat && event.key.scancode == SDL_SCANCODE_F11)
			{
				SDL_SetWindowFullscreen(platform_window,
					(SDL_GetWindowFlags(platform_window) & SDL_WINDOW_FULLSCREEN) ? false : true);
			}
#endif
			break;
		case SDL_EVENT_MOUSE_MOTION:
#if !defined(HALO_ANDROID) || (defined(HALO_MACOS) && !defined(HALO_IOS))
			/* in the menus the mouse moves the pointer, not the view */
			if (input_state.ui_pointer)
			{
				ui_pointer.x = event.motion.x;
				ui_pointer.y = event.motion.y;
				ui_pointer.moved = TRUE;
				break;
			}
#endif
#if defined(__linux__) && !defined(HALO_ANDROID)
			if (mouse_warp_capture)
			{
				if (event.motion.x == mouse_center_x && event.motion.y == mouse_center_y)
					break;
				recenter_mouse = TRUE;
			}
#endif
			input_state.mouse_dx += event.motion.xrel;
			input_state.mouse_dy += event.motion.yrel;
			break;
		case SDL_EVENT_MOUSE_BUTTON_DOWN:
		case SDL_EVENT_MOUSE_BUTTON_UP:
#if !defined(HALO_ANDROID) || (defined(HALO_MACOS) && !defined(HALO_IOS))
			/* clicks in the menus go to the pointer; a button held down
			when the menu closes stays up until pressed again, so the click
			that resumes the game does not also fire */
			if (input_state.ui_pointer)
			{
				if (event.button.down && event.button.button == SDL_BUTTON_LEFT)
				{
					ui_pointer.left_clicks++;
					ui_pointer.click_x = event.button.x;
					ui_pointer.click_y = event.button.y;
				}
				else if (event.button.down && event.button.button == SDL_BUTTON_RIGHT)
				{
					ui_pointer.right_clicks++;
				}
				break;
			}
#endif
#if defined(HALO_MACOS) && !defined(HALO_IOS)
			if (input_state.mouse_released)
			{
				/* Clicking back into gameplay captures, but this press never
				fires. A later, distinct click can use its gameplay binding. */
				if (event.button.down && event.button.button == SDL_BUTTON_LEFT)
					platform_mouse_released_set(FALSE);
				break;
			}
#endif
			if (event.button.button < PLATFORM_MOUSE_BUTTON_COUNT)
				input_state.mouse_buttons[event.button.button] = event.button.down;
			break;
		case SDL_EVENT_MOUSE_WHEEL:
#if !defined(HALO_ANDROID) || (defined(HALO_MACOS) && !defined(HALO_IOS))
			if (input_state.ui_pointer)
			{
				/* whole notches: smooth-scrolling wheels send fractions */
				ui_pointer_wheel += event.wheel.y;
				while (ui_pointer_wheel >= 1.0f)
				{
					ui_pointer.wheel_steps++;
					ui_pointer_wheel -= 1.0f;
				}
				while (ui_pointer_wheel <= -1.0f)
				{
					ui_pointer.wheel_steps--;
					ui_pointer_wheel += 1.0f;
				}
				break;
			}
#endif
			input_state.mouse_wheel += event.wheel.y;
			break;
		case SDL_EVENT_WINDOW_FOCUS_LOST:
			menu_keyboard_reset();
#if defined(HALO_MACOS) && !defined(HALO_IOS)
			platform_mouse_released_set(TRUE);
#else
			memset(input_state.keys, 0, sizeof(input_state.keys));
			memset(input_state.mouse_buttons, 0, sizeof(input_state.mouse_buttons));
#endif
#if defined(__linux__) && !defined(HALO_ANDROID)
			platform_mouse_capture(FALSE);
#endif
			input_state.focused = FALSE;
			game_directory_set_foreground(FALSE);
			break;
		case SDL_EVENT_WINDOW_FOCUS_GAINED:
			input_state.focused = TRUE;
			platform_directory_foreground_update();
			look_at_clipboard = TRUE;
#if !defined(HALO_ANDROID)
			if (!input_state.mouse_released && !input_state.ui_pointer)
				platform_mouse_capture(TRUE);
#endif
			break;
		case SDL_EVENT_WINDOW_MINIMIZED:
		case SDL_EVENT_WINDOW_HIDDEN:
			game_directory_set_foreground(FALSE);
			break;
		case SDL_EVENT_WINDOW_RESTORED:
		case SDL_EVENT_WINDOW_SHOWN:
			platform_directory_foreground_update();
			break;
#if defined(HALO_MACOS) && !defined(HALO_IOS)
		case SDL_EVENT_USER:
			if (event.user.code == HALO_NATIVE_MOUSE_RELEASE)
				platform_mouse_released_set(TRUE);
			break;
#endif
		case SDL_EVENT_GAMEPAD_ADDED:
#ifdef HALO_ANDROID
			/* (the guest reaches SDL only through host_imports.list, which
			has no SDL_GetGamepadName) */
			SDL_OpenGamepad(event.gdevice.which);
#else
			{
				SDL_Gamepad *gamepad = SDL_OpenGamepad(event.gdevice.which);

				/* (which pads the game drives: under Steam Input, Steam's
				virtual ones, named for the controllers behind them; its
				kind, and the device SDL reads it through: on Linux, a
				hidraw node is SDL's own driver of the pad, an event node
				the kernel's) */
				if (gamepad)
				{
					const char *name = SDL_GetGamepadName(gamepad);
					const char *type = SDL_GetGamepadStringForType(SDL_GetGamepadType(gamepad));
					const char *path = SDL_GetGamepadPath(gamepad);

					platform_log("gamepad: %s (%s%s%s)", name ? name : "(unnamed)", type ? type : "unknown",
						path ? ", " : "", path ? path : "");
				}
			}
#endif
			break;
		case SDL_EVENT_GAMEPAD_REMOVED:
			/* (SDL keeps a gamepad open until it is closed, even once the
			controller has gone) */
			{
				SDL_Gamepad *gamepad = SDL_GetGamepadFromID(event.gdevice.which);

				if (gamepad)
					SDL_CloseGamepad(gamepad);
			}
			break;
		default:
			break;
		}
	}
#if defined(__linux__) && !defined(HALO_ANDROID)
	if (recenter_mouse && mouse_warp_capture)
		platform_center_mouse();
#endif
	pthread_mutex_unlock(&input_lock);
	looked_at_clipboard = TRUE;
	platform_invite_clipboard(look_at_clipboard);
}

#if !defined(HALO_ANDROID) || (defined(HALO_MACOS) && !defined(HALO_IOS))
/* ---------- the menus' pointer */

/* While a menu is up the mouse is released, its pointer shows (centered when
the menu opens) and its motion, clicks and wheel go to the menus
(halo_ui_pointer_update, d3d8_gl.c) instead of the controller and the aim. */
void platform_ui_pointer_set_active(BOOL active)
{
	if (!platform_window || (active != FALSE) == (input_state.ui_pointer != FALSE))
		return;
	pthread_mutex_lock(&input_lock);
	input_state.ui_pointer = active;
	menu_keyboard_reset();
#if defined(HALO_MACOS) && !defined(HALO_IOS)
	/* Menus always free the pointer. Only an explicit Resume can authorize
	   capture as they close; Escape/Back and navigation never do. */
	if (active)
		input_state.mouse_released = TRUE;
	platform_input_clear();
#endif
	memset(&ui_pointer, 0, sizeof(ui_pointer));
	ui_pointer_wheel = 0.0f;
	input_state.mouse_dx = 0.0f;
	input_state.mouse_dy = 0.0f;
	input_state.mouse_wheel = 0.0f;
	memset(input_state.mouse_buttons, 0, sizeof(input_state.mouse_buttons));
	pthread_mutex_unlock(&input_lock);
	platform_mouse_capture(!active && !input_state.mouse_released);
	if (active)
	{
		int width, height;

		SDL_GetWindowSize(platform_window, &width, &height);
		SDL_WarpMouseInWindow(platform_window, width * 0.5f, height * 0.5f);
		pthread_mutex_lock(&input_lock);
		ui_pointer.x = width * 0.5f;
		ui_pointer.y = height * 0.5f;
		pthread_mutex_unlock(&input_lock);
	}
}

/* what the pointer did since the last call; FALSE when it is not active */
BOOL platform_ui_pointer_read(struct platform_ui_pointer *pointer)
{
	BOOL active;

	pthread_mutex_lock(&input_lock);
	active = input_state.ui_pointer;
	*pointer = ui_pointer;
	ui_pointer.moved = FALSE;
	ui_pointer.left_clicks = 0;
	ui_pointer.right_clicks = 0;
	ui_pointer.wheel_steps = 0;
	pthread_mutex_unlock(&input_lock);
	return active;
}

void platform_video_window_size(int *width, int *height)
{
	if (!platform_window || !SDL_GetWindowSize(platform_window, width, height))
	{
		if (width) *width = 0;
		if (height) *height = 0;
	}
}

#endif
void platform_input_read(struct platform_input_state *state, BOOL consume_motion)
{
	pthread_mutex_lock(&input_lock);
	*state = input_state;
	if (consume_motion)
	{
		int scancode;

		for (scancode = 0; scancode < SDL_SCANCODE_COUNT; scancode++)
		{
			state->keys[scancode] |= keys_pressed[scancode];
			keys_pressed[scancode] = 0;
		}
	}
	if (consume_motion)
	{
		input_state.mouse_dx = 0;
		input_state.mouse_dy = 0;
		input_state.mouse_wheel = 0;
		input_state.pause_pressed = FALSE;
		input_state.menu_back_pressed = FALSE;
	}
	pthread_mutex_unlock(&input_lock);
}
