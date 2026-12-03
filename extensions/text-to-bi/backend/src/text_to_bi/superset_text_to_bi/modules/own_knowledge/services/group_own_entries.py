import re
import unicodedata
from typing import Any


def _normalized(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def _same_definition(first: dict[str, Any], second: dict[str, Any]) -> bool:
    left, right = _normalized(first["definition"]), _normalized(second["definition"])
    if left == right:
        return True
    numbers_left = re.findall(r"\d+(?:[.,]\d+)?", left)
    numbers_right = re.findall(r"\d+(?:[.,]\d+)?", right)
    if not numbers_left or numbers_left != numbers_right:
        return False
    if re.search(r"\b(nhưng|ngoại trừ|trừ khi|không giống|khác với)\b", left + " " + right):
        return False
    def refers(text: str, name: str) -> bool:
        return bool(re.search(r"\((?:như|giống)\s+" + re.escape(_normalized(name)) + r"\)", text))
    return refers(left, second["name"]) or refers(right, first["name"])


def group_own_entries(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    groups: list[list[dict[str, Any]]] = []
    scope = ("dataset_id", "kind", "review_status", "active_for_agent")
    for entry in entries:
        group = next((items for items in groups if all(entry[key] == items[0][key] for key in scope)
                      and any(_same_definition(entry, item) for item in items)), None)
        if group is None:
            groups.append([entry])
        else:
            group.append(entry)
    return [{**items[0], "aliases": [{"name": item["name"], "definition": item["definition"]}
                                     for item in items[1:]]} for items in groups]
