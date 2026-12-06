"""The isolated sandbox has a conservative catalog fallback without LLM credentials."""
import re
from types import SimpleNamespace

_ORDER_VERB = r"(?:მინდა\s+შეკვეთა|შეკვეთა\s+მინდა|მინდა\s+ყიდვა|ყიდვა\s+მინდა|შეუკვეთე|შეიძინე|მიყიდე|იყიდე|მინდა\s+ვიყიდო|ვიყიდო)"
_REFERENT = r"(?:ეს(?:\s+ნივთი)?|არჩეული(?:\s+ნივთი)?|იგივე|ზუსტად\s+იგივე)"
_QUANTITY = re.compile(r"\b([1-9]\d?)\s*ცალ(?:ი)?\b")


_SOLANA_METHOD = re.compile(
    r"(?<!\w)(?:სოლანათი|სოლანით|სოლანა[- ]?(?:თი|ით)|(?:solana(?:\s+devnet)?|devnet)[- ]?(?:ით|თი)|საცდელი\s+sol[- ]?ით)(?!\w)",
    re.IGNORECASE,
)


def checkout_quantity(text: str) -> int | None:
    clean = " ".join(text.casefold().strip(" .!…").split())
    if "?" in clean or re.search(r"\b(?:არ|აღარ)\b", clean) or not re.search(_ORDER_VERB, clean):
        return None
    numbers = _QUANTITY.findall(clean)
    return int(numbers[0]) if len(numbers) == 1 else 1 if not numbers else None


def refers_to_selection(text: str) -> bool:
    clean = " ".join(text.casefold().strip(" .!…").split())
    rest = " ".join(re.sub(_ORDER_VERB, "", _QUANTITY.sub("", _SOLANA_METHOD.sub("", clean))).split())
    return not rest or re.fullmatch(_REFERENT, rest) is not None


def fallback_query(text: str) -> str | None:
    from .loop import _photo_browse_query

    if query := _photo_browse_query(text):
        return query
    clean = " ".join(text.casefold().strip(" .!?…").split())
    if re.search(r"\b(?:არ|აღარ)\b", clean):
        return None
    clean = re.sub(_QUANTITY, "", _SOLANA_METHOD.sub("", clean))
    query = re.sub(_ORDER_VERB, "", clean).strip()
    if query == clean.strip():
        match = re.fullmatch(r"მინდა (.+)|(.+) მინდა", query)
        query = (match[1] or match[2]).strip() if match else ""
    if not query or re.fullmatch(_REFERENT, query):
        return None
    return _photo_browse_query("მაჩვენე " + query)


def pen_demo_planner(_prompt, messages, _tools):
    """Legacy constructor name; the fallback never runs a checkout or picks a SKU."""
    text = ("ნივთის საპოვნელად დაწერეთ, მაგალითად, „მაჩვენე თერმოსი“. "
            "შემდეგ მონიშნეთ სასურველი ვარიანტი და შეკვეთის მოსამზადებლად დაწერეთ „მინდა შეკვეთა“.")
    return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=text)])
