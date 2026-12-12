"""独立开播监控：一分钟采一次，攒出「谁播了多久」的准数据

跟桌宠界面完全分开跑：
· 桌宠开着，它自己查；桌宠关了，这个进程照样每分钟记一笔
· 记录的是「场次」（什么时候开播、什么时候下播），不是简单累加
· 数据写 live_stats.json，心跳写 .monitor.hb（桌宠靠它判断要不要自己查）
"""
import os
import sys
import json
import time
import atexit

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, 'core'), os.path.join(ROOT, 'tools')]

try:
    from app_paths import data as _data, log as _log
except Exception:
    _data = lambda n: os.path.join(ROOT, n)
    _log = lambda n: os.path.join(ROOT, n)

STATS = _data('live_stats.json')
HB = _data('.monitor.hb')
PID = _data('.monitor.pid')
LOG = _log('monitor.log')

SAMPLE_SECONDS = 60
MAX_SESSIONS = 30          # 每个人留最近 30 场


def log(msg):
    try:
        with open(LOG, 'a', encoding='utf-8') as f:
            f.write(time.strftime('[%m-%d %H:%M:%S] ') + msg + '\n')
    except Exception:
        pass


def _load():
    try:
        with open(STATS, encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return {'live': {}, 'days': {}, 'sessions': {}}


def _save(d):
    tmp = STATS + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(d, f, ensure_ascii=False)
    os.replace(tmp, STATS)


def heartbeat():
    try:
        with open(HB, 'w', encoding='utf-8') as f:
            f.write(str(int(time.time())))
    except Exception:
        pass


def record(names, now=None):
    """把这一轮的开播名单并进统计，返回当前在播 {名字: 起始时间}"""
    now = now or time.time()
    # 「我的关注」是区块标题，不是主播
    names = [n for n in (names or []) if n and n.strip() not in ('我的关注', '直播中')]
    d = _load()
    live = d.get('live') or {}
    days = d.get('days') or {}
    sess = d.get('sessions') or {}
    today = time.strftime('%Y-%m-%d', time.localtime(now))
    day = days.setdefault(today, {})

    last = float(d.get('updated') or 0)
    gap = (now - last) / 60.0 if last else 0.0
    if gap > 30:           # 机器睡过/刚启动，这段不算
        gap = 0.0

    cur = set(names)
    # 还在播的：把这段间隔记上
    for n in list(live.keys()):
        if n in cur and gap > 0:
            day[n] = round(float(day.get(n, 0) or 0) + gap, 1)
    # 新开播的：开一场
    for n in cur:
        if n not in live:
            live[n] = now
            lst = sess.setdefault(n, [])
            lst.append({'d': today, 's': int(now), 'e': 0})
            del lst[:-MAX_SESSIONS]
    # 下播的：收尾
    for n in list(live.keys()):
        if n not in cur:
            lst = sess.get(n) or []
            for s in reversed(lst):
                if not s.get('e'):
                    s['e'] = int(now)
                    break
            live.pop(n, None)

    d['live'] = live
    d['days'] = days
    d['sessions'] = sess
    d['updated'] = now
    d['ok_at'] = now
    _save(d)
    return live


def alive():
    """心跳 100 秒内有更新就算活着（采样 60 秒一次，留点余量）"""
    try:
        return time.time() - os.path.getmtime(HB) < 100
    except Exception:
        return False


def _single_instance():
    """用命名互斥量防重复启动：第二个实例拿到 ALREADY_EXISTS 就直接退出"""
    try:
        import ctypes
        h = ctypes.windll.kernel32.CreateMutexW(None, False, 'Global\\XiaoFengLiveMonitor')
        if ctypes.windll.kernel32.GetLastError() == 183:
            return None
        return h
    except Exception:
        return True


def is_running():
    """pid 文件指向的进程是否还活着"""
    try:
        with open(PID) as f:
            pid = int((f.read() or '0').strip())
        if pid <= 0:
            return False
        import ctypes
        h = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
        if not h:
            return False
        code = ctypes.c_ulong()
        ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(code))
        ctypes.windll.kernel32.CloseHandle(h)
        return code.value == 259        # STILL_ACTIVE
    except Exception:
        return False


def _ready_page():
    """确保后台 Chrome 里有一个 douyin 标签页可连（刚开机时经常还没打开）"""
    try:
        from web import Page, new_tab
        try:
            Page('douyin.com', skip_live=True).close()
            return True
        except Exception:
            new_tab('https://www.douyin.com/')
            time.sleep(2)
            Page('douyin.com', skip_live=True).close()
            return True
    except Exception:
        return False


def main():
    mutex = _single_instance()
    if mutex is None:
        log('已经有一个监控在跑，这个退出')
        return
    try:
        with open(PID, 'w') as f:
            f.write(str(os.getpid()))
        atexit.register(lambda: os.path.exists(PID) and os.remove(PID))
    except Exception:
        pass

    log('监控启动')
    while True:
        try:
            import web_guild
            names = None
            for _ in range(3):
                if _ready_page():
                    names = web_guild.live_now()
                    break
                time.sleep(5)
            if names is None:
                log('页面还没准备好，下一轮再试')
            else:
                record(names)
                heartbeat()
        except Exception as e:
            log('采样失败：%s' % e)
        time.sleep(SAMPLE_SECONDS)


if __name__ == '__main__':
    main()
