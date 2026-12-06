"""Shared validation for anonymous, draft-only product links."""
import re

SKU_PARAMETER = "plugin_sku"


def plugin_sku(value: object) -> str | None:
    return value if isinstance(value, str) and re.fullmatch(r"MS-[1-9][0-9]{0,8}", value) else None
