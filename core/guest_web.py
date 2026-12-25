# -*- coding: utf-8 -*-
"""游客浏览器：不登录抖音，也能查到谁在开播

为什么单独搞一个
    用登录过的浏览器访问抖音，网页版会占用「PC 端」登录名额，
    手机/平板那边就提示「账号在别处登录」，人正在刷抖音就被顶掉。
    实测游客态（不登录、只有 ttwid 这类匿名 cookie）照样能调
    用户主页接口拿到 live_status，那就没必要用你的账号。

怎么判
    https://www.douyin.com/aweme/v1/web/user/profile/other/ 的
    user.live_status：1 在播，0 没播。服务端字段，不是页面角标。
    124 人分 6 并发，一轮 25 秒左右。

单独一个 profile、单独一个调试端口，和主浏览器（9333）互不打扰。
"""
import json
import os
import subprocess
import threading
import time
import urllib.request

from app_paths import ROOT
PORT = 9445
PROFILE = os.path.join(ROOT, 'data', 'guest_profile')
PID_FILE = os.path.join(ROOT, 'data', '.guest.pid')

_LOCK = threading.RLock()

EDGE_CANDIDATES = [
    os.path.expandvars(r'%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe'),
    os.path.expandvars(r'%ProgramFiles%\Microsoft\Edge\Application\msedge.exe'),
    os.path.expandvars(r'%LOCALAPPDATA%\Microsoft\Edge\Application\msedge.exe'),
    os.path.expandvars(r'%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe'),
    r'C:\Program Files\Google\Chrome\Application\chrome.exe',
    r'C:\Program Files (x86)\Google\Chrome\Application\chrome.exe',
]

# 批量查在播：并发 6、批间歇 250ms，一口气全开会触发风控
LIVE_STATUS_JS = r"""
(async function(secs){
  var out = [], sleep = function(ms){ return new Promise(function(r){ setTimeout(r, ms); }); };
  var one = async function(s){
    try{
      var u = 'https://www.douyin.com/aweme/v1/web/user/profile/other/?device_platform=webapp'
            + '&aid=6383&channel=channel_pc_web&sec_user_id=' + s
            + '&publish_video_strategy_type=2&version_code=170400&version_name=17.4.0'
            + '&cookie_enabled=true&platform=PC&browser_language=zh-CN'
            + '&browser_platform=Win32&browser_name=Chrome&browser_version=120.0.0.0';
      var r = await fetch(u, {credentials:'include'});
      var t = await r.text();
      var d; try { d = JSON.parse(t); } catch(e){ return {sec:s, bad:1, len:t.length}; }
      var x = d.user || {};
      if(!x.nickname) return {sec:s, bad:1, len:t.length};
      return {sec:s, live: x.live_status === 1 ? 1 : 0, name: x.nickname,
              room: x.room_id_str || ''};
    }catch(e){ return {sec:s, bad:1, err:String(e)}; }
  };
  for (var i = 0; i < secs.length; i += 6){
    var part = await Promise.all(secs.slice(i, i + 6).map(one));
    out = out.concat(part);
    await sleep(250);
  }
  return JSON.stringify(out);
})
"""


def _endpoint_ready():
    try:
        urllib.request.urlopen('http://127.0.0.1:%d/json/version' % PORT, timeout=1.5)
        return True
    except Exception:
        return False


def _exe():
    for p in EDGE_CANDIDATES:
        if p and os.path.exists(p):
            return p
    return ''


def ensure():
    """游客浏览器活着就复用，没活就悄悄拉起来（无窗口）"""
    if _endpoint_ready():
        return True
    exe = _exe()
    if not exe:
        return False
    os.makedirs(PROFILE, exist_ok=True)
    args = [exe,
            '--headless=new',
            '--remote-debugging-port=%d' % PORT,
            '--user-data-dir=' + PROFILE,
            '--no-first-run', '--no-default-browser-check',
            '--mute-audio', '--disable-gpu', '--disable-dev-shm-usage',
            '--window-size=1280,900',
            '--disable-features=msEdgeFirstRunExperience,msEdgeSplashScreen,msEdgeSidebarV2',
            'https://live.douyin.com/']
    try:
        proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            open(PID_FILE, 'w').write(str(proc.pid))
        except Exception:
            pass
    except Exception:
        return False
    for _ in range(25):
        if _endpoint_ready():
            time.sleep(1.0)
            return True
        time.sleep(0.8)
    return False


def _page():
    from web import Page
    return Page('douyin.com', port=PORT)


def _parse(raw, total):
    if not raw or not str(raw).startswith('['):
        return {}, False, 0
    try:
        rows = json.loads(raw) or []
    except Exception:
        return {}, False, 0
    out, good = {}, 0
    for it in rows:
        if it.get('bad'):
            continue
        good += 1
        out[it.get('sec')] = {'live': bool(it.get('live')),
                              'name': (it.get('name') or '').strip(),
                              'room': (it.get('room') or '').strip()}
    ok = good >= max(1, int(total * 0.7))
    return out, ok, good


def fetch_profiles(sec_uids, timeout=180):
    """按 sec_uid 批量查在播状态

    返回 (map, ok)：map = {sec: {'live':bool,'name':str,'room':str}}
    ok=False 表示成功率太低（被风控 / 页面没起来），调用方整轮跳过
    """
    secs = [s for s in dict.fromkeys(sec_uids) if s]
    if not secs:
        return {}, True
    with _LOCK:
        if not ensure():
            return {}, False
        p = _page()
        try:
            url = ''
            try:
                url = p.js('location.href') or ''
            except Exception:
                url = ''
            if 'www.douyin.com' not in url:
                # 先去直播页待一下：全新档案直接开 www.douyin.com，
                # 匿名身份还没跑出来，接口会返回空 body（实测 len=0）。
                # 走过一次直播页之后再调就正常了。
                try:
                    p.goto('https://live.douyin.com/', wait=3)
                except Exception:
                    pass
                p.goto('https://www.douyin.com/', wait=4)
            expr = '(%s)(%s)' % (LIVE_STATUS_JS, json.dumps(secs))
            raw = p.js(expr, timeout=timeout)
            out, ok, good = _parse(raw, len(secs))
            if good == 0:
                # 还是全空，再热一次（页面可能被风控挂住了）
                try:
                    p.goto('https://live.douyin.com/', wait=6)
                    p.goto('https://www.douyin.com/', wait=5)
                    raw = p.js(expr, timeout=timeout)
                    out, ok, good = _parse(raw, len(secs))
                except Exception:
                    pass
        finally:
            p.close()
    if ok:
        _BAD[0] = 0
    elif good == 0:
        _BAD[0] += 1
        if _BAD[0] >= 3:
            _reset_profile()
    return out, ok


LIVE_LINK_JS = r"""
(function(){
  var as = [].slice.call(document.querySelectorAll('a[href*="live.douyin.com/"]'));
  for (var i = 0; i < as.length; i++){
    var m = (as[i].href || '').match(/live\.douyin\.com\/(\d{5,})/);
    if (m) return m[1];
  }
  return '';
})()
"""


def find_live_rid(sec_uid):
    """在用户主页上找直播间号（没在播就返回空）

    游客态访问主页就能看到「直播中」入口，不用登录，也就不会顶号。
    """
    sec = (sec_uid or '').strip()
    if not sec:
        return ''
    with _LOCK:
        if not ensure():
            return ''
        p = _page()
        try:
            p.goto('https://www.douyin.com/user/%s' % sec, wait=7)
            return (p.js(LIVE_LINK_JS) or '').strip()
        except Exception:
            return ''
        finally:
            p.close()


_BAD = [0]     # 连续几轮一条都没拿到


def _reset_profile():
    """档案被抖音拉黑（接口返回 444）时，换一张干净档案就恢复了。
    实测这不是封 IP，首页照样 200，只是这套匿名指纹被标记。"""
    close()
    time.sleep(1.5)
    try:
        import shutil
        shutil.rmtree(PROFILE, ignore_errors=True)
    except Exception:
        pass
    _BAD[0] = 0


def close():
    try:
        pid = int(open(PID_FILE).read().strip())
        subprocess.run(['taskkill', '/PID', str(pid), '/F'],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        pass
