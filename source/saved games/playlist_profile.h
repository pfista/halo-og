/*
PLAYLIST_PROFILE.H

header included in hcex build.
*/

#ifndef __PLAYLIST_PROFILE_H
#define __PLAYLIST_PROFILE_H
#pragma once

/* ---------- headers */

#include "cseries/cseries.h"

/* ---------- constants */

/* Stable saved/wire IDs. The original Xbox profiles occupy 0 through 25. */
enum { PLAYLIST_PROFILE_TEAM_SLAYER_PRO = 26,
	PLAYLIST_PROFILE_FFA_PRO,
	PLAYLIST_PROFILE_CTF_PRO,
	PLAYLIST_PROFILE_KING_PRO,
	PLAYLIST_PROFILE_ODDBALL_PRO,
	PLAYLIST_PROFILE_VERIFIED_END
};

static inline boolean playlist_profile_is_verified_index(long index)
{
	return index >= PLAYLIST_PROFILE_TEAM_SLAYER_PRO && index < PLAYLIST_PROFILE_VERIFIED_END;
}

/* ---------- macros */

/* ---------- structures */

struct game_variant;

/* ---------- prototypes/PLAYLIST_PROFILE.C */

void playlist_profiles_initialize(
	void);
void playlist_profiles_dispose(
	void);
word playlist_profile_number_of_default_profiles_on_disk(
	void);
boolean playlist_profile_get(
	long playlist_profile_index,
	struct game_variant *variant);
long playlist_profile_new(
	short local_player_index,
	wchar_t *name);
void playlist_profile_save(
	long playlist_profile_index,
	struct game_variant *variant);
void playlist_profile_delete(
	long playlist_profile_index);
boolean playlist_profile_get_from_path(
	char *full_path,
	struct game_variant *variant);
boolean playlist_profile_get_display_name(
	long playlist_profile_index,
	wchar_t *display_name);
wchar_t *playlist_profile_default_display_name(
	short default_profile_index);
wchar_t *playlist_profile_default_description(
	short default_profile_index);
#ifdef HALO_PORT_MAXIMUM_NETWORK_PLAYERS
wchar_t const *playlist_profile_verified_title(short index);
#endif
boolean playlist_profile_variant_is_locked(
	struct game_variant const *variant);
void playlist_profiles_enumerate_available_to_local_player_index(
	short local_player_index,
	word *number_of_profiles,
	long *playlist_profile_indices);

/* ---------- globals */

/* ---------- public code */

#endif // __PLAYLIST_PROFILE_H
