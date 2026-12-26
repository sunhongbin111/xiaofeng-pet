# -*- coding: utf-8 -*-
"""梦幻西游门派调整 / 法宝灵宝 / 召唤兽改动：官方页面抓取与结构化解析。

来源限定为网易梦幻西游电脑版官网公开页面：
  时间服：2026年10月门派调整
  畅玩服：2026年12月门派调整
页面正文包含「经脉、门派法术及神器、法宝调整」「通用法宝/灵宝」「召唤兽」等章节，
这里统一归一为 4 个类别：门派 / 法宝·灵宝 / 召唤兽 / 其他。
"""
import html as _html
import re

from mhxy_match_api import MatchAPIError, _get_html

BALANCE_SOURCES = {
    'time': {
        'server': 'time',
        'server_name': '时间服',
        'title': '2026年10月门派调整',
        'short': '2026年10月',
        'date': '2026-10-19',
        'url': 'https://xyq.163.com/news/20261012/4999_1316352.html',
        'style': 'time',
    },
    'cw': {
        'server': 'cw',
        'server_name': '畅玩服',
        'title': '2026年12月门派调整',
        'short': '2026年12月',
        'date': '2026-12-18',
        'url': 'https://mhxy.163.com/20261218/43781_1323300.html',
        'style': 'cw',
    },
}

CATEGORIES = ('门派', '法宝·灵宝', '召唤兽', '其他')

_SECT_NAMES = {
    '大唐官府', '化生寺', '女儿村', '方寸山', '神木林', '天机城',
    '天宫', '普陀山', '龙宫', '五庄观', '凌波城', '花果山', '弥勒山',
    '狮驼岭', '魔王寨', '阴曹地府', '盘丝洞', '无底洞', '女魃墓',
    '东海渊', '九黎城',
}

_SPACE_RE = re.compile(r'[ \t\r\f\v]+')
_BLANK_RE = re.compile(r'\n\s*\n+')
_TAG_RE = re.compile(r'<[^>]+>')

_BEFORE_MARKERS = ('【调整前】', '【原效果】', '【原描述】', '原效果：', '原描述：')
_AFTER_MARKERS = ('【调整后】', '【新效果】', '【新描述】', '新效果：', '新描述：')
_MARKER_ORDER = (
    '【调整前】', '【调整后】', '【原效果】', '【新效果】', '【原描述】', '【新描述】',
    '原效果：', '新效果：', '原描述：', '新描述：', '原名称：', '新名称：',
    '【消耗】', '【冷却】',
)
_MARKER_RE = re.compile('(' + '|'.join(re.escape(m) for m in _MARKER_ORDER) + ')')

_META_PREFIXES = (
    '【法宝类型】', '【法宝等级】', '【等级限制】', '【消耗】', '【冷却】',
    '说明：', '注：', '（',
)


def _inline(text):
    text = _html.unescape(_TAG_RE.sub('', str(text or ''))).replace('\xa0', ' ')
    return _SPACE_RE.sub(' ', text).strip()


def _block(fragment):
    """把 HTML 片段转成保留换行的纯文本。"""
    s = re.sub(r'<(script|style)[^>]*>.*?</\1>', '', str(fragment or ''), flags=re.S | re.I)
    s = re.sub(r'<br\s*/?>', '\n', s, flags=re.I)
    s = re.sub(r'</(p|div|li|tr|h[1-6])>', '\n', s, flags=re.I)
    s = re.sub(r'<[^>]+>', '', s)
    s = _html.unescape(s).replace('\xa0', ' ')
    lines = []
    for line in s.splitlines():
        line = _SPACE_RE.sub(' ', line).strip()
        if line:
            lines.append(line)
    return '\n'.join(lines).strip()


def _category_for(title):
    title = str(title or '')
    if any(k in title for k in ('经脉', '门派', '师门')):
        return '门派'
    if any(k in title for k in ('法宝', '灵宝')):
        return '法宝·灵宝'
    if any(k in title for k in ('召唤兽', '灵兽')):
        return '召唤兽'
    if any(k in title for k in (
            '战斗', '药品', '装备', '神变', '七十二变', '战前检查',
            '动画', '指令', '状态')):
        return '其他'
    return ''


def _bold_only_title(p_inner):
    """判断 <p> 是否只有一个加粗标题，例如 <p><strong>超级驱鬼</strong></p>。"""
    probe = re.sub(r'<a[^>]*>.*?</a>', '', p_inner, flags=re.S | re.I)
    probe = re.sub(r'<strong[^>]*>.*?</strong>', '', probe, flags=re.S | re.I)
    if _inline(probe):
        return ''
    m = re.search(r'<strong[^>]*>(.*?)</strong>', p_inner, re.S | re.I)
    if not m:
        return ''
    text = _inline(m.group(1))
    if not text or len(text) > 24 or text.startswith('【') or text.endswith('：') or text.endswith(':'):
        return ''
    return text


def _split_meta(text):
    """把【法宝类型】/【消耗】等辅助信息从正文中拆出，统一放到 extra。"""
    body, extra = [], []
    for line in str(text or '').splitlines():
        line = line.strip()
        if not line:
            continue
        if line in ('说明：', '说明:', '注：', '注:'):
            continue
        if line.startswith(_META_PREFIXES):
            extra.append(line)
        else:
            body.append(line)
    return '\n'.join(body).strip(), '\n'.join(extra).strip()


def _starts_marker(text):
    t = str(text or '').strip()
    return any(t.startswith(m) for m in _MARKER_ORDER)


def _parse_marked_text(text):
    """从含【调整前】/【调整后】/原效果：/新效果：等标记的文本中拆出字段。"""
    text = str(text or '').strip()
    before, after, effect_lines, extras = [], [], [], []
    old_name, new_name = '', ''
    if not text:
        return {'before': '', 'after': '', 'effect': '', 'extra': '', 'old_name': '', 'new_name': ''}
    parts = _MARKER_RE.split(text)
    preamble = parts[0].strip()
    if preamble:
        effect_lines.append(preamble)
    for i in range(1, len(parts) - 1, 2):
        marker = parts[i]
        content = parts[i + 1].strip()
        if not content:
            continue
        if marker == '原名称：':
            old_name = content.splitlines()[0].strip()
            continue
        if marker == '新名称：':
            new_name = content.splitlines()[0].strip()
            continue
        if marker in ('【调整前】', '【原效果】', '【原描述】', '原效果：', '原描述：'):
            body, meta = _split_meta(content)
            if body:
                before.append(body)
            if meta:
                extras.append(meta)
        elif marker in ('【调整后】', '【新效果】', '【新描述】', '新效果：', '新描述：'):
            body, meta = _split_meta(content)
            if body:
                after.append(body)
            if meta:
                extras.append(meta)
        else:  # 【消耗】/【冷却】
            extras.append((marker + content).strip())
    # 没有调整前/调整后标记时，把整段正文视为效果说明
    before_text = '\n'.join(x for x in before if x).strip()
    after_text = '\n'.join(x for x in after if x).strip()
    if before_text or after_text:
        effect_text = ''
    else:
        effect_text = '\n'.join(x for x in effect_lines if x).strip()
    # 说明、括号注释移入 extra
    all_extras = '\n'.join(x for x in extras if x).strip()
    if effect_text:
        effect_body, effect_meta = _split_meta(effect_text)
        effect_text = effect_body
        if effect_meta:
            all_extras = (all_extras + '\n' + effect_meta).strip()
    for key in ('before', 'after'):
        pass
    return {
        'before': before_text, 'after': after_text, 'effect': effect_text,
        'extra': all_extras, 'old_name': old_name, 'new_name': new_name,
    }


def _make_entry(spec, category, section, name, parsed, sect='', school='', extra_meta=''):
    old_name = parsed.get('old_name') or ''
    new_name = parsed.get('new_name') or ''
    if old_name or new_name:
        if old_name and new_name and old_name != new_name:
            name = f'{old_name} → {new_name}'
        elif new_name:
            name = new_name
        elif old_name:
            name = old_name
    extra_parts = [x for x in (parsed.get('extra'), extra_meta) if x]
    entry = {
        'category': category,
        'section': section,
        'sect': sect.strip(),
        'school': school.strip(),
        'name': str(name or '').strip() or '未命名改动',
        'before': parsed.get('before') or '',
        'after': parsed.get('after') or '',
        'effect': parsed.get('effect') or '',
        'extra': '\n'.join(extra_parts).strip(),
        'server': spec['server'],
        'server_name': spec['server_name'],
        'source_title': spec['title'],
        'source_date': spec['date'],
        'source_url': spec['url'],
    }
    return entry


# ------------------------------------------------------------------ 表格解析
def _table_cells(row_html):
    cells = re.findall(r'<t[dh][^>]*>(.*?)</t[dh]>', row_html, flags=re.S | re.I)
    out = []
    for cell in cells:
        text = _block(cell)
        if text:
            out.append(text)
    return out


def _extract_rows(table_html):
    rows = re.findall(r'<tr.*?</tr>', table_html, flags=re.S | re.I)
    return [_table_cells(r) for r in rows if _table_cells(r)]


def _is_continuation(cells):
    if not cells:
        return False
    first = cells[0]
    # 「新名称 / 新效果」行属于上一条，继续追加
    if first.startswith(('新效果', '新名称', '【调整后】', '【新效果】', '【新描述】', '新描述：')):
        return True
    # 「原名称 / 原效果 / 调整前」开头意味着新的一条（畅玩服改名条目就是这种两行一组）
    if first.startswith(('原效果', '原名称', '【调整前】', '【原描述】', '原描述：')):
        return False
    if _starts_marker(first):
        return True
    if len(cells) == 1 and (first.startswith('【') or len(first) > 28 or first.startswith('（')):
        return True
    return False


def _parse_direct_table(rows, header_cells, spec, category, section):
    """表头是「名称 | 效果」「门派 | 名称 | 效果」这类一行一条的表。"""
    entries = []
    three_col = (len(header_cells) >= 3 and '门派' in header_cells[0]
                 and '名称' in header_cells[1])
    for cells in rows:
        if cells == header_cells:
            continue
        if three_col and len(cells) >= 3:
            group, name, body = cells[0], cells[1], '\n'.join(cells[2:])
            sect = group if group in _SECT_NAMES else ''
            school = group if group not in _SECT_NAMES else ''
        elif len(cells) >= 2:
            group, name, body = '', cells[0], '\n'.join(cells[1:])
            sect, school = '', ''
        else:
            continue
        parsed = _parse_marked_text(body)
        if not parsed['before'] and not parsed['after'] and not parsed['effect']:
            parsed['effect'] = body.strip()
        entries.append(_make_entry(
            spec, category, section, name, parsed, sect=sect, school=school))
    return entries


def _parse_grouped_table(rows, spec, category, section, sect='', has_school_col=False):
    """跨行表格：时段表为「流派 | 技能名 | 调整前/调整后」；畅玩服为「技能名 | 原/新效果」。"""
    chunks = []
    cur = None
    header_seen = False
    for cells in rows:
        first = cells[0]
        if first in ('流派', '技能 / 经脉名称', '效果描述', '名称', '效果', '说明', '调整内容'):
            header_seen = True
            continue
        if _is_continuation(cells):
            if cur is not None:
                cur['cells'].extend(cells)
            continue
        cur = {'cells': list(cells)}
        chunks.append(cur)
    entries = []
    last_school = ''
    for ch in chunks:
        cells = list(ch['cells'])
        if has_school_col:
            # 时间服表格有「流派 | 技能名 | 调整前/调整后」三列；
            # 当流派单元格纵向合并时，后续行可能只有「技能名 | 效果」两列，需要沿用上一行的流派。
            marker_at = next((i for i, c in enumerate(cells) if _starts_marker(c)), None)
            if marker_at is not None:
                non_marker = cells[:marker_at]
                if len(non_marker) >= 2:
                    school, name = non_marker[0], non_marker[1]
                    last_school = school
                elif len(non_marker) == 1:
                    name = non_marker[0]
                    school = last_school
                else:
                    name, school = '', last_school
                body_cells = cells[marker_at:]
            elif len(cells) >= 3:
                # 流派 | 技能名 | 纯效果说明（如新增技能、删除技能）
                school, name = cells[0], cells[1]
                last_school = school
                body_cells = cells[2:]
            elif len(cells) == 2:
                # 技能名 | 纯效果说明（流派沿用上一行）
                school = last_school
                name = cells[0]
                body_cells = cells[1:]
            else:
                school = last_school
                name = cells[0] if cells else ''
                body_cells = []
        else:
            if cells and sect and cells[0] == sect:
                cells = cells[1:]
            non_marker = []
            body_idx = len(cells)
            for i, c in enumerate(cells):
                if _starts_marker(c):
                    body_idx = i
                    break
                non_marker.append(c)
            if non_marker:
                name = non_marker[0]
                body_cells = cells[body_idx:]
            else:
                name = ''
                body_cells = cells
            school = ''
        body = '\n'.join(body_cells).strip()
        parsed = _parse_marked_text(body)
        if not parsed['before'] and not parsed['after'] and not parsed['effect'] and body:
            parsed['effect'] = body
        if name == '删除' and parsed.get('effect'):
            first = parsed['effect'].splitlines()[0].strip()
            if first:
                name = '删除 · ' + (first[:14] + '…' if len(first) > 14 else first)
        if not name and not parsed['old_name'] and not parsed['new_name'] and not body:
            continue
        entries.append(_make_entry(
            spec, category, section, name, parsed, sect=sect, school=school))
    return entries


def _parse_table_auto(table_html, spec, category, section, sect='', school_col=False):
    rows = _extract_rows(table_html)
    if not rows:
        return []
    header = rows[0]
    # 直接映射表：表头首格是「名称」或「门派」，第二格是「名称/效果/说明/调整内容」
    if (header[0] in ('名称', '门派') and len(header) >= 2
            and any(k in header[1] for k in ('名称', '效果', '说明', '调整内容'))):
        return _parse_direct_table(rows[1:], header, spec, category, section)
    return _parse_grouped_table(
        rows, spec, category, section, sect=sect, has_school_col=school_col)


# ------------------------------------------------------------------ 章节解析
def _parse_time_sect_section(section_html, spec, section_title):
    """时间服「经脉、门派法术及神器、法宝调整」：每门派一个 <p><strong>门派</strong></p> + 表格。"""
    entries = []
    pat = re.compile(
        r'<p[^>]*>\s*(?:<a[^>]*>\s*</a>\s*)?<strong>\s*([^<]+?)\s*</strong>\s*</p>\s*'
        r'(<table.*?</table>)', re.S | re.I)
    for m in pat.finditer(section_html):
        sect = _inline(m.group(1))
        if sect not in _SECT_NAMES:
            continue
        entries.extend(_parse_table_auto(
            m.group(2), spec, '门派', section_title, sect=sect, school_col=True))
    return entries


def _parse_flat_section(section_html, spec, category, section_title):
    """时间服通用章节：<p><strong>标题</strong></p> + 若干段说明。"""
    body_html = re.sub(r'<table.*?</table>', '', section_html, flags=re.S | re.I)
    ps = re.findall(r'<p[^>]*>.*?</p>', body_html, flags=re.S | re.I)
    raw_entries = []
    cur = None
    for p_html in ps:
        inner = re.sub(r'^<p[^>]*>|</p>$', '', p_html, flags=re.S | re.I)
        title = _bold_only_title(inner)
        if title:
            cur = {'name': title, 'pieces': []}
            raw_entries.append(cur)
        elif cur is not None:
            text = _block(inner)
            if text:
                cur['pieces'].append(text)
    entries = []
    for raw in raw_entries:
        body = '\n'.join(raw['pieces']).strip()
        parsed = _parse_marked_text(body)
        if not parsed['before'] and not parsed['after'] and not parsed['effect'] and body:
            parsed['effect'] = body
        entries.append(_make_entry(spec, category, section_title, raw['name'], parsed))
    return entries


def _parse_cw_sect_section(section_html, spec, section_title):
    """畅玩服「门派调整说明」：每个门派一个 <h3>门派</h3> + 表格。"""
    entries = []
    pat = re.compile(r'<h3[^>]*>(.*?)</h3>\s*(<table.*?</table>)', re.S | re.I)
    for m in pat.finditer(section_html):
        sect = _inline(m.group(1))
        if sect not in _SECT_NAMES:
            continue
        entries.extend(_parse_table_auto(
            m.group(2), spec, '门派', section_title, sect=sect, school_col=False))
    return entries


def _parse_cw_multi_table_section(section_html, spec, category, section_title):
    entries = []
    tables = re.findall(r'<table.*?</table>', section_html, flags=re.S | re.I)
    for ti, table in enumerate(tables):
        sub_section = section_title
        rows = _extract_rows(table)
        if rows and rows[0] and rows[0][0] in ('门派', '名称'):
            if rows[0][0] == '门派':
                sub_section = section_title + ' · 门派灵宝'
            elif '效果' in ' '.join(rows[0]) and '召唤兽' not in section_title and '灵宝' in section_title:
                sub_section = section_title + ' · 通用灵宝'
            elif '说明' in ' '.join(rows[0]) and '召唤兽' in section_title:
                sub_section = section_title + ' · 新增召唤兽'
            elif '效果' in ' '.join(rows[0]) and '召唤兽' in section_title:
                sub_section = section_title + ' · 技能'
            elif '调整内容' in ' '.join(rows[0]):
                sub_section = section_title + ' · 技能'
        entries.extend(_parse_table_auto(
            table, spec, category, sub_section, school_col=False))
    return entries


def parse_balance_html(html, spec):
    """解析官网门派调整页面，返回统一结构的条目列表。"""
    entries = []
    sections = []
    h2s = list(re.finditer(r'<h2[^>]*>(.*?)</h2>', html, flags=re.S | re.I))
    for idx, m in enumerate(h2s):
        title = _inline(m.group(1)).rstrip('：: ')
        if not title:
            continue
        end = h2s[idx + 1].start() if idx + 1 < len(h2s) else len(html)
        sec_html = html[m.end():end]
        category = _category_for(title)
        if not category:
            continue
        if spec['style'] == 'time':
            if category == '门派' and '<table' in sec_html.lower():
                found = _parse_time_sect_section(sec_html, spec, title)
            else:
                found = _parse_flat_section(sec_html, spec, category, title)
        else:
            lower_title = title.lower()
            if category == '门派' and '<table' in sec_html.lower():
                found = _parse_cw_sect_section(sec_html, spec, title)
            elif '<table' in sec_html.lower():
                found = _parse_cw_multi_table_section(sec_html, spec, category, title)
            else:
                found = _parse_flat_section(sec_html, spec, category, title)
        if found:
            entries.extend(found)
            sections.append({'title': title, 'category': category, 'count': len(found)})

    # 过滤完全空条目并排序：门派按官方出现顺序，其余排后
    clean = []
    seen = set()
    for e in entries:
        if not (e['before'] or e['after'] or e['effect']):
            continue
        key = (e['category'], e['sect'], e['school'], e['name'],
               e['before'], e['after'], e['effect'])
        if key in seen:
            continue
        seen.add(key)
        clean.append(e)
    # 类别顺序：门派 → 法宝·灵宝 → 召唤兽 → 其他，类内保持官网原文顺序
    order = {c: i for i, c in enumerate(CATEGORIES)}
    clean.sort(key=lambda e: order.get(e['category'], len(order)))
    for i, e in enumerate(clean):
        e['id'] = f"{spec['server']}-{i}"
    return clean, sections


def fetch_balance(server):
    spec = BALANCE_SOURCES.get(server)
    if not spec:
        raise MatchAPIError('未知服务器类型：' + str(server))
    html = _get_html(spec['url'])
    entries, sections = parse_balance_html(html, spec)
    counts = {c: 0 for c in CATEGORIES}
    for e in entries:
        counts[e['category']] = counts.get(e['category'], 0) + 1
    return {
        'server': spec['server'],
        'server_name': spec['server_name'],
        'title': spec['title'],
        'short': spec['short'],
        'date': spec['date'],
        'url': spec['url'],
        'entries': entries,
        'sections': sections,
        'counts': counts,
        'note': '来源：梦幻西游电脑版官网公开门派调整页 · 以游戏内最终生效为准',
    }