from datetime import date
from types import SimpleNamespace

import pytest

pytest.importorskip("superset.connectors.sqla.models")

from text_to_bi.superset_text_to_bi.agent_package.tool_agent import ToolError
from text_to_bi.superset_text_to_bi.modules.text2sql.services.agent_catalog import (
    AgentCatalog,
    ColumnInfo,
    MetricInfo,
    TableInfo,
)
from text_to_bi.superset_text_to_bi.modules.text2sql.services.explanations import sql_explanations
from text_to_bi.superset_text_to_bi.modules.text2sql.services.sql_builder import metric_expression


def test_metric_left_case_and_reject_unsafe_expression():
    column = ColumnInfo('ma_chi_so', 'TEXT', 'Mã', None, (), False)
    table = TableInfo(1, 'public', 'weather', 'Thời tiết', None, None, (column,))
    expression = "SUM(CASE WHEN LEFT(ma_chi_so, 8) = 'nhiet_do' THEN 1 ELSE 0 END)"
    metric = MetricInfo('m', 'metric', None, expression, None, None, None, None, 1, None)
    assert 'LEFT' in metric_expression(metric, table).sql(dialect='postgres')
    invalid = MetricInfo('x', 'unsafe', None, "SUM(pg_sleep(1))", None, None, None, None, 1, None)
    with pytest.raises(ToolError):
        metric_expression(invalid, table)


def test_glossary_provenance_accepts_only_unambiguous_retrieved_hit():
    catalog = AgentCatalog({}, {}, [])
    hit = SimpleNamespace(entity_id='abc', name='nóng', display_name='Ngày nóng')
    items, notes = sql_explanations(
        catalog, 'SELECT 1', 'Đếm', None, ['Ngày nóng'], False, 1, date.today(), glossary_hits=[hit],
    )
    assert [(item.kind, item.reference_id) for item in items if item.kind == 'glossary'] == [('glossary', 'abc')]
    assert not notes
    items, notes = sql_explanations(
        catalog, 'SELECT 1', 'Đếm', None, [], False, 1, date.today(), glossary_hits=[], glossary_applied=['abc'],
    )
    assert all(item.kind != 'glossary' for item in items)
    assert notes
