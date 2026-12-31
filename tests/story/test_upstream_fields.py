# -*- coding: utf-8 -*-
"""上游字段契约：本仓库依赖的上游字段名必须仍然存在。

上游 StellaSoraData 是游戏解包镜像，字段名由打包工具生成、不承诺稳定。
2026-12-31 上游把 StoryId_a / ActivityStoryId_a / EvIds_a 统一改成
StoryIdA / ActivityStoryIdA / EvIdsA——纯改名，值与行内位置都没动。
若代码仍按旧名取值，row.get() 静默返回 None 并被兜底成空列表：活动 DAG
全空、主线解锁条件退化成「条件始终成立」，而构建一路绿灯。

本模块就是那份「依赖声明」：上游再改名即报红，并点名是哪个表哪个字段。
"""
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'scripts', 'story'))

from pipeline.conditions import (  # noqa: E402
    ALL_EVID_FIELD,
    ALL_STORY_FIELD,
    ANY_EVID_FIELD,
    ANY_STORY_FIELD,
)
from pipeline.upstream_fields import ids_matching_union, parent_level_ids  # noqa: E402

BIN = os.path.join(ROOT, 'data', 'StellaSoraData', 'CN', 'bin')

# 本仓库依赖、且上游确实填了数据的字段：(表名, 字段名, 口径)
# StoryCondition 的字段名从 pipeline.conditions 导入，保持单一事实源；
# EvIdsB 上游至今未填过，其后续变更由 conditions.py 的值交叉校验 + 下方差额断言兜住。
REQUIRED_FIELDS = [
    ('StoryCondition', ALL_STORY_FIELD, '主线解锁条件：全部已读（MUST）'),
    ('StoryCondition', ANY_STORY_FIELD, '主线解锁条件：任一已读（ONE-OF）'),
    ('StoryCondition', ALL_EVID_FIELD, '主线解锁条件：全部线索（MUST）'),
    ('ActivityStoryCondition', 'ActivityStoryIdA', '活动前置关卡：全部（MUST）'),
    ('ActivityStoryCondition', 'ActivityStoryIdB', '活动前置关卡：任一（ONE-OF）'),
]


def _table(name):
    path = os.path.join(BIN, name + '.json')
    if not os.path.exists(path):
        pytest.skip('上游 data/ 不在位，跳过字段契约断言')
    with open(path, encoding='utf-8') as f:
        return json.load(f)


@pytest.mark.parametrize('table_name,field,desc', REQUIRED_FIELDS)
def test_required_upstream_field_still_exists(table_name, field, desc):
    """声明用到的上游字段必须仍存在于上游表中——上游改名即在此报红。"""
    rows = _table(table_name)
    hit = [r for r in rows.values() if field in r]
    assert hit, ('上游表 %s 已无字段 %s（%s）：上游改名了，'
                 '请更新 scripts/story/pipeline/conditions.py 的字段声明'
                 % (table_name, field, desc))


def test_value_based_parent_edges_match_named_fields():
    """值识别推出的活动父边必须与按字段名取到的 *_A/*_B 完全一致。

    两者一致 → 上游结构没变；不一致 → 上游改了字段语义或表示方式，
    站点会悄悄画错拓扑，故此处必须红。
    """
    cond = _table('ActivityStoryCondition')
    act = _table('ActivityStory')
    level_ids = {str(k) for k in act}
    mismatch = []
    for row_id, row in cond.items():
        named = list(row.get('ActivityStoryIdA') or []) + list(row.get('ActivityStoryIdB') or [])
        by_value = parent_level_ids(row, level_ids)
        if sorted(named) != sorted(by_value):
            mismatch.append((row_id, sorted(named), sorted(by_value)))
    assert not mismatch, '值识别与字段名取法不一致：%r' % mismatch[:5]


def test_story_condition_lists_match_named_fields():
    """主线条件行：按值识别出的剧情/线索 id 必须都能在声明字段里取到。

    判据取「差额」而非「非空后比相等」：上游改名导致 named 为空时必须报错，
    而按名字多出的未知 id 另有 condition_story_unknown 负责，不在这里重复报。
    """
    cond = _table('StoryCondition')
    story = _table('Story')
    evidence = _table('StoryEvidence')
    story_ids = {r.get('StoryId') for r in story.values() if r.get('StoryId')}
    evidence_ids = {r.get('EvId') for r in evidence.values() if r.get('EvId')}
    mismatch = []
    for row_id, row in cond.items():
        named = list(row.get(ALL_STORY_FIELD) or []) + list(row.get(ANY_STORY_FIELD) or [])
        by_value = ids_matching_union(row, story_ids)
        missing = [x for x in by_value if x not in named]
        if missing:
            mismatch.append((row_id, 'story', named, by_value))
        named_ev = list(row.get(ALL_EVID_FIELD) or []) + list(row.get(ANY_EVID_FIELD) or [])
        by_value_ev = ids_matching_union(row, evidence_ids)
        missing_ev = [x for x in by_value_ev if x not in named_ev]
        if missing_ev:
            mismatch.append((row_id, 'evidence', named_ev, by_value_ev))
    assert not mismatch, '主线条件行的值识别发现声明字段漏取：%r' % mismatch[:5]


# ============================================================ 合成输入单测（不依赖 data/）
@pytest.mark.parametrize('row,level_ids,expected', [
    # 老活动把线索 id 设成目标关卡自身 id：必须靠「不含本行 Id」排除，不能认成自环父边
    ({'Id': 102, 'RenamedParent': [101], 'EvIdsA': [102]}, {'101', '102'}, [101]),
    # 两组同语义列表并存（A/B）且 int/str 混用：按字符串判归属、返回值保原类型
    ({'Id': '203', 'FieldX': [201], 'FieldY': ['202'], 'Other': ['E_9']},
     {'201', '202', '203'}, [201, '202']),
    # 无前置关卡：返回空列表
    ({'Id': 301, 'EvIdsA': [301]}, {'301'}, []),
])
def test_parent_level_ids_ignores_field_names_and_self_evidence(row, level_ids, expected):
    assert parent_level_ids(row, level_ids) == expected


def test_ids_matching_union_merges_lists_and_dedups():
    row = {'Id': 1, 'X': ['ST1', 'ST2'], 'Y': ['ST2', 'ST3'], 'Z': ['ST1', 'NOPE']}
    assert ids_matching_union(row, {'ST1', 'ST2', 'ST3'}) == ['ST1', 'ST2', 'ST3']
