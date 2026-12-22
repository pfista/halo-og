/*
UI_WIDGET_DEFINITIONS.H

January-derived UI widget tag-definition prefix.
*/

#ifndef __UI_WIDGET_DEFINITIONS_H
#define __UI_WIDGET_DEFINITIONS_H
#pragma once

/* ---------- headers */

#include <stddef.h>
#include "tag_files/tag_groups.h"
#include "integer_math.h"

/* ---------- constants */

enum
{
	UI_WIDGET_DEFINITION_TAG = 'DeLa'
};

enum
{
	_list_items_generated_in_code,
	_list_items_generated_from_string_list_tag,
	_list_items_only_one_tooltip_entry,
	_list_single_preview_box_no_scroll,
	NUMBER_OF_UI_WIDGET_LIST_FLAGS
};

/* ---------- macros */

#define ui_widget_definition_get(index) \
	((struct ui_widget_definition *)tag_get(UI_WIDGET_DEFINITION_TAG, (index)))

/* ---------- structures */

struct ui_widget_definition
{
	short type;                         /* 0x000 */
	byte unknown002[0x22];              /* 0x002 */
	rectangle2d bounds;                 /* 0x024 */
	byte unknown02C[0x28];              /* 0x02C */
	struct tag_block event_handlers;    /* 0x054 */
	byte unknown060[0x8C];              /* 0x060 */
	struct tag_reference text_label_string_list; /* 0x0EC */
	byte unknown0FC[0x54];              /* 0x0FC */
	long list_flags;                    /* 0x150 */
	byte unknown154[0x28C];             /* 0x154 */
	long child_count;                   /* 0x3E0, tag-block count */
	byte unknown3E4[8];                 /* 0x3E4, remainder of tag block */
};

typedef char verify_shared_ui_widget_definition_text_label_string_list_offset[
	offsetof(struct ui_widget_definition, text_label_string_list) == 0xEC ? 1 : -1];
typedef char verify_shared_ui_widget_definition_list_flags_offset[
	offsetof(struct ui_widget_definition, list_flags) == 0x150 ? 1 : -1];

#endif // __UI_WIDGET_DEFINITIONS_H
