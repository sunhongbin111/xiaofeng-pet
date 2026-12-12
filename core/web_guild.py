# -*- coding: utf-8 -*-
"""狮心会名单 + 开播检测（全在网页版后台跑，不碰你的抖音 App）

数据来源：
  1) 抖音网页搜索「狮心会」的「用户」结果 —— 昵称、粉丝数、头像、是否已关注
  2) live.douyin.com 首页右侧「我的关注」直播列表 —— 谁正在播
"""
import json
import os
import re
import shutil
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))

try:
    from app_paths import data as _data, CHROME_DIR as _CHROME_DIR
except Exception:
    _data = lambda n: os.path.join(ROOT, n)
    _CHROME_DIR = os.path.join(ROOT, 'data', 'chrome_profiles')

DATA = _data('lionheart.json')
# 首次安装/数据为空时的初始名单；升级不会覆盖 data/lionheart.json
SEED = os.path.join(ROOT, 'core', 'anchor_seed.json')

# 后台只有一个 Chrome 页面，所有网页操作必须排队，不然会互相把页面导航走
_WEB = threading.RLock()

CARD_JS = r"""
(function(){
  var out=[];
  var cards=[...document.querySelectorAll('a[href*="/user/"]')];
  cards.forEach(function(a){
    var href=a.href||'';
    var m=href.match(/\/user\/([A-Za-z0-9_\-]+)/);
    if(!m) return;
    var sec=m[1];
    if(sec==='self') return;
    var box=a.closest('li')||a.parentElement;
    var txt=(box?box.innerText:a.innerText||'').replace(/\s+/g,' ').trim();
    var img=box?box.querySelector('img'):null;
    out.push({sec_uid:sec, text:txt, avatar:(img?img.src:'')});
  });
  return JSON.stringify(out);
})()
"""


PID_FILE = _data('.chrome.pid')

# 能跑调试端口的 Chromium 系浏览器。Windows 自带 Edge，别人电脑上没装 Chrome 也能直接用。
BROWSERS = [
    ('Chrome', [
        os.path.expandvars(r'%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe'),
        r'C:\Program Files\Google\Chrome\Application\chrome.exe',
        r'C:\Program Files (x86)\Google\Chrome\Application\chrome.exe',
    ], 'chrome'),
    ('Edge', [
        os.path.expandvars(r'%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe'),
        os.path.expandvars(r'%ProgramFiles%\Microsoft\Edge\Application\msedge.exe'),
        os.path.expandvars(r'%LOCALAPPDATA%\Microsoft\Edge\Application\msedge.exe'),
    ], 'edge'),
]


def _pick_browser():
    """挑一个浏览器：已经登录过（档案目录存在）的优先，其次 Chrome，最后 Windows 自带的 Edge"""
    found = []
    for name, cands, prof in BROWSERS:
        exe = next((p for p in cands if os.path.exists(p)), None)
        if exe:
            pdir = os.path.join(_CHROME_DIR, prof)
            found.append((name, exe, pdir, os.path.isdir(pdir)))
    if not found:
        return None
    for item in found:
        if item[3]:
            return item
    return found[0]



def _hide_chrome_windows():
    """把后台 Chrome 的窗口整个藏起来（任务栏上就不显示了，页面照样在跑）"""
    try:
        pid = int(open(PID_FILE).read().strip())
    except Exception:
        return False
    try:
        import win32con
        import win32gui
        import win32process
    except Exception:
        return False
    hit = 0

    def cb(hwnd, _):
        nonlocal hit
        try:
            _, p = win32process.GetWindowThreadProcessId(hwnd)
            if p == pid and win32gui.IsWindowVisible(hwnd):
                win32gui.ShowWindow(hwnd, win32con.SW_HIDE)
                hit += 1
        except Exception:
            pass
        return True

    try:
        win32gui.EnumWindows(cb, None)
    except Exception:
        pass
    return hit > 0


def _ensure_chrome():
    """后台那个带调试端口的浏览器得活着，被关了就在这里悄悄拉起来（无窗口）"""
    import subprocess
    import urllib.request
    try:
        urllib.request.urlopen('http://127.0.0.1:9333/json/version', timeout=1.5)
        _hide_chrome_windows()
        return True
    except Exception:
        pass
    pick = _pick_browser()
    if not pick:
        return False
    name, exe, profile, _ = pick
    args = [exe, '--remote-debugging-port=9333',
            f'--user-data-dir={profile}',
            '--no-first-run', '--no-default-browser-check',
            '--mute-audio',
            '--autoplay-policy=no-user-gesture-required',
            '--window-position=-3200,-3200',
            '--window-size=1200,860',
            '--disable-backgrounding-occluded-windows',
            '--disable-renderer-backgrounding',
            '--disable-background-timer-throttling',
            '--hide-crash-restore-bubble',
            '--disable-session-crashed-bubble']
    if name == 'Edge':
        # Edge 的首次运行向导、同步提示会弹窗，压掉
        args.append('--disable-features=msEdgeFirstRunExperience,msEdgeSplashScreen,msEdgeSidebarV2')
    args.append('https://www.douyin.com/')
    try:
        proc = subprocess.Popen(args)
        open(PID_FILE, 'w').write(str(proc.pid))
    except Exception:
        return False
    for _ in range(15):
        time.sleep(1.0)
        try:
            urllib.request.urlopen('http://127.0.0.1:9333/json/version', timeout=1.5)
            time.sleep(1.0)
            _hide_chrome_windows()
            return True
        except Exception:
            continue
    return False


def _page():
    _ensure_chrome()
    from web import Page
    return Page('douyin.com', skip_live=True)


def parse_card(text, avatar='', sec_uid=''):
    """从一张用户卡片的文字里拆出昵称、粉丝数、是否已关注"""
    t = (text or '').replace('\u3000', ' ')
    name = re.split(r'\s*(已关注|相互关注|关注|发过相关视频|认证徽章|抖音号)', t)[0].strip()
    name = re.sub(r'\s+', '', name)[:20]
    fans = 0
    m = re.search(r'([\d.]+)\s*(万|w|W)?\s*粉丝', t)
    if m:
        v = float(m.group(1))
        if m.group(2):
            v *= 10000
        fans = int(v)
    follows = bool(re.search(r'已关注|相互关注', t))
    return {'name': name, 'sec_uid': sec_uid, 'avatar': avatar,
            'fans': fans, 'following': follows}


def search_members(keyword='狮心会', pages=2):
    """网页搜索 -> 结构化用户列表"""
    from urllib.parse import quote
    p = _page()
    seen, out = set(), []
    try:
        p.goto(f'https://www.douyin.com/search/{quote(keyword)}?type=user', wait=7)
        for page in range(pages):
            raw = p.js(CARD_JS) or '[]'
            try:
                cards = json.loads(raw)
            except Exception:
                cards = []
            for c in cards:
                if c['sec_uid'] in seen:
                    continue
                seen.add(c['sec_uid'])
                row = parse_card(c.get('text', ''), c.get('avatar', ''), c['sec_uid'])
                if not row['name']:
                    continue
                out.append(row)
            if page < pages - 1:
                p.js("window.scrollBy(0, 2400); 'ok'")
                time.sleep(3.0)
    finally:
        p.close()
    return out


LIVE_JS = r"""
(function(){
  var txt=document.body.innerText||'';
  return txt;
})()
"""


def live_now():
    """live.douyin.com -> 正在直播的关注主播 {名字片段}"""
    with _WEB:
        p = _page()
        try:
            p.goto('https://live.douyin.com/', wait=8)
            # 「我的关注」区是异步渲染的，清过缓存后首屏经常要十几秒才出来
            txt = ''
            deadline = time.time() + 25
            while time.time() < deadline:
                txt = p.js(LIVE_JS) or ''
                if '我的关注' in txt and '直播中' in txt:
                    break
                time.sleep(1.5)
        finally:
            p.close()
    labels = {'直播中', '我的关注', '关注', '推荐', '精选', '直播', '朋友', '全部'}
    lines = [l.strip() for l in txt.split('\n') if l.strip()]
    names = []
    for i, l in enumerate(lines):
        if l != '直播中':
            continue
        # 名字可能在「直播中」上面，也可能在下面，两边都看一眼
        for j in (i + 1, i - 1):
            if 0 <= j < len(lines) and lines[j] not in labels:
                names.append(lines[j])
                break
    return list(dict.fromkeys(names))


def _read_json(path):
    try:
        with open(path, encoding='utf-8') as f:
            d = json.load(f)
        return d if isinstance(d, dict) else None
    except Exception:
        return None


def _has_members(d):
    return bool(d and isinstance(d.get('members'), list) and d.get('members'))


def load():
    """先读本地主播数据库；没有或为空时，用安装包自带快照初始化一次。

    data/lionheart.json 是唯一的主播数据库：成员、粉丝历史、开播状态、签到设置都在里面。
    升级只补文件，不覆盖已有数据。
    """
    d = _read_json(DATA) if os.path.exists(DATA) else None
    if _has_members(d):
        return d
    # 数据文件坏了：先试同目录备份
    if d is None:
        d = _read_json(DATA + '.bak')
        if _has_members(d):
            try:
                save(d)
            except Exception:
                pass
            return d
    # 首次安装 / 空数据库：用随包快照，之后所有刷新都写回 DATA
    seed = _read_json(SEED)
    if _has_members(seed):
        try:
            save(seed)
        except Exception:
            pass
        return seed
    return d or {'members': [], 'notify': [], 'seen_live': {}}


def save(d):
    """原子写，避免刷新到一半断电/被杀进程把主播数据库写坏。"""
    os.makedirs(os.path.dirname(DATA), exist_ok=True)
    tmp = DATA + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    try:
        if os.path.exists(DATA):
            shutil.copyfile(DATA, DATA + '.bak')
    except Exception:
        pass
    os.replace(tmp, DATA)


# ---------------------------------------------------------------- 主页信息
PROFILE_JS = """
(async function(sec){
  var u = 'https://www.douyin.com/aweme/v1/web/user/profile/other/?device_platform=webapp'
        + '&aid=6383&channel=channel_pc_web&sec_user_id=' + sec
        + '&publish_video_strategy_type=2&version_code=170400&version_name=17.4.0'
        + '&cookie_enabled=true&platform=PC&browser_language=zh-CN&browser_platform=Win32'
        + '&browser_name=Chrome&browser_version=120.0.0.0';
  try{
    var r = await fetch(u, {credentials:'include'});
    return await r.text();
  }catch(e){ return 'ERR ' + e; }
})('%s')
"""


def _norm_user(u):
    uid = (u.get('unique_id') or '').strip()
    short = str(u.get('short_id') or '')
    if not uid and short and short != '0':
        uid = short
    av = ((u.get('avatar_thumb') or {}).get('url_list') or [None])[0]
    # 开播中才有 room_data，里面 owner.web_rid 就是 live.douyin.com/<web_rid>
    rid = ''
    try:
        rd = u.get('room_data')
        if isinstance(rd, str):
            rd = json.loads(rd or '{}')
        rid = str(((rd or {}).get('owner') or {}).get('web_rid') or '')
    except Exception:
        rid = ''
    return {
        'name': (u.get('nickname') or '').strip(),
        'uid': uid,
        'fans': int(u.get('follower_count') or 0),
        'avatar': av or '',
        'web_rid': rid,
        'living': bool(u.get('live_status')),
    }


def profiles_fast(sec_uids, progress=None):
    """一次连上网页，挨个 fetch 用户信息（约 0.4 秒/个），比开页面快十几倍"""
    secs = [s for s in sec_uids if s]
    if not secs:
        return {}
    out = {}
    with _WEB:
        p = _page()
        try:
            p.goto('https://www.douyin.com/', wait=4)
            for i, sec in enumerate(secs, 1):
                try:
                    r = p.js(PROFILE_JS % sec, timeout=20)
                    if r and r.startswith('{'):
                        u = (json.loads(r) or {}).get('user') or {}
                        if u:
                            out[sec] = _norm_user(u)
                except Exception:
                    pass
                if progress:
                    try:
                        progress(i, len(secs), out.get(sec, {}).get('name', ''))
                    except Exception:
                        pass
        finally:
            try:
                p.close()
            except Exception:
                pass
    return out


def profile_of(sec_uid, wait=6):
    """打开某人的主页，从接口里拿 昵称 / 抖音号 / 粉丝数 / 头像"""
    if not sec_uid:
        return None
    with _WEB:
        p = _page()
        try:
            p.call('Network.enable')
            p.call('Network.setCacheDisabled', {'cacheDisabled': True})
            p.goto(f'https://www.douyin.com/user/{sec_uid}', wait=3)
            evs = p.collect(wait)
            rid = None
            for e in evs:
                if e.get('method') != 'Network.responseReceived':
                    continue
                if 'user/profile/other' in e['params']['response']['url']:
                    rid = e['params']['requestId']
            if not rid:
                return None
            body = p.body(rid)
            if not body:
                return None
            u = (json.loads(body) or {}).get('user') or {}
            if not u:
                return None
            uid = (u.get('unique_id') or '').strip()
            short = str(u.get('short_id') or '')
            if not uid and short and short != '0':
                uid = short
            av = ((u.get('avatar_thumb') or {}).get('url_list') or [None])[0]
            return {
                'sec_uid': sec_uid,
                'name': (u.get('nickname') or '').strip(),
                'uid': uid,
                'fans': int(u.get('follower_count') or 0),
                'avatar': av or '',
                'following': int(u.get('follower_count') or 0),
            }
        except Exception:
            return None
        finally:
            try:
                p.close()
            except Exception:
                pass


ID_CARD_JS = r"""
(function(){
  var out=[];
  document.querySelectorAll('a[href*="/user/"]').forEach(function(a){
    var m=(a.getAttribute('href')||'').match(/\/user\/([A-Za-z0-9_\-]+)/);
    if(!m || m[1]==='self') return;
    var box=a.closest('li')||a.parentElement;
    var txt=(box?box.innerText:a.innerText||'').replace(/\s+/g,' ').trim();
    var img=box?box.querySelector('img'):null;
    out.push({sec_uid:m[1], text:txt, avatar:(img?img.src:'')});
  });
  return JSON.stringify(out);
})()
"""


SEARCH_USER_JS = """
(async function(){
  var kw = encodeURIComponent(%s);
  var u = 'https://www.douyin.com/aweme/v1/web/discover/search/?device_platform=webapp&aid=6383'
        + '&keyword=' + kw + '&search_source=normal_search&query_correct_type=1&is_filter_search=0'
        + '&offset=%d&count=20&search_channel=aweme_user_web&cookie_enabled=true&platform=PC'
        + '&browser_language=zh-CN&browser_platform=Win32&browser_name=Chrome&browser_version=120.0.0.0';
  try{
    var r = await fetch(u, {credentials:'include'});
    return await r.text();
  }catch(e){ return 'ERR ' + e; }
})()
"""


def search_users_api(keyword, offset=0, page=None):
    """走搜索接口找用户（不渲染页面，快），返回 [{name, uid, short, sec_uid, fans, avatar}]"""
    with _WEB:
        own = page is None
        p = page or _page()
        try:
            if own:
                p.goto('https://www.douyin.com/', wait=4)
            r = p.js(SEARCH_USER_JS % (json.dumps(keyword), offset), timeout=30)
            if not r or not r.startswith('{'):
                return []
            d = json.loads(r)
        except Exception:
            return []
        finally:
            if own:
                try:
                    p.close()
                except Exception:
                    pass
    out = []
    for it in (d.get('user_list') or []):
        u = it.get('user_info') or {}
        sec = u.get('sec_uid') or ''
        if not sec:
            continue
        av = ((u.get('avatar_thumb') or {}).get('url_list') or [None])[0]
        out.append({
            'name': (u.get('nickname') or '').strip(),
            'uid': (u.get('unique_id') or '').strip(),
            'short': str(u.get('short_id') or ''),
            'sec_uid': sec,
            'fans': int(u.get('follower_count') or 0),
            'avatar': av or '',
        })
    return out


def resolve_uid(query):
    """按抖音号 / 短ID / 昵称找人 -> ({name, sec_uid, uid, avatar, fans} | None)"""
    q = (query or '').strip().lstrip('@')
    if not q:
        return None
    rows = search_users_api(q)
    ql = q.lower()
    for key in ('uid', 'short'):
        for r in rows:
            if (r.get(key) or '').lower() == ql:
                return r
    for r in rows:
        if (r.get('name') or '').lower() == ql:
            return r
    # 昵称包含（比如带表情/后缀）
    cands = [r for r in rows if q and q in (r.get('name') or '')]
    if len(cands) == 1:
        return cands[0]
    return None


# ---------------------------------------------------------------- 粉丝历史
def today():
    return time.strftime('%Y-%m-%d')


def note_fans(m, fans=None, exact=True):
    """记一条粉丝数历史（每天一条，覆盖当天）；顺便给出今日/本月变化

    exact=False 表示这个数是「4.2万」这类四舍五入来的，不能拿来算涨跌"""
    if fans is None:
        fans = int(m.get('fans') or 0)
    if not fans:
        return
    hist = m.setdefault('hist', [])
    d = today()
    if hist and hist[-1].get('d') == d:
        hist[-1]['fans'] = int(fans)
        hist[-1]['x'] = 1 if exact else 0
    else:
        hist.append({'d': d, 'fans': int(fans), 'x': 1 if exact else 0})
    del hist[:-90]                       # 只留 90 天
    m['fans'] = int(fans)


def fans_delta(m):
    """(今日变化, 本月对比上月, 隔了几天)

    只有两次都是精确值（接口给的，不是「4.2万」凑出来的）才算涨跌；
    隔了好几天没开机时，变化量是那几天的总和，界面会标上「N天」。"""
    hist = m.get('hist') or []
    day_d, gap = None, None
    if len(hist) >= 2:
        a, b = hist[-2], hist[-1]
        try:
            da = time.mktime(time.strptime(a['d'], '%Y-%m-%d'))
            db = time.mktime(time.strptime(b['d'], '%Y-%m-%d'))
            gap = int(round((db - da) / 86400))
        except Exception:
            gap = None
        if gap and gap >= 1 and a.get('x') and b.get('x'):
            day_d = int(b['fans']) - int(a['fans'])
    # 按月汇总：最后一天的每月值
    per_month = {}
    for h in hist:
        per_month[h['d'][:7]] = h['fans']
    months = sorted(per_month)
    if len(months) >= 2:
        month_d = per_month[months[-1]] - per_month[months[-2]]
    else:
        month_d = None
    return day_d, month_d, gap


def refresh_members(keyword='狮心会'):
    """重新搜一遍，跟已有数据合并（已有的都保留，只增不减）"""
    d = load()
    old = {m.get('sec_uid') or ('name:' + m['name']): m for m in d.get('members', [])}
    rows = search_users_api(keyword)
    merged = []
    seen = set()
    for row in rows:
        if '狮心' not in row['name']:
            continue          # 搜索结果里会混进无关的人
        if row['name'] in ('狮心传媒', '狮心文化'):
            continue
        prev = old.get(row['sec_uid'], {})
        seen.add(row['sec_uid'])
        # 以旧记录为底，只覆盖搜索到的字段；live_min / 观看记录 / 备注等不能丢
        cur = dict(prev)
        cur.update({
            'name': row['name'], 'sec_uid': row['sec_uid'], 'uid': row['uid'],
            'avatar': row['avatar'] or prev.get('avatar', ''),
            'fans': row['fans'] or prev.get('fans', 0),
            'following': prev.get('following', False),
            'manual': prev.get('manual', False),
            'notify': prev.get('notify', False),
            'pin': prev.get('pin', False),
            'hist': prev.get('hist', []),
            'old_names': prev.get('old_names', []),
        })
        merged.append(cur)
    # 已有的全部保留（关注列表扒出来的、手动加的都不能丢）
    for k, m in old.items():
        if m.get('sec_uid') and m['sec_uid'] in seen:
            continue
        if not m.get('sec_uid') and any(x['name'] == m['name'] for x in merged):
            continue
        merged.append(m)
    merged.sort(key=lambda m: -int(m.get('fans') or 0))
    d['members'] = merged
    save(d)
    return merged


if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'search'
    if cmd == 'search':
        rows = search_members()
        print(f'抓到 {len(rows)} 个：')
        for r in sorted(rows, key=lambda x: -x['fans'])[:40]:
            print(f"  {r['fans']:>9}  {r['name']:<16} {'已关注' if r['following'] else ''} {r['sec_uid'][:18]}")
    elif cmd == 'refresh':
        rows = refresh_members()
        print(f'名单已更新，共 {len(rows)} 个（狮心会）')
        for r in rows[:40]:
            print(f"  {r['fans']:>9}  {r['name']}")
    elif cmd == 'live':
        print('正在直播:', live_now())
