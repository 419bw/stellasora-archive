# -*- coding: utf-8 -*-
"""Render PageDoc text, choices and branch navigation as HTML."""
import os
import re
import sys
from html import escape

# markup 编译器住在剧情管线包里（scripts/story/pipeline/markup.py）。兜底保证
# 本模块可独立导入（对拍脚本、pytest）：scripts/story 不在 path 上就补上。
# 必须 append 不能 insert(0)：站点侧自有 families 包（Phase D1 拆分），insert(0)
# 会让剧情侧 families 掩蔽站点侧，随后 ``families.main.templates`` 之类全部错位
# （报 'families.main' is not a package）。build_site 已预置 story 时守卫整体
# 跳过，行为不变；站点进程的约定就是 scripts/site 排在 scripts/story 之前。
_STORY_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'story')
if _STORY_DIR not in sys.path:
    sys.path.append(_STORY_DIR)
from pipeline import markup  # noqa: E402
from pipeline.diagnostics import warn  # noqa: E402
from pipeline.conditions import reading_beats  # noqa: E402

META = re.compile(r'^- \*\*(.+?)\*\*：(.*)$')

BACKLOG_OPEN = ('<div class="backlog-board"><div class="backlog-header">'
                '<div class="backlog-title">'
                '<svg class="backlog-pin" viewBox="0 0 24 24" width="15" height="15" fill="currentColor">'
                '<path d="M12 2C8.13 2 5 5.13 5 9c0 5.25 7 13 7 13s7-7.75 7-13c0-3.87-3.13-7-7-7zm0 9.5c-1.38 0-2.5-1.12-2.5-2.5s1.12-2.5 2.5-2.5 2.5 1.12 2.5 2.5-1.12 2.5-2.5 2.5z"/>'
                '</svg><span>紀錄</span></div>'
                '<span class="backlog-close">✕</span></div>'
                '<div class="backlog-body">')

CHOICE_LABEL = {
    'major': '重大抉择',
    'personality': '玩家抉择',
    'phone': '通讯回复抉择',
    'loop': '调查循环',
}

_FLAT_PIN_SVG = (
    '<svg class="ev-pin" viewBox="0 0 16 16" aria-hidden="true">'
    '<circle class="ev-pin-ring" cx="8" cy="8" r="6"/>'
    '<circle class="ev-pin-core" cx="8" cy="8" r="2"/>'
    '</svg>'
)

_VS_TRI_SVG = (
    '<svg class="ev-vs-tri" viewBox="0 0 18 18" aria-hidden="true">'
    '<path d="M5 3.6 L13.8 9 L5 14.4 Z" stroke-width="2.6" stroke-linejoin="round" stroke-linecap="round"/>'
    '</svg>'
)


def _highlight_prompt(prompt, highlights):
    html = ruby_html(prompt)
    for word in (highlights or ()):
        if word:
            escaped = escape(word)
            html = html.replace(escaped, '<em>%s</em>' % escaped)
    return html


def _inline(s):
    """Render inline metadata with ruby, bold and code spans."""
    s = ruby_html(s)
    s = re.sub(r'`([^`]+)`', r'<code>\1</code>', s)
    s = re.sub(r'\*\*([^*]+)\*\*', r'<b>\1</b>', s)
    return s


def ruby_html(text):
    return markup.html(text)


def _clean_opt(s):
    # Strip rubies, html tags, ellipses, and whitespace for robust option-to-branch matching
    s = markup.plain(s)
    return re.sub(r'[.…—\s　]', '', s)


def _branch_nav_html(choice_id, merge_id):
    choice_btn = ''
    if choice_id:
        choice_btn = (
            f'<a class="branch-nav-btn to-choice" href="#{choice_id}" title="回到抉择选项位置">'
            f'<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2.2">'
            f'<path d="M12 19V5M5 12l7-7 7 7"/>'
            f'</svg><span>返回抉择</span></a>'
        )
    merge_btn = ''
    if merge_id:
        merge_btn = (
            f'<a class="branch-nav-btn to-merge" href="#{merge_id}" title="跳过其它互斥分支，前往剧情汇合处">'
            f'<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2.2">'
            f'<path d="M12 5v14M19 12l-7 7-7-7"/>'
            f'</svg><span>跳到汇合</span></a>'
        )
    return (
        f'<div class="branch-nav">'
        f'{choice_btn}'
        f'{merge_btn}'
        f'</div>'
    )


def choice_tag(b):
    """choice beat → 标记文本（与 render_md 的 label+prompt 拼接一致）。"""
    if b['kind'] == 'generic':
        label = '玩家回应' if len(b['options']) == 1 else '抉择'
    else:
        label = CHOICE_LABEL[b['kind']]
    return label


def merge_tag(b):
    """merge beat → ▲ 标记文本（与 render_md 的三种形态一致）。"""
    if b.get('loop'):
        return '↩ 以上 %d 处调查到此结束，可返回案板继续查阅' % b['count']
    if b['forks'] > 1:
        return '▲ 以上 %d 层嵌套抉择的 %d 条分支台词，到此统一汇合' % (b['forks'], b['count'])
    if b['count'] == 1:
        return '▲ 以上台词只出现在所选分支，其余选项直接进入下一段'
    return '▲ 以上 %d 条分支互斥，自此汇合' % b['count']


def _parse_choice_structure(beats):
    """beat 流 → (choices, branches, merges)，与原 md2html._parse_choice_structure
    对 md 引文行的扫描逐字段等价（cid 文档序自增、若选按选项名归属、
    层嵌套抉择整栈闭合、单选项父抉择 single_parent 标记）。"""
    choices = []
    branches = []
    merges = []
    stack = []
    cid = 0

    for b in beats:
        k = b['k']
        if k == 'choice':
            cid += 1
            c_info = {
                'cid': cid,
                'choice_id': f'choice-{cid}',
                'options': [t for t, d, ev in b['options']],
                'branches': [],
                'merge_id': None,
            }
            choices.append(c_info)
            stack.append(c_info)
        elif k == 'branch_open':
            opt_name = b['option']
            # The generator attributes a branch to the choice its option name
            # belongs to (the frame its jump entered), which is not always the
            # most recently opened one — e.g. a 玩家回应 opened inside branch
            # content carries no jump of its own. Match by option name from the
            # innermost frame outward, falling back to the previous stack-top rule.
            parent_c = None
            for fr in reversed(stack):
                if any(_clean_opt(o) == _clean_opt(opt_name) for o in fr['options']):
                    parent_c = fr
                    break
            if parent_c is None and stack:
                parent_c = stack[-1]
            # A choice that offers only one option is not a fork at all: the game
            # cannot branch there, so its 若选 markers are pure presenter noise.
            # See _dev/AI_HANDOVER_GUIDE.md 3.5 — upstream CG_126_03.lua closes choice
            # group a_10 with a_4's SetChoiceEnd, leaving the frame live and making
            # the generator re-emit the same 若选 for every later beat. Rendering it
            # as a branch box would show a "fork" that does not exist, so such a
            # marker is rendered as plain dialogue instead.
            single_parent = bool(parent_c) and len(parent_c['options']) <= 1
            b_idx = len(parent_c['branches']) if parent_c else len(branches)
            c_id_num = parent_c['cid'] if parent_c else 0
            b_info = {
                'bid': f'branch-{c_id_num}-{b_idx}',
                'b_idx': b_idx,
                'opt_name': opt_name,
                'parent_cid': c_id_num,
                'choice_id': parent_c['choice_id'] if parent_c else f'choice-{c_id_num}',
                'single_parent': single_parent,
            }
            branches.append(b_info)
            if parent_c:
                parent_c['branches'].append(b_info)
        elif k == 'merge':
            mid = f'merge-{cid}'
            if stack:
                if b['forks'] > 1:      # 「层嵌套抉择」：整栈统一闭合
                    mid = f'merge-{stack[0]["cid"]}'
                    while stack:
                        sc = stack.pop()
                        sc['merge_id'] = mid
                else:
                    # the merge arrives when the fork structure rejoins, so it
                    # closes the innermost frame that actually owns branches —
                    # a forked-over 玩家回应 frame on top must not steal it
                    sc = next((fr for fr in reversed(stack) if fr['branches']), stack[-1])
                    stack.remove(sc)
                    mid = f'merge-{sc["cid"]}'
                    sc['merge_id'] = mid
            merges.append({'merge_id': mid})

    for br in branches:
        c = next((x for x in choices if x['cid'] == br['parent_cid']), None)
        br['merge_id'] = c['merge_id'] if c else None

    return choices, branches, merges


def render_body(doc, branch_targets=None, jump_back=None, clue_board=None):
    """Render one PageDoc sidecar dict to the story-body HTML fragment.

    branch_targets: list (document order) of 重大抉择 groups; each group is a list of
    {'opt', 'code', 'title', 'url', 'cls', 'tag'} targets keyed by the option text the
    target belongs to (built by build_site from the option jump EvIds).
    """
    doc = markup.decode_text(doc)
    beats = reading_beats(doc['beats'])
    choices, branches, merges = _parse_choice_structure(beats)
    choice_iter = iter(choices)
    branch_iter = iter(branches)
    merge_iter = iter(merges)
    condition_ends = [b for b in beats if b['k'] == 'condition_end']
    condition_merges = {b['group']: f'condition-merge-{i}'
                        for i, b in enumerate(condition_ends, 1)}
    active_conditions = []

    out = []
    stats = {'line': 0, 'marker': 0, 'scene': 0, 'choice': 0, 'meta': 0}
    active_branch = None
    # branch_targets is a list of per-major-choice target groups (document order);
    # within a group each target carries the option text it belongs to.
    major_choice_seq = [0]
    clue_name_by_ev = {c['ev']: c['name'] for c in (clue_board or ()) if c.get('ev')}
    pending_evs = []

    def flush_evidence():
        if not pending_evs:
            return
        seen = []
        for ev in pending_evs:
            if ev in clue_name_by_ev and ev not in seen:
                seen.append(ev)
        pending_evs.clear()
        if not seen:
            return
        links = '、'.join(
            '<button type="button" class="ev-got-link" data-ev="%s">%s</button>'
            % (escape(ev), escape(clue_name_by_ev[ev]))
            for ev in seen
        )
        out.append('<p class="ev-got-row"><span class="ev-got-mark" aria-hidden="true">▸</span>获得线索：%s</p>' % links)

    def close_active_branch():
        nonlocal active_branch
        if active_branch:
            out.append(_branch_nav_html(active_branch['choice_id'], active_branch.get('merge_id')))
            active_branch = None

    # ---- H1 ----
    out.append('<h1>%s</h1>' % escape(doc['heading'][2:]))

    # ---- 1. 信息节 ----
    out.append('<h2 data-part="1">%s</h2>' % escape(doc['info_title']))
    for ln in doc['info']:
        m = META.match(ln)
        if m:
            k, v = m.groups()
            # the label's own colon comes from CSS, so drop the one in the text
            out.append('<p class="meta"><b>%s</b>%s</p>' % (escape(k), _inline(v.lstrip('：'))))
            stats['meta'] += 1
        else:
            out.append('<p>%s</p>' % _inline(ln))

    part = 2
    # ---- 2. 官方跳过概要（可缺省）----
    if doc['recap']:
        out.append('<h2 data-part="%d">官方跳过概要</h2>' % part)
        out.append('<blockquote>%s</blockquote>'
                   % ('<p class="recap-text">%s</p>' % ruby_html(doc['recap'])))
        part += 1

    # ---- 正文（backlog 板 / 逸闻笔记手帐页）----
    out.append('<h2 data-part="%d">%s</h2>' % (part, escape(doc['body_title'])))
    part += 1
    if beats and all(b['k'] == 'anecdote' for b in beats):
        tabs = ''.join(
            '<a class="anecdote-tab" href="#note-%s">'
            '<span class="anecdote-tab-dot"></span>'
            '<span class="anecdote-tab-title">%s</span>'
            '</a>' % (b['id'], escape(markup.plain(b['title'])))
            for b in beats
        )
        out.append('<nav class="anecdote-tabs" aria-label="本页笔记快速定位">%s</nav>' % tabs)
        out.append('<div class="anecdote-deck">')
        for b in beats:
            paras = ''.join('<p>%s</p>' % ruby_html(p.strip())
                            for p in markup.text(b['story']).split('\n') if p.strip())
            out.append(
                '<article class="anecdote-book" id="note-%s" data-note-id="%s">'
                '<div class="anecdote-paper">'
                '<span class="anecdote-ribbon" aria-hidden="true"></span>'
                '<header class="anecdote-head">'
                '<h3 class="anecdote-title">%s</h3>'
                '</header>'
                '<div class="anecdote-prose">%s</div>'
                '<footer class="anecdote-foot">'
                '<span class="anecdote-pin" aria-hidden="true">'
                '<svg viewBox="0 0 24 24" width="16" height="16" fill="currentColor">'
                '<path d="M12 2C8.13 2 5 5.13 5 9c0 5.25 7 13 7 13s7-7.75 7-13c0-3.87-3.13-7-7-7zm0 9.5c-1.38 0-2.5-1.12-2.5-2.5s1.12-2.5 2.5-2.5 2.5 1.12 2.5 2.5-1.12 2.5-2.5 2.5z"/>'
                '</svg>'
                '</span>'
                '<span class="anecdote-source"><b>获取条件：</b><span class="anecdote-cond">%s</span></span>'
                '</footer>'
                '</div>'
                '</article>'
                % (b['id'], b['id'], ruby_html(b['title']),
                   paras, ruby_html(b['source']))
            )
        out.append('</div>')
        return '\n'.join(out), stats

    out.append(BACKLOG_OPEN)

    for b in beats:
        k = b['k']
        if k == 'evidence':
            pending_evs.append(b.get('ev') or '')
            continue
        flush_evidence()
        if k == 'talk':
            if b.get('sticker'):
                out.append('<p class="line sticker"><b class="who">%s</b>'
                           '<span class="say">〔发送表情 <code>%s</code>〕</span></p>'
                           % (escape(b['speaker']), escape(markup.plain(b['text']))))
            else:
                tag = '思考' if b['thought'] else ('短信' if b['channel'] == 'msg' else None)
                cls = 'line'
                if b['speaker'] == '旁白':
                    cls += ' narrator'
                if tag:
                    cls += ' thought' if tag == '思考' else (' chat' if tag == '短信' else ' bubble')
                out.append('<p class="%s"><b class="who">%s%s</b><span class="say">「%s」</span></p>'
                           % (cls, escape(b['speaker']),
                              '<i class="tag">%s</i>' % escape(tag) if tag else '',
                              ruby_html(b['text'])))
            stats['line'] += 1
        elif k == 'bubble':
            cls = 'line bubble'
            if b['speaker'] == '旁白':
                cls = 'line narrator bubble'
            out.append('<p class="%s"><b class="who">%s<i class="tag">战斗气泡</i></b>'
                       '<span class="say">「%s」</span></p>'
                       % (cls, escape(b['speaker']), ruby_html(b['text'])))
            stats['line'] += 1
        elif k == 'scene':
            bits = [x for x in (b['place'], b['date'], b['time']) if x]
            out.append('<aside class="scene">%s</aside>' % escape('场景 · ' + ' · '.join(bits)))
            stats['scene'] += 1
        elif k == 'wave':
            out.append('<p class="wave">%s</p>' % escape('战斗阶段 %s' % b['no']))
            stats['marker'] += 1
        elif k == 'condition_branch':
            group = b['group']
            if active_conditions and active_conditions[-1] == group:
                merge_id = condition_merges.get(group)
                if merge_id:
                    out.append(_branch_nav_html(None, merge_id))
            else:
                active_conditions.append(group)
            out.append('<aside class="branch-open condition-branch"><b>历史条件分支</b>%s</aside>'
                       % ''.join('<div>%s</div>' % escape(label) for label in b['labels']))
            stats['marker'] += 1
        elif k == 'condition_end':
            group = b['group']
            # 侧车被手工改坏 / 上游指令交叉嵌套时不崩：补一个兜底锚点、按 group 退栈
            # （不再无条件 pop——交叉嵌套时 pop 会弹错组，见 _dev/AI_HANDOVER_GUIDE.md
            # 「兜底与诊断策略」）。站点侧只告警，不建登记侧车。
            if group not in condition_merges:
                warn('condition_end 的 group %r 没有对应的汇合锚点，使用兜底锚点' % (group,))
                condition_merges[group] = 'condition-merge-%d' % (len(condition_merges) + 1)
            if group not in active_conditions:
                warn('condition_end 的 group %r 没有活跃的条件组（指令交叉嵌套？）' % (group,))
            else:
                active_conditions.remove(group)
            merge_id = condition_merges[group]
            out.append(_branch_nav_html(None, merge_id))
            out.append('<p class="merge" id="%s">▲ 历史条件分支到此汇合</p>' % merge_id)
            stats['marker'] += 1
        elif k == 'branch_open':
            b_obj = next(branch_iter, None)
            if b_obj and b_obj.get('single_parent'):
                # single-option parent: the 若选 line is not a branch header.
                # Drop it (and its 返回抉择/跳到汇合 nav bar) so the dialogue
                # simply continues; the iterator is consumed to keep every
                # later branch aligned. Compromise for the upstream
                # CG_126_03 SetChoiceEnd mix-up, see _dev/AI_HANDOVER_GUIDE.md 3.5.
                continue
            close_active_branch()
            bid_attr = f' id="{b_obj["bid"]}"' if b_obj else ''
            out.append('<p class="branch-open"%s>%s</p>'
                       % (bid_attr, '若选「%s」↓' % ruby_html(b['option'])))
            stats['marker'] += 1
            if b_obj:
                active_branch = {
                    'choice_id': b_obj['choice_id'],
                    'merge_id': b_obj.get('merge_id'),
                }
        elif k == 'merge':
            close_active_branch()
            m_obj = next(merge_iter, None)
            mid_attr = f' id="{m_obj["merge_id"]}"' if m_obj else ''
            if b.get('loop') and m_obj and m_obj.get('parent_cid'):
                parent_href = '#choice-%d' % m_obj['parent_cid']
                out.append('<p class="merge"%s><a href="%s">%s</a></p>'
                           % (mid_attr, parent_href, escape(merge_tag(b))))
            else:
                out.append('<p class="merge"%s>%s</p>' % (mid_attr, escape(merge_tag(b))))
            stats['marker'] += 1
            if b['silent']:
                out.append('<p class="note">%s</p>'
                           % '（其中%s没有专属台词，选中即跳到汇合点）'
                             % '、'.join('「%s」' % ruby_html(s) for s in b['silent']))
        elif k == 'choice':
            tag_content = choice_tag(b)
            is_major = b['kind'] == 'major'
            is_spotlight = is_major and b.get('style') == 'spotlight'
            is_loop = b['kind'] == 'loop'
            c_obj = next(choice_iter, None)
            if is_loop:
                cid_attr = f' id="{c_obj["choice_id"]}"' if c_obj else ''
                c_branches = [br for br in c_obj['branches'] if not br.get('single_parent')] if c_obj else []
                c_merge_id = c_obj.get('merge_id') if c_obj else None
                slips = []
                for pos, (t, _d, _ev) in enumerate(b['options'], 1):
                    target_anchor = f'#{c_merge_id}' if c_merge_id else '#'
                    clean_w = _clean_opt(t)
                    for br in c_branches:
                        clean_b = _clean_opt(br['opt_name'])
                        if clean_w == clean_b or clean_w.startswith(clean_b) or clean_b.startswith(clean_w):
                            target_anchor = f"#{br['bid']}"
                            break
                    slips.append(
                        '<a class="opt-link ev-slip" href="%s" data-pos="%d">'
                        '%s<span class="ev-slip-num">%02d</span>'
                        '<span class="ev-slip-title">%s</span></a>'
                        % (target_anchor, pos, _FLAT_PIN_SVG, pos, ruby_html(t))
                    )
                prompt_html = _highlight_prompt(b['prompt'], b.get('highlights'))
                ribbon = (
                    '<div class="ev-ribbon-wrap"><div class="ev-ribbon"><span>%s</span></div></div>'
                    % prompt_html
                ) if prompt_html else ''
                out.append(
                    '<section class="ev-board"%s aria-label="调查循环">'
                    '<svg class="ev-threads" aria-hidden="true"></svg>'
                    '<div class="ev-slips">%s</div>%s</section>'
                    % (cid_attr, ''.join(slips), ribbon)
                )
                stats['marker'] += 1
                stats['choice'] += 1
                continue
            if b['kind'] == 'generic' and len(b['options']) == 1:
                # 玩家回应：单选项通用回应渲染为聊天气泡（a bare marker has no
                # lead-in; the prompt form carries the fixed first half of the
                # player's reply, kept as a muted line in the bubble）
                lead = b['prompt']
                resp_items = []
                if lead:
                    resp_items.append('<p class="reply-lead">%s</p>' % ruby_html(lead))
                for t, d, ev in b['options']:
                    line_text = '<b>%s</b>%s' % (ruby_html(t), ('：' + ruby_html(d) if d else ''))
                    resp_items.append('<p>%s</p>' % line_text)
                id_attr = ' id="%s"' % c_obj['choice_id'] if c_obj and c_obj.get('choice_id') else ''
                out.append('<div class="player-reply"%s><div class="reply-who">魔王 选择了</div>'
                           '<div class="reply-body">%s</div></div>'
                           % (id_attr, ''.join(resp_items)))
                stats['choice'] += 1
                continue
            if is_spotlight:
                cid_attr = f' id="{c_obj["choice_id"]}"' if c_obj else ''
                out.append('<div class="ev-vs-divider"%s>%s</div>' % (cid_attr, escape(tag_content)))
            else:
                cls = 'choice major-choice' if is_major else 'choice'
                cid_attr = f' id="{c_obj["choice_id"]}"' if c_obj else ''
                out.append('<p class="%s"%s>%s</p>' % (cls, cid_attr, (ruby_html(tag_content) + ('：' + ruby_html(b['prompt']) if b['prompt'] else ''))))
            stats['marker'] += 1
            c_targets = None
            if is_major:
                if branch_targets and major_choice_seq[0] < len(branch_targets):
                    c_targets = branch_targets[major_choice_seq[0]]
                major_choice_seq[0] += 1
            opts = []
            # suppressed branches point at anchors that are never rendered,
            # so the option badges must ignore them (single-option parent)
            c_branches = [br for br in c_obj['branches'] if not br.get('single_parent')] if c_obj else []
            c_merge_id = c_obj.get('merge_id') if c_obj else None

            for opt_i, (t, d, ev) in enumerate(b['options']):
                # badge follows the option by name: several options may share
                # one branch level, so index-based matching cannot be right
                tgt = None
                if c_targets:
                    clean_w = _clean_opt(t)
                    for cand in c_targets:
                        if clean_w == _clean_opt(cand.get('opt') or ''):
                            tgt = cand
                            break
                target_badge = ''
                if tgt and tgt.get('url'):
                    target_badge = ('<a class="opt-target" href="%s" title="前往对应分支关卡">'
                                    '<span>分支走向</span><strong>%s %s →</strong></a>'
                                    % (escape(tgt['url']), escape(tgt['code']), escape(tgt['title'])))

                target_anchor = None
                jump_badge = ''
                if c_branches:
                    matched_b = None
                    clean_w = _clean_opt(t)
                    for br in c_branches:
                        clean_b = _clean_opt(br['opt_name'])
                        if clean_w == clean_b or clean_w.startswith(clean_b) or clean_b.startswith(clean_w):
                            matched_b = br
                            break
                    if matched_b:
                        target_anchor = f"#{matched_b['bid']}"
                        jump_badge = '<span class="opt-jump-badge">跳转分支 ↓</span>'
                    elif c_merge_id:
                        target_anchor = f"#{c_merge_id}"
                        jump_badge = '<span class="opt-jump-badge is-merge">直接汇合 ↓</span>'
                elif c_merge_id:
                    target_anchor = f"#{c_merge_id}"
                    jump_badge = '<span class="opt-jump-badge is-merge">直接汇合 ↓</span>'

                opt_text_html = '<div class="opt-main"><b>%s</b>%s</div>' % (ruby_html(t), ('：' + ruby_html(d) if d else ''))
                if is_spotlight:
                    side_cls = 'is-red' if opt_i == 0 else 'is-blue'
                    halos = ('<span class="ev-vs-halo ev-vs-halo-a" aria-hidden="true"></span>'
                             '<span class="ev-vs-halo ev-vs-halo-b" aria-hidden="true"></span>')
                    if target_anchor:
                        title_tip = '点击直接跳转至剧情汇合处' if 'is-merge' in jump_badge else '点击跳转至分支台词'
                        item_inner = (
                            f'{halos}<a class="opt-link ev-vs-link" href="{target_anchor}" title="{title_tip}">'
                            f'{_VS_TRI_SVG}{opt_text_html}</a>{target_badge}'
                        )
                        opts.append(f'<li class="has-jump ev-vs-card {side_cls}">{item_inner}</li>')
                    else:
                        opts.append(f'<li class="ev-vs-card {side_cls}">{halos}<div class="ev-vs-link">{_VS_TRI_SVG}{opt_text_html}</div>{target_badge}</li>')
                elif target_anchor:
                    title_tip = '点击直接跳转至剧情汇合处' if 'is-merge' in jump_badge else '点击跳转至分支台词'
                    item_inner = (
                        f'<a class="opt-link" href="{target_anchor}" title="{title_tip}">'
                        f'{opt_text_html}{jump_badge}</a>{target_badge}'
                    )
                    opts.append(f'<li class="has-jump">{item_inner}</li>')
                else:
                    opts.append(f'<li>{opt_text_html}{target_badge}</li>')

            opts_cls = 'options major-options ev-vs-options' if is_spotlight else ('options major-options' if is_major else 'options')
            out.append('<ul class="%s">%s</ul>' % (opts_cls, ''.join(opts)))
            stats['choice'] += 1

    # ---- 正文结束：关闭 backlog 板（附录 h2 与 EOF 在 md2html 里输出相同）----
    flush_evidence()
    close_active_branch()
    if jump_back and jump_back.get('url'):
        out.append(
            '<div class="branch-open is-backtrack">自动回溯：返回 '
            '<a href="%s"><b>%s</b> %s</a> 的重大抉择处重新选择</div>'
            % (escape(jump_back['url']), escape(jump_back.get('code') or ''), escape(jump_back.get('title') or ''))
        )
    out.append('</div></div>')

    # ---- 附录（当前唯一使用方：唱片散文）----
    a = doc.get('appendix')
    if a:
        out.append('<h2 data-part="%d">%s</h2>' % (part, escape(a['title'])))
        out.append('<blockquote><p>%s</p></blockquote>' % _inline(a['note'].strip()))
        out.append('<blockquote>%s</blockquote>'
                   % ''.join('<p>%s</p>' % _inline(ln.strip())
                             for ln in a['prose'].split('\n')))

    return '\n'.join(out), stats
