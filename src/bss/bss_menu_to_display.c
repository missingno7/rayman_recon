/* DOS menu records 2:3bd08..3c578; layout fragment, not original TU.
 * Nine selectable rows (key screen 0..8) and row 9, where the menu code prepares
 * the one text it draws with plasma. The same two arrays of 10 in Android
 * (4160 = 10 * 416 bytes each; AFFICHE_KEY_SCREEN writes menu_to_display + 0xea0 = row 9).
 * Names RAYVERSE.
 */
#include "game.h"
display_item_t menu_to_display[10];
