import re
from typing import Any


def reusable_definition(payload: dict[str, Any], reply: str) -> tuple[int, str, str] | None:
    knowledge = payload.get("knowledge")
    if not isinstance(knowledge, dict):
        return None
    dataset_id, name = knowledge.get("dataset_id"), knowledge.get("name")
    answer = reply.strip()
    if isinstance(dataset_id, bool) or not isinstance(dataset_id, int) or dataset_id < 1:
        return None
    if not isinstance(name, str) or not name.strip() or not 1 <= len(answer) <= 2000:
        return None
    if re.search(r"\b(khác|không biết|chưa biết|sẽ gửi|không rõ)\b", answer, re.IGNORECASE):
        return None
    return dataset_id, name.strip(), answer
