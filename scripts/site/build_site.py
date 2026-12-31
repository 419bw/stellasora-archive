# -*- coding: utf-8 -*-
"""Build the static story site from story_docs/ (Markdown) + story_docs/_data (JSON).

    python scripts/build_site.py        # -> site/

Refactored modular structure (Phase D/E):
  - registry.py:           族注册表（FAMILIES/FAMILY_META/slug_of/SLUG_ALIAS）。
  - theme/:                公共组件——layout（页面骨架+helper）、gate（未开放门控）、
                           graph（拓扑图共用骨架：连线/卡片/列锚点/map）、
                           home/index/reading/battle 四类页型模板。
  - families/<id>/:        族级模板片段与钩子（INDEX_OVERRIDE/BRANCHING_ACTS/章图与活动图组装层）。
  - assemble.py:           (family, kind) 模板分发注册表 + CSS 超级拼接（Phase E1）。
  - site_js.py / render_html.py / graph_layout.py: 其余既有模块。
"""
import sys
import os
import json
import collections
import shutil
from datetime import datetime, timezone

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
SCRIPTS_DIR = os.path.dirname(SCRIPT_DIR)
ROOT = os.path.dirname(SCRIPTS_DIR)
# 注意 path 顺序：scripts/site 必须排在 scripts/story 之前——两侧各有一个
# ``families`` 包（剧情族 / 站点族），站点构建只应看到 scripts/site/families；
# 剧情侧的 families 由 build_story/aggregate 在自己进程内使用，互不干扰。
sys.path.insert(0, os.path.join(SCRIPTS_DIR, 'story'))
sys.path.insert(0, SCRIPT_DIR)

from site_js import JS
import graph_layout
import release_gate
from pipeline.diagnostics import warn  # noqa: E402
from pipeline.upstream_fields import parent_level_ids  # noqa: E402
# 条件表字段名只有一处声明：上游改名时改 conditions.py 一处，站点侧跟着走，
# 不会出现「剧情侧改了、站点侧还按旧名取值」的半改状态。
from pipeline.conditions import (ALL_STORY_FIELD, ANY_STORY_FIELD,  # noqa: E402
                                ALL_EVID_FIELD, ANY_EVID_FIELD)

# Phase D1：模板层按主题拆包（原 site_templates.py 单文件 915 行 → theme/ + families/）。
from registry import FAMILIES, FAMILY_NAME, SITE_BASE, slug_of  # noqa: E402
from theme.layout import depth_of, layout, node_state_class, rel  # noqa: E402
from theme.gate import locked_notice_page  # noqa: E402
# Phase D3：页型渲染统一走 assemble.py 的 (family, kind) 分发表，main() 零特判；
# BRANCHING_ACTS 声明随活动族模板落位（消灭 10106/20101 硬编码）。
from assemble import assemble_css, render  # noqa: E402
from families.events.templates import BRANCHING_ACTS  # noqa: E402

SRC = os.path.join(ROOT, 'story_docs')
DATA = os.path.join(SRC, '_data')
SITE = os.path.join(ROOT, 'site')


def load(name):
    return json.load(open(os.path.join(DATA, name), encoding='utf-8'))


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(text if text.endswith('\n') else text + '\n')


def strip_locked_from_data(gate):
    """Drop locked groups from the sidecars copied into site/data/.

    ``shutil.copytree`` copies story_docs/_data verbatim, so a locked group's
    records (recap / preview / speakers / search text) would otherwise stay
    readable under site/data/*.json and in search.js. Only ids and open times
    survive -- the gate descriptor carries nothing that could spoil content.
    """
    for name, key in (('sections.json', 'pages'), ('search.json', 'entries')):
        path = os.path.join(SITE, 'data', name)
        if not os.path.exists(path):
            continue
        obj = json.load(open(path, encoding='utf-8'))
        kept = [r for r in (obj.get(key) or [])
                if not gate.is_page(r.get('family'), r.get('id'))]
        obj[key] = kept
        if isinstance(obj.get('meta'), dict) and 'pages' in obj['meta']:
            obj['meta']['pages'] = len(kept)
        write(path, json.dumps(obj, ensure_ascii=False, indent=1) + '\n')
    path = os.path.join(SITE, 'data', 'chapters.json')
    if os.path.exists(path):
        obj = json.load(open(path, encoding='utf-8'))
        obj['chapters'] = [c for c in (obj.get('chapters') or [])
                           if not gate.is_group('main', c.get('id'))]
        meta = obj.setdefault('meta', {})
        meta['chapters'] = len(obj['chapters'])
        meta['nodes'] = sum(len(c.get('nodes') or []) for c in obj['chapters'])
        write(path, json.dumps(obj, ensure_ascii=False, indent=1) + '\n')


def load_activity_battle_pages(sec_pages):
    """Load the 19 official battle stages from ActivityStory.json that have no dialogue script."""
    act_groups = {}
    for p in sec_pages:
        if p['family'] == 'events':
            act_groups[p['group']['id']] = p['group']['label']

    bin_act_file = os.path.join(ROOT, 'data', 'StellaSoraData', 'CN', 'bin', 'ActivityStory.json')
    lang_act_file = os.path.join(ROOT, 'data', 'StellaSoraData', 'CN', 'language', 'zh_CN', 'ActivityStory.json')
    cond_file = os.path.join(ROOT, 'data', 'StellaSoraData', 'CN', 'bin', 'ActivityStoryCondition.json')

    bin_act = json.load(open(bin_act_file, encoding='utf-8'))
    act_level_ids = {str(k) for k in bin_act}
    lang_act = json.load(open(lang_act_file, encoding='utf-8'))
    cond_data = json.load(open(cond_file, encoding='utf-8')) if os.path.exists(cond_file) else {}

    battle_stages = [s for s in bin_act.values() if s.get('AvgLuaName') is None]
    battle_stages.sort(key=lambda x: (x.get('ChapterId', 0), x['Id']))

    res = []
    for b in battle_stages:
        sid = b['Id']
        cid = b.get('ChapterId')
        code = lang_act.get(b.get('Index'), '')
        title = lang_act.get(b.get('Title'), '')
        desc = lang_act.get(b.get('Desc'), '')
        aim = lang_act.get(b.get('Aim'), '')
        grp_label = act_groups.get(cid, '活动剧情')
        c = cond_data.get(str(sid), {})
        pars = parent_level_ids(c, act_level_ids)

        parent_titles = []
        for pid in pars:
            p_row = bin_act.get(str(pid)) or bin_act.get(pid) or {}
            p_code = lang_act.get(p_row.get('Index'), '')
            p_title = lang_act.get(p_row.get('Title'), '')
            parent_titles.append(('%s %s' % (p_code, p_title)).strip())
        cond_text = ('通关前置关卡 ' + '、'.join(parent_titles)) if parent_titles else '初始开放'

        res.append({
            'id': sid,
            'sid': sid,
            'story_id': str(sid),
            'family': 'events',
            'code': code,
            'title': title,
            'group': {
                'kind': 'activity',
                'id': cid,
                'label': grp_label,
            },
            'chapter_name': grp_label,
            'page': 'events/%d/%d.html' % (cid, sid),
            'desc': desc,
            'aim': aim,
            'condition': str(b.get('ConditionId') or sid),
            'condition_text': cond_text,
            'parents': [str(p) for p in pars],
            'kind': 'battle',
            'state': 'released',
            'counts': {'talk': 0, 'bubble': 0, 'choice': 0, 'sticker': 0},
            'stems': [],
            'speakers': [],
        })
    return res


def load_activity_clue_boards(pages, gate):
    """Build per-activity clue board payloads for unlocked events with visible clues."""
    evid_file = os.path.join(ROOT, 'data', 'StellaSoraData', 'CN', 'bin', 'ActivityStoryEvidence.json')
    lang_file = os.path.join(ROOT, 'data', 'StellaSoraData', 'CN', 'language', 'zh_CN', 'ActivityStoryEvidence.json')
    if not os.path.exists(evid_file) or not os.path.exists(lang_file):
        return {}
    evid_data = json.load(open(evid_file, encoding='utf-8'))
    evid_lang = json.load(open(lang_file, encoding='utf-8'))

    event_by_id = {str(p['id']): p for p in pages if p['family'] == 'events'}
    obtained_by_ev = {}
    for p in pages:
        if p['family'] != 'events':
            continue
        bp = os.path.join(SRC, '_beats', p['page'][:-5] + '.json')
        if not os.path.exists(bp):
            continue
        doc = json.load(open(bp, encoding='utf-8'))
        for ev in (doc.get('meta', {}).get('evidences') or ()):
            obtained_by_ev.setdefault(ev, p)

    boards = collections.defaultdict(list)
    for k in sorted(evid_data, key=lambda x: int(x) if str(x).isdigit() else str(x)):
        row = evid_data[k]
        if not row.get('visible'):
            continue
        # ActivityId ends with stage-tab suffix (2010502 -> group 20105)
        raw_act = str(row.get('ActivityId') or '')
        act_id = int(raw_act[:-2]) if len(raw_act) > 5 and raw_act[:-2].isdigit() else None
        if act_id is None or gate.is_group('events', act_id):
            continue
        ev_id = row.get('EvId') or ''
        name = (evid_lang.get(row.get('Name') or '') or ev_id).strip()
        desc = (evid_lang.get(row.get('Desc') or '') or '').strip()
        unlock = (evid_lang.get(row.get('UnlockDesc') or '') or '').strip()
        if unlock and unlock == desc:
            unlock = ''
        # 20105 的 Ee1528 把涂黑态（■■）放在 UnlockDesc、完整版放在 Desc，按内容识别方向
        if unlock and '■' in unlock and '■' not in desc:
            desc, unlock = unlock, desc
        obt_p = obtained_by_ev.get(ev_id)
        unl_p = event_by_id.get(str(row.get('UnlockStoryId') or ''))
        boards[act_id].append({
            'ev': ev_id,
            'name': name,
            'desc': desc,
            'unlock': unlock,
            'obtained': {'code': obt_p.get('code') or '', 'title': obt_p.get('title') or '',
                         'page': obt_p['page']} if obt_p else None,
            'unlocked_in': {'code': unl_p.get('code') or '', 'title': unl_p.get('title') or '',
                            'page': unl_p['page']} if unl_p else None,
        })
    return dict(boards)


def build_navigation_index(pages, chapters, act_battle_pages=None):
    """Precompute previous, next, and branching targets for every story page."""
    nav_index = {}
    branch_index = {}
    act_battle_pages = act_battle_pages or []

    # 1. Main story graph navigation
    node_to_chap = {}
    sid_to_node = {}
    for c in chapters:
        for n in c['nodes']:
            sid_to_node[n['story_id']] = n
            node_to_chap[n['sid']] = c

    # Compute children map
    children_map = collections.defaultdict(list)
    for c in chapters:
        for n in c['nodes']:
            for p in n['parents']:
                children_map[p].append(n)

    # option jump EvId -> branch level. StoryCondition ties a child level's
    # ConditionId to the EvId(s) of the choice options that unlock it from a
    # given parent story, so branch badges can follow the option, not its index.
    story_cond_file = os.path.join(ROOT, 'data', 'StellaSoraData', 'CN', 'bin', 'StoryCondition.json')
    story_cond = json.load(open(story_cond_file, encoding='utf-8')) if os.path.exists(story_cond_file) else {}
    story_cond_by_cond = {}
    for row in story_cond.values():
        cid = row.get('ConditionId')
        if cid:
            story_cond_by_cond.setdefault(cid, row)
    unresolved_branches = []

    def target_info(ch, page_url, cur_d):
        return {
            'code': ch.get('code') or '·',
            'title': ch.get('title') or '',
            'url': rel(cur_d, ch['page']),
            'cls': node_state_class(ch),
            'tag': '终局' if ch.get('is_branch') or ch.get('is_last') else ('战斗' if ch.get('kind') == 'battle' else '剧情'),
        }

    for p in pages:
        if p['family'] == 'main':
            stem = p.get('story_id')
            n = sid_to_node.get(stem)
            cur_d = depth_of(p['page'])
            prev_items = []
            next_items = []
            if n:
                for parent_sid in n['parents']:
                    par = sid_to_node.get(parent_sid)
                    if par and par.get('page'):
                        prev_items.append({
                            'code': par.get('code') or '·',
                            'title': par.get('title') or '',
                            'url': rel(cur_d, par['page']),
                            'cls': node_state_class(par),
                        })
                ch_nodes = children_map.get(n['story_id'], [])
                for ch in ch_nodes:
                    if ch.get('page'):
                        next_items.append(target_info(ch, p['page'], cur_d))
                if len(ch_nodes) > 1:
                    ev_to_child = {}
                    for ch in ch_nodes:
                        if not ch.get('page'):
                            continue
                        entry = story_cond_by_cond.get(ch.get('condition'))
                        if not entry:
                            continue
                        parents = (entry.get(ALL_STORY_FIELD) or []) + (entry.get(ANY_STORY_FIELD) or [])
                        if n['story_id'] not in parents:
                            continue
                        evs = (entry.get(ALL_EVID_FIELD) or []) + (entry.get(ANY_EVID_FIELD) or [])
                        for ev in evs:
                            ev_to_child.setdefault(ev, ch)
                    groups = []
                    for choice in (p.get('major_choices') or []):
                        targets = []
                        for opt in choice:
                            ch = ev_to_child.get(opt.get('ev'))
                            if ch:
                                info = target_info(ch, p['page'], cur_d)
                                info['opt'] = opt.get('title') or ''
                                targets.append(info)
                            elif opt.get('ev'):
                                unresolved_branches.append((p['page'], opt.get('title') or '', opt.get('ev')))
                        if targets:
                            groups.append(targets)
                    if groups:
                        branch_index[p['page']] = groups

            nav_index[p['page']] = {'prev': prev_items, 'next': next_items}

    # 特别篇（special）顺序导航：特别篇没有拓扑图，导航只能是线性的。
    # 判据统一读 c['special']（契约锁死 special ⇔ 无边 ⇔ 无编号），
    # 不再硬编码某个章 id——上游再加特别篇自动覆盖。
    for c in chapters:
        if not c.get('special'):
            continue
        sp_nodes = c['nodes']
        for i, n in enumerate(sp_nodes):
            page_url = n.get('page')
            if not page_url:
                continue
            cur_d = depth_of(page_url)
            prev_items = []
            next_items = []
            if i > 0 and sp_nodes[i - 1].get('page'):
                prev_n = sp_nodes[i - 1]
                prev_items.append({
                    'code': prev_n.get('code') or '·',
                    'title': prev_n.get('title') or '',
                    'url': rel(cur_d, prev_n['page']),
                    'cls': node_state_class(prev_n),
                })
            if i < len(sp_nodes) - 1 and sp_nodes[i + 1].get('page'):
                next_n = sp_nodes[i + 1]
                next_items.append({
                    'code': next_n.get('code') or '·',
                    'title': next_n.get('title') or '',
                    'url': rel(cur_d, next_n['page']),
                    'cls': node_state_class(next_n),
                    'tag': '战斗' if next_n.get('kind') == 'battle' else '剧情',
                })
            nav_index[page_url] = {'prev': prev_items, 'next': next_items}

    # 2. Activity DAG & linear navigation for all 11 activities via ActivityStoryCondition.json
    cond_file = os.path.join(ROOT, 'data', 'StellaSoraData', 'CN', 'bin', 'ActivityStoryCondition.json')
    cond_data = json.load(open(cond_file, encoding='utf-8')) if os.path.exists(cond_file) else {}
    evid_file = os.path.join(ROOT, 'data', 'StellaSoraData', 'CN', 'bin', 'ActivityStoryEvidence.json')
    evid_data = json.load(open(evid_file, encoding='utf-8')) if os.path.exists(evid_file) else {}
    act_evidence = {str(k): (row.get('EvId') or '') for k, row in evid_data.items()}
    act_bin_file = os.path.join(ROOT, 'data', 'StellaSoraData', 'CN', 'bin', 'ActivityStory.json')
    act_data = json.load(open(act_bin_file, encoding='utf-8')) if os.path.exists(act_bin_file) else {}
    act_level_ids = {str(k) for k in act_data}

    all_event_pages = [p for p in pages if p['family'] == 'events'] + act_battle_pages
    by_act = collections.defaultdict(list)
    for p in all_event_pages:
        by_act[p['group']['id']].append(p)

    for act_id, act_pages in by_act.items():
        act_pages.sort(key=lambda x: x['id'])
        act_page_map = {p['id']: p for p in act_pages}

        act_parents = collections.defaultdict(list)
        act_children = collections.defaultdict(list)
        for p in act_pages:
            c = cond_data.get(str(p['id']), {})
            pars = parent_level_ids(c, act_level_ids)
            for par_id in pars:
                if par_id in act_page_map:
                    act_parents[p['id']].append(par_id)
                    act_children[par_id].append(p['id'])

        for p in act_pages:
            cur_d = depth_of(p['page'])
            prev_items = []
            for par_id in act_parents[p['id']]:
                par_p = act_page_map.get(par_id)
                if par_p:
                    is_b = par_p.get('kind') == 'battle'
                    prev_items.append({
                        'code': par_p.get('code') or '·',
                        'title': par_p.get('title') or '',
                        'url': rel(cur_d, par_p['page']),
                        'cls': 'battle' if is_b else 'story',
                    })
            next_items = []
            ch_ids = sorted(act_children.get(p['id'], []))
            for ch_id in ch_ids:
                ch_p = act_page_map.get(ch_id)
                if ch_p:
                    is_b = ch_p.get('kind') == 'battle'
                    tag = '战斗' if is_b else ('分支' if len(ch_ids) > 1 else '剧情')
                    next_items.append({
                        'code': ch_p.get('code') or '·',
                        'title': ch_p.get('title') or '',
                        'url': rel(cur_d, ch_p['page']),
                        'cls': 'battle' if is_b else 'story',
                        'tag': tag,
                    })
            nav_index[p['page']] = {'prev': prev_items, 'next': next_items}
            if len(ch_ids) > 1:
                # option jump EvId -> branch activity level:
                # 20105+ stores condition gate clues in ActivityStoryCondition.EvIdsA
                # (referencing ActivityStoryEvidence rows whose Id != level Id);
                # older activities put the EvId row directly under str(ch_id).
                ev_to_act = {}
                for ch_id in ch_ids:
                    cond = cond_data.get(str(ch_id), {})
                    ev_refs = cond.get(ALL_EVID_FIELD) or []
                    evs = [act_evidence.get(str(eid)) for eid in ev_refs]
                    if not any(evs):
                        evs = [act_evidence.get(str(ch_id))]
                    for ev in evs:
                        if ev:
                            ev_to_act.setdefault(ev, ch_id)
                groups = []
                for choice in (p.get('major_choices') or []):
                    targets = []
                    for opt in choice:
                        ch_p = act_page_map.get(ev_to_act.get(opt.get('ev')))
                        if ch_p:
                            is_b = ch_p.get('kind') == 'battle'
                            targets.append({
                                'opt': opt.get('title') or '',
                                'code': ch_p.get('code') or '·',
                                'title': ch_p.get('title') or '',
                                'url': rel(cur_d, ch_p['page']),
                                'cls': 'battle' if is_b else 'story',
                                'tag': '战斗' if is_b else '分支',
                            })
                        elif opt.get('ev'):
                            unresolved_branches.append((p['page'], opt.get('title') or '', opt.get('ev')))
                    if targets:
                        groups.append(targets)
                if groups:
                    branch_index[p['page']] = groups

    # 3. Non-main, non-events linear sequence navigation for remaining groups
    by_grp = collections.defaultdict(list)
    for p in pages:
        if p['family'] not in ('main', 'events'):
            gid = p['group'].get('kind') if p['family'] == 'anecdotes' else p['group'].get('id')
            grp_key = (p['family'], gid)
            by_grp[grp_key].append(p)

    for grp_key, grp_pages in by_grp.items():
        sorted_p = sorted(
            grp_pages,
            key=lambda x: (str(x['group'].get('id', '')), x['id']) if grp_key[0] == 'anecdotes' else x['id'],
        )
        for idx, cur_p in enumerate(sorted_p):
            cur_d = depth_of(cur_p['page'])
            prev_items = []
            next_items = []
            if idx > 0:
                prev_p = sorted_p[idx - 1]
                prev_items.append({
                    'code': prev_p.get('code') or '',
                    'title': prev_p.get('title') or '',
                    'url': rel(cur_d, prev_p['page']),
                })
            if idx < len(sorted_p) - 1:
                next_p = sorted_p[idx + 1]
                next_items.append({
                    'code': next_p.get('code') or '',
                    'title': next_p.get('title') or '',
                    'url': rel(cur_d, next_p['page']),
                })
            nav_index[cur_p['page']] = {'prev': prev_items, 'next': next_items}

    if unresolved_branches:
        # 与 _diagnostics.json 同一套告警出口（站点侧只告警，不建登记侧车）
        warn('分支走向角标：%d 个选项未解析到目标关卡（对应上方页面将不显示角标）：%s'
             % (len(unresolved_branches),
                '；'.join('%s 选项「%s」ev=%s' % x for x in unresolved_branches)))

    return nav_index, branch_index


def main():
    if os.path.isdir(SITE):
        shutil.rmtree(SITE)
    os.makedirs(SITE)

    # Assets & Search Data
    # The release gate has to run before anything consumes the sidecars: a group
    # whose official open time is still in the future is published as a locked
    # placeholder, never as a transcript.
    gate = release_gate.load_gate()
    if gate:
        print('开放时间门控：%d 个组尚未开放，只显示未开放占位：%s'
              % (sum(len(v) for v in gate.groups.values()),
                 '，'.join('%s#%s（%s）' % (f, i, it['open_text'] or '时间待定')
                           for f, items in gate.groups.items() for i, it in items.items())))
    shutil.copytree(DATA, os.path.join(SITE, 'data'))
    if gate:
        strip_locked_from_data(gate)
    index = json.load(open(os.path.join(SITE, 'data', 'search.json'), encoding='utf-8'))
    write(os.path.join(SITE, 'data', 'search.js'),
          'window.STORY_INDEX = %s;\n' % json.dumps(index, ensure_ascii=False,
                                                    separators=(',', ':')))
    write(os.path.join(SITE, 'assets', 'tokens.css'), assemble_css())
    write(os.path.join(SITE, 'assets', 'site.js'), JS)
    src_assets = os.path.join(ROOT, 'assets')
    if os.path.exists(src_assets):
        for f in os.listdir(src_assets):
            sf = os.path.join(src_assets, f)
            if os.path.isfile(sf):
                shutil.copyfile(sf, os.path.join(SITE, 'assets', f))

    # Core Data
    ch_data = load('chapters.json')
    chapters = [c for c in ch_data['chapters'] if not gate.is_group('main', c['id'])]
    sec_data = load('sections.json')
    pages = [p for p in sec_data['pages'] if not gate.is_page(p['family'], p['id'])]
    pers_data = load('personality.json')
    act_battle_pages = [p for p in load_activity_battle_pages(pages)
                        if not gate.is_page('events', p['id'])]

    by_family = collections.defaultdict(list)
    for p in pages:
        by_family[p['family']].append(p)
    # Include activity battle stages in the events family index
    by_family['events'].extend(act_battle_pages)

    # Compute navigation & branch mapping
    nav_index, branch_index = build_navigation_index(pages, chapters, act_battle_pages)

    # 1. Homepage
    write(os.path.join(SITE, 'index.html'), render(None, 'home', pages, pers_data))

    # 2. Main story index & chapter graph pages
    write(os.path.join(SITE, 'main', 'index.html'),
          render('main', 'index', chapters, gate.items('main')))
    for c in chapters:
        write(os.path.join(SITE, 'main', c['slug'], 'index.html'),
              render('main', 'chapter_graph', c, chapters))

    # 2b. Battle archive pages for main story pure battle stages
    rendered_pages = {p['page'] for p in pages}
    main_battle_nodes = [
        n for c in chapters for n in c['nodes']
        if n.get('kind') == 'battle' and n.get('page') and n['page'] not in rendered_pages
    ]
    node_to_chap = {n['sid']: c for c in chapters for n in c['nodes']}
    for n in main_battle_nodes:
        chap = node_to_chap.get(n['sid'], {})
        stage_info = dict(n, chapter_name=chap.get('name'), chapter_title=chap.get('title'))
        html = render('main', 'battle_archive', stage_info, nav_info=nav_index.get(n['page']))
        write(os.path.join(SITE, n['page'].replace('/', os.sep)), html)

    # 2c. Activity DAG topology pages for the declared branching acts
    #     (including battle stages; 声明见 families/events/templates.BRANCHING_ACTS)
    cond_file = os.path.join(ROOT, "data", "StellaSoraData", "CN", "bin", "ActivityStoryCondition.json")
    cond_data = json.load(open(cond_file, encoding="utf-8")) if os.path.exists(cond_file) else {}
    act_bin_file = os.path.join(ROOT, "data", "StellaSoraData", "CN", "bin", "ActivityStory.json")
    act_data = json.load(open(act_bin_file, encoding="utf-8")) if os.path.exists(act_bin_file) else {}
    act_level_ids = {str(k) for k in act_data}
    all_event_pages = [p for p in pages if p['family'] == 'events'] + act_battle_pages

    for b_act in BRANCHING_ACTS:
        act_id = b_act["id"]
        if gate.is_group('events', act_id):
            continue  # still locked: its events/<id>/index.html is a notice page
        act_all = [p for p in all_event_pages if p["group"].get("id") == act_id]
        act_all.sort(key=lambda x: x["id"])

        act_nodes = []
        for p in act_all:
            c = cond_data.get(str(p["id"]), {})
            # 拓扑图的节点 story_id 是字符串，父节点也得是字符串才能在
            # graph_layout.by_sid 里对上（那边按 story_id 建索引）
            parents = [str(x) for x in parent_level_ids(c, act_level_ids)]
            code = p["code"]
            act_nodes.append({
                "sid": p["id"],
                "story_id": str(p["id"]),
                "code": code,
                "title": p["title"],
                "kind": p.get("kind", "story"),
                "state": "released",
                "is_branch": code.endswith(('A', 'B', 'C')),
                "is_last": p["id"] == act_all[-1]["id"],
                "memory": None,
                "condition": p["id"],
                "parents": parents,
                "time": None,
                "page": p["page"]
            })
        geom = graph_layout.layout(act_nodes)
        geom["card"] = b_act["card"]
        geom["step_x"] = b_act["step_x"]
        geom["step_y"] = b_act["step_y"]
        act_info = {
            "id": act_id,
            "name": b_act["name"],
            "title": b_act["title"],
            "nodes": act_nodes,
            "geometry": geom
        }
        html = render('events', 'activity_graph', act_info, BRANCHING_ACTS)
        write(os.path.join(SITE, "events", str(act_id), "index.html"), html)

    # 2d. Battle archive pages for activity battle stages (19 pages)
    for bp in act_battle_pages:
        html = render('events', 'battle_archive', bp, nav_info=nav_index.get(bp['page']))
        write(os.path.join(SITE, bp['page'].replace('/', os.sep)), html)

    # 3. Other family indexes
    for family, _, intro in FAMILIES:
        if family != 'main':
            write(os.path.join(SITE, slug_of(family), 'index.html'),
                  render(family, 'index', family, intro, by_family[family], gate.items(family)))

    # 3b. Locked-notice pages for every URL a still-locked group would occupy,
    #     so old links read "not open yet" instead of 404 or a transcript.
    for item in [it for items in gate.groups.values() for it in items.values()]:
        for url in item['pages']:
            write(os.path.join(SITE, *url.split('/')), locked_notice_page(item, url))

    # 4. Detailed script pages — rendered from the PageDoc sidecars
    #    (story_docs/_beats/*.json, written by build_story's record_page); the
    #    story_docs md files remain the human-review source but are not read here.
    clue_boards = load_activity_clue_boards(pages, gate)
    event_by_stem = {
        p['stems'][0]: p for p in pages
        if p['family'] == 'events' and p.get('stems')
    }
    for rec in pages:
        beats_path = os.path.join(SRC, '_beats', rec['page'][:-5] + '.json')
        doc = json.load(open(beats_path, encoding='utf-8'))
        page_rel = rec['page']
        cur_nav = nav_index.get(page_rel)
        cur_branches = branch_index.get(page_rel)
        act_id = rec['group'].get('id') if rec['family'] == 'events' else None
        clue_board = None
        if act_id in clue_boards:
            cur_d = depth_of(page_rel)
            clue_board = []
            for item in clue_boards[act_id]:
                entry = dict(item)
                for key in ('obtained', 'unlocked_in'):
                    ref = entry.get(key)
                    if ref:
                        entry[key] = {'code': ref['code'], 'title': ref['title'],
                                      'url': rel(cur_d, ref['page'])}
                clue_board.append(entry)
        jb_info = None
        jb = doc.get('meta', {}).get('jump_back')
        if jb and jb.get('stem') in event_by_stem:
            tp = event_by_stem[jb['stem']]
            jb_info = {'code': tp.get('code') or '', 'title': tp.get('title') or '',
                       'url': rel(depth_of(page_rel), tp['page'])}
        html = render(rec.get('family'), 'reading', rec, doc,
                      nav_info=cur_nav, branch_targets=cur_branches,
                      clue_board=clue_board, jump_back=jb_info)
        write(os.path.join(SITE, page_rel.replace('/', os.sep)), html)

    # 5. SEO artifacts (sitemap / robots / 404). The URL set shares the SAME
    #    gate-filtered sources as the rendering above: a still-locked group's
    #    URLs must never reach search engines (guide ch8, 8.5/8.6).
    seo_urls = {'index.html'}
    seo_urls.update('%s/index.html' % slug_of(f) for f, _n, _i in FAMILIES)
    seo_urls.update('main/%s/index.html' % c['slug'] for c in chapters)
    seo_urls.update('events/%d/index.html' % a['id'] for a in BRANCHING_ACTS
                    if not gate.is_group('events', a['id']))
    seo_urls.update(n['page'] for n in main_battle_nodes)
    seo_urls.update(bp['page'] for bp in act_battle_pages)
    seo_urls.update(rec['page'] for rec in pages)
    today = datetime.now(timezone.utc).strftime('%Y-%m-%d')
    sm = ['<?xml version="1.0" encoding="UTF-8"?>',
          '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for u in sorted(seo_urls):
        sm.append('<url><loc>%s%s</loc><lastmod>%s</lastmod></url>' % (SITE_BASE, u, today))
    sm.append('</urlset>')
    write(os.path.join(SITE, 'sitemap.xml'), '\n'.join(sm))
    # /data/ holds the full-text search sidecars: crawlable duplicates of the
    # reading pages, so spiders are kept out (browser JS loading is unaffected).
    write(os.path.join(SITE, 'robots.txt'),
          'User-agent: *\nAllow: /\nDisallow: /data/\n\nSitemap: %ssitemap.xml' % SITE_BASE)
    # Without a 404.html Cloudflare Pages serves index.html with 200 for any
    # unmatched route (soft-404); this page turns those into real 404s.
    write(os.path.join(SITE, '404.html'), layout(
        '页面不存在',
        '<h1>页面不存在</h1>\n'
        '<p class="lede">您访问的页面不存在或已被移除。</p>\n'
        '<p class="aside"><a href="index.html">返回首页</a>，或使用顶部导航进入各剧情板块。</p>',
        0, '', desc='您访问的页面不存在或已被移除。', robots='noindex'))

    graphs = len(chapters) + len(BRANCHING_ACTS)
    battle_pages_total = len(main_battle_nodes) + len(act_battle_pages)
    print("站点生成：site/ 剧本页 %d 篇 + 战斗档案 %d 篇 + 索引 %d 页 + 拓扑地图 %d 页"
          % (len(pages), battle_pages_total, len(FAMILIES) + 1, graphs))


if __name__ == '__main__':
    main()
