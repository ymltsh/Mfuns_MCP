"""黑名单响应解析，兼容历史结构并优先识别被拉黑用户 UID。"""

from __future__ import annotations

from typing import Any


def _positive_uid(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, (int, str)):
        return None
    try:
        uid = int(value)
    except ValueError:
        return None
    return uid if uid > 0 else None


def parse_blacklist_user_ids(data: Any) -> set[int]:
    """解析 UID 列表、包装列表、UID 映射及黑名单记录。

    记录的外层 id 可能是记录 ID，user_id 可能是当前账号；
    优先使用 black_user_id 等目标字段或嵌套用户信息。
    """
    result: set[int] = set()

    def add(value: Any) -> None:
        uid = _positive_uid(value)
        if uid is not None:
            result.add(uid)

    def walk(value: Any) -> None:
        if isinstance(value, list):
            for entry in value:
                walk(entry)
            return
        if not isinstance(value, dict):
            add(value)
            return

        for key in ("list", "users", "items", "blacklist", "data"):
            if key in value and value[key] is not None:
                walk(value[key])
                return

        numeric_keys = [key for key in value if _positive_uid(key) is not None]
        if numeric_keys:
            for key in numeric_keys:
                if value[key] is not False and value[key] != 0:
                    add(key)
            return

        for key in ("black_user_id", "blocked_user_id", "target_user_id", "black_uid", "uid"):
            if _positive_uid(value.get(key)) is not None:
                add(value[key])
                return

        for key in ("black_user_info", "blocked_user_info", "target_user_info", "user"):
            nested = value.get(key)
            if isinstance(nested, dict):
                nested_id = nested.get("id", nested.get("user_id"))
                if _positive_uid(nested_id) is not None:
                    add(nested_id)
                    return

        add(value.get("user_id", value.get("id")))

    walk(data)
    return result
