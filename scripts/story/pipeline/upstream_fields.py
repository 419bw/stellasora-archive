# -*- coding: utf-8 -*-
"""上游表字段的取值：按「元素的归属」识别语义，不按字段名。

上游 StellaSoraData 是游戏解包镜像，字段名由打包工具生成、不承诺稳定：
2026-12-31 上游把 StoryId_a / ActivityStoryId_a / EvIds_a 统一改成
StoryIdA / ActivityStoryIdA / EvIdsA（纯改名，值与行内位置都不变）。
代码若按名字取值，改名后 row.get() 返回 None，被 `or []` 兜底成空列表——
活动 DAG 全空、主线解锁条件退化成「条件始终成立」，且全程不报错。

本模块把「这一行里哪个列表是什么」改成按值判定：
  * 前置关卡 Id：元素是关卡 Id 全集的成员，且不含本行 Id
    （老活动把门控线索 Id 设成目标关卡自身 Id，靠「≠ 本行 Id」排除；
     新活动的门控线索是独立 token，压根不在关卡 Id 全集里）
  * 已读剧情 Id：元素是 Story.StoryId 全集的成员
  * 线索 EvId：元素是 StoryEvidence.EvId 全集的成员

「全部(MUST)还是任一(ONE-OF)」这类语义只写在字段名上：官方客户端
（ss_lua AvgData:IsUnlock / ActivityStoryDataBase）同样按 *_a=MUST、
*_b=ONE-OF 读，数据本身没有该信息——按拓扑反推在 C07_17（三个并列结局
却要求全读）上会说反。故语义字段名仍需认，集中在 conditions.py 的
ALL_STORY_FIELD / ANY_STORY_FIELD / ALL_EVID_FIELD / ANY_EVID_FIELD
四处声明；tests/story/test_upstream_fields.py 既断言这些名字仍存在于
上游表，也断言按值识别出的 id 与按名字取到的一致——上游再改名即报红。
"""


def list_fields(row):
    """行内所有非空列表型字段，按行内顺序返回 [(字段名, 值), ...]。"""
    return [(k, v) for k, v in row.items() if isinstance(v, list) and v]


def ids_matching(row, universe):
    """行内所有「元素全属于 universe」的列表值，按行内顺序返回。

    归属判定按字符串比（上游 Id 可能是 int 也可能是 str），返回值保持原样——
    调用方要拿它去查按 Id 建索引的表，类型必须与表里一致。
    """
    return [v for _k, v in list_fields(row)
            if all(str(x) in universe for x in v)]


def ids_matching_union(row, universe):
    """ids_matching 的并集版本：同一行可能有多个同语义列表（StoryCondition
    的 StoryIdA 与 StoryIdB 可同时出现），对账时比的是并集。"""
    out = []
    for values in ids_matching(row, universe):
        for v in values:
            if v not in out:
                out.append(v)
    return out


def parent_level_ids(row, level_ids):
    """活动条件行 → 前置关卡 Id 列表（官方 *_a/*_b 两组的并集）。

    官方客户端把 *_a 读作 MUST、*_b 读作 ONE-OF（ActivityStoryDataBase
    的 func_Check），但对「前置关卡」这一用途而言两组都是父边，故合并。
    """
    own = str(row.get('Id'))
    out = []
    for values in ids_matching(row, level_ids):
        if own not in {str(x) for x in values}:
            out.extend(values)
    return out
