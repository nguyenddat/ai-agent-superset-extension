import importlib.util
from pathlib import Path

path = Path(__file__).parents[1] / "src/text_to_bi/superset_text_to_bi/modules/text2sql/services/knowledge_capture.py"
spec = importlib.util.spec_from_file_location("knowledge_capture", path)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
reusable_definition = module.reusable_definition


def test_reusable_definition_accepts_valid_scoped_definition():
    payload = {"knowledge": {"dataset_id": 12, "name": "Ngày oi bức"}}
    assert reusable_definition(payload, " Nhiệt độ từ 35 °C trở lên ") == (
        12, "Ngày oi bức", "Nhiệt độ từ 35 °C trở lên",
    )


def test_reusable_definition_ignores_unscoped_or_incomplete_answers():
    assert reusable_definition({}, "Hà Nội") is None
    assert reusable_definition({"knowledge": {"dataset_id": True, "name": "x"}}, "y") is None
    payload = {"knowledge": {"dataset_id": 12, "name": "Ngày oi bức"}}
    assert reusable_definition(payload, "Tôi sẽ gửi định nghĩa khác") is None
    assert reusable_definition(payload, "   ") is None
