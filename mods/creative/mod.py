
from __future__ import annotations

import functools
import math
import sys
import time
from pathlib import Path

import pygame as pg

from game.localization import translate_mod

MOD_ID = "creative"
SETTINGS = (
    {
        "key": "flight_speed", "label": "Flight speed", "type": "slider",
        "default": 0.25, "min": 0.05, "max": 0.8,
    },
    {
        "key": "give_stacks", "label": "Give", "type": "toggle",
        "default": True,
    },
    {
        "key": "noclip", "label": "Noclip", "type": "toggle",
        "default": False,
    },
)

_DEFAULTS = {setting["key"]: setting["default"] for setting in SETTINGS}
_CONFIG = dict(_DEFAULTS)
_ORIGINALS = {}
_INSTALLED = False
_ALL_ITEMS_TEXTURE = None

_B18_CREATIVE_BLOCK_IDS = (
    4, 1, 56, 14, 15, 16, 21, 73, 98, 98, 98, 82, 57, 41, 42, 7, 22, 45,
    48, 44, 44, 44, 44, 44, 44, 49, 87, 88, 89, 17, 17, 17, 18, 3, 2, 12,
    24, 13, 30, 5, 6, 6, 6, 32, 19, 79, 80, 37, 38, 39, 40, 83, 81, 103,
    86, 91, 106, 101, 102, 54, 58, 20, 46, 47, *(35 for _ in range(16)),
    23, 61, 25, 84, 29, 33, 85, 107, 65, 66, 27, 28, 50, 53, 67, 108,
    109, 69, 70, 72, 76, 77, 92, 96,
)

_B12_SUPPORTED_CREATIVE_VARIANTS = {
    6: frozenset((0,)),
    17: frozenset((0, 1, 2)),
    35: frozenset(range(16)),
    44: frozenset(range(4)),
}
_B12_CORE_BLOCK_IDS = frozenset({
    1, 2, 3, 4, 5, 6, 7, 9, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20,
    21, 22, 23, 24, 25, 35, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46,
    47, 48, 49, 50, 51, 52, 53, 54, 55, 56, 57, 58, 59, 60, 61, 62,
    63, 64, 65, 66, 67, 68, 69, 70, 71, 72, 73, 74, 75, 76, 77, 78,
    79, 80, 81, 82, 83, 84, 85, 86, 87, 88, 89, 90, 91, 92,
})


def _apply_config(config):
    for key, default in _DEFAULTS.items():
        value = config.get(key, default)
        if key == "flight_speed":
            try:
                value = max(0.05, min(0.8, float(value)))
            except (TypeError, ValueError):
                value = default
        else:
            value = value if isinstance(value, bool) else default
        _CONFIG[key] = value


def on_config_changed(game_or_config, config=None):
    if config is None and isinstance(game_or_config, dict):
        config = game_or_config
    if isinstance(config, dict):
        _apply_config(config)


def _give_choice_label(give_stacks):
    from game.localization import translate_mod
    key = "settings.give_stacks.stack" if bool(give_stacks) else "settings.give_stacks.one"
    default = "Give: STACK" if bool(give_stacks) else "Give: ONE"
    return translate_mod("creative", key, default=default)


def _creative_active(player):
    return bool(player is not None and int(getattr(player, "gamemode", 0)) == 1)


def _restore_player_gravity(player):
    gravity = getattr(player, "_creative_original_gravity", None)
    if gravity is None:
        try:
            from game.entities.entity import Entity
            gravity = Entity.GRAVITY
        except Exception:
            return
    player.GRAVITY = float(gravity)


def _creative_ground_contact(player):
    if bool(getattr(player, "on_ground", False)):
        return True
    if bool(_CONFIG.get("noclip", False)):
        return False
    collide = getattr(player, "_collides", None)
    position = getattr(player, "pos", None)
    if not callable(collide) or position is None or len(position) < 3:
        return False
    try:
        return bool(collide(float(position[0]), float(position[1]) - 0.05, float(position[2])))
    except (TypeError, ValueError, IndexError):
        return False


def _player_handle_keys(original):
    @functools.wraps(original)
    def wrapped(player, keys, dt):
        old_velocity = tuple(float(value) for value in player.vel)
        was_on_ground = bool(getattr(player, "on_ground", False))
        was_flying = bool(getattr(player, "_creative_flight_enabled", False))
        was_touching_ground = _creative_ground_contact(player) if was_flying else was_on_ground
        original(player, keys, dt)
        if not _creative_active(player):
            player._creative_noclip_active = False
            player._creative_flight_active = False
            player._creative_flight_enabled = False
            _restore_player_gravity(player)
            return

        if not hasattr(player, "_creative_original_gravity"):
            player._creative_original_gravity = float(getattr(player, "GRAVITY", 0.08))
        settings_key = player._key
        jump = bool(keys[settings_key("jump", pg.K_SPACE)])
        was_jump_down = bool(getattr(player, "_creative_jump_was_down", False))
        toggle_window = max(
            0.0,
            float(getattr(player, "_creative_jump_toggle_window", 0.0))
            - min(max(float(dt), 0.0), 0.1) * 20.0,
        )
        if jump and not was_jump_down:
            if toggle_window > 0.0:
                player._creative_flight_enabled = not was_flying
                toggle_window = 0.0
            else:
                toggle_window = 7.0
        player._creative_jump_was_down = jump
        player._creative_jump_toggle_window = toggle_window

        flying = bool(getattr(player, "_creative_flight_enabled", False))
        if was_flying and was_touching_ground:
            flying = False
            player._creative_flight_enabled = False

        if not flying:
            player._creative_noclip_active = False
            player._creative_flight_active = False
            _restore_player_gravity(player)
            return

        speed_scale = float(_CONFIG["flight_speed"]) / 0.25
        flight_acceleration = 0.05 * speed_scale
        forward_amount = (
            float(bool(keys[settings_key("forward", pg.K_w)]))
            - float(bool(keys[settings_key("back", pg.K_s)]))
        )
        strafe_amount = (
            float(bool(keys[settings_key("right", pg.K_d)]))
            - float(bool(keys[settings_key("left", pg.K_a)]))
        )
        analog_axes = getattr(keys, "movement_axes", None)
        if analog_axes is not None:
            try:
                analog_strafe, analog_forward = analog_axes
                strafe_amount += max(-1.0, min(1.0, float(analog_strafe)))
                forward_amount += max(-1.0, min(1.0, float(analog_forward)))
            except (TypeError, ValueError):
                pass
        length = math.hypot(forward_amount, strafe_amount)
        if length > 1.0:
            forward_amount /= length
            strafe_amount /= length

        yaw = math.radians(float(player.yaw))
        move_x = -math.sin(yaw) * forward_amount + math.cos(yaw) * strafe_amount
        move_z = -math.cos(yaw) * forward_amount - math.sin(yaw) * strafe_amount
        ticks = min(max(float(dt), 0.0), 0.1) * 20.0

        original_ax, original_az = getattr(player, "_heading_accel", (0.0, 0.0))
        player.vel[0] -= float(original_ax) * ticks
        player.vel[2] -= float(original_az) * ticks
        if was_on_ground:
            player.vel[1] = old_velocity[1]
        player.vel[0] += move_x * flight_acceleration * ticks
        player.vel[2] += move_z * flight_acceleration * ticks
        descend = bool(keys[settings_key("sneak", pg.K_LSHIFT)])
        vertical_acceleration = 0.15 * speed_scale
        player.vel[1] += (float(jump) - float(descend)) * vertical_acceleration * ticks
        player._heading_accel = (
            move_x * flight_acceleration,
            move_z * flight_acceleration,
        )
        player.jump_requested = False
        player.is_sneaking = False
        player.GRAVITY = 0.0
        player._creative_noclip_active = bool(_CONFIG["noclip"])
        player._creative_flight_active = True
        player._jump_airborne = False
        player.on_ground = False
    return wrapped


def _player_update(original):
    @functools.wraps(original)
    def wrapped(player, keys, dt):
        result = original(player, keys, dt)
        if _creative_active(player) and getattr(player, "_creative_flight_active", False):
            ticks = min(max(float(dt), 0.0), 0.1) * 20.0
            player.vel[1] *= 0.6 ** ticks
        else:
            player._creative_flight_active = False
        return result
    return wrapped


def _entity_move(original):
    @functools.wraps(original)
    def wrapped(entity, dx, dy, dz):
        if getattr(entity, "_creative_noclip_active", False):
            entity.pos[0] += float(dx)
            entity.pos[1] += float(dy)
            entity.pos[2] += float(dz)
            entity.horizontal_collision = False
            entity.vertical_collision = False
            entity._blocked_down = False
            entity.on_ground = False
            return
        return original(entity, dx, dy, dz)
    return wrapped


def _inside_block_overlay(original):
    @functools.wraps(original)
    def wrapped(player, world=None):
        if getattr(player, "_creative_noclip_active", False):
            return None
        return original(player, world)
    return wrapped


def _player_inside_opaque_block(original):
    @functools.wraps(original)
    def wrapped(player, *args, **kwargs):
        if getattr(player, "_creative_noclip_active", False):
            return False
        return original(player, *args, **kwargs)
    return wrapped


def _player_can_be_collided_with(original):
    @functools.wraps(original)
    def wrapped(player):
        if getattr(player, "_creative_noclip_active", False):
            return False
        return original(player)
    return wrapped


def _player_can_be_pushed(original):
    @functools.wraps(original)
    def wrapped(player):
        if getattr(player, "_creative_noclip_active", False):
            return False
        return original(player)
    return wrapped


def _apply_entity_collisions(original):
    @functools.wraps(original)
    def wrapped(entity):
        if getattr(entity, "_creative_noclip_active", False):
            return
        return original(entity)
    return wrapped


def _creative_items():
    from game.block import Block
    from game.entities.item import Item, ItemStack

    Block._load_defs()
    block_id_to_key = {
        int(definition["id"]): key
        for key, definition in (Block._block_defs or {}).items()
        if isinstance(definition, dict) and definition.get("id") is not None
    }
    variant_counts = {6: 0, 17: 0, 35: 0, 44: 0, 98: 0}
    entries = []
    for block_id in _B18_CREATIVE_BLOCK_IDS:
        key = block_id_to_key.get(block_id)
        if key is None or block_id not in _B12_CORE_BLOCK_IDS:
            continue
        damage = variant_counts.get(block_id, 0)
        if block_id in variant_counts:
            variant_counts[block_id] += 1
        supported = _B12_SUPPORTED_CREATIVE_VARIANTS.get(block_id, frozenset((0,)))
        if damage not in supported:
            continue
        entries.append(ItemStack(key, 1, damage))

    item_entries = sorted(
        (
            (int(definition.get("id", 10**9)), key)
            for key, definition in (Item.item_defs or {}).items()
            if isinstance(definition, dict)
            and int(definition.get("id", -1)) >= 256
        ),
        key=lambda pair: pair[0],
    )
    for _item_id, key in item_entries:
        entries.append(ItemStack(key, 1))

    mod_block_defs = getattr(Item, "block_defs", {}) or {}
    existing_block_keys = {
        stack.id for stack in entries if stack.id in mod_block_defs
    }
    mod_block_entries = sorted(
        (
            (int(definition.get("id", 10**9)), key)
            for key, definition in mod_block_defs.items()
            if isinstance(definition, dict)
            and definition.get("mod_id")
            and definition.get("blockitem")
            and key not in existing_block_keys
        ),
        key=lambda pair: pair[0],
    )
    for _block_id, key in mod_block_entries:
        entries.append(ItemStack(key, 1))

    if any(key == "dye" for _item_id, key in item_entries):
        entries.extend(ItemStack("dye", 1, damage) for damage in range(1, 16))
    return entries


def _creative_catalog_pages():
    from game.entities.item import Item

    all_items = _creative_items()
    vanilla_items = []
    mod_items = {}
    for stack in all_items:
        mod_id = Item.definition(stack.id).get("mod_id")
        if mod_id:
            mod_items.setdefault(str(mod_id), []).append(stack)
        else:
            vanilla_items.append(stack)

    all_label = translate_mod("creative", "screen.itemSelection")
    pages = [{
        "id": "all",
        "label": translate_mod("creative", "screen.page.all", default=all_label),
        "items": vanilla_items,
    }]
    for mod_id in sorted(mod_items, key=str.casefold):
        pages.append({
            "id": mod_id,
            "label": translate_mod(mod_id, "mod.name", default=mod_id.replace("_", " ").title()),
            "items": mod_items[mod_id],
        })
    return pages


def _creative_mob_catalog():
    import importlib
    import pkgutil
    import re

    from game.entities.mob import Mob

    def _snake_case(value):
        value = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1_\2", str(value))
        return re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", value).lower()

    def _display_name(entity_type):
        declared = getattr(entity_type, "CREATIVE_MOB_NAME", None)
        if declared:
            return str(declared)
        return re.sub(r"(?<!^)(?=[A-Z])", " ", entity_type.__name__).strip()

    try:
        import game.entities as entities_package
        module_names = [entities_package.__name__]
        module_names.extend(sorted(
            module_info.name
            for module_info in pkgutil.walk_packages(
                entities_package.__path__, entities_package.__name__ + ".",
            )
        ))
    except Exception:
        module_names = ()

    vanilla_types = []
    known_types = set()
    for module_name in module_names:
        try:
            module = importlib.import_module(module_name)
        except Exception:
            continue
        for entity_type in vars(module).values():
            if not isinstance(entity_type, type) or entity_type in known_types:
                continue
            if entity_type.__module__ != module.__name__:
                continue
            try:
                if not issubclass(entity_type, Mob):
                    continue
            except TypeError:
                continue
            if entity_type.__name__ in {"Animal", "Creature"}:
                continue
            if getattr(entity_type, "ABSTRACT_ENTITY", False):
                continue
            known_types.add(entity_type)
            vanilla_types.append(entity_type)

    def _entity_identifier(entity_type):
        declared = getattr(entity_type, "CREATIVE_MOB_ID", None)
        return str(declared or _snake_case(entity_type.__name__))

    vanilla_types.sort(key=lambda entity_type: (
        bool(getattr(entity_type, "is_hostile", False)),
        _entity_identifier(entity_type).casefold(),
        entity_type.__module__,
    ))

    entries = []
    for entity_type in vanilla_types:
        entries.append({
            "id": _entity_identifier(entity_type),
            "name": _display_name(entity_type),
            "entity_type": entity_type,
            "model_kind": getattr(entity_type, "CREATIVE_MODEL_KIND", None),
            "mod_id": None,
        })

    known_ids = {entry["id"] for entry in entries}
    try:
        from game.app.mods import _LOADED_MODULES
        loaded_mods = tuple(sorted(_LOADED_MODULES.items(), key=lambda pair: pair[0]))
    except Exception:
        loaded_mods = ()

    for mod_id, module in loaded_mods:
        exported = getattr(module, "CREATIVE_MOBS", ())
        if isinstance(exported, (dict, type)):
            exported = (exported,)
        try:
            exported = tuple(exported or ())
        except TypeError:
            continue
        for spec in exported:
            if isinstance(spec, type):
                spec = {"entity_type": spec}
            if not isinstance(spec, dict):
                continue
            entity_type = spec.get("entity_type", spec.get("class"))
            if not isinstance(entity_type, type):
                continue
            try:
                if not issubclass(entity_type, Mob):
                    continue
            except TypeError:
                continue
            if entity_type in known_types:
                continue
            identifier = str(spec.get("id") or f"{mod_id}:{_snake_case(entity_type.__name__)}")
            if identifier in known_ids:
                continue
            model_kind = spec.get("model_kind") or getattr(
                entity_type, "CREATIVE_MODEL_KIND", None,
            )
            name = str(spec.get("name") or _display_name(entity_type))
            entries.append({
                "id": identifier, "name": name, "entity_type": entity_type,
                "model_kind": str(model_kind) if model_kind else None,
                "mod_id": str(mod_id),
            })
            known_ids.add(identifier)
            known_types.add(entity_type)
    return entries


def _creative_mob_catalog_pages():
    all_mobs = _creative_mob_catalog()
    vanilla_mobs = []
    mod_mobs = {}
    for entry in all_mobs:
        mod_id = entry.get("mod_id")
        if mod_id:
            mod_mobs.setdefault(str(mod_id), []).append(entry)
        else:
            vanilla_mobs.append(entry)

    pages = [{
        "id": "all",
        "label": translate_mod("creative", "screen.mobSpawning", default="Spawn mob"),
        "mobs": vanilla_mobs,
    }]
    for mod_id in sorted(mod_mobs, key=str.casefold):
        pages.append({
            "id": mod_id,
            "label": translate_mod(
                mod_id, "mod.name", default=mod_id.replace("_", " ").title(),
            ),
            "mobs": mod_mobs[mod_id],
        })
    return pages


def _metadata_block_faces(stack, base_definition):
    if stack is None or not isinstance(base_definition, dict):
        return None
    damage = int(getattr(stack, "damage", 0) or 0) & 15
    item_id = getattr(stack, "id", None)
    definition = dict(base_definition)

    if item_id == "wool":
        from game.block.wool import wool_texture_index
        definition["faces"] = wool_texture_index(damage, base_definition)
    elif item_id == "sapling":
        return None
    elif item_id == "log":
        side = 116 if damage == 1 else 117 if damage == 2 else 20
        definition["faces"] = [side, side, 21, 21, side, side]
    elif item_id == "leaves":
        from game.block import Block
        base_tile = 52 if bool(getattr(Block, "_fancy_graphics", True)) else 53
        definition["faces"] = base_tile + (80 if (damage & 3) == 1 else 0)
    elif item_id == "stone_slab":
        variants = base_definition.get("metaFaces") or {}
        found = variants.get(str(damage & 3))
        if found is not None:
            definition["faces"] = found
    else:
        return None
    return definition


def _draw_stack_count(display, stack, left, top):
    if stack is None or int(getattr(stack, "count", 0)) <= 1:
        return
    from game.gameplay.screens import draw_string
    label = str(stack.count)
    width = display.string_width(label)
    draw_string(display, label, left + 17 - width, top + 9, 0xFFFFFF)


class _CatalogInventory:

    stack_limit = 64

    def __init__(self):
        self.items = [None] * 72

    def get_stack(self, slot):
        return self.items[slot] if 0 <= int(slot) < len(self.items) else None

    def set_stack(self, slot, stack):
        if 0 <= int(slot) < len(self.items):
            self.items[slot] = stack





def _preserve_legacy_gl_state(draw_method):
    @functools.wraps(draw_method)
    def wrapped(self, *args, **kwargs):
        from OpenGL.GL import GL_ALL_ATTRIB_BITS, glPopAttrib, glPushAttrib
        glPushAttrib(GL_ALL_ATTRIB_BITS)
        try:
            return draw_method(self, *args, **kwargs)
        finally:
            glPopAttrib()
    return wrapped


class CreativeInventoryScreen:

    COLUMNS = 8
    ROWS = 9
    PAGE_SIZE = COLUMNS * ROWS
    PANEL_WIDTH = 176
    PANEL_HEIGHT = 208
    CATALOG_HEADER_HEIGHT = 18
    SPLIT_GAP = 32
    SLOT_X = 8
    SLOT_Y = 18
    SLOT_STEP = 18
    SCROLL_X = 154
    SCROLL_TOP = 17
    SCROLL_HEIGHT = 162
    SCROLL_THUMB_HEIGHT = 16
    TAB_ARROW_WIDTH = 20
    MOB_PREVIEW_BODY_YAW = 120.0
    MOB_PREVIEW_HEAD_YAW = 160.0
    MOB_PREVIEW_TILT = 30.0
    MOB_GHAST_PREVIEW_SCALE = 1.25
    MOB_GHAST_PREVIEW_BOTTOM_OFFSET = 2.0

    MOB_COLUMNS = COLUMNS
    MOB_ROWS = ROWS
    MOB_PAGE_SIZE = MOB_COLUMNS * MOB_ROWS
    MOB_CELL_WIDTH = SLOT_STEP
    MOB_CELL_HEIGHT = SLOT_STEP
    MOB_CELL_X = SLOT_X
    MOB_CELL_Y = SLOT_Y
    MOB_SCROLL_X = SCROLL_X
    MOB_SCROLL_TOP = SCROLL_TOP
    MOB_SCROLL_HEIGHT = SCROLL_HEIGHT
    MOB_SCROLL_THUMB_MIN = SCROLL_THUMB_HEIGHT
    MOB_PREVIEW_SCALE = 8.5

    def __init__(self):
        self.mc = None
        self.width = 0
        self.height = 0
        self.controls = []
        self.items = []
        self.pages = []
        self.page_index = 0
        self.item_tab_scroll = 0
        self.scroll_row = 0
        self._scroll_dragging = False
        self.catalog_inventory = _CatalogInventory()
        self.slots = []
        self.dragged = None
        self.mob_entries = []
        self.mob_pages = []
        self.mob_page_index = 0
        self.mob_tab_scroll = 0
        self.mob_scroll = 0
        self._mob_scroll_dragging = False
        self._mob_preview_cache = {}
        self._preview_last_update = time.perf_counter()
        self._preview_update_accum = 0.0

    def set_world_and_resolution(self, mc, width, height):
        global _ALL_ITEMS_TEXTURE
        from engine.textures import Texture
        from game.gameplay.screens import Slot

        self.mc, self.width, self.height = mc, width, height
        self.pages = _creative_catalog_pages()
        self.page_index = 0
        self.item_tab_scroll = 0
        self.items = self.pages[0]["items"] if self.pages else []
        self.scroll_row = 0
        self._scroll_dragging = False
        self._mob_scroll_dragging = False
        self._mob_preview_cache = {}
        self._preview_last_update = time.perf_counter()
        self._preview_update_accum = 0.0
        self.mob_pages = _creative_mob_catalog_pages()
        self.mob_page_index = 0
        self.mob_tab_scroll = 0
        self.mob_entries = self.mob_pages[0]["mobs"] if self.mob_pages else []
        self.mob_scroll = 0
        self.dragged = None
        self.catalog_inventory = _CatalogInventory()
        self.slots = [
            Slot(self.catalog_inventory, index,
                 self.SLOT_X + (index % self.COLUMNS) * self.SLOT_STEP,
                 self.SLOT_Y + (index // self.COLUMNS) * self.SLOT_STEP)
            for index in range(self.PAGE_SIZE)
        ]
        player = getattr(mc, "player", None)
        if player is not None:
            self.slots.extend(
                Slot(player.inventory, index, 8 + index * 18, 184)
                for index in range(9)
            )
        if _ALL_ITEMS_TEXTURE is None:
            asset_path = Path(__file__).resolve().parent / "allitems.png"
            surface = pg.image.load(str(asset_path)).convert_alpha()
            _ALL_ITEMS_TEXTURE = Texture(surface)
        self._populate_catalog_slots()

    def _set_page(self, page_index):
        if not self.pages:
            return
        self.page_index = max(0, min(len(self.pages) - 1, int(page_index)))
        self.items = self.pages[self.page_index]["items"]
        self.scroll_row = 0
        self._populate_catalog_slots()

    def _set_mob_page(self, page_index):
        if not self.mob_pages:
            return
        self.mob_page_index = max(0, min(len(self.mob_pages) - 1, int(page_index)))
        self.mob_entries = self.mob_pages[self.mob_page_index]["mobs"]
        self.mob_scroll = 0
        self._mob_preview_cache.clear()

    def _page_label(self):
        if not self.pages:
            return translate_mod("creative", "screen.page.all", default="All")
        return str(self.pages[self.page_index].get("label", "All"))

    def _mob_page_label(self):
        if not self.mob_pages:
            return translate_mod("creative", "screen.page.all", default="All")
        return str(self.mob_pages[self.mob_page_index].get("label", "Minecraft"))

    def _survival_inventory_bounds(self):
        left, panel_top = self._panel_origin()
        return (
            left + self.PANEL_WIDTH + 4, panel_top + 4,
            left + self.PANEL_WIDTH + 28, panel_top + 28,
        )

    def _inventory_button_bounds(self):
        return self._survival_inventory_bounds()

    def _open_survival_inventory(self):
        player = getattr(self.mc, "player", None)
        if player is None:
            return False
        from game.gameplay.screens import GuiInventory
        self.mc.display_gui_screen(GuiInventory(player))
        return True

    def _populate_catalog_slots(self):
        first = self.scroll_row * self.COLUMNS
        for index, slot in enumerate(self.slots[:self.PAGE_SIZE]):
            item_index = first + index
            slot.inventory.set_stack(
                slot.index,
                self.items[item_index] if item_index < len(self.items) else None,
            )

    def does_gui_pause_game(self):
        return False

    def on_gui_closed(self):
        if self.dragged is not None and getattr(self.mc, "player", None) is not None:
            self.mc.player.drop_player_item(self.dragged)
            self.dragged = None
        self._scroll_dragging = False
        self._mob_scroll_dragging = False
        self._mob_preview_cache.clear()

    def _tick_mob_preview(self, entity):
        tick = int(getattr(entity, "ticks_existed", 0)) + 1
        entity.ticks_existed = tick

        base_yaw = float(self.MOB_PREVIEW_BODY_YAW)
        head_center = float(self.MOB_PREVIEW_HEAD_YAW)
        old_head_yaw = float(getattr(entity, "yaw", head_center))
        head_yaw = head_center + math.sin(tick * 0.035) * 7.0
        entity.prev_yaw = old_head_yaw
        entity.yaw = head_yaw
        entity.prev_render_yaw_offset = base_yaw
        entity.render_yaw_offset = base_yaw

        if hasattr(entity, "prev_rotation_pitch"):
            entity.prev_rotation_pitch = float(getattr(entity, "rotation_pitch", 0.0))
            entity.rotation_pitch = 0.0

        if hasattr(entity, "prev_tentacle_angle"):
            entity.prev_tentacle_angle = float(entity.tentacle_angle)
            phase = float(getattr(entity, "swim_phase", 0.0))
            phase_speed = float(getattr(entity, "tentacle_phase_speed", 0.1))
            phase = (phase + phase_speed) % math.tau
            entity.prev_swim_phase = float(getattr(entity, "swim_phase", 0.0))
            entity.swim_phase = phase
            entity.tentacle_angle = abs(math.sin(phase)) * math.pi * 0.25
            if hasattr(entity, "prev_body_yaw_animation"):
                entity.prev_body_yaw_animation = float(entity.body_yaw_animation)

        if hasattr(entity, "prev_wing_rotation"):
            entity.prev_wing_rotation = float(entity.wing_rotation)
            entity.prev_dest_pos = float(getattr(entity, "dest_pos", 0.0))
            entity.dest_pos = 0.08 + 0.04 * (0.5 + 0.5 * math.sin(tick * 0.09))
            entity.wing_rotation = float(entity.wing_rotation) + 0.12

        if hasattr(entity, "prev_squish_factor"):
            entity.prev_squish_factor = float(getattr(entity, "squish_factor", 0.0))
            entity.squish_factor = 0.035 * math.sin(tick * 0.16)

        preview_update = getattr(entity, "update_creative_preview", None)
        if callable(preview_update):
            try:
                preview_update(1.0 / 20.0)
            except Exception:
                pass

    def update_screen(self):
        now = time.perf_counter()
        last = getattr(self, "_preview_last_update", now)
        self._preview_last_update = now
        elapsed = max(0.0, min(0.25, now - last))
        self._preview_update_accum = min(
            0.25, float(getattr(self, "_preview_update_accum", 0.0)) + elapsed,
        )
        ticks = min(5, int(self._preview_update_accum / 0.05))
        if ticks <= 0:
            return
        self._preview_update_accum -= ticks * 0.05
        for _ in range(ticks):
            for entity in tuple(self._mob_preview_cache.values()):
                if entity is not None:
                    self._tick_mob_preview(entity)

    def key_typed(self, char, key):
        inventory_binding = getattr(self.mc.settings, "key_inventory", None)
        inventory_key = inventory_binding.key if inventory_binding else pg.K_e
        if key in (pg.K_ESCAPE, inventory_key):
            self.mc.display_gui_screen(None)

    def _panel_origin(self):
        total_width = self.PANEL_WIDTH * 2 + self.SPLIT_GAP
        left = max(0, (self.width - total_width) // 2)
        top = max(0, (self.height - self.PANEL_HEIGHT) // 2)
        return left, top

    def _mob_panel_origin(self):
        left, top = self._panel_origin()
        return left + self.PANEL_WIDTH + self.SPLIT_GAP, top

    def _header_top(self, panel_left):
        _left, panel_top = self._panel_origin()
        return panel_top

    def _catalog_arrow_hit(self, panel_left, pages, x, y):
        if len(pages) <= 1:
            return None
        top = self._header_top(panel_left)
        if not (top <= y < top + 18):
            return None
        if panel_left <= x < panel_left + 20:
            return -1
        if panel_left + self.PANEL_WIDTH - 20 <= x < panel_left + self.PANEL_WIDTH:
            return 1
        return None

    def _draw_catalog_header(self, panel_left, title, pages, selected, mx, my):
        from game.gameplay.screens import draw_string

        top = self._header_top(panel_left)
        label = str(title)
        max_width = self.PANEL_WIDTH - (36 if len(pages) > 1 else 12)
        while label and self.mc.display.string_width(label) > max_width:
            label = label[:-1]
        if len(label) < len(str(title)) and len(label) > 2:
            label = label[:-2] + ".."
        draw_string(
            self.mc.display, label,
            panel_left + (self.PANEL_WIDTH - self.mc.display.string_width(label)) // 2,
            top + 6, 0x404040, shadow=False,
        )
        if len(pages) > 1:
            draw_string(self.mc.display, "<", panel_left + 6, top + 6, 0x404040, shadow=False)
            draw_string(
                self.mc.display, ">", panel_left + self.PANEL_WIDTH - 13,
                top + 6, 0x404040, shadow=False,
            )

    def _max_scroll_rows(self):
        return max(0, len(self.items) // self.COLUMNS - self.ROWS + 2)

    def _set_scroll_row(self, row):
        self.scroll_row = max(0, min(self._max_scroll_rows(), int(row)))
        self._populate_catalog_slots()

    def _set_scroll_from_y(self, y):
        top = self._panel_origin()[1] + self.SCROLL_TOP
        travel = max(1, self.SCROLL_HEIGHT - self.SCROLL_THUMB_HEIGHT)
        fraction = max(0.0, min(1.0, (float(y) - top - self.SCROLL_THUMB_HEIGHT / 2) / travel))
        self._set_scroll_row(round(fraction * self._max_scroll_rows()))

    def _scroll_by(self, rows):
        self._set_scroll_row(self.scroll_row + int(rows))

    def _max_mob_scroll(self):
        total_rows = (len(self.mob_entries) + self.MOB_COLUMNS - 1) // self.MOB_COLUMNS
        return max(0, total_rows - self.MOB_ROWS)

    def _set_mob_scroll(self, offset):
        self.mob_scroll = max(0, min(self._max_mob_scroll(), int(offset)))

    def _scroll_mobs(self, amount):
        self._set_mob_scroll(self.mob_scroll + int(amount))

    def _mob_track_bounds(self):
        left, top = self._mob_panel_origin()
        return (
            left + self.MOB_SCROLL_X, top + self.MOB_SCROLL_TOP,
            left + self.MOB_SCROLL_X + 16,
            top + self.MOB_SCROLL_TOP + self.MOB_SCROLL_HEIGHT,
        )

    def _mob_thumb_bounds(self):
        track_left, track_top, track_right, track_bottom = self._mob_track_bounds()
        track_height = max(1, track_bottom - track_top)
        total_rows = (len(self.mob_entries) + self.MOB_COLUMNS - 1) // self.MOB_COLUMNS
        visible_rows = min(self.MOB_ROWS, total_rows)
        thumb_height = (
            track_height if total_rows <= visible_rows
            else min(track_height, self.MOB_SCROLL_THUMB_MIN)
        )
        travel = max(0, track_height - thumb_height)
        max_scroll = self._max_mob_scroll()
        fraction = self.mob_scroll / max_scroll if max_scroll else 0.0
        thumb_top = track_top + round(travel * fraction)
        return track_left, thumb_top, track_right, thumb_top + thumb_height

    def _set_mob_scroll_from_y(self, y):
        _left, track_top, _right, track_bottom = self._mob_track_bounds()
        _thumb_left, thumb_top, _thumb_right, thumb_bottom = self._mob_thumb_bounds()
        thumb_height = thumb_bottom - thumb_top
        travel = max(1, (track_bottom - track_top) - thumb_height)
        fraction = max(0.0, min(1.0, (float(y) - track_top - thumb_height / 2) / travel))
        self._set_mob_scroll(round(fraction * self._max_mob_scroll()))

    def _mob_entry_at(self, x, y):
        left, top = self._mob_panel_origin()
        local_x, local_y = float(x) - left - self.MOB_CELL_X, float(y) - top - self.MOB_CELL_Y
        if local_x < 0 or local_y < 0:
            return None
        col = int(local_x // self.MOB_CELL_WIDTH)
        row = int(local_y // self.MOB_CELL_HEIGHT)
        if not (0 <= col < self.MOB_COLUMNS and 0 <= row < self.MOB_ROWS):
            return None
        cell_x = local_x - col * self.MOB_CELL_WIDTH
        cell_y = local_y - row * self.MOB_CELL_HEIGHT
        if cell_x >= 16 or cell_y >= 16:
            return None
        index = (self.mob_scroll + row) * self.MOB_COLUMNS + col
        return index if 0 <= index < len(self.mob_entries) else None

    def _mob_entry_bounds(self, index):
        visible_index = int(index) - self.mob_scroll * self.MOB_COLUMNS
        if not (0 <= visible_index < self.MOB_PAGE_SIZE):
            return None
        left, top = self._mob_panel_origin()
        col = visible_index % self.MOB_COLUMNS
        row = visible_index // self.MOB_COLUMNS
        cell_left = left + self.MOB_CELL_X + col * self.MOB_CELL_WIDTH
        cell_top = top + self.MOB_CELL_Y + row * self.MOB_CELL_HEIGHT
        return cell_left, cell_top, cell_left + 16, cell_top + 16

    def _spawn_mob_entry(self, index):
        if not (0 <= int(index) < len(self.mob_entries)):
            return False
        world = getattr(self.mc, "world", None)
        player = getattr(self.mc, "player", None)
        if world is None or player is None or not _creative_active(player):
            return False
        entity_type = self.mob_entries[int(index)]["entity_type"]
        spawn = getattr(entity_type, "spawn_near_player", None)
        if not callable(spawn):
            return False
        try:
            return spawn(world, player) is not None
        except Exception:
            return False

    def _mob_preview_entity(self, entry):
        from types import SimpleNamespace

        key = entry["id"]
        if key not in self._mob_preview_cache:
            entity_type = entry["entity_type"]
            try:
                body_yaw = float(self.MOB_PREVIEW_BODY_YAW)
                head_yaw = float(self.MOB_PREVIEW_HEAD_YAW)
                try:
                    entity = entity_type((0.0, 0.0, 0.0), yaw=head_yaw)
                except TypeError:
                    entity = entity_type((0.0, 0.0, 0.0))
                entity.yaw = head_yaw
                entity.prev_yaw = head_yaw
                entity.render_yaw_offset = body_yaw
                entity.prev_render_yaw_offset = body_yaw
                entity.renderer = SimpleNamespace(
                    camera_relative_offset=lambda _x, _y, _z: (0.0, 0.0, 0.0),
                )
                entity.get_entity_brightness = lambda: 1.0
                if hasattr(entity, "set_slime_size"):
                    entity.set_slime_size(1)
                if hasattr(entity, "on_ground"):
                    entity.on_ground = True
                self._mob_preview_cache[key] = entity
            except Exception:
                self._mob_preview_cache[key] = None
        return self._mob_preview_cache[key]

    @staticmethod
    def _mob_preview_kind(entry):
        declared = entry.get("model_kind")
        if declared:
            return str(declared).lower()
        identifier = str(entry.get("id", "")).rsplit(":", 1)[-1].lower()
        return identifier.replace("_", "")

    def _mob_preview_scale(self, entry, entity):
        kind = self._mob_preview_kind(entry)
        if kind == "ghast":
            return self.MOB_GHAST_PREVIEW_SCALE
        model_scale = max(1.0, float(getattr(entity, "model_scale", 1.0)))
        return float(self.MOB_PREVIEW_SCALE) / model_scale

    def _mob_preview_partial_tick(self):
        return max(0.0, min(
            1.0, float(getattr(self, "_preview_update_accum", 0.0)) / 0.05,
        ))

    def _draw_mob_preview(self, entry, center_x, bottom_y):
        from types import SimpleNamespace
        from OpenGL.GL import (
            GL_ALL_ATTRIB_BITS, GL_COLOR_MATERIAL, GL_DEPTH_BUFFER_BIT,
            GL_DEPTH_TEST, GL_FOG, GL_LIGHTING, GL_MODULATE,
            GL_SCISSOR_TEST, GL_TEXTURE_2D, GL_TEXTURE_ENV,
            GL_TEXTURE_ENV_MODE, GL_PROJECTION, GL_MODELVIEW, GL_LEQUAL,
            GL_TRUE, glClear, glClearDepth, glDepthFunc, glDepthMask,
            glDisable, glEnable, glPopAttrib, glPopMatrix, glPushAttrib,
            glPushMatrix, glRotatef, glScalef, glTranslatef, glColor4f,
            glMatrixMode, glLoadIdentity, glOrtho, glScissor, glTexEnvi,
        )
        from game.entities.entity import Entity as BaseEntity
        from game.entities.mob import Mob

        entity = self._mob_preview_entity(entry)
        if entity is None:
            return False
        display = getattr(self.mc, "display", None)
        display_width = float(getattr(display, "width", self.width))
        display_height = float(getattr(display, "height", self.height))
        scale_x = display_width / max(1.0, float(self.width))
        scale_y = display_height / max(1.0, float(self.height))

        cell_left = float(center_x) - 8.0
        cell_top = float(bottom_y) - 16.0
        scissor_x = int(round(cell_left * scale_x))
        scissor_y = int(round(display_height - (cell_top + 16.0) * scale_y))
        scissor_w = max(1, int(round(16.0 * scale_x)))
        scissor_h = max(1, int(round(16.0 * scale_y)))

        glPushAttrib(GL_ALL_ATTRIB_BITS)
        projection_pushed = False
        modelview_pushed = False
        had_batched_flag = hasattr(BaseEntity, "_entity_draw_lighting_batched")
        old_batched_flag = getattr(BaseEntity, "_entity_draw_lighting_batched", False)
        try:
            glEnable(GL_SCISSOR_TEST)
            glScissor(scissor_x, scissor_y, scissor_w, scissor_h)
            glEnable(GL_DEPTH_TEST)
            glDepthMask(GL_TRUE)
            glDepthFunc(GL_LEQUAL)
            glClearDepth(1.0)
            glClear(GL_DEPTH_BUFFER_BIT)
            glDisable(GL_FOG)
            glDisable(GL_LIGHTING)
            glDisable(GL_COLOR_MATERIAL)
            glEnable(GL_TEXTURE_2D)
            glTexEnvi(GL_TEXTURE_ENV, GL_TEXTURE_ENV_MODE, GL_MODULATE)
            glColor4f(1.0, 1.0, 1.0, 1.0)

            glMatrixMode(GL_PROJECTION)
            glPushMatrix()
            projection_pushed = True
            glLoadIdentity()
            glOrtho(0.0, display_width, display_height, 0.0, -64.0, 64.0)
            glMatrixMode(GL_MODELVIEW)
            glPushMatrix()
            modelview_pushed = True
            glLoadIdentity()
            bottom_offset = (
                self.MOB_GHAST_PREVIEW_BOTTOM_OFFSET
                if self._mob_preview_kind(entry) == "ghast" else 0.0
            )
            glTranslatef(
                float(center_x) * scale_x,
                (float(bottom_y) - bottom_offset) * scale_y, -1.0,
            )
            preview_scale = self._mob_preview_scale(entry, entity)
            glScalef(preview_scale * scale_x, -preview_scale * scale_y, preview_scale * scale_x)
            glRotatef(float(self.MOB_PREVIEW_TILT), 1.0, 0.0, 0.0)

            preview_renderer = SimpleNamespace(
                camera_relative_offset=lambda _x, _y, _z: (0.0, 0.0, 0.0),
            )
            partial = self._mob_preview_partial_tick()
            preview_world = SimpleNamespace(partial_ticks=lambda: partial)
            old_renderer, old_world = BaseEntity.renderer, BaseEntity.world
            BaseEntity._entity_draw_lighting_batched = True
            try:
                BaseEntity.renderer = preview_renderer
                BaseEntity.world = preview_world
                entity.renderer = preview_renderer
                entity.shadow_size = 0.0
                if type(entity).draw is Mob.draw and entry.get("model_kind"):
                    from game.entities.mob_models import render_mob_model
                    render_mob_model(
                        entity, 0.0, 0.0, 0.0,
                        float(self.MOB_PREVIEW_BODY_YAW), partial,
                        model_kind=str(entry["model_kind"]),
                        head_yaw=float(getattr(entity, "yaw", self.MOB_PREVIEW_HEAD_YAW)),
                    )
                else:
                    entity.draw()
            finally:
                BaseEntity.renderer, BaseEntity.world = old_renderer, old_world
                if had_batched_flag:
                    BaseEntity._entity_draw_lighting_batched = old_batched_flag
                else:
                    delattr(BaseEntity, "_entity_draw_lighting_batched")
        except Exception:
            return False
        finally:
            if modelview_pushed:
                glMatrixMode(GL_MODELVIEW)
                glPopMatrix()
            if projection_pushed:
                glMatrixMode(GL_PROJECTION)
                glPopMatrix()
            glMatrixMode(GL_MODELVIEW)
            glPopAttrib()
        return True

    def _draw_mob_catalog(self, mx, my):
        from OpenGL.GL import (
            GL_ALL_ATTRIB_BITS, GL_DEPTH_TEST, GL_LIGHTING,
            GL_BLEND, GL_ONE_MINUS_SRC_ALPHA, GL_QUADS, GL_SRC_ALPHA,
            GL_TEXTURE_2D, glBegin, glBlendFunc, glColor4f, glDisable,
            glEnable, glEnd, glPopAttrib, glPushAttrib, glVertex2f,
        )
        from game.gameplay.screens import draw_gradient_rect, draw_string, draw_tex_rect

        left, top = self._mob_panel_origin()
        glPushAttrib(GL_ALL_ATTRIB_BITS)
        try:
            draw_tex_rect(
                _ALL_ITEMS_TEXTURE, left, top, 0, 0,
                self.PANEL_WIDTH, self.PANEL_HEIGHT,
            )
            glDisable(GL_DEPTH_TEST)
            glDisable(GL_LIGHTING)
            for visible_index in range(self.MOB_PAGE_SIZE):
                index = self.mob_scroll * self.MOB_COLUMNS + visible_index
                if index >= len(self.mob_entries):
                    break
                entry = self.mob_entries[index]
                bounds = self._mob_entry_bounds(index)
                if bounds is None:
                    continue
                cell_left, cell_top, cell_right, cell_bottom = bounds
                hovered = cell_left <= mx < cell_right and cell_top <= my < cell_bottom
                if hovered:
                    glDisable(GL_TEXTURE_2D)
                    glEnable(GL_BLEND)
                    glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
                    glColor4f(1.0, 1.0, 1.0, 0.5)
                    glBegin(GL_QUADS)
                    glVertex2f(cell_left, cell_top)
                    glVertex2f(cell_right, cell_top)
                    glVertex2f(cell_right, cell_bottom)
                    glVertex2f(cell_left, cell_bottom)
                    glEnd()
                    glColor4f(1.0, 1.0, 1.0, 1.0)
                    glEnable(GL_TEXTURE_2D)
                self._draw_mob_preview(
                    entry, cell_left + 8.0, cell_top + 16.0,
                )
                glColor4f(1.0, 1.0, 1.0, 1.0)

            thumb_left, thumb_top, _thumb_right, _thumb_bottom = self._mob_thumb_bounds()
            draw_tex_rect(
                _ALL_ITEMS_TEXTURE, thumb_left, thumb_top,
                0, 208, 16, 16,
            )
            if not self.mob_entries:
                draw_string(
                    self.mc.display,
                    translate_mod("creative", "screen.noMobs", default="No mobs in this tab"),
                    left + 14, top + 34, 0x303030, shadow=False,
                )
            hovered_index = self._mob_entry_at(mx, my)
            if hovered_index is not None:
                name = str(self.mob_entries[hovered_index].get("name", "Mob"))
                tooltip_width = self.mc.display.string_width(name) + 8
                tooltip_left = min(float(self.width) - tooltip_width - 2, float(mx) + 8)
                tooltip_top = min(float(self.height) - 14, float(my) + 8)
                draw_gradient_rect(
                    tooltip_left, tooltip_top, tooltip_left + tooltip_width,
                    tooltip_top + 12, 0xF0101010, 0xF0101010,
                )
                draw_string(
                    self.mc.display, name, tooltip_left + 4,
                    tooltip_top + 2, 0xFFFFFF, shadow=False,
                )
        finally:
            glPopAttrib()

    def controller_scroll(self, delta_pixels):
        accumulated = float(getattr(self, "_controller_scroll_pixels", 0.0))
        accumulated += float(delta_pixels)
        rows = int(accumulated / float(self.SLOT_STEP))
        if rows:
            accumulated -= rows * float(self.SLOT_STEP)
            self._scroll_by(rows)
        self._controller_scroll_pixels = accumulated
        return True

    def _slot_at(self, x, y):
        left, top = self._panel_origin()
        for slot in self.slots:
            if slot.contains(x, y, left, top):
                return slot
        return None

    def _item_at(self, x, y):
        left, top = self._panel_origin()
        local_x = float(x) - left - self.SLOT_X
        local_y = float(y) - top - self.SLOT_Y
        if local_x < 0 or local_y < 0:
            return None
        col = int(local_x // self.SLOT_STEP)
        row = int(local_y // self.SLOT_STEP)
        if not (0 <= col < self.COLUMNS and 0 <= row < self.ROWS):
            return None
        index = (self.scroll_row + row) * self.COLUMNS + col
        return self.items[index] if index < len(self.items) else None

    def navigation_targets(self):
        left, top = self._panel_origin()
        targets = [
            (left + slot.x + 8.0, top + slot.y + 8.0)
            for slot in self.slots
        ]
        chest_left, chest_top, chest_right, chest_bottom = self._survival_inventory_bounds()
        targets.append(((chest_left + chest_right) / 2.0,
                        (chest_top + chest_bottom) / 2.0))
        for visible_index in range(self.MOB_PAGE_SIZE):
            mob_index = self.mob_scroll * self.MOB_COLUMNS + visible_index
            if mob_index >= len(self.mob_entries):
                break
            bounds = self._mob_entry_bounds(mob_index)
            if bounds is None:
                continue
            cell_left, cell_top, cell_right, cell_bottom = bounds
            targets.append((
                (cell_left + cell_right) / 2.0,
                (cell_top + cell_bottom) / 2.0,
            ))
        if self._max_mob_scroll() > 0:
            track_left, track_top, track_right, track_bottom = self._mob_track_bounds()
            targets.extend((
                ((track_left + track_right) / 2.0, track_top + 2.0),
                ((track_left + track_right) / 2.0, track_bottom - 2.0),
            ))
        return targets

    @staticmethod
    def _same_stack(first, second):
        return (
            first is not None and second is not None
            and first.id == second.id and first.damage == second.damage
        )

    def _click_catalog_slot(self, slot, left_click):
        from game.entities.item import ItemStack

        source = slot.get_stack()
        held = self.dragged
        if held is not None and source is not None and held.id == source.id:
            maximum = held.max_stack_size
            if left_click:
                if bool(_CONFIG["give_stacks"]):
                    held.count = maximum
                elif held.count < maximum:
                    held.count += 1
            elif held.count <= 1:
                self.dragged = None
            else:
                held.count -= 1
            return
        if held is not None:
            self.dragged = None
            return
        if source is None:
            return
        count = source.max_stack_size if bool(_CONFIG["give_stacks"]) else 1
        self.dragged = ItemStack(source.id, count, source.damage)

    def _click_inventory_slot(self, slot, left_click):
        from game.gameplay.screens import GuiContainer
        GuiContainer._click_slot(self, slot, left_click)

    def mouse_clicked(self, x, y, button):
        if button == 1:
            item_left, _item_top = self._panel_origin()
            item_direction = self._catalog_arrow_hit(item_left, self.pages, x, y)
            if item_direction is not None:
                self._set_page((self.page_index + item_direction) % len(self.pages))
                return

            mob_left, _mob_top = self._mob_panel_origin()
            mob_direction = self._catalog_arrow_hit(mob_left, self.mob_pages, x, y)
            if mob_direction is not None:
                self._set_mob_page((self.mob_page_index + mob_direction) % len(self.mob_pages))
                return

        left, top = self._panel_origin()
        if button == 1:
            bx1, by1, bx2, by2 = self._survival_inventory_bounds()
            if bx1 <= x < bx2 and by1 <= y < by2:
                self._open_survival_inventory()
                return
            track_left, track_top, track_right, track_bottom = self._mob_track_bounds()
            if track_left <= x < track_right and track_top <= y < track_bottom:
                self._mob_scroll_dragging = True
                self._set_mob_scroll_from_y(y)
                return
            mob_index = self._mob_entry_at(x, y)
            if mob_index is not None:
                self._spawn_mob_entry(mob_index)
                return
        if button in (4, 5):
            mob_left, mob_top = self._mob_panel_origin()
            if (mob_left <= x < mob_left + self.PANEL_WIDTH
                    and mob_top <= y < mob_top + self.PANEL_HEIGHT):
                self._scroll_mobs(-1 if button == 4 else 1)
            elif left <= x < left + self.PANEL_WIDTH and top <= y < top + self.PANEL_HEIGHT:
                self._scroll_by(-1 if button == 4 else 1)
            return
        if button not in (1, 3):
            return

        scroll_left = left + self.SCROLL_X
        scroll_top = top + self.SCROLL_TOP
        if button == 1 and scroll_left <= x < scroll_left + 16 and scroll_top <= y < scroll_top + self.SCROLL_HEIGHT:
            self._scroll_dragging = True
            self._set_scroll_from_y(y)
            return

        slot = self._slot_at(x, y)
        if slot is not None:
            if slot.inventory is self.catalog_inventory:
                self._click_catalog_slot(slot, button == 1)
            else:
                self._click_inventory_slot(slot, button == 1)
            return

        if self.dragged is not None and not (
            left <= x < left + self.PANEL_WIDTH and top <= y < top + self.PANEL_HEIGHT
        ):
            player = getattr(self.mc, "player", None)
            if player is not None:
                if button == 1:
                    player.drop_player_item(self.dragged)
                    self.dragged = None
                else:
                    player.drop_player_item(self.dragged.split(1))
                    if self.dragged.count <= 0:
                        self.dragged = None

    def mouse_moved(self, x, y, buttons=()):
        if not (buttons and bool(buttons[0])):
            return
        if self._scroll_dragging:
            self._set_scroll_from_y(y)
        if self._mob_scroll_dragging:
            self._set_mob_scroll_from_y(y)

    def mouse_released(self, x, y, button):
        if button == 1:
            self._scroll_dragging = False
            self._mob_scroll_dragging = False

    def draw_default_background(self):
        from game.gameplay.screens import draw_gradient_rect
        draw_gradient_rect(0, 0, self.width, self.height, 0xA0101010, 0xA0101010)

    def _draw_slot_item(self, slot, left, top):
        from types import SimpleNamespace
        from game.entities.item import Item
        from game.gameplay.screens import GuiContainer

        stack = slot.get_stack()
        if stack is None:
            return GuiContainer._draw_slot_item(self, slot, left, top)

        base = Item.block_defs.get(stack.id)
        variant = _metadata_block_faces(stack, base)
        if variant is None:
            return GuiContainer._draw_slot_item(self, slot, left, top)

        proxy_id = f"__creative_icon_{stack.id}_{int(stack.damage) & 15}__"
        while proxy_id in Item.block_defs or proxy_id in Item.item_defs:
            proxy_id += "_"
        Item.block_defs[proxy_id] = variant
        proxy_stack = SimpleNamespace(
            id=proxy_id, count=stack.count, damage=stack.damage,
            tint_item_id=stack.id,
            animations_to_go=getattr(stack, "animations_to_go", 0),
        )
        x, y = left + slot.x, top + slot.y
        try:
            self.mc.gui._draw_item_icon(proxy_stack, x, y, 16)
        finally:
            Item.block_defs.pop(proxy_id, None)
        _draw_stack_count(self.mc.display, stack, x, y)

    @_preserve_legacy_gl_state
    def draw_screen(self, mx, my):
        from OpenGL.GL import (
            GL_BLEND, GL_ONE_MINUS_SRC_ALPHA, GL_QUADS, GL_SRC_ALPHA,
            GL_TEXTURE_2D, glBegin, glBlendFunc, glColor4f, glDisable,
            glEnable, glEnd, glVertex2f,
        )
        from game.gameplay.screens import GuiContainer, draw_tex_rect

        left, top = self._panel_origin()
        self.draw_default_background()
        glColor4f(1.0, 1.0, 1.0, 1.0)
        draw_tex_rect(_ALL_ITEMS_TEXTURE, left, top, 0, 0, self.PANEL_WIDTH, self.PANEL_HEIGHT)

        player = getattr(self.mc, "player", None)
        self.mc.gui.begin_flat_icon_batch()
        try:
            for slot in self.slots:
                self._draw_slot_item(slot, left, top)
                if slot.contains(mx, my, left, top):
                    glDisable(GL_TEXTURE_2D)
                    glEnable(GL_BLEND)
                    glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
                    glColor4f(1.0, 1.0, 1.0, 0.5)
                    glBegin(GL_QUADS)
                    glVertex2f(left + slot.x, top + slot.y)
                    glVertex2f(left + slot.x + 16, top + slot.y)
                    glVertex2f(left + slot.x + 16, top + slot.y + 16)
                    glVertex2f(left + slot.x, top + slot.y + 16)
                    glEnd()
                    glColor4f(1.0, 1.0, 1.0, 1.0)

            chest_left, chest_top, chest_right, chest_bottom = self._survival_inventory_bounds()
            chest_hovered = (
                chest_left <= mx < chest_right and chest_top <= my < chest_bottom
            )
            if chest_hovered:
                glDisable(GL_TEXTURE_2D)
                glEnable(GL_BLEND)
                glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
                glColor4f(1.0, 1.0, 1.0, 0.32)
                glBegin(GL_QUADS)
                glVertex2f(chest_left, chest_top)
                glVertex2f(chest_right, chest_top)
                glVertex2f(chest_right, chest_bottom)
                glVertex2f(chest_left, chest_bottom)
                glEnd()
                glColor4f(1.0, 1.0, 1.0, 1.0)
                glEnable(GL_TEXTURE_2D)
            from game.entities.item import ItemStack
            self.mc.gui._draw_item_icon(
                ItemStack("chest", 1), chest_left + 4, chest_top + 4, 16,
            )

            thumb_travel = self.SCROLL_HEIGHT - self.SCROLL_THUMB_HEIGHT - 1
            max_rows = self._max_scroll_rows()
            fraction = self.scroll_row / max_rows if max_rows else 0.0
            thumb_y = top + self.SCROLL_TOP + round(thumb_travel * fraction)
            draw_tex_rect(_ALL_ITEMS_TEXTURE, left + self.SCROLL_X, thumb_y, 0, 208, 16, 16)
        finally:
            self.mc.gui.end_flat_icon_batch()

        self._draw_mob_catalog(mx, my)

        from OpenGL.GL import GL_DEPTH_TEST, GL_LIGHTING, glDisable, glEnable
        glDisable(GL_DEPTH_TEST)
        glDisable(GL_LIGHTING)
        try:
            item_title = self._page_label()
            mob_title = self._mob_page_label()
            if self.mob_page_index == 0 and self.mob_pages:
                mob_title = translate_mod("creative", "screen.mobSpawning", default="Spawn mob")
            self._draw_catalog_header(
                left, item_title, self.pages, self.page_index, mx, my,
            )
            mob_left, _mob_top = self._mob_panel_origin()
            self._draw_catalog_header(
                mob_left, mob_title, self.mob_pages, self.mob_page_index, mx, my,
            )

            if self.dragged is not None:
                cursor_left, cursor_top = mx - 8, my - 8
                self.mc.gui._draw_item_icon(
                    self.dragged, cursor_left, cursor_top, 16,
                )
                _draw_stack_count(
                    self.mc.display, self.dragged, cursor_left, cursor_top,
                )
        finally:
            glEnable(GL_DEPTH_TEST)
            glEnable(GL_LIGHTING)
            from OpenGL.GL import glColor4f
            glColor4f(1.0, 1.0, 1.0, 1.0)

        hovered_slot = self._slot_at(mx, my)
        if hovered_slot is not None:
            hovered_stack = hovered_slot.get_stack()
            if hovered_stack is not None:
                self.mc.gui.draw_item_tooltip(hovered_stack, mx, my)


def _player_collect_items(original):
    @functools.wraps(original)
    def wrapped(player, *args, **kwargs):
        if not _creative_active(player):
            return original(player, *args, **kwargs)
        gamemode = player.gamemode
        try:
            player.gamemode = 0
            return original(player, *args, **kwargs)
        finally:
            player.gamemode = gamemode
    return wrapped


def _player_tick_survival(original):
    @functools.wraps(original)
    def wrapped(player, dt, *args, **kwargs):
        result = original(player, dt, *args, **kwargs)
        if not _creative_active(player) or player.health <= 0 or player.pos[1] >= -64.0:
            player._creative_void_accum = 0.0
            return result

        accum = float(getattr(player, "_creative_void_accum", 0.0))
        accum += min(max(float(dt), 0.0), 0.25)
        while accum >= 0.05 and player.health > 0:
            accum -= 0.05
            gamemode = player.gamemode
            try:
                player.gamemode = 0
                player.damage_player(4, source="void", bypass_armor=True)
            finally:
                player.gamemode = gamemode
        player._creative_void_accum = accum
        return result
    return wrapped


def _game_loop_update(original):
    @functools.wraps(original)
    def wrapped(game, dt, *args, **kwargs):
        player = getattr(game, "player", None)
        if not _creative_active(player):
            return original(game, dt, *args, **kwargs)

        had_instance_method = "respawn_at" in getattr(player, "__dict__", {})
        saved_method = getattr(player, "respawn_at")

        def guarded_respawn(position):
            if _creative_active(player) and float(player.pos[1]) <= -100.0:
                return None
            return saved_method(position)

        player.respawn_at = guarded_respawn
        try:
            return original(game, dt, *args, **kwargs)
        finally:
            if had_instance_method:
                player.respawn_at = saved_method
            else:
                try:
                    del player.respawn_at
                except AttributeError:
                    pass
    return wrapped


def _install_controller_button_hook():
    if "controller_button" in _ORIGINALS:
        return True
    try:
        controller_module = sys.modules.get("_minecraftpy_mod_controller")
        if controller_module is None:
            from game.app.mods import _LOADED_MODULES
            controller_module = _LOADED_MODULES.get("controller")
        controller_class = getattr(controller_module, "ControllerIntegration", None)
        if controller_class is None:
            return False
        original = controller_class._handle_button

        @functools.wraps(original)
        def controller_button(integration, button, pressed):
            game = integration.game
            player = getattr(game, "player", None)
            if pressed and button in (2, 3) and _creative_active(player):
                player.stop_digging()
                player.stop_using_item()
                game.display_gui_screen(CreativeInventoryScreen())
                return
            return original(integration, button, pressed)

        _ORIGINALS["controller_button"] = original
        controller_class._handle_button = controller_button
        return True
    except Exception:
        return False


def _wrap_game_start_world(original_start_world):
    @functools.wraps(original_start_world)
    def start_world(mc, world_name="World1", *, display_name=None, seed=None,
                    debug_world=False, accurate_generation=None, creative_mode=False):
        current_screen = getattr(mc, "current_screen", None)
        if current_screen is not None and current_screen.__class__.__name__ == "GuiCreateWorld":
            creative_mode = bool(getattr(current_screen, "creative_mode", creative_mode))
        result = original_start_world(
            mc, world_name, display_name=display_name, seed=seed,
            debug_world=debug_world,
            accurate_generation=accurate_generation,
        )
        if creative_mode and getattr(mc, "player", None) is not None:
            mc.player.gamemode = 1
            save_store = getattr(getattr(mc, "world", None), "save_store", None)
            save_level = getattr(save_store, "save_level", None)
            if callable(save_level):
                save_level(mc.world, mc.player)
        if getattr(mc, "player", None) is not None:
            mc.player._creative_mod_active = int(getattr(mc.player, "gamemode", 0)) == 1
        return result
    return start_world


def _install_hooks(game):
    global _INSTALLED
    if _INSTALLED:
        return
    from game.entities.player import Player
    from game.entities.entity import Entity
    from game.app.game import Game
    from game.app.loop import GameLoopMixin
    from game.app.input import GameInputMixin
    from game.world import World
    from game.gameplay.screens import (
        GuiSelectWorld, GuiCreateWorld, GuiButton, GuiGeneratedModSettings,
    )
    from game.entities import player_model

    _ORIGINALS["player_handle_keys"] = Player.handle_keys
    Player.handle_keys = _player_handle_keys(Player.handle_keys)
    _ORIGINALS["player_update"] = Player.update
    Player.update = _player_update(Player.update)
    _ORIGINALS["player_collect_items"] = Player.collect_items
    Player.collect_items = _player_collect_items(Player.collect_items)
    _ORIGINALS["player_tick_survival"] = Player._tick_survival
    Player._tick_survival = _player_tick_survival(Player._tick_survival)
    _ORIGINALS["game_loop_update"] = GameLoopMixin._update
    GameLoopMixin._update = _game_loop_update(GameLoopMixin._update)
    _ORIGINALS["player_inside_opaque_block"] = Player._inside_opaque_block
    Player._inside_opaque_block = _player_inside_opaque_block(Player._inside_opaque_block)
    _ORIGINALS["player_can_be_collided_with"] = Player.can_be_collided_with
    Player.can_be_collided_with = _player_can_be_collided_with(Player.can_be_collided_with)
    _ORIGINALS["player_can_be_pushed"] = Player.can_be_pushed
    Player.can_be_pushed = _player_can_be_pushed(Player.can_be_pushed)
    _ORIGINALS["apply_entity_collisions"] = Entity._apply_entity_collisions
    Entity._apply_entity_collisions = _apply_entity_collisions(Entity._apply_entity_collisions)
    _ORIGINALS["entity_move"] = Entity.move
    Entity.move = _entity_move(Entity.move)
    _ORIGINALS["inside_block_overlay"] = player_model.inside_opaque_block_texture
    player_model.inside_opaque_block_texture = _inside_block_overlay(
        player_model.inside_opaque_block_texture
    )

    _ORIGINALS["mod_settings_position"] = GuiGeneratedModSettings._position_controls
    original_position_controls = GuiGeneratedModSettings._position_controls

    @functools.wraps(original_position_controls)
    def position_mod_controls(screen):
        original_position_controls(screen)
        if getattr(getattr(screen, "entry", None), "identifier", None) != MOD_ID:
            return
        for index, setting in enumerate(screen.settings):
            if setting.get("key") == "give_stacks":
                control = screen._toggle_controls.get(index)
                if control is not None:
                    control.text = _give_choice_label(
                        screen.config.get("give_stacks", True)
                    )

    GuiGeneratedModSettings._position_controls = position_mod_controls

    _ORIGINALS["game_start_world"] = Game.start_world
    Game.start_world = _wrap_game_start_world(Game.start_world)

    _ORIGINALS["game_key"] = GameInputMixin._game_key
    original_game_key = GameInputMixin._game_key

    @functools.wraps(original_game_key)
    def game_key(mc, event):
        player = getattr(mc, "player", None)
        inventory_binding = getattr(mc.settings, "key_inventory", None)
        inventory_key = inventory_binding.key if inventory_binding else pg.K_e
        if event.key == inventory_key and _creative_active(player):
            player.stop_digging()
            player.stop_using_item()
            mc.display_gui_screen(CreativeInventoryScreen())
            return
        return original_game_key(mc, event)

    GameInputMixin._game_key = game_key

    _install_controller_button_hook()

    _ORIGINALS["input_events"] = GameInputMixin._handle_events
    original_handle_events = GameInputMixin._handle_events

    @functools.wraps(original_handle_events)
    def handle_events(mc):
        original_event_get = pg.event.get
        inventory_open = isinstance(
            getattr(mc, "current_screen", None), CreativeInventoryScreen,
        )

        def event_get(*args, **kwargs):
            events = original_event_get(*args, **kwargs)
            translated = []
            wheel_type = getattr(pg, "MOUSEWHEEL", None)
            for event in events:
                event_type = getattr(event, "type", None)
                if inventory_open and wheel_type is not None and event_type == wheel_type:
                    amount = int(getattr(event, "y", 0))
                    if getattr(event, "flipped", False):
                        amount = -amount
                    if amount:
                        translated.append(pg.event.Event(
                            pg.MOUSEBUTTONDOWN,
                            {"button": 4 if amount > 0 else 5,
                             "pos": pg.mouse.get_pos()},
                        ))
                else:
                    translated.append(event)
            return translated

        pg.event.get = event_get
        try:
            return original_handle_events(mc)
        finally:
            pg.event.get = original_event_get

    GameInputMixin._handle_events = handle_events

    _ORIGINALS["world_select_init"] = GuiSelectWorld.init_gui
    original_select_init = GuiSelectWorld.init_gui

    def select_init(screen):
        original_select_init(screen)
        screen.creative_mode = bool(getattr(screen, "creative_mode", False))

    GuiSelectWorld.init_gui = select_init

    _ORIGINALS["create_world_init"] = GuiCreateWorld.init_gui
    original_create_init = GuiCreateWorld.init_gui

    @functools.wraps(original_create_init)
    def create_world_init(screen):
        original_create_init(screen)
        screen.creative_mode = bool(getattr(screen.parent, "creative_mode", False))
        mode_rect = getattr(screen, "create_layout", {}).get(
            "mode_rect",
            (screen.width // 2 - 100, screen.height // 4 + 180, 200, 20),
        )
        screen.controls.append(GuiButton(
            9, *mode_rect[:2],
            translate_mod(
                "creative", "worldSelect.gamemodeCreative" if screen.creative_mode else "worldSelect.gamemodeSurvival",
            ),
            mode_rect[2], mode_rect[3],
        ))

    GuiCreateWorld.init_gui = create_world_init
    _ORIGINALS["create_world_action"] = GuiCreateWorld.action_performed
    original_create_action = GuiCreateWorld.action_performed

    @functools.wraps(original_create_action)
    def create_world_action(screen, button):
        if button.id == 9:
            screen.creative_mode = not screen.creative_mode
            if getattr(screen, "parent", None) is not None:
                screen.parent.creative_mode = screen.creative_mode
            button.text = translate_mod(
                "creative", "worldSelect.gamemodeCreative" if screen.creative_mode else "worldSelect.gamemodeSurvival",
            )
            return
        return original_create_action(screen, button)

    GuiCreateWorld.action_performed = create_world_action

    _ORIGINALS["world_select_action"] = GuiSelectWorld.action_performed
    original_select_action = GuiSelectWorld.action_performed

    def select_action(screen, button):
        if 0 <= button.id < 5 and not hasattr(screen, "entries"):
            try:
                screen.error_text = None
                world_name = f"World{button.id + 1}"
                try:
                    alt_held = bool(pg.key.get_mods() & pg.KMOD_ALT)
                except pg.error:
                    alt_held = False
                from game.gameplay.screens import _world_slot_exists
                slot_exists = _world_slot_exists(screen.save_root, button.id + 1)
                debug_world = (not slot_exists) and alt_held
                accurate = screen.accurate_generation if not slot_exists else None
                screen.mc.start_world(
                    world_name, debug_world=debug_world,
                    accurate_generation=accurate,
                    creative_mode=bool(screen.creative_mode and not slot_exists),
                )
            except Exception as error:
                from game.localization import translate_mod
                screen.error_text = translate_mod(
                    "creative", "worldSelect.openError", button.id + 1, str(error),
                )
            return
        return original_select_action(screen, button)

    GuiSelectWorld.action_performed = select_action
    _INSTALLED = True


def initialize(game):
    from game.app.mods import load_mod_config
    _apply_config(load_mod_config(MOD_ID, _DEFAULTS))
    _install_hooks(game)


def on_world_tick(game, world, player, dt):
    if "controller_button" not in _ORIGINALS:
        _install_controller_button_hook()
    if player is None:
        return
    if int(getattr(player, "gamemode", 0)) == 1:
        player._creative_mod_active = True
        if not hasattr(player, "_creative_flight_enabled"):
            player._creative_flight_enabled = False
        if not hasattr(player, "_creative_jump_was_down"):
            player._creative_jump_was_down = False
        if not hasattr(player, "_creative_jump_toggle_window"):
            player._creative_jump_toggle_window = 0.0
    else:
        player._creative_mod_active = False
        player._creative_flight_enabled = False
        player._creative_flight_active = False
        player._creative_noclip_active = False
