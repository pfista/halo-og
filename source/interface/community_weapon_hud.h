/* Scoped presentation fixes for reviewed community weapon HUD tags
 * (Digsite AR grenade launcher; DW2 Battle Rifle and Excavator).
 * Fiesta copies retain the full source identity under community/weapon_pack.
 * Do not match arbitrary custom tags by basename. */
#ifndef __COMMUNITY_WEAPON_HUD_H
#define __COMMUNITY_WEAPON_HUD_H

static __inline boolean community_weapon_hud_path_matches(
	char const *name,
	char const *original)
{
	char const prefix[] = "community\\weapon_pack\\";
	return name && (!csstrcasecmp(name, original) ||
		(!csstrncmp(name, prefix, sizeof(prefix)-1) &&
		 !csstrcasecmp(name + sizeof(prefix)-1, original)));
}

#endif
