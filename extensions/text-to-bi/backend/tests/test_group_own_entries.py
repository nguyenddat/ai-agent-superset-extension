import importlib.util
from pathlib import Path

path = (Path(__file__).parents[1] /
        "src/text_to_bi/superset_text_to_bi/modules/own_knowledge/services/group_own_entries.py")
spec = importlib.util.spec_from_file_location("group_own_entries", path)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def entry(name, definition, dataset_id=12, status="pending"):
    return {
        "id": name, "dataset_id": dataset_id, "kind": "glossary", "name": name, "definition": definition,
        "review_status": status, "active_for_agent": True,
    }


def test_groups_exact_or_explicitly_confirmed_equivalence():
    result = module.group_own_entries([
        entry("ngày oi bức", "Nhiệt độ cao nhất ngày từ 35 °C trở lên"),
        entry("ngày ngột ngạt", "Ngày có nhiệt độ cao nhất từ 35 °C trở lên (như ngày oi bức)"),
    ])
    assert len(result) == 1
    assert result[0]["aliases"][0]["name"] == "ngày ngột ngạt"


def test_does_not_merge_different_threshold_scope_or_unconfirmed_similarity():
    original = entry("ngày oi bức", "Nhiệt độ cao nhất ngày từ 35 °C trở lên")
    cases = [
        entry("ngày khác", "Ngày có nhiệt độ từ 33 °C (như ngày oi bức)"),
        entry("ngày khác", "Nhiệt độ cao nhất ngày từ 35 °C trở lên", dataset_id=13),
        entry("ngày khác", "Nhiệt độ cao nhất ngày từ 35 °C trở lên", status="kept_own"),
        entry("ngày khác", "Độ ẩm trên 35 phần trăm"),
    ]
    for candidate in cases:
        assert len(module.group_own_entries([original, candidate])) == 2
