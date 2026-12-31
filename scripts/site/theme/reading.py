# -*- coding: utf-8 -*-
"""剧本阅读页（Phase D1 从 site_templates.py 拆出，函数体逐字不动）。"""
import json

import render_html

from families.events.templates import BRANCHING_ACTS
from registry import FAMILY_NAME, slug_of
from theme.layout import clean_subtitle, depth_of, esc, full_title, layout, meta_desc

_BRANCHING_ACT_IDS = {str(a['id']) for a in BRANCHING_ACTS}


def _clue_board_html(clue_board):
    if not clue_board:
        return ''
    payload = json.dumps(clue_board, ensure_ascii=False).replace('</', '<\\/')
    return (
        '\n<button class="ev-clue-fab" id="evClueFab" type="button" data-family="events"'
        ' aria-expanded="false" aria-controls="evClueDrawer">'
        '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor"'
        ' stroke-width="1.9" stroke-linejoin="round" aria-hidden="true">'
        '<path d="M3 7a2 2 0 0 1 2-2h4.2l1.8 2H19a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>'
        '</svg><span>线索一览</span></button>'
        '\n<div class="ev-clue-drawer" id="evClueDrawer" data-family="events" aria-hidden="true">'
        '<div class="backlog-board" role="dialog" aria-label="线索一览">'
        '<div class="backlog-header"><div class="backlog-title"><span>线索一览</span></div>'
        '<button class="ev-clue-close" id="evClueClose" type="button" aria-label="收起">'
        '<svg viewBox="0 0 24 24" width="18" height="18" stroke="currentColor" stroke-width="2" fill="none">'
        '<path d="M18 6L6 18M6 6l12 12"/></svg></button></div>'
        '<div class="ev-clue-body">'
        '<div class="ev-clue-tray" id="evClueTray"></div>'
        '<div class="ev-clue-pane" id="evCluePane">'
        '<div class="ev-clue-pane-inner" id="evCluePaneInner">'
        '<div class="ev-clue-pane-head">'
        '<span class="ev-clue-badge" id="evClueEv"></span>'
        '<div class="text-variant-controls" id="evClueModes" hidden>'
        '<button type="button" data-clue-mode="base" aria-pressed="true">初期</button>'
        '<button type="button" data-clue-mode="unlock" aria-pressed="false">揭秘</button>'
        '</div></div>'
        '<h3 id="evClueTitle"></h3>'
        '<div class="ev-clue-note"><div class="ev-clue-note-body" id="evClueDesc"></div></div>'
        '</div></div></div>'
        '<div class="ev-clue-foot" id="evClueSrc"></div>'
        '</div></div>'
        '\n<script type="application/json" id="evClueData">%s</script>' % payload
    )


def script_page(rec, doc, nav_info=None, branch_targets=None, clue_board=None, jump_back=None):
    body, _ = render_html.render_body(
        doc, branch_targets=branch_targets, jump_back=jump_back, clue_board=clue_board)
    g = rec['group']
    up = g.get('label') or ''
    page = rec['page']
    d = depth_of(page)
    root = '../' * d
    
    crumb_title = full_title(rec.get('code'), rec.get('title'))
    if rec['family'] == 'main':
        crumb = '<a href="%sindex.html">首页</a> › <a href="%smain/index.html">主线剧情</a> › <a href="index.html">%s</a> › %s' % (
            root, root, esc(up or '章节地图'), esc(crumb_title))
    elif rec['family'] == 'events' and str(g.get('id')) in _BRANCHING_ACT_IDS:
        crumb = '<a href="%sindex.html">首页</a> › <a href="%sevents/index.html">活动剧情</a> › <a href="index.html">%s 关卡拓扑</a> › %s' % (
            root, root, esc(up or '活动拓扑'), esc(crumb_title))
    else:
        crumb = '<a href="%sindex.html">首页</a> › <a href="%s%s/index.html">%s</a> › %s' % (
            root, root, slug_of(rec['family']), esc(FAMILY_NAME[rec['family']]), esc(crumb_title))
            
    facets = ' '.join('<a class="facet" href="%s%s/index.html?q=%s">%s</a>'
                      % (root, slug_of(rec['family']), esc(s), esc(s))
                      for s in rec['speakers'][:14])
                      
    extra = []
    if rec['family'] == 'characters':
        extra.append('好感等级 %s 解锁' % rec.get('affinity'))
    if rec.get('twins'):
        extra.append('同剧本档案：' + '、'.join(t for t in rec['twins'] if t))
    if rec.get('prose_lines'):
        extra.append('附官方散文 %d 行' % rec['prose_lines'])
    if rec.get('mount_note'):
        extra.append(rec['mount_note'])
    aside = ('<p class="aside meta-note">%s</p>' % esc('　·　'.join(x for x in extra if x))
             if extra else '')

    # Story Flow Navigation (Prev / Next / Branches)
    story_nav_html = ''
    if nav_info:
        prev_items = nav_info.get('prev', [])
        next_items = nav_info.get('next', [])
        if prev_items or next_items:
            prev_html = ''
            if prev_items:
                links = ''.join('<a class="nav-link" href="%s"><b>%s</b> %s</a>'
                                % (esc(it['url']), esc(it['code']), esc(clean_subtitle(it['code'], it['title'])))
                                for it in prev_items)
                prev_html = '<div class="story-nav-prev"><span class="nav-label">← 上一节 / 前置</span>%s</div>' % links
            else:
                prev_html = '<div class="story-nav-prev"><span class="nav-label">起点</span><span class="nav-link">当前篇章起始节</span></div>'

            next_html = ''
            if len(next_items) == 1:
                it = next_items[0]
                next_html = ('<div class="story-nav-next"><span class="nav-label">下一节 →</span>'
                             '<a class="nav-link" href="%s"><b>%s</b> %s</a></div>'
                             % (esc(it['url']), esc(it['code']), esc(clean_subtitle(it['code'], it['title']))))
            elif len(next_items) > 1:
                links = ''.join('<a class="nav-link" href="%s"><span class="branch-tag %s">%s</span><b>%s</b> %s</a>'
                                % (esc(it['url']), esc(it.get('cls', 'story')), esc(it.get('tag', '分支')),
                                   esc(it['code']), esc(clean_subtitle(it['code'], it['title'])))
                                for it in next_items)
                next_html = ('<div class="story-nav-branches"><span class="nav-label">后续分支路线选择 →</span>'
                             '<div class="branch-links">%s</div></div>' % links)
            else:
                next_html = '<div class="story-nav-next"><span class="nav-label">终点</span><span class="nav-link">当前路线终结</span></div>'

            story_nav_html = '<nav class="story-nav" aria-label="剧情前后导航">%s%s</nav>' % (prev_html, next_html)

    cast_html = ('\n<details class="cast"><summary>出场说话人（%d）</summary><div class="facets">%s</div></details>'
                 % (len(rec['speakers']), facets)) if rec.get('speakers') else ''

    return layout(rec['title'] or page, """
%s
<div class="page" data-family="%s" data-counts='%s'>
%s
</div>
%s%s%s
""" % (aside, esc(rec['family']),
       json.dumps(rec['counts'], ensure_ascii=False), body,
       story_nav_html, cast_html, _clue_board_html(clue_board)), d, crumb,
        path=page,
        desc=meta_desc(rec.get('preview') or rec.get('recap'),
                       fallback='%s %s 官方剧本全文与分支抉择，收录于星塔旅人剧情档案。'
                                % (g.get('label') or '', full_title(rec.get('code'), rec.get('title')))))
