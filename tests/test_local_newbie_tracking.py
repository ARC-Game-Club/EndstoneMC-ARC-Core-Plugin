import os
import sys
import tempfile
import types
import unittest
from types import SimpleNamespace

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

# Provide minimal endstone stub if running outside EndStone server
if "endstone" not in sys.modules:
    endstone_mod = types.ModuleType("endstone")
    class _ColorFormat:
        RED = GREEN = YELLOW = BLUE = AQUA = GOLD = WHITE = GRAY = RESET = BOLD = ""
    class _Plugin:
        pass
    class _Player:
        pass
    class _GameMode:
        CREATIVE = 1
        SURVIVAL = 0
        ADVENTURE = 2
        SPECTATOR = 6
    endstone_mod.ColorFormat = _ColorFormat
    endstone_mod.Player = _Player
    endstone_mod.GameMode = _GameMode
    sys.modules["endstone"] = endstone_mod

    for sub, attrs in [
        ("endstone.plugin", {"Plugin": _Plugin}),
        ("endstone.command", {"Command": object, "CommandSender": object}),
        ("endstone.event", {
            "event_handler": lambda fn=None, **kw: (fn if fn is not None else (lambda f: f)),
            "PlayerJoinEvent": object, "PlayerQuitEvent": object,
            "PlayerRespawnEvent": object, "BlockBreakEvent": object,
            "BlockPlaceEvent": object, "PlayerDeathEvent": object,
            "PlayerInteractEvent": object, "ActorExplodeEvent": object,
            "PlayerInteractActorEvent": object, "ActorDamageEvent": object,
            "ActorDeathEvent": object, "ActorSpawnEvent": object,
            "PlayerChatEvent": object, "PlayerDropItemEvent": object,
            "PlayerPickupItemEvent": object, "PlayerItemHeldEvent": object,
            "PlayerItemConsumeEvent": object, "PlayerTeleportEvent": object,
            "PlayerCommandEvent": object, "ServerCommandEvent": object,
            "PlayerGameModeChangeEvent": object,
        }),
        ("endstone.form", {
            "ActionForm": object, "ModalForm": object, "MessageForm": object,
            "Label": object, "TextInput": object, "Dropdown": object,
            "Toggle": object, "Slider": object, "StepSlider": object,
        }),
        ("endstone.inventory", {"ItemStack": object}),
        ("endstone.level", {"Dimension": object, "Location": object}),
        ("endstone.scoreboard", {"Criteria": object, "DisplaySlot": object, "ObjectiveSortOrder": object}),
        ("endstone.damage", {"DamageSource": object}),
        ("endstone.actor", {"Actor": object}),
        ("endstone.block", {"Block": object}),
    ]:
        m = types.ModuleType(sub)
        for k, v in attrs.items():
            setattr(m, k, v)
        sys.modules[sub] = m

from endstone_arc_core.DatabaseManager import DatabaseManager
from endstone_arc_core.arc_core_plugin import ARCCorePlugin


class _FakeSettingManager:
    def GetSetting(self, key):
        if key == "DEFAULT_FREE_LAND_BLOCKS":
            return "1500"
        return ""


class _Harness:
    def __init__(self, db_path: str, sync_mode: str):
        self.database_manager = DatabaseManager(db_path)
        self.setting_manager = _FakeSettingManager()
        self._sync_consumer_mode = sync_mode
        self.logs = []
        self.basic_init_calls = 0

        self.database_manager.create_table(
            "player_basic_info",
            {
                "uuid": "TEXT PRIMARY KEY",
                "xuid": "TEXT NOT NULL",
                "name": "TEXT NOT NULL",
                "last_join_time": "TEXT",
            },
        )
        self.database_manager.create_table(
            "player_local_info",
            {
                "xuid": "TEXT PRIMARY KEY",
                "is_op": "INTEGER DEFAULT 0",
                "remaining_free_land_blocks": "INTEGER DEFAULT 1500",
                "last_checkin_date": "TEXT",
                "total_checkin_count": "INTEGER DEFAULT 0",
                "last_checkin_at": "TEXT",
                "continuous_checkin_days": "INTEGER DEFAULT 0",
            },
        )

    def _safe_log(self, level, msg):
        self.logs.append((level, msg))

    def _resolve_xuid(self, player):
        return str(player.xuid)

    def _is_sync_consumer_client(self):
        return ARCCorePlugin._is_sync_consumer_client(self)

    def init_local_seen_players_table(self):
        return ARCCorePlugin.init_local_seen_players_table(self)

    def _is_local_seen_player(self, xuid):
        return ARCCorePlugin._is_local_seen_player(self, xuid)

    def _mark_local_seen_player(self, xuid):
        return ARCCorePlugin._mark_local_seen_player(self, xuid)

    def _pull_basic_info_from_hub(self, xuid):
        return None

    def _cache_basic_info_row_locally(self, row):
        pass

    def init_player_basic_info(self, player):
        self.basic_init_calls += 1
        return self.database_manager.insert(
            "player_basic_info",
            {"uuid": str(player.unique_id), "xuid": str(player.xuid), "name": player.name},
        )

    def _fix_recovered_player_uuid(self, player, row):
        pass

    def init_player_local_info(self, player):
        return ARCCorePlugin.init_player_local_info(self, player)

    def update_player_name(self, player):
        pass

    def update_player_op_status(self, player):
        pass

    def init_player_economy_info(self, player):
        return True

    def get_player_money(self, player):
        return 0

    def _mark_player_once_op(self, xuid):
        pass

    def ensure_player_data_initialized(self, player):
        return ARCCorePlugin.ensure_player_data_initialized(self, player)


class LocalNewbieTrackingTest(unittest.TestCase):
    def test_sync_client_does_not_seed_from_basic_info_and_treats_veteran_as_local_new(self):
        with tempfile.TemporaryDirectory() as tmp:
            h = _Harness(os.path.join(tmp, "ARCCore.db"), "client")
            h.database_manager.insert(
                "player_basic_info",
                {"uuid": "u1", "xuid": "2535000000000001", "name": "MainVet"},
            )
            h.database_manager.insert(
                "player_local_info",
                {"xuid": "2535000000000001", "is_op": 0, "remaining_free_land_blocks": 1500},
            )
            self.assertTrue(h.init_local_seen_players_table())
            self.assertEqual(
                h.database_manager.query_one("SELECT COUNT(*) AS c FROM local_seen_players", ())["c"],
                0,
            )

            player = SimpleNamespace(name="MainVet", xuid="2535000000000001", unique_id="u1", is_op=False)
            ok1, is_new1 = h.ensure_player_data_initialized(player)
            self.assertTrue(ok1)
            self.assertTrue(is_new1)
            self.assertEqual(h.basic_init_calls, 0)

            ok2, is_new2 = h.ensure_player_data_initialized(player)
            self.assertTrue(ok2)
            self.assertFalse(is_new2)
            self.assertEqual(h.basic_init_calls, 0)

            h.database_manager.close()

    def test_standalone_seeds_existing_basic_info_and_marks_only_brand_new(self):
        with tempfile.TemporaryDirectory() as tmp:
            h = _Harness(os.path.join(tmp, "ARCCore.db"), "none")
            h.database_manager.insert(
                "player_basic_info",
                {"uuid": "u_old", "xuid": "2535000000000002", "name": "OldTimer", "last_join_time": "2026-01-01 00:00:00"},
            )
            self.assertTrue(h.init_local_seen_players_table())
            self.assertEqual(
                h.database_manager.query_one("SELECT COUNT(*) AS c FROM local_seen_players", ())["c"],
                1,
            )

            old_p = SimpleNamespace(name="OldTimer", xuid="2535000000000002", unique_id="u_old", is_op=False)
            ok_old, new_old = h.ensure_player_data_initialized(old_p)
            self.assertTrue(ok_old)
            self.assertFalse(new_old)

            fresh_p = SimpleNamespace(name="FreshKid", xuid="2535000000000003", unique_id="u_new", is_op=False)
            ok_f1, new_f1 = h.ensure_player_data_initialized(fresh_p)
            self.assertTrue(ok_f1)
            self.assertTrue(new_f1)
            self.assertEqual(h.basic_init_calls, 1)

            ok_f2, new_f2 = h.ensure_player_data_initialized(fresh_p)
            self.assertTrue(ok_f2)
            self.assertFalse(new_f2)

            h.database_manager.close()


if __name__ == "__main__":
    unittest.main()
