# -*- coding: utf-8 -*-
"""主菜单扁平化布局与 LanguageManager.GetTextOrDefault 回归测试。"""
import ast
import sys
import tempfile
import threading
import types
import unittest
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_SRC = _ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from endstone_arc_core import LanguageManager as _LM_MOD
from endstone_arc_core import ui_icons

_PLUGIN_PATH = _SRC / "endstone_arc_core" / "arc_core_plugin.py"
_SOURCE = _PLUGIN_PATH.read_text(encoding="utf-8")


def _extract_method(class_name: str, method_name: str, extra_ns=None):
    tree = ast.parse(_SOURCE)
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and node.name == class_name:
            for item in node.body:
                if isinstance(item, ast.FunctionDef) and item.name == method_name:
                    src = ast.get_source_segment(_SOURCE, item)
                    assert src, f"无法提取 {class_name}.{method_name} 源码"
                    ns = {
                        "Player": object,
                        "ui_icons": ui_icons,
                    }
                    if extra_ns:
                        ns.update(extra_ns)
                    exec(compile(src, str(_PLUGIN_PATH), "exec"), ns)
                    return ns[method_name]
    raise AssertionError(f"源码里找不到方法 {class_name}.{method_name}")


class _FakeActionForm:
    def __init__(self, title="", content="", on_close=None):
        self.title = title
        self.content = content
        self.on_close = on_close
        self.buttons = []

    def add_button(self, text, icon=None, on_click=None):
        self.buttons.append((text, icon, on_click))


class _FakeLM:
    def __init__(self, data=None):
        self.data = dict(data or {
            "CHECKIN_MENU_BUTTON": "每日签到",
            "NEWBIE_GUIDE_BUTTON": "新手引导",
            "TELEPORT_MENU_NAME": "传送系统",
            "LAND_MENU_NAME": "领地系统",
            "BANK_MENU_NAME": "银行",
            "MAIL_MENU_BUTTON": "邮箱",
            "MAIL_MENU_BUTTON_UNREAD": "邮箱（{0} 条未读）",
            "MY_ACHIEVEMENTS_BUTTON": "我的成就",
            "TITLE_MANAGE_BUTTON": "头衔管理",
            "MAIN_MENU_MY_INFO_NAME": "我的信息",
            "SMALL_HORN_MENU_BUTTON": "小喇叭",
            "SUICIDE_FUNC_BUTTON": "重生",
            "MY_INFO_CLAIM_INVITE_REWARD_BUTTON": "领取邀请奖励",
            "OP_PANEL_NAME": "OP面板",
            "RETURN_BUTTON_TEXT": "返回",
        })

    def GetText(self, key, lang_code=None):
        return self.data.get(key, "")

    def GetTextOrDefault(self, key, default="", lang_code=None):
        val = self.data.get(key, "")
        return val if val else default


class _FakeDB:
    def __init__(self, pending=0):
        self.pending = pending

    def query_one(self, sql, params=()):
        return {"pending_invite_reward_times": self.pending}


class _FakeMailSystem:
    def __init__(self, unread=0):
        self.unread = unread

    def count_unread(self, xuid):
        return self.unread


class _FakePluginManager:
    def __init__(self, plugins=None):
        self._plugins = set(plugins or ())

    def get_plugin(self, name):
        return object() if name in self._plugins else None


class _FakePlayer:
    def __init__(self, name="Steve", xuid="10001", is_op=False):
        self.name = name
        self.xuid = xuid
        self.is_op = is_op
        self.sent_forms = []

    def send_form(self, form):
        self.sent_forms.append(form)


def _build_fake_plugin(*, checked_in=False, unread=0, pending_invite=0, has_achievement=True):
    p = types.SimpleNamespace()
    p._main_menu_buttons = {}
    p._main_menu_buttons_lock = threading.RLock()
    p.language_manager = _FakeLM()
    p.database_manager = _FakeDB(pending=pending_invite)
    p.mail_system = _FakeMailSystem(unread=unread)
    p.server = types.SimpleNamespace(
        plugin_manager=_FakePluginManager(["arc_achievement"] if has_achievement else [])
    )
    p._ui_icon = lambda icon: icon
    p._player_has_checked_in_today = lambda _pl: checked_in
    p._is_checkin_enabled = lambda: True
    p._teleport_menu_has_any_feature = lambda: True
    p._is_land_system_enabled = lambda: True
    p._is_land_claim_allowed = lambda: True
    p.show_main_menu = lambda _pl: None
    p.show_daily_checkin_panel = lambda _pl: None
    p.show_newbie_welcome_panel = lambda _pl: None
    p.show_teleport_menu = lambda _pl: None
    p.show_land_main_menu = lambda _pl: None
    p.show_bank_main_menu = lambda _pl: None
    p.show_mailbox_panel = lambda _pl: None
    p.show_arc_achievement_menu = lambda _pl: None
    p.show_title_manage_panel = lambda _pl: None
    p.show_my_info_panel = lambda _pl: None
    p.show_small_horn_buy_panel = lambda _pl, on_panel_close=None: None
    p.claim_invite_rewards = lambda _pl, on_back=None: None
    p.execute_suicide = lambda _pl: None
    p.show_op_main_panel = lambda _pl: None

    extra = {"ActionForm": _FakeActionForm}
    for name in (
        "_put_main_menu_button",
        "_register_core_main_menu_buttons",
        "_iter_main_menu_buttons_for_player",
        "_get_player_pending_invite_reward_times",
        "_claim_invite_reward_menu_text",
        "_mail_menu_priority",
        "_mail_menu_button_text",
        "show_suicide_confirm_panel",
        "show_arc_tools_menu",
    ):
        fn = _extract_method("ARCCorePlugin", name, extra_ns=extra)
        setattr(p, name, types.MethodType(fn, p))

    p._register_core_main_menu_buttons()
    return p


class TestLanguageManagerGetTextOrDefault(unittest.TestCase):
    def setUp(self):
        self._orig_main_path = _LM_MOD.MAIN_PATH
        self._orig_dict = _LM_MOD.LanguageManager.language_dict
        self._tmp = tempfile.TemporaryDirectory()
        _LM_MOD.MAIN_PATH = self._tmp.name
        _LM_MOD.LanguageManager.language_dict = {}
        lang_file = Path(self._tmp.name) / "ZH-CN.txt"
        lang_file.write_text("EXIST_KEY=第一行\\n第二行\nEMPTY_KEY=\n", encoding="utf-8")
        self.lang_file = lang_file
        self.lm = _LM_MOD.LanguageManager("ZH-CN")

    def tearDown(self):
        _LM_MOD.MAIN_PATH = self._orig_main_path
        _LM_MOD.LanguageManager.language_dict = self._orig_dict
        self._tmp.cleanup()

    def test_returns_translation_when_present(self):
        self.assertEqual(self.lm.GetTextOrDefault("EXIST_KEY", "默认"), "第一行\n第二行")

    def test_returns_default_for_missing_without_appending_file(self):
        before = self.lang_file.read_text(encoding="utf-8")
        self.assertEqual(self.lm.GetTextOrDefault("MISSING_KEY", "默认文案"), "默认文案")
        after = self.lang_file.read_text(encoding="utf-8")
        self.assertEqual(before, after)
        self.assertNotIn("MISSING_KEY", after)

    def test_returns_default_for_empty_key(self):
        self.assertEqual(self.lm.GetTextOrDefault("EMPTY_KEY", "兜底"), "兜底")


class TestMainMenuLayout(unittest.TestCase):
    def test_tools_removed_and_personal_entries_promoted(self):
        plugin = _build_fake_plugin(checked_in=False, unread=0, pending_invite=0, has_achievement=True)
        player = _FakePlayer(is_op=False)
        items = list(plugin._iter_main_menu_buttons_for_player(player))
        ids = [bid for _t, _i, bid, _cb in items]
        icons = {bid: icon for _t, icon, bid, _cb in items}

        self.assertNotIn("arc_core:tools", ids)
        self.assertNotIn("arc_core:claim_invite_reward", ids)
        self.assertEqual(
            ids,
            [
                "arc_core:checkin",
                "arc_core:newbie",
                "arc_core:teleport",
                "arc_core:land",
                "arc_core:bank",
                "arc_core:mail",
                "arc_core:achievements",
                "arc_core:titles",
                "arc_core:my_info",
                "arc_core:small_horn",
                "arc_core:suicide",
            ],
        )
        self.assertEqual(icons["arc_core:achievements"], "textures/arc_core/achievements.png")
        self.assertEqual(icons["arc_core:titles"], "textures/arc_core/title_manage.png")
        self.assertEqual(icons["arc_core:my_info"], "textures/arc_core/my_info.png")
        self.assertEqual(icons["arc_core:small_horn"], "textures/arc_core/horn.png")
        self.assertEqual(icons["arc_core:suicide"], "textures/arc_core/suicide.png")

    def test_achievements_hidden_without_plugin(self):
        plugin = _build_fake_plugin(checked_in=True, unread=0, pending_invite=0, has_achievement=False)
        ids = [bid for _t, _i, bid, _cb in plugin._iter_main_menu_buttons_for_player(_FakePlayer())]
        self.assertNotIn("arc_core:achievements", ids)
        self.assertIn("arc_core:titles", ids)
        self.assertIn("arc_core:my_info", ids)

    def test_invite_reward_not_in_main_menu_and_unread_mail_floats_to_top(self):
        plugin = _build_fake_plugin(checked_in=True, unread=3, pending_invite=2, has_achievement=True)
        items = list(plugin._iter_main_menu_buttons_for_player(_FakePlayer()))
        ids = [bid for _t, _i, bid, _cb in items]
        texts = {bid: text for text, _i, bid, _cb in items}

        self.assertNotIn("arc_core:claim_invite_reward", ids)
        self.assertEqual(ids[0], "arc_core:mail")
        self.assertEqual(ids[-1], "arc_core:checkin")
        self.assertIn("3", texts["arc_core:mail"])

    def test_send_invite_reward_mail_and_atomic_migration(self):
        sent_mails = []
        notified = []

        class _CaptureMail:
            def send_mail(self, **kwargs):
                sent_mails.append(kwargs)
                return "mail-id-1"

        class _AtomicDB:
            def __init__(self, pending=0):
                self.pending = pending

            def query_one(self, sql, params=()):
                return {"pending_invite_reward_times": self.pending}

            def execute_and_get_rowcount(self, sql, params=()):
                if self.pending > 0:
                    self.pending = 0
                    return 1
                return 0

        plugin = _build_fake_plugin(pending_invite=2)
        plugin.database_manager = _AtomicDB(pending=2)
        plugin.mail_system = _CaptureMail()
        plugin.get_invite_reward_config = lambda: {
            "item_name": "minecraft:diamond",
            "item_count": 3,
            "money": 100.0,
            "free_blocks": 10,
        }
        plugin._round_money = lambda v: round(float(v), 2)
        plugin._find_online_player_by_xuid = lambda x: _FakePlayer(xuid=x)
        plugin._notify_important = lambda p, msg, title="": notified.append((p.xuid, msg, title))
        plugin._toast_title = lambda _k, default="": default
        plugin.add_pending_invite_rewards = lambda _x, _t: (_ for _ in ()).throw(AssertionError("should not rollback"))
        plugin.logger = types.SimpleNamespace(error=lambda _m: None)

        for name in ("send_invite_reward_mail", "_migrate_pending_invite_rewards_to_mail"):
            fn = _extract_method("ARCCorePlugin", name, extra_ns={"Optional": __import__("typing").Optional, "ColorFormat": types.SimpleNamespace(RED="")})
            setattr(plugin, name, types.MethodType(fn, plugin))

        player = _FakePlayer(name="Alex", xuid="20002")
        self.assertEqual(plugin._migrate_pending_invite_rewards_to_mail(player, notify_online=True), 2)
        # 第二次调用不会重复发邮件
        self.assertEqual(plugin._migrate_pending_invite_rewards_to_mail(player, notify_online=True), 0)
        self.assertEqual(len(sent_mails), 1)
        m = sent_mails[0]
        self.assertEqual(m["receiver_xuid"], "20002")
        self.assertEqual(m["items"], [{"item_name": "minecraft:diamond", "count": 6}])
        self.assertEqual(m["money"], 200.0)
        self.assertEqual(m["free_land_blocks"], 20)
        self.assertEqual(len(notified), 1)

    def test_mail_deliver_attachments_grants_free_land_blocks(self):
        state = {"free_blocks": 100, "money": 0.0}
        plugin = _build_fake_plugin()
        plugin.increase_player_money = lambda _p, amt, notify=False: (state.__setitem__("money", state["money"] + amt) or True)
        plugin._format_money_display = lambda v: str(v)
        plugin._grant_items_to_player = lambda _p, items: [f"{it['item_name']}×{it['count']}" for it in items]
        plugin.get_player_free_land_blocks = lambda _p: state["free_blocks"]
        plugin.set_player_free_land_blocks = lambda _p, val: (state.__setitem__("free_blocks", val) or True)
        plugin.report_arc_error = lambda *a, **kw: (_ for _ in ()).throw(AssertionError(a))
        fn = _extract_method(
            "ARCCorePlugin",
            "_mail_deliver_attachments",
            extra_ns={"Dict": __import__("typing").Dict, "Any": __import__("typing").Any, "List": __import__("typing").List},
        )
        plugin._mail_deliver_attachments = types.MethodType(fn, plugin)

        parts = plugin._mail_deliver_attachments(
            _FakePlayer(),
            {"mail_id": "m1", "money": 50.0, "items": [{"item_name": "minecraft:diamond", "count": 1}], "free_land_blocks": 15},
        )
        self.assertEqual(state["money"], 50.0)
        self.assertEqual(state["free_blocks"], 115)
        self.assertTrue(any("15" in p for p in parts))

    def test_suicide_confirm_panel(self):
        plugin = _build_fake_plugin()
        player = _FakePlayer()
        plugin.show_suicide_confirm_panel(player)
        self.assertEqual(len(player.sent_forms), 1)
        form = player.sent_forms[0]
        self.assertEqual(form.title, "确认重生")
        self.assertEqual(len(form.buttons), 2)
        self.assertEqual(form.buttons[0][0], "确认重生")
        self.assertEqual(form.buttons[0][1], "textures/arc_core/suicide.png")
        self.assertEqual(form.buttons[1][0], "返回")
        self.assertEqual(form.buttons[1][1], "textures/arc_core/back.png")


if __name__ == "__main__":
    unittest.main()
