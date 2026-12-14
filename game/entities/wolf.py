from __future__ import annotations

import math

from .animal import Animal
from .entity import Entity


class Wolf(Animal):

    WIDTH = 0.8
    HEIGHT = 0.8
    HEALTH = 10  
    MOVE_SPEED = 1.1
    MAX_SPAWN_GROUP = 8
    LIVING_SOUND = None
    HURT_SOUND = "mob.wolf.hurt"
    DEATH_SOUND = "mob.wolf.death"
    DROP_ITEM = None
    TARGET_RANGE = 16.0

    def __init__(self, pos, *, yaw=None, rng=None):
        super().__init__(pos, yaw=yaw, rng=rng)
        self.size = (self.WIDTH, self.HEIGHT, self.WIDTH)
        self.health = self.HEALTH
        self.prev_health = self.HEALTH
        self.MOVE_SPEED = type(self).MOVE_SPEED
        self.skin_path = "mob/wolf.png"
        self.owner = ""
        self.angry = False
        self.sitting = False
        self.looks_with_interest = False
        self.interest_angle = 0.0
        self.prev_interest_angle = 0.0
        self.is_wet = False
        self.is_shaking = False
        self.shake_progress = 0.0
        self.prev_shake_progress = 0.0
        self._drops_spawned = False

    @property
    def is_tamed(self) -> bool:
        return bool(str(self.owner or "").strip())

    @property
    def is_angry(self) -> bool:
        return bool(self.angry)

    @property
    def is_sitting(self) -> bool:
        return bool(self.sitting)

    def set_owner(self, owner: str | None) -> None:
        self.owner = str(owner or "").strip()[:16]
        self._refresh_skin()

    def set_angry(self, angry: bool) -> None:
        self.angry = bool(angry)
        self._refresh_skin()

    def set_sitting(self, sitting: bool) -> None:
        self.sitting = bool(sitting)
        if self.sitting:
            self.path_to_entity = None
            self.player_to_attack = None
            self.move_forward = 0.0
            self.move_strafing = 0.0
            self.is_jumping = False
        self._refresh_skin()

    def _refresh_skin(self) -> None:
        if self.is_tamed:
            self.skin_path = "mob/wolf_tame.png"
        elif self.angry:
            self.skin_path = "mob/wolf_angry.png"
        else:
            self.skin_path = "mob/wolf.png"

    @staticmethod
    def _player_name(player) -> str:
        for attr in ("username", "skin_username", "name"):
            value = getattr(player, attr, None)
            if value:
                return str(value).strip()
        return ""

    def is_owner(self, player) -> bool:
        owner = str(self.owner or "").strip()
        name = self._player_name(player)
        return bool(owner and name and owner.casefold() == name.casefold())

    def _is_same_owner_wolf(self, entity) -> bool:
        if not isinstance(entity, Wolf) or not self.is_tamed or not entity.is_tamed:
            return False
        owner = str(self.owner or "").strip().casefold()
        other_owner = str(entity.owner or "").strip().casefold()
        return bool(owner and owner == other_owner)

    def _owner_entity(self):
        if not self.is_tamed:
            return None
        for player in self._world_players():
            if self.is_owner(player) and self._is_alive(player):
                return player
        return None

    def get_tail_angle(self) -> float:
        if self.angry:
            return math.pi * 0.49
        if self.is_tamed:
            health_fraction = max(0.0, min(1.0, float(self.health) / float(self.HEALTH)))
            return math.pi * (0.15 + 0.40 * health_fraction)
        return math.pi * 0.2

    def _stop_moving(self) -> None:
        self.move_forward = 0.0
        self.move_strafing = 0.0
        self.random_yaw_velocity = 0.0
        self.is_jumping = False
        self._pending_path_yaw = None

    @staticmethod
    def _held_item_id(player) -> str:
        inventory = getattr(player, "inventory", None)
        getter = getattr(inventory, "get_active_item", None)
        held = getter() if callable(getter) else None
        return str(getattr(held, "id", "") or "") if held is not None else ""

    def _player_has_interest_item(self, player) -> bool:
        held_id = self._held_item_id(player)
        if self.is_tamed:
            return held_id == "raw_porkchop"
        return held_id == "bone"

    def _nearest_player_for_look(self):
        best = None
        best_distance_sq = float(self.IDLE_LOOK_RANGE) ** 2
        for player in self._world_players():
            if not self._is_alive(player) or not self._player_has_interest_item(player):
                continue
            dx = float(player.pos[0]) - float(self.pos[0])
            dy = float(player.pos[1]) - float(self.pos[1])
            dz = float(player.pos[2]) - float(self.pos[2])
            distance_sq = dx * dx + dy * dy + dz * dz
            if distance_sq >= best_distance_sq or not self.can_entity_be_seen(player):
                continue
            best = player
            best_distance_sq = distance_sq
        return best if best is not None else super()._nearest_player_for_look()

    def get_interest_angle(self, partial: float = 0.0) -> float:
        alpha = max(0.0, min(1.0, float(partial)))
        previous = float(self.prev_interest_angle)
        current = float(self.interest_angle)
        return (previous + (current - previous) * alpha) * 0.15 * math.pi

    def get_shake_angle(self, partial: float = 0.0, offset: float = 0.0) -> float:
        alpha = max(0.0, min(1.0, float(partial)))
        progress = (
            float(self.prev_shake_progress)
            + (float(self.shake_progress) - float(self.prev_shake_progress)) * alpha
            + float(offset)
        ) / 1.8
        progress = max(0.0, min(1.0, progress))
        return (
            math.sin(progress * math.pi)
            * math.sin(progress * math.pi * 11.0)
            * 0.15 * math.pi
        )

    def get_wet_brightness(self, partial: float = 0.0) -> float:
        if not self.is_wet:
            return 1.0
        alpha = max(0.0, min(1.0, float(partial)))
        progress = (
            float(self.prev_shake_progress)
            + (float(self.shake_progress) - float(self.prev_shake_progress)) * alpha
        )
        return 0.75 + max(0.0, min(2.0, progress)) * 0.125

    def _start_wet_shake(self) -> None:
        self.is_shaking = True
        self.shake_progress = 0.0
        self.prev_shake_progress = 0.0
        pitch = (self._rng.random() - self._rng.random()) * 0.2 + 1.0
        self._play_world_sound("mob.wolf.shake", volume=1.0, pitch=pitch, position=self.pos)

    def _spawn_shake_splashes(self) -> None:
        world = Entity.world
        spawn = getattr(world, "spawn_particle", None) if world is not None else None
        if not callable(spawn):
            return
        particle_count = int(math.sin((self.shake_progress - 0.4) * math.pi) * 7.0)
        if particle_count <= 0:
            return
        base_y = float(self.pos[1])
        get_box = getattr(self, "get_bounding_box", None)
        if callable(get_box):
            try:
                box = get_box()
                if box is not None and len(box) == 6:
                    base_y = float(box[1])
            except (TypeError, ValueError, AttributeError, IndexError):
                pass
        for _ in range(particle_count):
            ox = (self._rng.random() * 2.0 - 1.0) * self.WIDTH * 0.5
            oz = (self._rng.random() * 2.0 - 1.0) * self.WIDTH * 0.5
            spawn(
                "splash", self.pos[0] + ox, base_y + 0.8, self.pos[2] + oz,
                float(self.vel[0]), float(self.vel[1]), float(self.vel[2]),
            )

    def _advance_wolf_animation_tick(self) -> None:
        if getattr(self, "_mp_remote_entity", False):
            return
        self.prev_interest_angle = self.interest_angle
        target = self._look_target
        self.looks_with_interest = bool(
            target is not None
            and self._is_alive(target)
            and self.path_to_entity is None
            and not self.angry
            and self._player_has_interest_item(target)
        )
        interest_target = 1.0 if self.looks_with_interest else 0.0
        self.interest_angle += (interest_target - self.interest_angle) * 0.4

        self.prev_shake_progress = self.shake_progress
        if self.in_water:
            self.is_wet = True
            self.is_shaking = False
            self.shake_progress = 0.0
            self.prev_shake_progress = 0.0
            return

        if self.is_wet and not self.is_shaking and self.path_to_entity is None:
            self._start_wet_shake()
            return

        if not self.is_shaking:
            return

        self.shake_progress += 0.05
        if self.prev_shake_progress >= 2.0:
            self.is_wet = False
            self.is_shaking = False
            self.shake_progress = 0.0
            self.prev_shake_progress = 0.0
            return

        if self.shake_progress > 0.4:
            self._spawn_shake_splashes()

    def _advance_living_visual_tick(self, dx: float, dz: float, travelled: float) -> None:
        super()._advance_living_visual_tick(dx, dz, travelled)
        self._advance_wolf_animation_tick()

    def _find_nearby_sheep(self):
        from .sheep import Sheep

        world = Entity.world
        if world is None:
            return None
        candidates = []
        for entity in tuple(getattr(world, "entities", ()) or ()):
            if not isinstance(entity, Sheep) or not self._is_alive(entity):
                continue
            dx = float(entity.pos[0]) - self.pos[0]
            dy = float(entity.pos[1]) - self.pos[1]
            dz = float(entity.pos[2]) - self.pos[2]
            if abs(dx) <= 16.0 and abs(dz) <= 16.0 and abs(dy) <= 4.0:
                candidates.append(entity)
        return candidates[self._rand_int(len(candidates))] if candidates else None

    def find_player_to_attack(self):
        if not self.angry:
            return None
        owner = self._owner_entity()
        best = None
        best_distance_sq = self.TARGET_RANGE * self.TARGET_RANGE
        for player in self._world_players():
            if player is owner or not self._is_alive(player):
                continue
            dx = float(player.pos[0]) - self.pos[0]
            dy = float(player.pos[1]) - self.pos[1]
            dz = float(player.pos[2]) - self.pos[2]
            distance_sq = dx * dx + dy * dy + dz * dz
            if distance_sq >= best_distance_sq:
                continue
            if self.can_entity_be_seen(player):
                best = player
                best_distance_sq = distance_sq
        return best

    def _update_player_action_state(self) -> None:
        if self.in_water or self.in_lava:
            self.set_sitting(False)

        if self._is_same_owner_wolf(self.player_to_attack):
            self.player_to_attack = None
            self.path_to_entity = None

        if self.sitting:
            self.path_to_entity = None
            self.player_to_attack = None
            self._stop_moving()
            self._idle_look()
            return

        owner = self._owner_entity()
        if self.is_tamed and self.player_to_attack is None:
            attacker = (
                getattr(owner, "last_damage_attacker", None)
                if owner is not None and int(getattr(owner, "hurt_time", 0)) > 0 else None
            )
            if self._is_alive(attacker) and attacker is not owner:
                self.player_to_attack = attacker
            elif owner is not None:
                if self.distance_to_entity(owner) > 5.0:
                    self.player_to_attack = owner
                else:
                    self.path_to_entity = None
                    self._stop_moving()
                    self._idle_look()
                    return
            else:
                self.set_sitting(True)
                self._stop_moving()
                return

        follow_owner = bool(self.is_tamed and owner is not None and self.player_to_attack is owner)
        if follow_owner and self.distance_to_entity(owner) <= 5.0:
            self.player_to_attack = None
            self.path_to_entity = None
            self._stop_moving()
            self._idle_look()
            return

        super()._update_player_action_state()

        if follow_owner and owner is not None and self.distance_to_entity(owner) > 12.0:
            if self.path_to_entity is None:
                self._try_teleport_to_owner(owner)

        if (not self.is_tamed and self.player_to_attack is None
                and self.path_to_entity is None and self._rand_int(100) == 0):
            sheep = self._find_nearby_sheep()
            if sheep is not None:
                self.player_to_attack = sheep
                self.path_to_entity = self._path_to_target()

    def _try_teleport_to_owner(self, owner) -> bool:
        world = Entity.world
        if world is None or self.in_water or self.in_lava:
            return False
        original_pos = list(self.pos)
        original_prev_pos = list(getattr(self, "prev_pos", self.pos))
        original_vel = list(self.vel)
        original_ground = bool(self.on_ground)
        original_blocked_down = bool(self._blocked_down)
        original_vertical_collision = bool(self.vertical_collision)
        original_horizontal_collision = bool(self.horizontal_collision)
        original_y_size = float(self.y_size)
        original_render_y_offset = float(self.render_y_offset)
        original_fall_distance = float(getattr(self, "_fall_distance", 0.0))
        try:
            from game.block import Block
            from game.block.fire_rules import is_normal_cube
            bx = math.floor(float(owner.pos[0]) + 0.5) - 2
            bz = math.floor(float(owner.pos[2]) + 0.5) - 2
            owner_box_getter = getattr(owner, "get_bounding_box", None)
            owner_min_y = float(owner.pos[1])
            if callable(owner_box_getter):
                try:
                    owner_box = owner_box_getter()
                    if owner_box is not None and len(owner_box) == 6:
                        owner_min_y = float(owner_box[1])
                except (TypeError, ValueError, AttributeError, IndexError):
                    pass
            by = math.floor(owner_min_y + 0.5)
            for dx in range(5):
                for dz in range(5):
                    if 1 <= dx <= 3 and 1 <= dz <= 3:
                        continue
                    x, z, y = bx + dx, bz + dz, by
                    floor_block = world.get_block_type(x, y - 1, z)
                    if not is_normal_cube(Block._block_defs.get(floor_block)):
                        continue
                    if world.get_block_type(x, y, z) is not None:
                        continue
                    if world.get_block_type(x, y + 1, z) is not None:
                        continue
                    px, py, pz = float(x), float(y) - 0.5, float(z)
                    if self._collides(px, py, pz):
                        continue
                    if self._overlaps_any_liquid(px, py, pz):
                        continue
                    if not self._aabb_clear_of_spawn_blockers(px, py, pz):
                        continue
                    self.pos[:] = [px, py, pz]
                    self.vel[:] = [0.0, 0.0, 0.0]
                    self.y_size = 0.0
                    self.render_y_offset = 0.0
                    self.on_ground = False
                    self._prev_on_ground_for_fall = True
                    self._fall_distance = 0.0
                    self.horizontal_collision = False
                    self.vertical_collision = False
                    self._blocked_down = False
                    self._jump_airborne = False

                    self.move(0.0, -0.05, 0.0)
                    if not self._blocked_down:
                        self.pos[:] = original_pos
                        self.prev_pos[:] = original_prev_pos
                        self.vel[:] = original_vel
                        self.on_ground = original_ground
                        self._blocked_down = original_blocked_down
                        self.vertical_collision = original_vertical_collision
                        self.horizontal_collision = original_horizontal_collision
                        self.y_size = original_y_size
                        self.render_y_offset = original_render_y_offset
                        self._fall_distance = original_fall_distance
                        continue
                    self.on_ground = True
                    self._prev_on_ground_for_fall = True
                    self._fall_distance = 0.0
                    self.y_size = 0.0
                    self.render_y_offset = 0.0
                    self.prev_pos[:] = self.pos
                    self.path_to_entity = None
                    self.player_to_attack = None
                    self._path_retry_cooldown = 0
                    self._stop_moving()
                    sync_spatial = getattr(world, "_sync_entity_spatial_index", None)
                    if callable(sync_spatial):
                        sync_spatial(self)
                    return True
        except Exception:
            return False
        return False

    def attack_entity(self, target, distance: float) -> None:
        owner = self._owner_entity()
        if (target is None or target is owner or self._is_same_owner_wolf(target)
                or self.attack_time > 0):
            return
        if 2.0 < distance < 6.0 and self._rand_int(10) == 0:
            if self.on_ground:
                dx = float(target.pos[0]) - self.pos[0]
                dz = float(target.pos[2]) - self.pos[2]
                length = math.sqrt(dx * dx + dz * dz) or 1.0
                self.vel[0] = dx / length * 0.4 + self.vel[0] * 0.2
                self.vel[2] = dz / length * 0.4 + self.vel[2] * 0.2
                self.vel[1] = 0.4
                self.on_ground = False
            return

        target_bottom = float(target.pos[1])
        target_top = target_bottom + float(target.size[1])
        own_bottom = float(self.pos[1])
        own_top = own_bottom + float(self.size[1])
        if distance < 1.5 and target_top > own_bottom and target_bottom < own_top:
            self.attack_time = 20
            damage_player = getattr(target, "damage_player", None)
            if callable(damage_player):
                damage_player(4 if self.is_tamed else 2, source="mob", attacker=self)
            else:
                damage = getattr(target, "attack_entity_from", None)
                if callable(damage):
                    damage(self, 4 if self.is_tamed else 2)

    def _alert_nearby_wolves(self, attacker) -> None:
        world = Entity.world
        if world is None or attacker is None:
            return
        if not (getattr(attacker, "is_living_entity", False)
                or type(attacker).__name__ in {"Player", "RemotePlayer"}):
            return
        if type(attacker).__name__ in {"Creeper", "Ghast"}:
            return
        for entity in tuple(getattr(world, "entities", ()) or ()):
            if entity is self or not isinstance(entity, Wolf) or entity.is_tamed:
                continue
            if entity.player_to_attack is not None:
                continue
            dx = float(entity.pos[0]) - self.pos[0]
            dy = float(entity.pos[1]) - self.pos[1]
            dz = float(entity.pos[2]) - self.pos[2]
            if abs(dx) > 16.0 or abs(dz) > 16.0 or abs(dy) > 4.0:
                continue
            entity.player_to_attack = attacker
            if type(attacker).__name__ in {"Player", "RemotePlayer"}:
                entity.set_angry(True)

    def attack_entity_from(self, attacker=None, amount=1) -> bool:
        source = attacker
        if attacker is not None and hasattr(attacker, "shooting_entity"):
            source = getattr(attacker, "shooting_entity", None) or attacker
        if self._is_same_owner_wolf(source):
            return False
        self.set_sitting(False)
        try:
            adjusted = max(0, int(amount))
        except (TypeError, ValueError):
            return False
        if source is not None and type(source).__name__ not in {"Player", "RemotePlayer"} \
                and type(attacker).__name__ not in {"ArrowEntity"}:
            adjusted = (adjusted + 1) // 2
        accepted = super().attack_entity_from(attacker, adjusted)
        if not accepted:
            return False

        if self.is_tamed:
            if source is not None and not self.is_owner(source) and source is not self:
                self.player_to_attack = source
                self.set_sitting(False)
        else:
            if source is not None and self._is_alive(source):
                self.player_to_attack = source
            if source is not None and type(source).__name__ in {"Player", "RemotePlayer"}:
                self.set_angry(True)
                self.player_to_attack = source
            self._alert_nearby_wolves(source)
        self._refresh_skin()
        return True

    def _play_world_sound(self, name, volume=1.0, pitch=1.0, position=None) -> None:
        super()._play_world_sound(
            name, volume=float(volume) * 0.4, pitch=pitch, position=position,
        )

    def _tick_living_sound(self) -> None:
        if self._rand_int(1000) < self._living_sound_time:
            self._living_sound_time = -80
            if self.angry:
                name = "mob.wolf.growl"
            elif self._rand_int(3) == 0:
                name = "mob.wolf.whine" if self.is_tamed and self.health < self.HEALTH else "mob.wolf.panting"
            else:
                name = "mob.wolf.bark"
            pitch = (self._rng.random() - self._rng.random()) * 0.2 + 1.0
            self._play_world_sound(name, volume=1.0, pitch=pitch, position=self.pos)
        self._living_sound_time += 1

    def _tick_despawn(self) -> None:
        if self.is_tamed:
            return
        super()._tick_despawn()

    def _show_taming_particles(self, success: bool) -> None:
        world = Entity.world
        spawn = getattr(world, "spawn_particle", None) if world is not None else None
        if not callable(spawn):
            return
        name = "heart" if success else "smoke"
        for _ in range(7):
            mx = self._rng.gauss(0.0, 0.02)
            my = self._rng.gauss(0.0, 0.02)
            mz = self._rng.gauss(0.0, 0.02)
            spawn(
                name,
                self.pos[0] + (self._rng.random() * 2.0 - 1.0) * self.WIDTH,
                self.pos[1] + 0.5 + self._rng.random() * self.HEIGHT,
                self.pos[2] + (self._rng.random() * 2.0 - 1.0) * self.WIDTH,
                mx, my, mz,
            )

    @staticmethod
    def _consume_current_item(inventory) -> None:
        consume = getattr(inventory, "consume_current", None)
        if callable(consume):
            consume(1)
            return
        getter = getattr(inventory, "get_active_item", None)
        held = getter() if callable(getter) else None
        if held is None:
            return
        held.count -= 1
        if held.count <= 0:
            slot = int(getattr(inventory, "active_idx", getattr(inventory, "current_item", 0)))
            setter = getattr(inventory, "set_stack", None)
            if callable(setter):
                setter(slot, None)

    def interact(self, player):
        if self.dead or self.health <= 0 or player is None:
            return False
        if not self._is_alive(player):
            return False
        inventory = getattr(player, "inventory", None)
        get_active = getattr(inventory, "get_active_item", None)
        held = get_active() if callable(get_active) else None
        held_id = str(getattr(held, "id", "")) if held is not None else ""
        world = Entity.world
        if (bool(getattr(world, "_multiplayer_client_world", False))
                and bool(getattr(self, "_mp_remote_entity", False))):
            request = getattr(world, "_network_entity_interact_callback", None)
            if not callable(request):
                return False
            if not self.is_tamed and held_id == "bone" and not self.angry:
                return bool(request(self, "wolf_tame"))
            if self.is_tamed and held_id == "raw_porkchop" and self.health < self.HEALTH:
                return bool(request(self, "wolf_feed"))
            if self.is_owner(player):
                return bool(request(self, "wolf_sit"))
            return False

        if not self.is_tamed:
            if held_id != "bone" or held is None or int(getattr(held, "count", 0)) <= 0 or self.angry:
                return False
            self._consume_current_item(inventory)
            if self._rand_int(3) == 0:
                self.set_owner(self._player_name(player))
                self.set_sitting(True)
                self.health = self.HEALTH
                self.prev_health = self.health
                self._show_taming_particles(True)
            else:
                self._show_taming_particles(False)
            return True

        if (held_id == "raw_porkchop" and held is not None
                and int(getattr(held, "count", 0)) > 0 and self.health < self.HEALTH):
            self._consume_current_item(inventory)
            old_health = self.health
            self.health = min(self.HEALTH, self.health + 3)
            self.prev_health = self.health
            self.hearts_life = 0
            self._refresh_skin()
            if self.health > old_health:
                self._show_taming_particles(True)
            return self.health > old_health

        if self.is_owner(player):
            self.set_sitting(not self.sitting)
            return True
        return False

    def get_can_spawn_here(self, x: float, y: float, z: float) -> bool:
        world = Entity.world
        if world is not None and callable(getattr(world, "get_biome", None)):
            try:
                biome = world.get_biome(math.floor(x), math.floor(z))
                if str(getattr(biome, "key", "")) not in {"forest", "taiga"}:
                    return False
            except Exception:
                return False
        return super().get_can_spawn_here(x, y, z)

    def draw(self):
        from .mob_models import draw_living_with_model

        self._refresh_skin()
        draw_living_with_model(self, "wolf")


def command_owned_wolves_to_attack(owner, target) -> int:
    if owner is None or target is None or target is owner:
        return 0
    if not getattr(target, "is_living_entity", False):
        return 0
    if not Wolf._is_alive(target):
        return 0
    if type(target).__name__ in {"Creeper", "Ghast"}:
        return 0

    world = Entity.world
    if world is None:
        return 0
    owner_name = Wolf._player_name(owner)
    if not owner_name:
        return 0
    if (isinstance(target, Wolf) and target.is_tamed
            and str(target.owner or "").strip().casefold() == owner_name.casefold()):
        return 0

    commanded = 0
    for wolf in tuple(getattr(world, "entities", ()) or ()):
        if (not isinstance(wolf, Wolf) or not wolf.is_tamed or not wolf._is_alive(wolf)
                or not wolf.is_owner(owner) or wolf is target):
            continue
        dx = float(wolf.pos[0]) - float(owner.pos[0])
        dy = float(wolf.pos[1]) - float(owner.pos[1])
        dz = float(wolf.pos[2]) - float(owner.pos[2])
        if abs(dx) > 16.0 or abs(dz) > 16.0 or abs(dy) > 4.0:
            continue
        wolf.set_sitting(False)
        wolf.player_to_attack = target
        wolf.path_to_entity = None
        wolf._path_retry_cooldown = 0
        commanded += 1
    return commanded


EntityWolf = Wolf
