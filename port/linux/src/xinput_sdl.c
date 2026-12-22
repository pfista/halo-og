/*
XINPUT_SDL.C

Xbox controllers and the debug keyboard for the Linux build.

Port 0 is always connected: it is the keyboard and mouse, merged with the
first SDL gamepad when one is present. Further SDL gamepads take ports 1-3.

Keyboard and mouse (port 0) are configured in [bindings] in config.toml
(input_bindings.def holds each port's defaults). Mouse motion aims directly
(see halo_linux_mouse_look).

In the menus the mouse is free and drives a pointer instead
(port/linux/include/halo_ui_pointer.h, source/interface/ui_widget.c): its
motion, buttons and wheel do not reach the controller then.

Mouse aim does not go through the right stick: the game's look code asks
halo_linux_mouse_look for the motion since its last call and adds it to the
stick's facing change, so aiming is direct rather than rate based.

The game's debug keyboard exists only for the console. Its configured key
is translated into Xbox backquote and always reaches the queue; everything else only while
the console is open, since the game also polls a few keys directly (escape
returns to the main menu). While the console is open the keyboard does not
drive the controller.
*/

#include "platform.h"
#include "sdl_platform.h"
#include "port_config.h"
#include "input_bindings.h"
#include "../include/controller_settings.h"

#include <SDL3/SDL.h>
#include <math.h>
#include <stdlib.h>
#include <string.h>

#define PORT_COUNT 4
#define VK_OEM_3_BACKQUOTE 0xc0

/* ---------- game hooks */

/* main/console.c */
extern unsigned char console_is_active(void);

/* ---------- device tables */

XPP_DEVICE_TYPE XDEVICE_TYPE_GAMEPAD_TABLE;
XPP_DEVICE_TYPE XDEVICE_TYPE_MEMORY_UNIT_TABLE;
XPP_DEVICE_TYPE XDEVICE_TYPE_DEBUG_KEYBOARD_TABLE;

struct controller
{
	BOOL open;
	DWORD packet_number;
	XINPUT_GAMEPAD previous;
};

static struct controller controllers[PORT_COUNT];
static unsigned controller_physical_axis_flags[PORT_COUNT];
static struct halo_menu_navigation_state menu_navigation_states[PORT_COUNT];
static BOOL menu_navigation_valid[PORT_COUNT];
static struct controller keyboard_device;
static DWORD reported_gamepads = 0;
static BOOL reported_keyboard = FALSE;

struct rumble_state
{
	WORD desired_left;
	WORD desired_right;
	BOOL dirty;
	WORD applied_left;
	WORD applied_right;
	SDL_Gamepad *applied_gamepad;
	Uint64 last_applied_ms;
};
static pthread_mutex_t rumble_lock = PTHREAD_MUTEX_INITIALIZER;
static struct rumble_state rumble_states[PORT_COUNT];

#define RUMBLE_DURATION_MS 100
#define RUMBLE_REFRESH_MS 50

static void rumble_reset_port(int port)
{
	if (port < 0 || port >= PORT_COUNT)
		return;
	pthread_mutex_lock(&rumble_lock);
	memset(&rumble_states[port], 0, sizeof(rumble_states[port]));
	pthread_mutex_unlock(&rumble_lock);
}

/* Called strictly on the main thread during XInputGetState() after SDL events
are pumped. Avoids off-thread SDL gamepad calls and skips redundant zero-rumble
writes when motors are already stopped. */
static void rumble_apply_port(int port, SDL_Gamepad *gamepad)
{
	WORD left, right;
	BOOL should_send = FALSE;
	Uint32 duration = 0;
	Uint64 now;

	if (port < 0 || port >= PORT_COUNT)
		return;
	if (!gamepad)
	{
		pthread_mutex_lock(&rumble_lock);
		rumble_states[port].applied_gamepad = NULL;
		rumble_states[port].applied_left = 0;
		rumble_states[port].applied_right = 0;
		rumble_states[port].last_applied_ms = 0;
		pthread_mutex_unlock(&rumble_lock);
		return;
	}
	now = SDL_GetTicks();
	pthread_mutex_lock(&rumble_lock);
	if (rumble_states[port].applied_gamepad != gamepad)
	{
		rumble_states[port].applied_gamepad = gamepad;
		rumble_states[port].applied_left = 0;
		rumble_states[port].applied_right = 0;
		rumble_states[port].last_applied_ms = 0;
	}
	left = rumble_states[port].desired_left;
	right = rumble_states[port].desired_right;
	if (left == 0 && right == 0)
	{
		if (rumble_states[port].applied_left != 0 || rumble_states[port].applied_right != 0)
		{
			should_send = TRUE;
			duration = 0;
		}
	}
	else if (rumble_states[port].dirty ||
		left != rumble_states[port].applied_left ||
		right != rumble_states[port].applied_right ||
		now - rumble_states[port].last_applied_ms >= RUMBLE_REFRESH_MS)
	{
		should_send = TRUE;
		duration = RUMBLE_DURATION_MS;
	}
	rumble_states[port].dirty = FALSE;
	if (should_send)
	{
		rumble_states[port].applied_left = left;
		rumble_states[port].applied_right = right;
		rumble_states[port].last_applied_ms = now;
	}
	pthread_mutex_unlock(&rumble_lock);

	if (should_send)
		SDL_RumbleGamepad(gamepad, left, right, duration);
}

/* ---------- mouse */

static pthread_mutex_t mouse_lock = PTHREAD_MUTEX_INITIALIZER;
static float mouse_pending_x, mouse_pending_y;
static unsigned long mouse_polls_unconsumed = 0;
static float mouse_wheel_accumulated = 0.0f;
/* the wheel's switch (wheel_update): when the wheel last moved, until when
Y is held, and whether a scroll is under way */
static Uint64 wheel_moved_ms = 0;
static Uint64 wheel_press_until_ms = 0;
static BOOL wheel_scrolling = FALSE;
/* when port 0's aim last moved, by the mouse and by its physical look stick axes
(halo_linux_mouse_aiming) */
static Uint64 mouse_aimed_ms = 0;
static Uint64 stick_aimed_ms = 0;

static float mouse_sensitivity(void)
{
	static float sensitivity = -1.0f;

	if (sensitivity < 0.0f)
	{
		sensitivity = (float)config_real("input.mouse_sensitivity");
		if (sensitivity <= 0.0f)
			sensitivity = 1.0f;
	}
	return sensitivity;
}

/* radians of yaw and pitch for the mouse motion since the last call; the
game adds these to the facing change of the player on gamepad 0 */
int halo_linux_mouse_look(short gamepad_index, float *yaw, float *pitch)
{
	/* radians per pixel of relative motion at sensitivity 1 */
	const float scale = 0.0022f;
	static int invert = -1;
	float x, y;

	*yaw = 0.0f;
	*pitch = 0.0f;
	if (gamepad_index != 0)
		return FALSE;
	if (invert < 0)
		invert = config_boolean("input.invert_mouse");
	pthread_mutex_lock(&mouse_lock);
	x = mouse_pending_x;
	y = mouse_pending_y;
	mouse_pending_x = 0.0f;
	mouse_pending_y = 0.0f;
	mouse_polls_unconsumed = 0;
	pthread_mutex_unlock(&mouse_lock);
	if (x == 0.0f && y == 0.0f)
		return FALSE;
	*yaw = -x * scale * mouse_sensitivity();
	*pitch = (invert ? y : -y) * scale * mouse_sensitivity();
	return TRUE;
}

/* whether the player on the gamepad aims with the mouse (it moved after the
controller look axes last did) and input.mouse_aim_assist is off: then the view's
magnetism leaves them be (player_control.c); the bullets' autoaim stays */
int halo_linux_mouse_aiming(short gamepad_index)
{
	static int aim_assist = -1;
	int aiming;

	if (gamepad_index != 0)
		return FALSE;
	if (aim_assist < 0)
		aim_assist = config_boolean("input.mouse_aim_assist");
	if (aim_assist)
		return FALSE;
	pthread_mutex_lock(&mouse_lock);
	aiming = mouse_aimed_ms != 0 && mouse_aimed_ms >= stick_aimed_ms;
	pthread_mutex_unlock(&mouse_lock);
	return aiming;
}

/* collects the motion the game has not asked for yet; motion that nobody
consumes for a few polls (menus, cutscenes) is dropped so it cannot jerk
the view later */
static void mouse_poll(const struct platform_input_state *input)
{
	pthread_mutex_lock(&mouse_lock);
	if (++mouse_polls_unconsumed > 4)
	{
		mouse_pending_x = 0.0f;
		mouse_pending_y = 0.0f;
	}
	if (!input->mouse_released && !input->ui_pointer)
	{
		mouse_pending_x += input->mouse_dx;
		mouse_pending_y += input->mouse_dy;
		if (input->mouse_dx != 0.0f || input->mouse_dy != 0.0f)
			mouse_aimed_ms = SDL_GetTicks();
		mouse_wheel_accumulated += input->mouse_wheel;
		if (input->mouse_wheel != 0.0f)
			wheel_moved_ms = SDL_GetTicks();
	}
	else
	{
		mouse_pending_x = mouse_pending_y = mouse_wheel_accumulated = 0.0f;
		wheel_press_until_ms = 0;
	}
	pthread_mutex_unlock(&mouse_lock);
}

/* ---------- keyboard and mouse as a controller */

static BYTE analog(BOOL down)
{
	return down ? 0xff : 0x00;
}

/* The keys held when the console opens or closes count as up until let go
of: the Escape or Enter that closes it does not also pause the game, back
out of a menu or fire. */
static void keys_held_over_console(struct platform_input_state *input)
{
	static unsigned char held[SDL_SCANCODE_COUNT];
	static int console = -1;
	int active = console_is_active() != 0;
	int scancode;

	/* (the first look: a key held as the game starts is the game's) */
	if (console < 0)
		console = active;
	if (console != active)
	{
		console = active;
		memcpy(held, input->keys, sizeof(held));
	}
	for (scancode = 0; scancode < SDL_SCANCODE_COUNT; scancode++)
	{
		if (!input->keys[scancode])
			held[scancode] = 0;
		else if (held[scancode])
			input->keys[scancode] = 0;
	}
}

static void keyboard_gamepad(const struct platform_input_state *input, XINPUT_GAMEPAD *pad)
{
	const unsigned char *k = input->keys;
	const unsigned char *m = input->mouse_released ? NULL : input->mouse_buttons;
	int wheel = !input->mouse_released && SDL_GetTicks() < wheel_press_until_ms;
	int x = 0, y = 0;
	unsigned char gameplay_keys[SDL_SCANCODE_COUNT];
	int index;

#if defined(HALO_MACOS) && !defined(HALO_IOS)
	if (input->pause_pressed) pad->wButtons |= XINPUT_GAMEPAD_START;
	if (input->menu_back_pressed) pad->bAnalogButtons[XINPUT_GAMEPAD_B] = 0xff;
	/* A free cursor cannot leave keyboard movement/fire running. Menu
	   navigation remains available; physical controllers are independent. */
	if (input->mouse_released && !input->ui_pointer)
		return;
#endif

	/* Console and mouse-release hotkeys are consumed, even if a controller
	action is also assigned that key. */
	memcpy(gameplay_keys, k, sizeof(gameplay_keys));
#if defined(HALO_MACOS) && !defined(HALO_IOS)
	gameplay_keys[SDL_SCANCODE_ESCAPE] = 0;
#endif
	for (index = 1; index < SDL_SCANCODE_COUNT; index++)
		if (gameplay_keys[index] && (input_binding_matches_key(_binding_console, (SDL_Scancode)index) ||
			input_binding_matches_key(_binding_release_mouse, (SDL_Scancode)index))) gameplay_keys[index] = 0;
	k = gameplay_keys;

#define HELD(action) input_binding_down(_binding_##action, k, m, wheel)

	if (HELD(move_right)) x++;
	if (HELD(move_left)) x--;
	if (HELD(move_forward)) y++;
	if (HELD(move_back)) y--;
	if (x || y)
	{
		if (HELD(crouch))
		{
			/* Crouched keyboard movement must stay below player_control.c's 0.98
			 * grounded crouch cutoff after input_xbox.c's 9000 dead zone and
			 * input_abstraction.c's square-projection scale (sqrt(2) on diagonals).
			 * Target 0.97 throttle magnitude on both cardinals and diagonals. */
			float axis = (x && y) ? (0.97f * 0.5f) : 0.97f;
			SHORT magnitude = (SHORT)(9000 + axis * (32767 - 9000));

			pad->sThumbLX = (SHORT)(x * magnitude);
			pad->sThumbLY = (SHORT)(y * magnitude);
		}
		else
		{
			/* full deflection, diagonals on the unit circle */
			float length = (x && y) ? 0.70710678f : 1.0f;

			pad->sThumbLX = (SHORT)(x * 32767 * length);
			pad->sThumbLY = (SHORT)(y * 32767 * length);
		}
	}

	if (HELD(dpad_up)) pad->wButtons |= XINPUT_GAMEPAD_DPAD_UP;
	if (HELD(dpad_down)) pad->wButtons |= XINPUT_GAMEPAD_DPAD_DOWN;
	if (HELD(dpad_left)) pad->wButtons |= XINPUT_GAMEPAD_DPAD_LEFT;
	if (HELD(dpad_right)) pad->wButtons |= XINPUT_GAMEPAD_DPAD_RIGHT;
	if (HELD(start)) pad->wButtons |= XINPUT_GAMEPAD_START;
	if (HELD(select)) pad->wButtons |= XINPUT_GAMEPAD_BACK;
	if (HELD(crouch)) pad->wButtons |= XINPUT_GAMEPAD_LEFT_THUMB;
	if (HELD(zoom)) pad->wButtons |= XINPUT_GAMEPAD_RIGHT_THUMB;
	pad->bAnalogButtons[XINPUT_GAMEPAD_A] |= analog(HELD(a));
	pad->bAnalogButtons[XINPUT_GAMEPAD_B] |= analog(HELD(b));
	pad->bAnalogButtons[XINPUT_GAMEPAD_X] |= analog(HELD(x));
	pad->bAnalogButtons[XINPUT_GAMEPAD_Y] |= analog(HELD(y));
	pad->bAnalogButtons[XINPUT_GAMEPAD_WHITE] |= analog(HELD(white));
	pad->bAnalogButtons[XINPUT_GAMEPAD_BLACK] |= analog(HELD(black));
	pad->bAnalogButtons[XINPUT_GAMEPAD_LEFT_TRIGGER] |= analog(HELD(left_trigger));
	pad->bAnalogButtons[XINPUT_GAMEPAD_RIGHT_TRIGGER] |= analog(HELD(right_trigger));
#undef HELD
}

/* Faster consumes keyboard navigation as ordered key transitions. Keep the
 * remaining binding sources separate so a key cannot also move the merged
 * D-pad/left stick, while mouse bindings and physical controllers still work. */
static void keyboard_navigation_gamepad(const struct platform_input_state *input, XINPUT_GAMEPAD *pad)
{
	const unsigned char *m = input->mouse_released ? NULL : input->mouse_buttons;
	int wheel = !input->mouse_released && SDL_GetTicks() < wheel_press_until_ms;
	int x = 0, y = 0;

#if defined(HALO_MACOS) && !defined(HALO_IOS)
	if (input->mouse_released && !input->ui_pointer)
		return;
#endif
#define HELD(action) input_binding_down(_binding_##action, NULL, m, wheel)
	if (HELD(move_right)) x++;
	if (HELD(move_left)) x--;
	if (HELD(move_forward)) y++;
	if (HELD(move_back)) y--;
	if (x || y)
	{
		float length = (x && y) ? 0.70710678f : 1.0f;

		pad->sThumbLX = (SHORT)(x * 32767 * length);
		pad->sThumbLY = (SHORT)(y * 32767 * length);
	}
	if (HELD(dpad_up)) pad->wButtons |= XINPUT_GAMEPAD_DPAD_UP;
	if (HELD(dpad_down)) pad->wButtons |= XINPUT_GAMEPAD_DPAD_DOWN;
	if (HELD(dpad_left)) pad->wButtons |= XINPUT_GAMEPAD_DPAD_LEFT;
	if (HELD(dpad_right)) pad->wButtons |= XINPUT_GAMEPAD_DPAD_RIGHT;
#undef HELD
}

/* A scroll of the wheel switches weapons once: it holds Y for WHEEL_PRESS_MS
once the wheel has turned a notch, and the scroll lasts until the wheel has
been still for WHEEL_SCROLL_GAP_MS. One notch often arrives as several events
over a few tens of milliseconds (high-resolution and smooth-scrolling
wheels), and one flick turns several notches; switching for each would bring
the same weapon straight back. Timed in milliseconds, not polls: polls come
once a frame, at the display's refresh rate. */
#define WHEEL_PRESS_MS 50
#define WHEEL_SCROLL_GAP_MS 200

/* debug.test_input "bot:<seed>": a scripted player for the automated
network tests (port/linux/game/network_test.c), different for each seed:
it walks and strafes in circles, turns, fires every few seconds, jumps now
and then and throws a grenade every seven seconds; "sound:<seed>" adds
ordinary switch/reload presses for sound-rule validation; "look:<seed>" stands
still, only turning and looking up and down (where remote players aim and
whether they stand); "press:<seconds>=<button>,..." presses each button
(test_input_press's names) that many seconds after the game started, which
walks the menus of a machine with no script console to reach (a phone) */
int test_input_press(const char *name);
static int test_input_holding_action;
static Uint64 test_input_holding_action_since;

/* the automated tests (port/linux/game/network_test.c): the scripted player
stands still, holding the action button (X: picking up, swapping weapons)
after a second */
void test_input_hold_action(int hold)
{
	if (hold && !test_input_holding_action)
		test_input_holding_action_since = SDL_GetTicks();
	test_input_holding_action = hold;
}

static unsigned test_input_gamepad(XINPUT_GAMEPAD *pad)
{
	static int checked;
	static int seed = -1;
	static int looking;
	static int sound_events;
	static const char *presses;
	double t;

	if (!checked)
	{
		const char *setting = config_string("debug.test_input");

		checked = 1;
		if (!strncmp(setting, "bot:", 4))
			seed = atoi(setting + 4);
		else if (!strcmp(setting, "bot"))
			seed = 0;
		else if (!strncmp(setting, "sound:", 6))
		{
			seed = atoi(setting + 6);
			sound_events = 1;
		}
		else if (!strncmp(setting, "look:", 5))
		{
			seed = atoi(setting + 5);
			looking = 1;
		}
		else if (!strncmp(setting, "press:", 6))
			presses = setting + 6;
	}
	/* the presses whose time has come, in order */
	while (presses && *presses)
	{
		char name[32];
		char *end;
		double at = strtod(presses, &end);
		size_t length;

		if (*end != '=')
		{
			presses = NULL;
			break;
		}
		if ((double)SDL_GetTicks() / 1000.0 < at)
			break;
		length = strcspn(end + 1, ",");
		if (length < sizeof(name))
		{
			memcpy(name, end + 1, length);
			name[length] = 0;
			test_input_press(name);
		}
		presses = end + 1 + length;
		if (*presses == ',')
			presses++;
	}
	if (test_input_holding_action)
	{
		/* (standing still, the button held from a second on) */
		if (SDL_GetTicks() - test_input_holding_action_since >= 1000)
			pad->bAnalogButtons[XINPUT_GAMEPAD_X] = 255;
		return 0;
	}
	if (seed < 0)
		return 0;
	t = (double)SDL_GetTicks() / 1000.0 + seed * 1.7;
	if (looking)
	{
		pad->sThumbRX = (SHORT)(sin(t * 0.5) * 14000.0);
		pad->sThumbRY = (SHORT)(sin(t * 0.3) * 32000.0);
		return 4u | 8u; /* Script writes right X/Y. */
	}
	pad->sThumbLY = (SHORT)(sin(t * 0.9) * 32000.0);
	pad->sThumbLX = (SHORT)(cos(t * 0.6 + seed) * 20000.0);
	pad->sThumbRX = (SHORT)(sin(t * 0.4) * 14000.0);
	if (fmod(t, 3.0) < 0.3)
		pad->bAnalogButtons[XINPUT_GAMEPAD_RIGHT_TRIGGER] = 255;
	if (fmod(t, 5.0) < 0.1)
		pad->bAnalogButtons[XINPUT_GAMEPAD_A] = 255;
	if (fmod(t, 7.0) < 0.2)
		pad->bAnalogButtons[XINPUT_GAMEPAD_LEFT_TRIGGER] = 255;
	if (sound_events)
	{
		if (fmod(t, 11.0) < 0.2)
			pad->bAnalogButtons[XINPUT_GAMEPAD_Y] = 255;
		if (fmod(t, 13.0) < 0.2)
			pad->bAnalogButtons[XINPUT_GAMEPAD_X] = 255;
	}
	return 1u | 2u | 4u; /* Script writes left X/Y and right X. */
}

/* Console "press <button>": presses of controller 1 queued for automated
menu checks (tools/menu_layout_check.py), which walk the real menus as a
player would. "rsl" pushes the right stick left, "lt+rsu" does two things at
once and "rsl:800" holds it for 800 ms. Each press is held, then released,
before the next begins. A press lasts until the game has read it several times as well as a minimum
time: a slow frame must not let a press, or the release between two, pass
between two reads unseen. */
#define TEST_PRESS_QUEUE 64
#define TEST_PRESS_READS 3
#define TEST_PRESS_HOLD_MS 60
#define TEST_PRESS_GAP_MS 120

static struct test_press
{
	WORD buttons;
	BYTE analog; /* a bit for each analog button */
	SHORT sticks[4]; /* left x and y, right x and y */
	unsigned hold_ms;
} test_presses[TEST_PRESS_QUEUE];
static unsigned test_press_first, test_press_count;
static unsigned test_press_reads;
static BOOL test_press_released;
static Uint64 test_press_started;

static BOOL test_press_parse(const char *name, struct test_press *press)
{
	static const struct
	{
		const char *name;
		WORD buttons;
		signed char analog;
	} known[] =
	{
		{ "up", XINPUT_GAMEPAD_DPAD_UP, -1 }, { "down", XINPUT_GAMEPAD_DPAD_DOWN, -1 },
		{ "left", XINPUT_GAMEPAD_DPAD_LEFT, -1 }, { "right", XINPUT_GAMEPAD_DPAD_RIGHT, -1 },
		{ "start", XINPUT_GAMEPAD_START, -1 }, { "back", XINPUT_GAMEPAD_BACK, -1 },
		{ "a", 0, XINPUT_GAMEPAD_A }, { "b", 0, XINPUT_GAMEPAD_B },
		{ "x", 0, XINPUT_GAMEPAD_X }, { "y", 0, XINPUT_GAMEPAD_Y },
		{ "lt", 0, XINPUT_GAMEPAD_LEFT_TRIGGER }, { "rt", 0, XINPUT_GAMEPAD_RIGHT_TRIGGER },
		{ "lb", 0, XINPUT_GAMEPAD_BLACK }, { "rb", 0, XINPUT_GAMEPAD_WHITE },
		/* the sticks' clicks: crouch and zoom on the default layout */
		{ "ls", XINPUT_GAMEPAD_LEFT_THUMB, -1 }, { "rs", XINPUT_GAMEPAD_RIGHT_THUMB, -1 },
	};
	static const char directions[] = "lrdu";

	memset(press, 0, sizeof(*press));
	press->hold_ms = TEST_PRESS_HOLD_MS;
	for (;;)
	{
		size_t length = strcspn(name, "+:");
		const char *direction = length == 3 ? strchr(directions, name[2]) : NULL;
		unsigned index;

		for (index = 0; index < sizeof(known) / sizeof(known[0]); index++)
			if (strlen(known[index].name) == length && !strncmp(name, known[index].name, length))
				break;
		if (index < sizeof(known) / sizeof(known[0]))
		{
			press->buttons |= known[index].buttons;
			if (known[index].analog >= 0) press->analog |= (BYTE)(1 << known[index].analog);
		}
		else if (direction && (name[0] == 'l' || name[0] == 'r') && name[1] == 's')
		{
			int way = (int)(direction - directions);
			press->sticks[(name[0] == 'r') * 2 + way / 2] = way % 2 ? 32767 : -32767;
		}
		else return FALSE;
		name += length;
		if (*name != '+') break;
		name++;
	}
	if (*name == ':') press->hold_ms = (unsigned)atoi(name + 1);
	return TRUE;
}

int test_input_press(const char *name)
{
	struct test_press press;

	if (!name || test_press_count >= TEST_PRESS_QUEUE || !test_press_parse(name, &press))
		return 0;
	test_presses[(test_press_first + test_press_count++) % TEST_PRESS_QUEUE] = press;
	return 1;
}

/* the presses still waiting or held, for a script to wait on */
int test_input_presses_pending(void)
{
	return (int)test_press_count;
}

static void test_input_presses(XINPUT_GAMEPAD *pad, XINPUT_GAMEPAD *navigation)
{
	Uint64 now;

	if (!test_press_count)
		return;
	now = SDL_GetTicks();
	if (!test_press_started)
	{
		test_press_started = now ? now : 1;
		test_press_reads = 0;
		test_press_released = FALSE;
	}
	test_press_reads++;
	if (!test_press_released)
	{
		const struct test_press *press = &test_presses[test_press_first];
		int index;

		pad->wButtons |= press->buttons;
		navigation->wButtons |= press->buttons;
		for (index = 0; index < 8; index++)
			if (press->analog & (1 << index)) pad->bAnalogButtons[index] = 255;
		if (press->sticks[0]) pad->sThumbLX = press->sticks[0];
		if (press->sticks[1]) pad->sThumbLY = press->sticks[1];
		if (press->sticks[2]) pad->sThumbRX = press->sticks[2];
		if (press->sticks[3]) pad->sThumbRY = press->sticks[3];
		if (test_press_reads >= TEST_PRESS_READS && now - test_press_started >= press->hold_ms)
		{
			test_press_released = TRUE;
			test_press_started = now ? now : 1;
			test_press_reads = 0;
		}
	}
	else if (test_press_reads >= TEST_PRESS_READS && now - test_press_started >= TEST_PRESS_GAP_MS)
	{
		test_press_first = (test_press_first + 1) % TEST_PRESS_QUEUE;
		test_press_count--;
		test_press_started = 0;
	}
}

static void wheel_update(void)
{
	Uint64 now = SDL_GetTicks();

	pthread_mutex_lock(&mouse_lock);
	if (!wheel_scrolling)
	{
		if (fabsf(mouse_wheel_accumulated) >= 1.0f)
		{
			wheel_scrolling = TRUE;
			wheel_press_until_ms = now + WHEEL_PRESS_MS;
		}
	}
	else if (now >= wheel_press_until_ms && now - wheel_moved_ms >= WHEEL_SCROLL_GAP_MS)
	{
		wheel_scrolling = FALSE;
		mouse_wheel_accumulated = 0.0f;
	}
	pthread_mutex_unlock(&mouse_lock);
}

/* ---------- SDL gamepads */

/* the SDL gamepads in connection order, at most one per port */
static int sdl_gamepads(SDL_Gamepad *gamepads[PORT_COUNT])
{
	SDL_JoystickID *ids;
	int count = 0, index, found = 0;

	memset(gamepads, 0, sizeof(SDL_Gamepad *) * PORT_COUNT);
	ids = SDL_GetGamepads(&count);
	if (!ids)
		return 0;
#ifdef HALO_ANDROID
	{
		/* Android can list input devices with a few gamepad buttons (the
		emulator's keyboard, some phones' key devices) as generic gamepads:
		recognised controllers take the first ports */
		int pass;

		for (pass = 0; pass < 2; pass++)
		{
			for (index = 0; index < count && found < PORT_COUNT; index++)
			{
				SDL_Gamepad *gamepad = SDL_GetGamepadFromID(ids[index]);
				SDL_GamepadType type;
				BOOL recognised;

				if (!gamepad)
					continue;
				type = SDL_GetGamepadType(gamepad);
				recognised = type != SDL_GAMEPAD_TYPE_UNKNOWN && type != SDL_GAMEPAD_TYPE_STANDARD;
				if (recognised == (pass == 0))
					gamepads[found++] = gamepad;
			}
		}
	}
#else
	for (index = 0; index < count && found < PORT_COUNT; index++)
	{
		SDL_Gamepad *gamepad = SDL_GetGamepadFromID(ids[index]);

		if (gamepad)
			gamepads[found++] = gamepad;
	}
#endif
	SDL_free(ids);
	return found;
}

static unsigned controller_physical_axis_mask(XINPUT_GAMEPAD const *physical,
	XINPUT_GAMEPAD const *synthetic)
{
	unsigned mask = 0;
	/* The established merge uses strictly greater raw deflection. Ties retain
	 * keyboard/script input, whose response remains at the original 9000. */
	if (abs(physical->sThumbLX) > abs(synthetic->sThumbLX)) mask |= HALO_CONTROLLER_AXIS_LEFT_X;
	if (abs(physical->sThumbLY) > abs(synthetic->sThumbLY)) mask |= HALO_CONTROLLER_AXIS_LEFT_Y;
	if (abs(physical->sThumbRX) > abs(synthetic->sThumbRX)) mask |= HALO_CONTROLLER_AXIS_RIGHT_X;
	if (abs(physical->sThumbRY) > abs(synthetic->sThumbRY)) mask |= HALO_CONTROLLER_AXIS_RIGHT_Y;
	return mask;
}

static SHORT stick(Sint16 value, BOOL flip)
{
	int result = flip ? -(int)value - 1 : value;

	/* The asymmetric Xbox endpoints need the -1, but neutral must stay zero
	 * when a user deliberately selects a zero dead zone. */
	if (value == 0) return 0;
	if (result < -32768) result = -32768;
	if (result > 32767) result = 32767;
	return (SHORT)result;
}

static inline void merge_gamepad_state(XINPUT_GAMEPAD const *physical, XINPUT_GAMEPAD *pad)
{
	int index;
	pad->wButtons |= physical->wButtons;
	for (index = 0; index < 8; index++)
		if (physical->bAnalogButtons[index] > pad->bAnalogButtons[index])
			pad->bAnalogButtons[index] = physical->bAnalogButtons[index];
	if (abs(physical->sThumbLX) > abs(pad->sThumbLX)) pad->sThumbLX = physical->sThumbLX;
	if (abs(physical->sThumbLY) > abs(pad->sThumbLY)) pad->sThumbLY = physical->sThumbLY;
	if (abs(physical->sThumbRX) > abs(pad->sThumbRX)) pad->sThumbRX = physical->sThumbRX;
	if (abs(physical->sThumbRY) > abs(pad->sThumbRY)) pad->sThumbRY = physical->sThumbRY;
}

static void merge_button(XINPUT_GAMEPAD *pad, int analog_index, BOOL down)
{
	if (down)
		pad->bAnalogButtons[analog_index] = 0xff;
}

static void sdl_gamepad_state(SDL_Gamepad *gamepad, XINPUT_GAMEPAD *pad)
{
	static const struct
	{
		SDL_GamepadButton button;
		WORD mask;
	} digital[] =
	{
		{ SDL_GAMEPAD_BUTTON_DPAD_UP, XINPUT_GAMEPAD_DPAD_UP },
		{ SDL_GAMEPAD_BUTTON_DPAD_DOWN, XINPUT_GAMEPAD_DPAD_DOWN },
		{ SDL_GAMEPAD_BUTTON_DPAD_LEFT, XINPUT_GAMEPAD_DPAD_LEFT },
		{ SDL_GAMEPAD_BUTTON_DPAD_RIGHT, XINPUT_GAMEPAD_DPAD_RIGHT },
		{ SDL_GAMEPAD_BUTTON_START, XINPUT_GAMEPAD_START },
		{ SDL_GAMEPAD_BUTTON_BACK, XINPUT_GAMEPAD_BACK },
		{ SDL_GAMEPAD_BUTTON_LEFT_STICK, XINPUT_GAMEPAD_LEFT_THUMB },
		{ SDL_GAMEPAD_BUTTON_RIGHT_STICK, XINPUT_GAMEPAD_RIGHT_THUMB },
	};
	XINPUT_GAMEPAD physical = {0};
	XINPUT_GAMEPAD *combined = pad;
	int index;
	int left_trigger, right_trigger;
	SHORT value;
	pad = &physical;

	for (index = 0; index < (int)(sizeof(digital) / sizeof(digital[0])); index++)
	{
		if (SDL_GetGamepadButton(gamepad, digital[index].button))
			pad->wButtons |= digital[index].mask;
	}
	merge_button(pad, XINPUT_GAMEPAD_A, SDL_GetGamepadButton(gamepad, SDL_GAMEPAD_BUTTON_SOUTH));
	merge_button(pad, XINPUT_GAMEPAD_B, SDL_GetGamepadButton(gamepad, SDL_GAMEPAD_BUTTON_EAST));
	merge_button(pad, XINPUT_GAMEPAD_X, SDL_GetGamepadButton(gamepad, SDL_GAMEPAD_BUTTON_WEST));
	merge_button(pad, XINPUT_GAMEPAD_Y, SDL_GetGamepadButton(gamepad, SDL_GAMEPAD_BUTTON_NORTH));
	/* Modern Duke controls: left bumper switches grenades (Xbox black),
	 * right bumper toggles the flashlight (Xbox white). */
	merge_button(pad, XINPUT_GAMEPAD_BLACK, SDL_GetGamepadButton(gamepad, SDL_GAMEPAD_BUTTON_LEFT_SHOULDER));
	merge_button(pad, XINPUT_GAMEPAD_WHITE, SDL_GetGamepadButton(gamepad, SDL_GAMEPAD_BUTTON_RIGHT_SHOULDER));

	left_trigger = SDL_GetGamepadAxis(gamepad, SDL_GAMEPAD_AXIS_LEFT_TRIGGER) * 255 / 32767;
	right_trigger = SDL_GetGamepadAxis(gamepad, SDL_GAMEPAD_AXIS_RIGHT_TRIGGER) * 255 / 32767;
	if (left_trigger > pad->bAnalogButtons[XINPUT_GAMEPAD_LEFT_TRIGGER])
		pad->bAnalogButtons[XINPUT_GAMEPAD_LEFT_TRIGGER] = (BYTE)left_trigger;
	if (right_trigger > pad->bAnalogButtons[XINPUT_GAMEPAD_RIGHT_TRIGGER])
		pad->bAnalogButtons[XINPUT_GAMEPAD_RIGHT_TRIGGER] = (BYTE)right_trigger;

	/* a stick only overrides the keyboard when it is pushed further */
	value = stick(SDL_GetGamepadAxis(gamepad, SDL_GAMEPAD_AXIS_LEFTX), FALSE);
	if (abs(value) > abs(pad->sThumbLX)) pad->sThumbLX = value;
	value = stick(SDL_GetGamepadAxis(gamepad, SDL_GAMEPAD_AXIS_LEFTY), TRUE);
	if (abs(value) > abs(pad->sThumbLY)) pad->sThumbLY = value;
	value = stick(SDL_GetGamepadAxis(gamepad, SDL_GAMEPAD_AXIS_RIGHTX), FALSE);
	if (abs(value) > abs(pad->sThumbRX)) pad->sThumbRX = value;
	value = stick(SDL_GetGamepadAxis(gamepad, SDL_GAMEPAD_AXIS_RIGHTY), TRUE);
	if (abs(value) > abs(pad->sThumbRY)) pad->sThumbRY = value;
	merge_gamepad_state(&physical, combined);
}

/* ---------- XAPI */

VOID WINAPI XInitDevices(DWORD preallocation_type_count, PXDEVICE_PREALLOC_TYPE preallocation_types)
{
	(void)preallocation_type_count;
	(void)preallocation_types;
	platform_sdl_initialize();
}

static DWORD connected_gamepads(void)
{
	SDL_Gamepad *gamepads[PORT_COUNT];
	int count = sdl_gamepads(gamepads);
	DWORD mask = XDEVICE_PORT0_MASK;
	int port;

	/* the first pad shares port 0 with the keyboard */
	for (port = 1; port < count; port++)
		mask |= 1UL << port;
	return mask;
}

BOOL WINAPI XGetDeviceChanges(PXPP_DEVICE_TYPE device_type, PDWORD insertions, PDWORD removals)
{
	*insertions = 0;
	*removals = 0;
	if (device_type == XDEVICE_TYPE_GAMEPAD)
	{
		DWORD connected = connected_gamepads();

		*insertions = connected & ~reported_gamepads;
		*removals = reported_gamepads & ~connected;
		reported_gamepads = connected;
	}
	else if (device_type == XDEVICE_TYPE_DEBUG_KEYBOARD)
	{
		if (!reported_keyboard)
		{
			*insertions = 1;
			reported_keyboard = TRUE;
		}
	}
	return *insertions || *removals;
}

HANDLE WINAPI XInputOpen(PXPP_DEVICE_TYPE device_type, DWORD port, DWORD slot,
	PXINPUT_POLLING_PARAMETERS polling_parameters)
{
	(void)slot;
	(void)polling_parameters;
	if (device_type == XDEVICE_TYPE_GAMEPAD && port < PORT_COUNT)
	{
		memset(&controllers[port], 0, sizeof(controllers[port]));
		controllers[port].open = TRUE;
		controller_physical_axis_flags[port] = 0;
		memset(&menu_navigation_states[port], 0, sizeof(menu_navigation_states[port]));
		menu_navigation_valid[port] = FALSE;
		rumble_reset_port((int)port);
		return (HANDLE)&controllers[port];
	}
	if (device_type == XDEVICE_TYPE_DEBUG_KEYBOARD && port == 0)
	{
		keyboard_device.open = TRUE;
		return (HANDLE)&keyboard_device;
	}
	SetLastError(ERROR_DEVICE_NOT_CONNECTED);
	return NULL;
}

VOID WINAPI XInputClose(HANDLE device)
{
	struct controller *controller = (struct controller *)device;
	int port;

	for (port = 0; port < PORT_COUNT; port++)
	{
		if (controller == &controllers[port])
		{
			rumble_reset_port(port);
			break;
		}
	}
	if (controller)
		controller->open = FALSE;
}

static int controller_port(HANDLE device)
{
	int port;

	for (port = 0; port < PORT_COUNT; port++)
	{
		if (device == (HANDLE)&controllers[port] && controllers[port].open)
			return port;
	}
	return -1;
}

/* whether A is held on the keyboard, where it jumps, and not on a controller:
Forge flies up with the one and takes hold with the other */
static BOOL keyboard_jump;

int halo_linux_keyboard_jump(short gamepad_index)
{
	return gamepad_index == 0 && keyboard_jump;
}

unsigned halo_controller_physical_axes(short gamepad_index)
{
	return gamepad_index >= 0 && gamepad_index < PORT_COUNT && controllers[gamepad_index].open ?
		controller_physical_axis_flags[gamepad_index] : 0;
}

int halo_menu_navigation_read(short gamepad_index, struct halo_menu_navigation_state *state)
{
	if (gamepad_index < 0 || gamepad_index >= PORT_COUNT ||
		!controllers[gamepad_index].open || !menu_navigation_valid[gamepad_index])
		return FALSE;
	*state = menu_navigation_states[gamepad_index];
	return TRUE;
}

DWORD WINAPI XInputGetState(HANDLE device, PXINPUT_STATE state)
{
	int port = controller_port(device);
	SDL_Gamepad *gamepads[PORT_COUNT];
	XINPUT_GAMEPAD navigation = {0};
	unsigned navigation_physical_axes = 0;
	int count;

	memset(state, 0, sizeof(*state));
	if (port < 0)
		return ERROR_DEVICE_NOT_CONNECTED;
	controller_physical_axis_flags[port] = 0;
	platform_pump_events();
	count = sdl_gamepads(gamepads);
#ifndef CONTROLLER_BACKEND_FIXTURE
	rumble_apply_port(port, port < count ? gamepads[port] : NULL);
#endif
	if (port == 0)
	{
		struct platform_input_state input;

		platform_input_read(&input, TRUE);
		mouse_poll(&input);
		wheel_update();
		keys_held_over_console(&input);
		if (!console_is_active())
		{
			keyboard_gamepad(&input, &state->Gamepad);
			keyboard_navigation_gamepad(&input, &navigation);
		}
		keyboard_jump = state->Gamepad.bAnalogButtons[XINPUT_GAMEPAD_A] != 0;
		if (count > 0)
		{
			XINPUT_GAMEPAD physical = {0};
			sdl_gamepad_state(gamepads[0], &physical);
			controller_physical_axis_flags[0] = controller_physical_axis_mask(&physical, &state->Gamepad);
			navigation_physical_axes = controller_physical_axis_mask(&physical, &navigation);
			merge_gamepad_state(&physical, &state->Gamepad);
			merge_gamepad_state(&physical, &navigation);
		}
		{
			unsigned scripted_axes = test_input_gamepad(&state->Gamepad);

			controller_physical_axis_flags[0] &= ~scripted_axes;
			navigation_physical_axes &= ~scripted_axes;
			if (scripted_axes & HALO_CONTROLLER_AXIS_LEFT_X) navigation.sThumbLX = state->Gamepad.sThumbLX;
			if (scripted_axes & HALO_CONTROLLER_AXIS_LEFT_Y) navigation.sThumbLY = state->Gamepad.sThumbLY;
			if (scripted_axes & HALO_CONTROLLER_AXIS_RIGHT_X) navigation.sThumbRX = state->Gamepad.sThumbRX;
			if (scripted_axes & HALO_CONTROLLER_AXIS_RIGHT_Y) navigation.sThumbRY = state->Gamepad.sThumbRY;
		}
		test_input_presses(&state->Gamepad, &navigation);
		if (halo_controller_look_active(0,
			controller_physical_axis_flags[0] & HALO_CONTROLLER_AXIS_LEFT_X ? state->Gamepad.sThumbLX : 0,
			controller_physical_axis_flags[0] & HALO_CONTROLLER_AXIS_LEFT_Y ? state->Gamepad.sThumbLY : 0,
			controller_physical_axis_flags[0] & HALO_CONTROLLER_AXIS_RIGHT_X ? state->Gamepad.sThumbRX : 0,
			controller_physical_axis_flags[0] & HALO_CONTROLLER_AXIS_RIGHT_Y ? state->Gamepad.sThumbRY : 0))
		{
			pthread_mutex_lock(&mouse_lock);
			stick_aimed_ms = SDL_GetTicks();
			pthread_mutex_unlock(&mouse_lock);
		}
	}
	else if (port < count)
	{
		sdl_gamepad_state(gamepads[port], &state->Gamepad);
		controller_physical_axis_flags[port] = 15u;
		navigation = state->Gamepad;
		navigation_physical_axes = 15u;
	}
	menu_navigation_states[port].dpad = navigation.wButtons &
		(XINPUT_GAMEPAD_DPAD_UP | XINPUT_GAMEPAD_DPAD_DOWN | XINPUT_GAMEPAD_DPAD_LEFT | XINPUT_GAMEPAD_DPAD_RIGHT);
	menu_navigation_states[port].left_x = navigation.sThumbLX;
	menu_navigation_states[port].left_y = navigation.sThumbLY;
	menu_navigation_states[port].right_x = navigation.sThumbRX;
	menu_navigation_states[port].right_y = navigation.sThumbRY;
	menu_navigation_states[port].physical_axes = navigation_physical_axes;
	menu_navigation_valid[port] = TRUE;

	if (memcmp(&state->Gamepad, &controllers[port].previous, sizeof(state->Gamepad)))
	{
		controllers[port].packet_number++;
		controllers[port].previous = state->Gamepad;
	}
	state->dwPacketNumber = controllers[port].packet_number;
	return ERROR_SUCCESS;
}

DWORD WINAPI XInputSetState(HANDLE device, PXINPUT_FEEDBACK feedback)
{
	int port = controller_port(device);

	if (!feedback)
		return ERROR_INVALID_PARAMETER;
	feedback->Header.dwStatus = ERROR_SUCCESS;
	if (port < 0)
		return ERROR_DEVICE_NOT_CONNECTED;
	/* Record desired motor speeds without touching SDL off-thread. The main
	thread applies changes during XInputGetState() and suppresses repeated
	zero-rumble writes when motors are already stopped. */
	pthread_mutex_lock(&rumble_lock);
	rumble_states[port].desired_left = feedback->Rumble.wLeftMotorSpeed;
	rumble_states[port].desired_right = feedback->Rumble.wRightMotorSpeed;
	rumble_states[port].dirty = TRUE;
	pthread_mutex_unlock(&rumble_lock);
	return ERROR_SUCCESS;
}

DWORD WINAPI XInputDebugInitKeyboardQueue(PXINPUT_DEBUG_KEYQUEUE_PARAMETERS parameters)
{
	(void)parameters;
	return ERROR_SUCCESS;
}

DWORD WINAPI XInputDebugGetKeystroke(PXINPUT_DEBUG_KEYSTROKE keystroke)
{
	struct platform_keystroke next;

	memset(keystroke, 0, sizeof(*keystroke));
	while (platform_next_keystroke(&next))
	{
		BOOL key_up = (next.flags & XINPUT_DEBUG_KEYSTROKE_FLAG_KEYUP) != 0;

		/* key ups always pass, so no key is left latched down */
		if (key_up || next.virtual_key == VK_OEM_3_BACKQUOTE || console_is_active())
		{
			keystroke->VirtualKey = next.virtual_key;
			keystroke->Ascii = next.ascii;
			keystroke->Flags = next.flags;
			return ERROR_SUCCESS;
		}
	}
	return ERROR_HANDLE_EOF;
}
