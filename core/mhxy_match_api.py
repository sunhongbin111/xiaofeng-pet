# -*- coding: utf-8 -*-
"""梦幻西游武神坛赛程数据：官方公开接口抓取与解析（时间服 / 畅玩服）。

时间服：xyq-wst.webapp.163.com/tag_data?tag=1&period=届数
  每行形如：[2026-12-20 20:51:55]决赛第4场[曲阜孔庙] vs [钓鱼岛] 战斗结果[曲阜孔庙]胜
畅玩服：interact32-z.webapp.163.com/xyqcwfdatasync/gsync_paged_list/
  taglv1=match_bracket 返回 16 强至封印蚩尤的逐轮对阵和赛果；积分赛官方网页只给积分榜。
"""
import datetime as _dt
from html.parser import HTMLParser
import json
import re
import time
import urllib.parse
import urllib.request

TIMEOUT = 12
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) XiaoFengPet/2.0'

TIME_PERIOD = 'https://xyq-wst.webapp.163.com/tag_period?tag=1'
TIME_MATCH = 'https://xyq-wst.webapp.163.com/tag_data?tag=1&period={period}'
TIME_SCHEDULE = 'https://xyq-wst.webapp.163.com/tag_data?tag=5&period={period}'
CW_LIST = 'https://interact32-z.webapp.163.com/xyqcwfdatasync/gsync_paged_list/'

_LINE_RE = re.compile(
    r'^\[(\d{4}-\d{2}-\d{2}) (\d{2}:\d{2}):\d{2}\]'
    r'(.*?)\[([^\]]*)\] vs \[([^\]]*)\](.*)$')

CW_ROUNDS = {
    1: ('淘汰赛16进8', '10:30'),
    2: ('淘汰赛8进4', '13:30'),
    3: ('半决赛', '16:00'),
    4: ('总决赛', '20:00'),
    5: ('封印蚩尤', '22:10'),
}

# 2026 武神坛明星赛 / 全明星争霸赛官方赛程（专题页公布的时间表；对阵由官方赛前公布）
_STAR_EVENTS = {
    'time_star': {
        'period': 2026,
        'title': '2026 武神坛明星赛（时间服）',
        'note': '时间服明星赛入围赛随机匹配：对阵在每轮开赛前30分钟公布；第四、五轮不公开对阵。',
        'rows': [
            ('2026-12-26', '14:00', '入围赛', 1, '入围赛第一轮', '32强随机匹配', '13:30 公布对阵', '13:30 公布 · 14:00 开赛'),
            ('2026-12-26', '16:00', '入围赛', 2, '入围赛第二轮', '32强随机匹配', '15:30 公布对阵', '15:30 公布 · 16:00 开赛'),
            ('2026-12-26', '18:30', '入围赛', 3, '入围赛第三轮', '32强随机匹配', '17:30 公布对阵', '17:30 公布 · 18:30 开赛'),
            ('2026-12-27', '16:00', '入围赛', 4, '入围赛第四轮', '32强随机匹配', '对阵不公开', '对阵不公开'),
            ('2026-12-27', '18:30', '入围赛', 5, '入围赛第五轮', '32强随机匹配', '对阵不公开', '对阵不公开'),
            ('2027-01-07', '', '循环赛', 1, '循环赛（1月7日）', '循环赛', '对阵以官方为准', '待开赛'),
            ('2027-01-08', '', '循环赛', 2, '循环赛（1月8日）', '循环赛', '对阵以官方为准', '待开赛'),
            ('2027-01-23', '', '线下决赛', 1, '线下决赛第1日', '线下决赛', '对阵以官方为准', '待开赛'),
            ('2027-01-24', '', '线下决赛', 2, '线下决赛第2日', '线下决赛', '对阵以官方为准', '待开赛'),
        ],
    },
    'cw_star': {
        'period': 2026,
        'title': '2026 武神坛全明星争霸赛（畅玩服）',
        'note': '畅玩服全明星赛 16 强入围赛为积分赛制，具体对阵以官方赛前公布为准。',
        'rows': [
            ('2026-12-26', '14:00', '入围赛', 1, '入围赛第一轮', '16强积分赛', '对阵待公布', '待开赛'),
            ('2026-12-26', '16:00', '入围赛', 2, '入围赛第二轮', '16强积分赛', '对阵待公布', '待开赛'),
            ('2026-12-27', '14:00', '入围赛', 3, '入围赛第三轮', '16强积分赛', '对阵待公布', '待开赛'),
            ('2026-12-27', '16:00', '入围赛', 4, '入围赛第四轮', '16强积分赛', '对阵待公布', '待开赛'),
            ('2027-01-09', '', '线下决赛', 1, '线下决赛第1日', '线下决赛', '对阵以官方为准', '待开赛'),
            ('2027-01-10', '', '线下决赛', 2, '线下决赛第2日', '线下决赛', '对阵以官方为准', '待开赛'),
        ],
    },
}


class MatchAPIError(RuntimeError):
    pass


def _get(url, params=None, timeout=TIMEOUT):
    if params:
        url += ('&' if '?' in url else '?') + urllib.parse.urlencode(params)
    headers = {'User-Agent': UA, 'Accept': 'application/json,text/plain,*/*'}
    if 'xyq-wst' in url or 'wst.webapp' in url:
        headers['Referer'] = 'https://xyq.163.com/wst/'
    elif 'xyqcwf' in url:
        headers['Referer'] = 'https://xyq.163.com/my/wst/'
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
        return raw.decode('utf-8', 'ignore')
    except Exception as exc:
        raise MatchAPIError(f'{type(exc).__name__}: {exc}') from exc


def _json(text):
    try:
        return json.loads(text)
    except Exception as exc:
        raise MatchAPIError(f'返回内容不是 JSON：{text[:80]!r}') from exc


_SCHEDULE_HEAD_RE = re.compile(r'^(.+?第\d+场)对战表如下[:：]?$')


def parse_time_schedule(text):
    """解析 tag=5 完整对阵表：返回 [{round_text, stage, round, team1, team2}]。"""
    payload = _json(text)
    raw = payload.get('data') or ''
    if not raw:
        return []
    rows = []
    round_text = ''
    stage = ''
    round_no = 0
    for line in str(raw).splitlines():
        line = line.strip()
        if not line:
            continue
        head = _SCHEDULE_HEAD_RE.match(line)
        if head:
            round_text = head.group(1).strip()
            stage = re.sub(r'第?\d+场$', '', round_text).strip() or round_text
            mround = re.search(r'(\d+)场$', round_text)
            round_no = int(mround.group(1)) if mround else 0
            continue
        if not round_text or ',' not in line:
            continue
        parts = [x.strip() for x in line.split(',', 1)]
        team1, team2 = parts[0], parts[1]
        if not team1 and not team2:
            continue
        rows.append({
            'round_text': round_text,
            'stage': stage,
            'round': round_no,
            'team1': team1,
            'team2': team2,
        })
    return rows


def merge_time_schedule(matches, schedule):
    """把完整对阵表里尚未出现在赛果中的场次补成「待开赛」行。"""
    seen = set()
    for m in matches:
        rt = m.get('round_text') or ''
        t1, t2 = m.get('team1') or '', m.get('team2') or ''
        # 赛果里胜者常排在前面、对阵表可能反着写；轮空场次 team2 为空
        seen.update({(rt, t1, t2), (rt, t2, t1), (rt, t1, ''), (rt, '', t1), (rt, t2, ''), (rt, '', t2)})
    extra = []
    for s in schedule:
        key = (s['round_text'], s['team1'], s['team2'])
        if key in seen:
            continue
        extra.append({
            'date': '',
            'time': '',
            'stage': s['stage'],
            'round': s['round'],
            'round_text': s['round_text'],
            'team1': s['team1'],
            'team2': s['team2'],
            'winner': '',
            'result': '待开赛',
            'finished': False,
            'pending': True,
            'sort': '9999-99-99 99:99 ' + s['round_text'],
        })
    matches.extend(extra)
    return matches


def parse_time_periods(text):
    data = _json(text).get('data') or []
    periods = []
    for item in data:
        try:
            periods.append(int(item))
        except Exception:
            pass
    if not periods:
        raise MatchAPIError('没有取到时间服武神坛届数')
    return sorted(set(periods))


def parse_time_period(text):
    return max(parse_time_periods(text))


def parse_time_matches(text):
    """解析时间服 tag=1 文本，返回按时间升序排列的对阵/赛果。"""
    payload = _json(text)
    raw = payload.get('data') or ''
    rows = []
    for line in str(raw).splitlines():
        line = line.strip()
        if not line:
            continue
        match = _LINE_RE.match(line)
        if not match:
            continue
        day, hhmm, stage_text, team1, team2, tail = match.groups()
        result = ''
        winner = ''
        mres = re.search(r'战斗结果\[([^\]]*)\]([胜负]?)', tail)
        if mres:
            name = mres.group(1).strip()
            flag = mres.group(2)
            result = name + flag
            if flag == '负':
                winner = team2 if name == team1 else team1
            else:
                winner = name
        team1 = team1.strip()
        team2 = team2.strip()
        if not team2 and winner == team1 and team1:
            result = '轮空'
        elif winner:
            result = winner + ' 胜'
        stage_text = stage_text.strip()
        stage = re.sub(r'第?\d+场$', '', stage_text).strip() or stage_text
        round_no = 0
        mround = re.search(r'(\d+)场$', stage_text)
        if mround:
            round_no = int(mround.group(1))
        rows.append({
            'date': day,
            'time': hhmm,
            'stage': stage,
            'round': round_no,
            'round_text': stage_text,
            'team1': team1,
            'team2': team2,
            'winner': winner,
            'result': result or ('已结束' if '战斗结果' in tail else '待定'),
            'finished': bool(winner) or '战斗结果' in tail,
            'sort': day + ' ' + hhmm,
        })
    rows.sort(key=lambda r: (r['sort'], r['stage'], r['round']))
    return rows


def fetch_time_data(period=None):
    """拉取时间服最新一届武神坛的对阵/赛果；若最新届尚无数据则回退到上一届。"""
    if period is None:
        periods = list(reversed(parse_time_periods(_get(TIME_PERIOD))))
    else:
        periods = [int(period)]
    chosen = None
    for p in periods[:6]:
        text = _get(TIME_MATCH.format(period=p))
        matches = parse_time_matches(text)
        try:
            schedule = parse_time_schedule(_get(TIME_SCHEDULE.format(period=p)))
            merge_time_schedule(matches, schedule)
        except Exception:
            pass
        if matches:
            chosen = (p, matches)
            break
    if chosen is None:
        p = periods[0] if periods else 0
        chosen = (p, [])
    p, matches = chosen
    pending = sum(1 for m in matches if m.get('pending'))
    note = '已开赛场次显示赛果；未开赛对阵按官方对阵表列出并标「待开赛」。'
    if pending:
        note = f'含 {pending} 场待开赛对阵（官方已公布、尚未开打）。'
    return {
        'server': 'time',
        'period': p,
        'title': f'第{p}届武神坛之战',
        'matches': matches,
        'note': note,
    }


def _cw_list(**params):
    base = {'taglv0': 'wst', 'game': 'xyqcwf', 'page': 1, 'num': 50}
    base.update(params)
    url = CW_LIST + '?' + urllib.parse.urlencode(base)
    data = _json(_get(url))
    return data


def parse_changwan_bracket(rows):
    """解析畅玩服 match_bracket 行，返回淘汰赛对阵列表。"""
    rows = [r for r in (rows or []) if isinstance(r, dict)]
    by_period = {}
    for row in rows:
        period = str(row.get('taglv2') or '').strip()
        if not period:
            continue
        if str(row.get('taglv3') or 'A') != 'A':
            continue
        try:
            pn = int(period)
        except Exception:
            continue
        by_period.setdefault(pn, []).append(row)
    if not by_period:
        raise MatchAPIError('没有取到畅玩服武神坛对阵')
    period = max(by_period)
    matches = []
    for row in sorted(by_period[period], key=lambda r: int(r.get('taglv4') or 0)):
        data = row.get('data') or {}
        round_no = int(data.get('round') or row.get('taglv4') or 0)
        if not round_no:
            continue
        stage, start_time = CW_ROUNDS.get(round_no, (f'第{round_no}轮', ''))
        day = str(row.get('update_time') or '')[:10]
        for m in (data.get('matches') or []):
            if not isinstance(m, dict):
                continue
            team1 = str(m.get('team1_name') or '').strip()
            team2 = str(m.get('team2_name') or '').strip()
            if not team1 and not team2:
                continue
            draw = ''
            if not team1 or not team2:
                draw = '待定'
            winner = str(m.get('winner') or '').strip()
            winner_host = m.get('winner_host')
            win_name = ''
            if winner and winner == str(m.get('team1') or ''):
                win_name = team1
            elif winner and winner == str(m.get('team2') or ''):
                win_name = team2
            elif winner_host is not None and winner_host == m.get('team1_host'):
                win_name = team1
            elif winner_host is not None and winner_host == m.get('team2_host'):
                win_name = team2
            if round_no == 5 and winner_host == m.get('team2_host') and team2 == '武神坛甲组':
                win_name = '玩家'
            stage_name = stage
            ff = m.get('final_fight')
            if round_no == 4 and ff == 2:
                stage_name = '季军赛'
            elif round_no == 4 and ff == 1:
                stage_name = '总决赛'
            matches.append({
                'date': day,
                'time': start_time,
                'stage': stage_name,
                'round': round_no,
                'round_text': f'{stage_name}第{round_no}轮',
                'team1': team1,
                'team2': team2,
                'winner': win_name,
                'result': (f'{win_name} 胜' if win_name else ('待定' if draw or not data.get('has_result') else '已结束')),
                'finished': bool(win_name) or bool(data.get('has_result')),
                'sort': f'{day} {start_time} {round_no:02d}',
            })
    matches.sort(key=lambda r: (r['date'], r['time'], r['stage'], r['team1'], r['team2']))
    return period, matches


def parse_changwan_ranks(rows, period):
    ranks = []
    for row in rows or []:
        if str(row.get('taglv2') or '') != str(period):
            continue
        for item in ((row.get('data') or {}).get('ranks') or []):
            if not isinstance(item, dict):
                continue
            ranks.append({
                'rank': int(item.get('rank') or 0),
                'server': str(item.get('server') or ''),
                'leader': str(item.get('leader_name') or ''),
                'score': item.get('score', ''),
            })
    ranks.sort(key=lambda r: r['rank'])
    return ranks


def fetch_changwan_data():
    """拉取畅玩服最新一届武神坛淘汰赛对阵和最新积分榜。"""
    payload = _cw_list(taglv1='match_bracket')
    if payload.get('success') is False:
        raise MatchAPIError(str(payload.get('msg') or '畅玩服接口返回失败'))
    all_rows = payload.get('data') or []
    period, matches = parse_changwan_bracket(all_rows)
    try:
        rank_payload = _cw_list(taglv1='score_rank')
        ranks = parse_changwan_ranks(rank_payload.get('data') or [], period)
    except Exception:
        ranks = []
    return {
        'server': 'cw',
        'period': period,
        'title': f'畅玩服第{period}届武神坛之战',
        'matches': matches,
        'ranks': ranks[:8],
        'note': '官方网页公开淘汰赛对阵与赛果；积分赛逐轮对阵以游戏内「精彩赛事」为准。',
    }


def star_data(server):
    """明星赛赛程（来自官方专题页公布的时间表）。"""
    spec = _STAR_EVENTS.get(server)
    if not spec:
        raise MatchAPIError('未知明星赛类型：' + str(server))
    rows = []
    for day, hhmm, stage, rnd, label, team1, team2, result in spec['rows']:
        rows.append({
            'date': day,
            'time': hhmm,
            'stage': stage,
            'round': rnd,
            'round_text': label,
            'team1': team1,
            'team2': team2,
            'winner': '',
            'result': result,
            'finished': False,
            'pending': True,
            'star_schedule': True,
            'sort': f'{day} {hhmm} {rnd:02d}',
        })
    return {
        'server': server,
        'kind': 'star',
        'period': spec['period'],
        'title': spec['title'],
        'matches': rows,
        'note': spec['note'],
    }


def fetch(server):
    if server == 'time':
        return fetch_time_data()
    if server == 'cw':
        return fetch_changwan_data()
    if server in _STAR_EVENTS:
        return star_data(server)
    raise MatchAPIError('未知服务器类型：' + str(server))


def format_day(date_text, with_weekday=True):
    """2026-12-20 -> 12月20日 周日；无日期 -> 日期待定"""
    if not str(date_text or '').strip():
        return '日期待定'
    try:
        d = _dt.date.fromisoformat(str(date_text)[:10])
    except Exception:
        return str(date_text or '日期待定')
    text = f'{d.month}月{d.day}日'
    if with_weekday:
        text += ' ' + '周' + '一二三四五六日'[d.weekday()]
    return text


def filter_matches(matches, day='', keyword=''):
    """按日期（YYYY-MM-DD，空为全部；__pending__ 为日期待定/未开赛）和区服关键词筛选。"""
    out = []
    kw = str(keyword or '').strip().lower()
    for m in matches or []:
        mday = str(m.get('date') or '')[:10]
        if day == '__pending__':
            if mday:
                continue
        elif day and mday != day:
            continue
        if kw:
            hay = ' '.join(str(m.get(k) or '') for k in ('team1', 'team2', 'stage', 'round_text')).lower()
            if kw not in hay:
                continue
        out.append(m)
    return out


# --------------------------------------------------------------------- 更新公告 / 活动专题
# 全部来自梦幻西游电脑版官网公开栏目：
#   时间服：xyq.163.com/news/update/（维护公告）、xyq.163.com/fans/special/（活动专题）
#   畅玩服：mhxy.163.com/news/update/（维护公告）、mhxy.163.com/news/acitivity/（活动专题）
FEEDS = {
    'time_update': {
        'url': 'https://xyq.163.com/news/update/',
        'title': '时间服 · 更新公告', 'short': '时间服', 'channel': 'update',
        'note': '梦幻西游电脑版时间服每周维护公告，官方发布后自动同步。',
    },
    'cw_update': {
        'url': 'https://mhxy.163.com/news/update/',
        'title': '畅玩服 · 更新公告', 'short': '畅玩服', 'channel': 'update',
        'note': '梦幻西游电脑版畅玩服维护公告，官方发布后自动同步。',
    },
    'time_activity': {
        'url': 'https://xyq.163.com/fans/special/',
        'title': '时间服 · 活动专题', 'short': '时间服', 'channel': 'activity',
        'note': '梦幻西游电脑版时间服活动专题，含节日活动、嘉年华、新服与资料片。',
    },
    'cw_activity': {
        'url': 'https://mhxy.163.com/news/acitivity/',
        'title': '畅玩服 · 活动专题', 'short': '畅玩服', 'channel': 'activity',
        'note': '梦幻西游电脑版畅玩服活动专题，含节日活动、新服与资料片。',
    },
}

_TAG_RE = re.compile(r'<[^>]+>')
_WS_RE = re.compile(r'\s+')


def _clean_text(value):
    text = _TAG_RE.sub(' ', str(value or ''))
    text = (text.replace('&nbsp;', ' ').replace('&amp;', '&').replace('&lt;', '<')
            .replace('&gt;', '>').replace('&quot;', '"'))
    return _WS_RE.sub(' ', text).strip()


def _decode_html(raw, url):
    """按页面声明的 charset 解码（官网新闻页是 GBK，活动专题页是 UTF-8）。"""
    head = raw[:1500].decode('ascii', 'ignore').lower()
    m = re.search(r'charset\s*=\s*["\']?\s*([a-z0-9_-]+)', head)
    enc = (m.group(1) if m else '').strip()
    if enc in ('gb2312', 'gbk', 'gb18030'):
        enc = 'gb18030'
    if enc not in ('utf-8', 'gb18030'):
        enc = 'utf-8' if 'mhxy.163.com' in url else 'gb18030'
    text = raw.decode(enc, 'ignore')
    if enc != 'utf-8' and '\ufffd' in text and 'mhxy.163.com' not in url:
        alt = raw.decode('utf-8', 'ignore')
        if '\ufffd' not in alt:
            return alt
    return text


def _get_html(url, timeout=TIMEOUT):
    req = urllib.request.Request(url, headers={
        'User-Agent': UA,
        'Accept': 'text/html,application/xhtml+xml,*/*',
        'Accept-Language': 'zh-CN,zh;q=0.9',
    })
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
        return _decode_html(raw, url)
    except Exception as exc:
        raise MatchAPIError(f'{type(exc).__name__}: {exc}') from exc


def _abs_url(href, base):
    href = str(href or '').strip()
    if not href:
        return ''
    if href.startswith('//'):
        return 'https:' + href
    return urllib.parse.urljoin(base, href)


def _infer_date(mmdd, today=None):
    """官方列表只给 MM/DD；按当前日期推断年份（跨年时回退到去年）。"""
    today = today or _dt.date.today()
    try:
        month, day = [int(x) for x in str(mmdd).split('/', 1)]
        cand = _dt.date(today.year, month, day)
    except Exception:
        return ''
    if cand > today + _dt.timedelta(days=7):
        try:
            cand = cand.replace(year=today.year - 1)
        except ValueError:
            pass
    return cand.isoformat()


def _parse_legacy_feed(html, base_url, feed_key):
    items = []
    for block in re.findall(r'<li\s+class="list">(.*?)</li>', html, re.S | re.I):
        m = re.search(r'<a\b[^>]*href="([^"]+)"[^>]*title="([^"]+)"', block, re.S | re.I)
        if m:
            href, title = m.group(1), m.group(2)
        else:
            m = re.search(r'<a\b[^>]*title="([^"]+)"[^>]*href="([^"]+)"', block, re.S | re.I)
            if not m:
                continue
            title, href = m.group(1), m.group(2)
        title = _clean_text(title)
        if feed_key == 'time_activity' and '[畅玩服]' in title:
            continue
        tm = re.search(r'<span\s+class="time">\s*([0-9]{1,2}/[0-9]{1,2})', block, re.S | re.I)
        date = _infer_date(tm.group(1)) if tm else ''
        dm = re.search(r'<div\s+class="desc">(.*?)</div>', block, re.S | re.I)
        desc = _clean_text(dm.group(1)) if dm else ''
        im = re.search(r'<img\b[^>]*src="([^"]+)"', block, re.S | re.I)
        cm = re.search(r'<span\s+class="sChannel">(.*?)</span>', block, re.S | re.I)
        items.append({
            'title': title, 'url': _abs_url(href, base_url), 'date': date,
            'date_text': (date[5:].replace('-', '/') if date else (tm.group(1) if tm else '')),
            'desc': desc, 'image': _abs_url(im.group(1), base_url) if im else '',
            'channel': _clean_text(cm.group(1)) if cm else '',
        })
    return items


def _parse_cw_feed(html, base_url, feed_key):
    items = []
    for block in re.findall(r'<a\b[^>]*class="newitem"[^>]*>.*?</a>', html, re.S | re.I):
        hm = re.search(r'<a\b[^>]*href="([^"]+)"', block, re.S | re.I)
        tm = re.search(r'<div\s+class="tit">(.*?)<span>(.*?)</span>\s*</div>', block, re.S | re.I)
        if not hm or not tm:
            continue
        title = _clean_text(tm.group(1))
        date_text = _clean_text(tm.group(2))
        date = date_text if re.match(r'^\d{4}-\d{2}-\d{2}$', date_text) else _infer_date(date_text.replace('-', '/'))
        dm = re.search(r'<div\s+class="desc">(.*?)</div>', block, re.S | re.I)
        im = re.search(r'<img\b[^>]*src="([^"]+)"', block, re.S | re.I)
        cm = re.search(r'<div\s+class="icon">(.*?)</div>', block, re.S | re.I)
        items.append({
            'title': title, 'url': _abs_url(hm.group(1), base_url), 'date': date,
            'date_text': date_text, 'desc': _clean_text(dm.group(1)) if dm else '',
            'image': _abs_url(im.group(1), base_url) if im else '',
            'channel': _clean_text(cm.group(1)) if cm else '',
        })
    return items


def parse_feed_list(html, feed_key, today=None):
    spec = FEEDS.get(feed_key)
    if not spec:
        raise MatchAPIError('未知栏目：' + str(feed_key))
    html = str(html or '')
    if feed_key in ('cw_update', 'cw_activity'):
        items = _parse_cw_feed(html, 'https://mhxy.163.com', feed_key)
    else:
        items = _parse_legacy_feed(html, 'https://xyq.163.com', feed_key)
        if today:
            for it in items:
                if it.get('date_text'):
                    it['date'] = _infer_date(it['date_text'], today) or it.get('date', '')
    seen = set()
    clean = []
    for it in items:
        if not it.get('title') or not it.get('url') or it['url'] in seen:
            continue
        seen.add(it['url'])
        clean.append(it)
    clean.sort(key=lambda x: x.get('date') or '', reverse=True)
    return clean[:30]


def fetch_feed(feed_key):
    spec = FEEDS.get(feed_key)
    if not spec:
        raise MatchAPIError('未知栏目：' + str(feed_key))
    items = parse_feed_list(_get_html(spec['url']), feed_key)
    return {
        'kind': 'feed', 'feed': feed_key, 'channel': spec['channel'],
        'title': spec['title'], 'items': items, 'note': spec['note'],
        'source_url': spec['url'],
    }


class _ArticleHTMLParser(HTMLParser):
    BLOCK_TAGS = {'p', 'div', 'li', 'h1', 'h2', 'h3', 'h4', 'tr', 'section', 'article'}
    SKIP_TAGS = {'script', 'style', 'noscript', 'iframe', 'svg'}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocks = []
        self._buf = []
        self._skip = 0
        self._cur_tag = 'p'

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag in self.SKIP_TAGS:
            self._skip += 1
            return
        if self._skip:
            return
        if tag in self.BLOCK_TAGS:
            self._flush()
            self._cur_tag = tag if tag in ('h1', 'h2', 'h3', 'h4', 'li') else 'p'
        elif tag == 'br':
            self._flush()

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in self.SKIP_TAGS:
            if self._skip:
                self._skip -= 1
            return
        if self._skip:
            return
        if tag in self.BLOCK_TAGS:
            self._flush()

    def handle_data(self, data):
        if self._skip:
            return
        self._buf.append(data)

    def _flush(self):
        text = ''.join(self._buf).replace('\xa0', ' ')
        self._buf = []
        text = _WS_RE.sub(' ', text).strip()
        if not text:
            return
        if text in ('字号：', '减小字体', '增大字体', '领取回流礼包', '活动订阅', '原文地址：', '导读：'):
            return
        tag = self._cur_tag or 'p'
        self.blocks.append({'type': tag, 'text': text})

    def close(self):
        super().close()
        self._flush()


def _extract_div_by_class(html, class_name):
    m = re.search(r'<div\b[^>]*class="[^"]*\b' + re.escape(class_name) + r'\b[^"]*"[^>]*>', html, re.I)
    if not m:
        return ''
    start = m.end() - 1
    tag_re = re.compile(r'<(/?)div\b[^>]*>', re.I)
    depth = 0
    for tm in tag_re.finditer(html, start):
        if tm.group(1):
            depth -= 1
            if depth == 0:
                return html[m.end():tm.start()]
        else:
            depth += 1
    return html[m.end():]


def parse_article(html, url='', fallback_title='', fallback_desc=''):
    title = ''
    tm = re.search(r'<h1\b[^>]*class="[^"]*artTitle[^"]*"[^>]*>(.*?)</h1>', html, re.S | re.I)
    if tm:
        title = _clean_text(tm.group(1))
    if not title:
        tm = re.search(r'<span\b[^>]*class="[^"]*artTitleText[^"]*"[^>]*>(.*?)</span>', html, re.S | re.I)
        if tm:
            title = _clean_text(tm.group(1))
    if not title:
        tm = re.search(r'<title>(.*?)</title>', html, re.S | re.I)
        if tm:
            title = _clean_text(tm.group(1)).split(' _ ')[0].split(' - ')[0]
    title = title or fallback_title or '官方公告'
    dm = re.search(r'时间[:：]\s*(\d{4}-\d{2}-\d{2})', html)
    date = dm.group(1) if dm else ''
    body_html = _extract_div_by_class(html, 'artText')
    parser = _ArticleHTMLParser()
    blocks = []
    if body_html:
        parser.feed(body_html)
        parser.close()
        blocks = parser.blocks[:220]
    if not blocks and fallback_desc:
        blocks = [{'type': 'p', 'text': fallback_desc}]
    return {
        'kind': 'article', 'url': url, 'title': title, 'date': date,
        'blocks': blocks, 'plain': '\n'.join(b['text'] for b in blocks)[:12000],
        'has_body': bool(blocks) and bool(body_html),
    }


def fetch_article(url, fallback_title='', fallback_desc=''):
    url = _abs_url(url, 'https://xyq.163.com')
    if not url:
        raise MatchAPIError('缺少文章链接')
    data = parse_article(_get_html(url), url, fallback_title, fallback_desc)
    data['source'] = url
    return data