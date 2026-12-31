# -*- coding: utf-8 -*-
"""Render PageDoc as readable Markdown with adjacent nonempty text variants."""
from __future__ import annotations
from .markup import markdown as md, alternatives
from .conditions import reading_beats


def variant_lines(text, prefix=''):
    return [prefix + '- %s：「%s」' % (label, value)
            for label, value in alternatives(text)]


def beat_lines(beats):
    """One beat list -> markdown lines. Used by both the main and event writers."""
    lines = []
    for b in reading_beats(beats):
        k = b['k']
        if k == 'talk':
            if b.get('sticker'):
                lines.append("**%s**：〔发送表情 `%s`〕" % (b['speaker'], md(b['text'])))
            else:
                tag = "（思考）" if b['thought'] else ("（短信）" if b['channel'] == 'msg' else "")
                lines.append("**%s**%s：「%s」" % (b['speaker'], tag, md(b['text'])))
            extra = variant_lines(b['text'])
            if extra:
                lines += [''] + extra
        elif k == 'bubble':
            lines.append("**%s**（战斗气泡）：「%s」" % (b['speaker'], md(b['text'])))
            extra = variant_lines(b['text'])
            if extra:
                lines += [''] + extra
        elif k == 'wave':
            lines += ["", "> **[战斗阶段 %s]**" % b['no']]
        elif k == 'scene':
            bits = [x for x in (b['place'], b['date'], b['time']) if x]
            lines += ["", "> **【场景 · %s】**" % " · ".join(bits)]
        elif k == 'condition_branch':
            lines += ['', '> **[历史条件分支]**']
            lines += ['> - %s' % label for label in b['labels']]
        elif k == 'condition_end':
            lines += ['', '> **[▲ 历史条件分支到此汇合]**']
        elif k == 'branch_open':
            lines += ["", "> **[若选「%s」↓]**" % md(b['option'])]
        elif k == 'merge':
            if b.get('loop'):
                mk = "> **[↩ 以上 %d 处调查到此结束，可返回调查板继续查阅]**" % b['count']
            elif b['forks'] > 1:
                mk = "> **[▲ 以上 %d 层嵌套抉择的 %d 条分支台词，到此统一汇合]**" % (b['forks'], b['count'])
            elif b['count'] == 1:
                mk = "> **[▲ 以上台词只出现在所选分支，其余选项直接进入下一段]**"
            else:
                mk = "> **[▲ 以上 %d 条分支互斥，自此汇合]**" % b['count']
            lines += ["", mk]
            if b['silent']:
                lines.append("> *（其中%s没有专属台词，选中即跳到汇合点）*" %
                             "、".join("「%s」" % md(s) for s in b['silent']))
        elif k == 'choice':
            label = {'major': '重大抉择', 'personality': '玩家抉择',
                     'generic': '玩家回应' if len(b['options']) == 1 else '抉择',
                     'phone': '通讯回复抉择',
                     'loop': '调查循环'}[b['kind']]
            prompt = "：%s" % md(b['prompt']) if b['prompt'] else ""
            lines += ["", "> **[%s%s]**" % (label, prompt)]
            lines += variant_lines(b['prompt'], '> ')
            for t, d, _ev in b['options']:
                lines.append('> - **%s**%s' % (md(t), '：%s' % md(d) if d else ''))
                lines += variant_lines(t, '>   ')
                lines += variant_lines(d, '>   ')
        elif k == 'anecdote':
            lines += ["",
                      "### %s" % md(b['title']),
                      "",
                      "> - **笔记 ID**：`%s`　**获取条件**：%s" % (b['id'], md(b['source']))]
            for para in md(b['story']).split("<br>"):
                if para.strip():
                    lines += ["", para.strip()]
        lines.append("")
    return lines


def page_markdown(doc):
    """Render page metadata, recap, dialogue and optional appendix."""
    lines = [doc.heading, "", "## 1. %s" % doc.info_title, *doc.info, ""]
    if doc.recap:
        lines += ["## 2. 官方跳过概要", "",
                  "> " + md(doc.recap).replace("<br>", "\n> "), ""]
    part = 3 if doc.recap else 2
    lines += ["## %d. %s" % (part, doc.body_title), ""]
    lines += beat_lines(doc.beats)
    text = "\n".join(lines).rstrip() + "\n"
    if doc.appendix:
        a = doc.appendix
        text += ("\n\n## %d. %s\n\n> %s\n\n" % (part + 1, a['title'], a['note'])
                 + "\n".join("> " + ln for ln in a['prose'].split("\n")) + "\n")
    return text
