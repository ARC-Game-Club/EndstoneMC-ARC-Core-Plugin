# -*- coding: utf-8 -*-
"""附加包语言表加载器：扫描世界资源包/行为包的 texts/*.lang，为物品/实体等键提供自动本地化。

键格式（来自真实附加包验证）：
- 物品：item.twm:scroll=护符卷轴、item.advancednetherite:netherite_diamond_axe=钻石·下界合金斧
- 实体：entity.alexscaves:atlatitan.name=擎天龙
- 方块：tile.<namespace>:<id>.name=...
- 命名空间.冒号.原样保留；值中的 \\n 是换行转义。

查找顺序：主语言（DEFAULT_LANGUAGE_CODE，默认 zh_CN）→ en_US 兜底。
目录覆盖：worlds/*/behavior_packs、worlds/*/resource_packs、development_*、服务器根 behavior_packs/resource_packs。
"""
from pathlib import Path

_TEXTS_GLOBS = [
    "worlds/*/behavior_packs/*/texts",
    "worlds/*/resource_packs/*/texts",
    "development_behavior_packs/*/texts",
    "development_resource_packs/*/texts",
    "behavior_packs/*/texts",
    "resource_packs/*/texts",
]

_LANG_FALLBACK = "en_US"
_SCAN_INTERVAL_SECONDS = 60.0


class PackLangManager:
    """合并全部附加包语言表；懒加载 + mtime 变更自愈，线程安全（整体换字典）。"""

    def __init__(self, logger=None, language_code_provider=None):
        self.logger = logger
        self._language_code_provider = language_code_provider  # callable -> "ZH-CN"
        self._main: dict = {}
        self._fallback: dict = {}
        self._mtimes: dict = {}
        self._last_scan_ts = 0.0
        import time
        self._time = time
        self.scan_if_stale(force=True)

    # ---------- 扫描 ----------

    def _wanted_lang_codes(self):
        """主语言代码（DEFAULT_LANGUAGE_CODE → zh_CN），兜底恒为 en_US。"""
        main = "zh_cn"
        try:
            raw = self._language_code_provider() if self._language_code_provider else ""
            raw = str(raw or "").strip().lower().replace("-", "_")
            if raw:
                main = raw
        except Exception:
            pass
        codes = []
        for c in (main, _LANG_FALLBACK):
            if c and c not in codes:
                codes.append(c)
        return codes

    def _texts_dirs(self):
        found = []
        for pattern in _TEXTS_GLOBS:
            try:
                found.extend(Path(".").glob(pattern))
            except Exception:
                continue
        seen = set()
        out = []
        for d in found:
            r = str(d.resolve())
            if r not in seen:
                seen.add(r)
                out.append(d)
        return out

    @staticmethod
    def _parse_lang_file(path: Path) -> dict:
        """解析单个 .lang：utf-8（兼容 BOM），跳过 # 注释与空行，decode \\n 转义。"""
        data: dict = {}
        try:
            text = path.read_text(encoding="utf-8-sig", errors="replace")
        except Exception:
            return data
        for line in text.splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            if key:
                data[key] = value.replace("\\n", "\n")
        return data

    def _scan(self):
        codes = self._wanted_lang_codes()
        main_code, fallback_code = codes[0], codes[-1]
        main: dict = {}
        fallback: dict = {}
        mtimes: dict = {}
        for texts_dir in self._texts_dirs():
            for code in codes:
                lang_path = texts_dir / f"{code}.lang"
                if not lang_path.exists():
                    continue
                try:
                    mtime = lang_path.stat().st_mtime
                except OSError:
                    continue
                mtimes[str(lang_path)] = mtime
                parsed = self._parse_lang_file(lang_path)
                if code == main_code:
                    # 后扫到的包不覆盖先扫到的（字典 update 顺序：先到者优先）
                    for k, v in parsed.items():
                        main.setdefault(k, v)
                elif code == fallback_code:
                    for k, v in parsed.items():
                        fallback.setdefault(k, v)
        self._main = main
        self._fallback = fallback
        self._mtimes = mtimes
        self._last_scan_ts = self._time.time()
        if self.logger:
            self.logger.info(
                f"[ARC Core]附加包语言表加载完成：主语言 {main_code} {len(main)} 键，"
                f"兜底 {fallback_code} {len(fallback)} 键（{len(mtimes)} 个 .lang 文件）"
            )

    def scan_if_stale(self, force: bool = False) -> None:
        """mtime 节流自愈：包更新/新增附加包后最多 60 秒内自动生效；force=True 立即重扫。"""
        now = self._time.time()
        if not force and now - self._last_scan_ts < _SCAN_INTERVAL_SECONDS:
            return
        if not force and self._mtimes:
            changed = False
            for path_str, old_mtime in self._mtimes.items():
                try:
                    if Path(path_str).stat().st_mtime != old_mtime:
                        changed = True
                        break
                except OSError:
                    changed = True
                    break
            if not changed:
                # 只检测已存在文件；新增附加包（新文件）靠 60s 兜底重扫
                self._last_scan_ts = now
                return
        try:
            self._scan()
        except Exception as e:
            if self.logger:
                self.logger.error(f"[ARC Core]附加包语言表扫描失败: {e}")

    def reload(self) -> None:
        """强制重扫（OP 重载配置时调用）。"""
        self.scan_if_stale(force=True)

    # ---------- 查找 ----------

    def lookup(self, key: str):
        """原始键查找：主语言优先，en_US 兜底；未命中返回 None。"""
        if not key:
            return None
        self.scan_if_stale()
        key = str(key).strip()
        value = self._main.get(key)
        if value is None:
            value = self._fallback.get(key)
        if value is None or value == "":
            return None
        return value

    @staticmethod
    def _first_line(value):
        if value is None:
            return None
        text = str(value).strip()
        if not text:
            return None
        for line in text.splitlines():
            line = line.strip()
            if line:
                return line
        return None

    def get_item_name(self, item_type: str):
        """物品显示名：依次尝试 item.<id> / item.<id>.name / tile.<id> / <id> / <id>.name。"""
        if not item_type:
            return None
        item_type = str(item_type).strip()
        candidates = [
            f"item.{item_type}",
            f"item.{item_type}.name",
            f"tile.{item_type}",
            f"tile.{item_type}.name",
            item_type,
            f"{item_type}.name",
        ]
        for key in candidates:
            value = self.lookup(key)
            if value:
                return self._first_line(value)
        return None

    def get_entity_name(self, entity_type_id: str):
        """实体显示名：依次尝试 entity.<ns:id>.name / entity.<ns>.<id>.name / entity.<ns:id> / 原键。"""
        if not entity_type_id:
            return None
        et = str(entity_type_id).strip()
        candidates = [f"entity.{et}.name", et]
        if et.startswith("entity."):
            mid = et[len("entity."):]
            if ":" in mid:
                ns, rest = mid.split(":", 1)
                dotted = rest[:-5] if rest.endswith(".name") else rest
                candidates.append(f"entity.{ns}.{dotted}.name")
                candidates.append(f"entity.{ns}.{dotted}")
            elif "." in mid:
                ns, rest = mid.split(".", 1)
                short = rest[:-5] if rest.endswith(".name") else rest
                candidates.append(f"entity.{ns}:{short}.name")
                candidates.append(f"entity.{ns}:{short}")
        for key in candidates:
            value = self.lookup(key)
            if value:
                return self._first_line(value)
        return None
