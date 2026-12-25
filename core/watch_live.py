# -*- coding: utf-8 -*-
"""直播间签到：在后台悄悄开一个静音的直播页，挂够时间再关掉（不弹窗口、不出声）"""
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
sys.path.insert(0, os.path.join(ROOT, 'core'))

# 每秒把页面里所有音视频压成静音，顺便保证一直在播
MUTE_JS = r"""
(function(){
  function m(){
    document.querySelectorAll('video,audio').forEach(function(v){
      try{ v.muted = true; v.volume = 0; }catch(e){}
    });
  }
  m();
  if(!window.__mx){ window.__mx = setInterval(m, 1000); }
  var v = document.querySelector('video');
  if(!v){ return 'no-video'; }
  if(v.paused){ try{ v.play(); }catch(e){} }
  return v.paused ? 'paused' : 'playing';
})()
"""


# 顺手抢福袋：只认几个明确的小按钮，点过一次就标记，不会乱点
GRAB_JS = r"""
(function(){
  var out = [];
  var want = /^(抢|立即抢|抢福袋|去抢|开抢|参与|参与抽奖|立即参与|领取|点击参与|立即领取)$/;
  var cand = document.querySelectorAll('button,[role="button"],span[class*="lottery"],span[class*="bag"]');
  for (var i = 0; i < cand.length; i++) {
    var n = cand[i];
    var t = (n.textContent || '').replace(/\s+/g, '');
    if (!t || t.length > 8 || !want.test(t)) { continue; }
    var r = n.getBoundingClientRect();
    if (r.width < 8 || r.height < 8 || r.width > 260 || r.height > 90) { continue; }
    if (r.bottom < 0 || r.top > window.innerHeight) { continue; }
    if (n.__grabDone) { continue; }
    n.__grabDone = 1;
    try { n.click(); } catch (e) { continue; }
    out.push(t);
  }
  return out.join('|');
})()
"""


def watch(web_rid, minutes=20, on_tick=None, should_stop=None, log=print,
          grab=True, on_grab=None):
    """挂直播间。返回 (是否挂满, 实际秒数)"""
    import web_guild
    from web import Page, close_tab, new_tab

    url = f'https://live.douyin.com/{web_rid}'
    web_guild._ensure_chrome()
    tab = new_tab(url)
    p = Page(tab=tab)
    total = max(30, int(minutes * 60))
    t0 = time.time()
    state = ''
    last_mute = 0.0
    last_grab = 0.0
    grabbed = 0
    try:
        while True:
            used = time.time() - t0
            if used >= total:
                return True, int(used)
            if should_stop and should_stop():
                return False, int(used)
            now = time.time()
            if now - last_mute >= 12:
                try:
                    state = p.js(MUTE_JS, timeout=10) or ''
                except Exception as e:
                    log(f'[签到] 保活失败 {e}')
                last_mute = now
            if grab and now - last_grab >= 6:
                last_grab = now
                try:
                    hit = p.js(GRAB_JS, timeout=8) or ''
                    if hit:
                        n = len([x for x in hit.split('|') if x])
                        if n:
                            grabbed += n
                            log(f'[签到] 抢到福袋 {n} 次（累计 {grabbed}）')
                            if on_grab:
                                on_grab(n, grabbed)
                except Exception:
                    pass
            if on_tick:
                try:
                    on_tick(int(used), total, state)
                except Exception:
                    pass
            left = total - used
            time.sleep(min(5, max(1, left)))
    finally:
        try:
            p.close()
        except Exception:
            pass
        try:
            close_tab(tab['id'])
            log(f'[签到] 已关闭直播间 {web_rid}')
        except Exception as e:
            log(f'[签到] 关页面失败 {e}')
