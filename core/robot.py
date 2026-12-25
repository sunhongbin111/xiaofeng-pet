# -*- coding: utf-8 -*-
"""抖音业务动作层（应用宝 Androws 容器内的安卓版抖音）

全部动作走"后台截图 + PostMessage 点击"，不移动真实鼠标、不抢窗口焦点。
"""
import os, time, json, ctypes, re, threading
if os.environ.get('DOUYINPET_DEVICE', '').lower() == 'adb':
    import adbdev as dywin          # 真机：ADB 截图 + 模拟点击
else:
    import dywin                    # 默认：应用宝容器窗口
import ocr_ui

user32 = ctypes.windll.user32

# 全局急停：你喊「停止」时把它按下去，所有长循环（等页面、重开抖音、翻列表）
# 都会在下一拍看到就撤，不然点了停止还要等它把整套动作做完
_CANCEL = threading.Event()


def cancel():
    _CANCEL.set()


def uncancel():
    _CANCEL.clear()


def cancelled():
    return _CANCEL.is_set()


def _nap(seconds):
    """可打断的等待：被取消就立刻返回 False"""
    end = time.time() + seconds
    while time.time() < end:
        if _CANCEL.is_set():
            return False
        time.sleep(min(0.25, max(0.05, end - time.time())))
    return True

# ---- 基于 775x1332 窗口标定的关键位置 ----
NAV_HOME = (60, 1277)
NAV_ME = (657, 1277)
TAB_LIVE = (220, 78)         # 顶部频道栏里的「直播」（原来的 255 落在「团购」上，一点就跑偏）
ENTRY_WALLET = (504, 715)
WALLET_FANSCLUB = (462, 955)
SUB_FOLLOW = (218, 468)      # 直播频道 -> 关注 子标签
ANCHOR_ROW_Y = 397           # 顶部"关注的主播"卡片行

BACK_KEY = 0x1B
BACK_POINTS = ((30, 66), (45, 52), (26, 48))   # 各页面的左上角返回箭头位置不一样，轮着试

# 抖音（安卓版）的正确重启方式：走应用宝启动器指定包名，
# 直接 Start-Process Androws.exe 会起出白屏空壳
LAUNCHER = r'E:\腾讯应用宝\Androws\Application\AndrowsLauncher.exe'
LAUNCH_ARGS = ['--from', '2', '--launch-pkg-name', 'com.ss.android.ugc.aweme',
               '--launch-proc-name', 'Androws.exe']

# 各种挡路弹窗的关掉按钮文案（按优先级）
POPUP_OK = ('以后再说', '稍后再说', '暂不更新', '跳过', '我知道了', '知道了', '取消')


def key_back(hwnd, wait=1.2):
    try:
        dywin.back(hwnd)
    except AttributeError:
        user32.PostMessageW(hwnd, 0x0100, BACK_KEY, 0x00010001)
        user32.PostMessageW(hwnd, 0x0101, BACK_KEY, 0xC0010001)
    time.sleep(wait)


# ---------------------------------------------------------------- 启动/导航
def find_store_window(log=None, allow_iconic=False):
    """找应用宝主窗口。
    注意：应用宝关到后台托盘时 IsWindowVisible 是 0，窗口也可能被用户调小，
    所以这里这里只排除最小化、放宽尺寸，并按标题认，别死抠"必须可见且宽于 800"。
    allow_iconic=True 时连"收在任务栏的最小化窗口"也认（用户主动喊任务时用，
    程序会把它挪到屏幕外再操作，不会跳到用户脸上）。"""
    import win32gui, win32process
    pids = dywin._pids('Androws.exe') | dywin._pids('AndrowsStore.exe')
    res = []
    seen = []

    def cb(hwnd, _):
        try:
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            if pids and pid not in pids:
                return
            title = win32gui.GetWindowText(hwnd)
            cls = win32gui.GetClassName(hwnd)
            r = win32gui.GetWindowRect(hwnd)
            iconic = bool(win32gui.IsIconic(hwnd))
            seen.append((pid, cls, title[:20], iconic, r[2] - r[0], r[3] - r[1]))
            if iconic and not allow_iconic:
                return
            if not any(k in title for k in ('应用宝', 'Androws')):
                return
            if cls != 'Qt5152QWindowIcon':
                return
            if not iconic and (r[2] - r[0] < 400 or r[3] - r[1] < 300):
                return
            res.append((hwnd, title, r, iconic))
        except Exception:
            pass
    win32gui.EnumWindows(cb, None)
    if log and not res:
        log(f'[!] 没认到应用宝主窗口，pids={sorted(pids)} 相关窗口={seen[:4]}')
    if not res:
        return None
    # 优先选已经展开的，其次才是最小化的
    res.sort(key=lambda x: (x[3], 0 if win32gui.IsWindowVisible(x[0]) else 1))
    return res[0]


def _find_douyin_icon(img):
    """在应用宝首页找"抖音"图标。
    左侧快捷启动栏的字又小又浅，整图 OCR 常常认不出来，所以认不到就把
    左边那一条放大 3 倍再认一次。返回 (x, y) 或 None。"""
    try:
        scr = ocr_ui.read(img)
        hits = [h for h in scr.find('抖音') if h[0] < img.size[0] * 0.6]
        if hits:
            return hits[0][0], hits[0][1]
    except Exception:
        pass
    try:
        from PIL import Image, ImageEnhance
        # 只裁"快捷启动"那一小条再放大：整条左栏一起放大会被 OCR 缩回去，反而认不出
        y0 = int(img.size[1] * 0.56)
        y1 = int(img.size[1] * 0.88)
        crop = img.crop((0, y0, min(240, img.size[0]), y1))
        scale = 3
        big = crop.resize((crop.width * scale, crop.height * scale), Image.LANCZOS)
        big = ImageEnhance.Contrast(big).enhance(1.8)
        scr2 = ocr_ui.read(big)
        hits2 = scr2.find('抖音', min_score=0.3)
        if hits2:
            hits2.sort(key=lambda h: h[1])
            x, y, _ = hits2[0]
            return float(x) / scale, float(y) / scale + y0
    except Exception as e:
        import traceback
        traceback.print_exc()
    return None


def ensure_app(log=print):
    """确保抖音可用：真机模式直接拉前台，应用宝模式找窗口、没有就点开"""
    if getattr(dywin, 'IS_ADB', False):
        return dywin.ensure_app_ready(log=log)
    w = dywin.find_douyin_window()
    if w:
        return w[0]
    store = find_store_window(log, allow_iconic=True)
    if not store:
        log('[!] 未找到腾讯应用宝窗口，请先打开应用宝')
        return None
    hwnd, title, rect, iconic = store
    import win32gui
    # 应用宝缩在任务栏里的话，先挪到屏幕外再操作：
    # 既能截图点击，又不会突然跳出窗口挡住你
    if iconic:
        try:
            dywin.restore_offscreen(hwnd)
            log('[.] 应用宝收在任务栏，先挪到屏幕外再操作')
        except Exception as e:
            log(f'[!] 应用宝恢复失败：{e}')
            return None
    elif not win32gui.IsWindowVisible(hwnd):
        # 被收进托盘了：试着唤出来，但不抢焦点（不然会跳到用户脸前）
        try:
            win32gui.ShowWindow(hwnd, 4)      # SW_SHOWNOACTIVATE
            time.sleep(0.9)
            if not win32gui.IsWindowVisible(hwnd):
                win32gui.ShowWindow(hwnd, 8)  # SW_SHOWNA
                time.sleep(0.6)
        except Exception as e:
            log(f'[!] 唤应用宝窗口失败：{e}')
        if not win32gui.IsWindowVisible(hwnd):
            log('[!] 应用宝缩在托盘里唤不出来，麻烦手动点开一下应用宝')
            return None
        log('[.] 把应用宝从托盘唤出来了（没抢焦点）')
    try:
        # 先按"屏幕外"截，截出来是白板就把窗口挪回原地再截一次
        # （屏幕外窗口在部分显卡上 PrintWindow 只吐白色）
        img = None
        for attempt in range(2):
            try:
                img = dywin.capture(hwnd)
            except Exception as e:
                log(f'[!] 截应用宝首页失败：{e}')
                return None
            if not dywin.looks_blank(img):
                break
            if attempt == 0:
                dywin.restore_onscreen(hwnd)
                log('[.] 屏幕外截图是空白的，挪回原位再截一次')
        if img is None or dywin.looks_blank(img):
            log('[!] 应用宝白屏了（界面整片空白、点不动），只能关掉重开应用宝；我也唤不醒它')
            return None
        pos = _find_douyin_icon(img)
        if not pos:
            log('[!] 应用宝首页没识别到"抖音"图标')
            return None
        # 文字在图标右边，往左偏 20px 点到图标本体
        dywin.click(hwnd, max(20, int(pos[0]) - 20), pos[1])
        log('[.] 正在启动抖音…')
        for _ in range(30):
            time.sleep(1.5)
            w = dywin.find_douyin_window()
            if w:
                time.sleep(5)
                return w[0]
        log('[!] 抖音启动超时')
        return None
    finally:
        # 操作完把应用宝还回任务栏，保持你原来放它的样子
        if iconic:
            try:
                dywin.minimize(hwnd)
            except Exception:
                pass


ROOM_CLOSE = (683, 90)       # 直播间右上角关闭

def _androws_modals():
    """应用宝弹在抖音上面的模态小窗（class Qt5152QWindowIcon，标题就叫 Androws）"""
    import win32gui
    res = []

    def cb(h, _):
        try:
            if (win32gui.IsWindowVisible(h)
                    and win32gui.GetWindowText(h) == 'Androws'
                    and win32gui.GetClassName(h).startswith('Qt')):
                res.append(h)
        except Exception:
            pass

    win32gui.EnumWindows(cb, None)
    return res


def on_quit_modal(hwnd):
    """抖音窗口被 disable + 有 Androws 模态窗 = 被「确定要退出抖音吗？」挡住"""
    import win32gui
    try:
        return (not win32gui.IsWindowEnabled(hwnd)) and bool(_androws_modals())
    except Exception:
        return False


def dismiss_modal(hwnd, log=print):
    """关掉「确定要退出抖音吗？」这类模态框：只点右上角 ×
    （绝不能点「最小化到托盘」/「退出」，那会把窗口销毁掉）"""
    import win32api
    import win32con
    import win32gui
    if not on_quit_modal(hwnd):
        return False
    for h in _androws_modals():
        win32gui.PostMessage(h, win32con.WM_CLOSE, 0, 0)
        time.sleep(0.9)
        if win32gui.IsWindow(h):
            try:
                l, t, r, b = win32gui.GetWindowRect(h)
            except Exception:
                log('[.] 关掉了应用宝的确认框')
                continue
            win32api.SetCursorPos((r - 41, t + 42))
            time.sleep(0.15)
            win32api.mouse_event(win32con.MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
            time.sleep(0.06)
            win32api.mouse_event(win32con.MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
            time.sleep(0.7)
        log('[.] 关掉了应用宝的确认框（它之前吞掉了所有点击）')
        try:
            if win32gui.IsWindowEnabled(hwnd):
                return True
        except Exception:
            pass
    return True


def in_room(scr):
    """判断是否在直播间：有"说点什么"输入框或本场点赞；
    福袋/红包弹窗盖住底部时，用直播间专属区域兜底，别误判成已经退出去"""
    if scr is None:
        return False
    if scr.has('说点什么') or scr.has('本场点赞') or scr.has('直播广场'):
        return True
    return scr.has('参与条件') or scr.has('主播签到') or scr.has('人气开场')


def is_immersive(scr):
    """是否卡在沉浸式视频详情页：底部导航整条消失，只剩评论框/相关搜索
    这种页面里所有"返回"都被视频画面吞掉（点箭头只会暂停播放），只能重开抖音"""
    if scr is None:
        return False
    if scr.has('首页') or scr.has('朋友'):
        return False
    return scr.has('发条评论') or scr.has('相关搜索') or scr.has('全屏观看')


def relaunch_douyin(log=print):
    """关掉抖音重开：新窗口必定停在带底部导航的首页。
    句柄会变，但 dywin._ensure 会自动找回，调用方的旧 hwnd 仍然能用。"""
    try:
        w = dywin.find_douyin_window()
        if w:
            import win32con
            log(f'[.] 关掉卡住的抖音窗口 {w[0]}')
            dywin.user32.PostMessageW(w[0], win32con.WM_CLOSE, 0, 0)
            time.sleep(3.5)
    except Exception as e:
        log(f'[!] 关窗口失败：{e}')
    import subprocess
    try:
        subprocess.Popen([LAUNCHER] + LAUNCH_ARGS)
    except Exception as e:
        log(f'[!] 拉起抖音失败：{e}')
        return None
    t0 = time.time()
    while time.time() - t0 < 60:
        if cancelled():
            log('[.] 收到停止，不等着它开了')
            return None
        w = dywin.find_douyin_window()
        if w:
            break
        time.sleep(1.5)
    else:
        log('[!] 抖音重开超时')
        return None
    if not _nap(5.0):        # 等它把首页渲染出来（还会弹"内测邀请"）
        return dywin.find_douyin_window()[0] if dywin.find_douyin_window() else None
    w = dywin.find_douyin_window()
    log(f'[.] 抖音重开好了 hwnd={w[0] if w else None}')
    return w[0] if w else None


def ensure_bottom_nav(hwnd, tries=8, log=print):
    """把界面退回带底部导航的层级（首页/朋友/消息/我）
    返回一律点抖音自己的左上角箭头，不按 ESC —— ESC 会被应用宝当成"关窗口"，
    每按一次弹一个「确定要退出抖音吗？」，弹框把后续点击全吞掉，界面永远退不回来"""
    n = 0
    sigs = []
    while n < tries:
        if cancelled():
            log('[.] 收到停止，不退了')
            return False
        if dismiss_modal(hwnd, log=log):     # 被退出确认框挡住时点击全废（关框不占次数）
            continue
        _, scr = ocr_ui.grab(hwnd)
        if scr is None:
            return False
        if scr.has('首页') and (scr.has('朋友') or scr.has('我')):
            return True
        if in_room(scr):
            dywin.click(hwnd, *ROOM_CLOSE)
            time.sleep(2.0)
            n += 1
            continue
        if is_immersive(scr):
            # 沉浸式视频页：点箭头/滑动/swipe 全被视频吞了，重开最省事（2 秒就起来）
            log('[.] 卡在沉浸视频页退不出去，重开抖音')
            if relaunch_douyin(log=log):
                close_popups(hwnd, log=log)
                return True
            return False
        # 连点两下页面一个字都没变：点击压根没生效，再点也是乱点，直接重开
        sig = tuple(sorted(t for t in scr.texts() if t))[:24]
        if len(sigs) >= 2 and sig == sigs[-1] == sigs[-2]:
            log('[.] 点了两下页面纹丝不动，重开抖音')
            if relaunch_douyin(log=log):
                close_popups(hwnd, log=log)
                return True
            return False
        sigs.append(sig)
        # 返回箭头在不同页面会挪位置（群聊/私信/钱包都不一样），轮着点
        dywin.click(hwnd, *BACK_POINTS[n % len(BACK_POINTS)])
        time.sleep(1.6)
        n += 1
    # 点了这么多次还在原地：最后试一把键盘返回（ESC 只按一次）
    if dismiss_modal(hwnd, log=log):
        return False
    _, scr = ocr_ui.grab(hwnd)
    if scr is not None and scr.has('首页') and (scr.has('朋友') or scr.has('我')):
        return True
    key_back(hwnd, 1.1)
    _, scr = ocr_ui.grab(hwnd)
    return bool(scr is not None and scr.has('首页') and (scr.has('朋友') or scr.has('我')))


def to_home(hwnd):
    """回到首页"""
    if not ensure_bottom_nav(hwnd):
        return False
    for _ in range(3):
        if cancelled():
            return False
        dywin.click(hwnd, *NAV_HOME)
        time.sleep(2.2)
        _, scr = ocr_ui.grab(hwnd)
        if scr and scr.has('团购') and (scr.has('热点') or scr.has('精选')) and not in_room(scr):
            return True
    return False


# ---------------------------------------------------------------- 需求1：粉丝团签到
def close_popups(hwnd, log=print):
    """关掉挡路的弹窗（内测邀请/玩法升级/升级提示…），有就关，没有就返回 False"""
    _, scr = ocr_ui.grab(hwnd)
    if scr is None:
        return False
    for kw in POPUP_OK:
        hit = scr.find(kw)
        if hit:
            dywin.click(hwnd, hit[0][0], hit[0][1])
            log(f'[弹窗] 点了「{kw}」')
            time.sleep(2.2)
            return True
    return False


def open_me(hwnd, log=print):
    """切到"我"页面，带重试"""
    close_popups(hwnd)
    if not ensure_bottom_nav(hwnd, log=log):
        log('[!] 退不回主页层级，重开抖音再来')
        if not relaunch_douyin(log=log):
            return False
        close_popups(hwnd, log=log)
        if not ensure_bottom_nav(hwnd, log=log):
            log('[!] 重开之后仍然退不回主页层级')
            return False
    for _ in range(4):
        if cancelled():
            log('[.] 收到停止，不切"我"了')
            return False
        dywin.click(hwnd, *NAV_ME)
        time.sleep(2.6)
        _, scr = ocr_ui.grab(hwnd)
        if scr and (scr.has('我的钱包') or scr.has('编辑主页') or scr.has('获赞')):
            return True
        close_popups(hwnd)     # 可能是弹窗挡住，关掉再试
    log('[!] 没能切到"我"页面')
    return False


def _wait_text(hwnd, keywords, timeout=10, log=None):
    """轮询等某段文字出现（安卓页面切换慢，一次 OCR 常常扑空）"""
    end = time.time() + timeout
    while time.time() < end:
        _, scr = ocr_ui.grab(hwnd)
        if scr:
            for kw in keywords:
                hits = scr.find(kw)
                if hits:
                    hits.sort(key=lambda h: h[1])
                    return kw, hits
        time.sleep(1.0)
    return None, None


def open_fans_club(hwnd, log=print):
    if not open_me(hwnd, log=log):
        log('[!] 没进到"我"页面')
        return False

    # 第一步：进「我的钱包」，点完要确认真的进了钱包页
    ok = False
    for i in range(3):
        kw, hits = _wait_text(hwnd, ('我的钱包',), timeout=6)
        if not hits:
            log('[!] 页面上没有"我的钱包"入口')
            return False
        hx, hy, _ = hits[0]
        dywin.click(hwnd, hx, hy)
        kw2, _ = _wait_text(hwnd, ('总资产', '账单付款', '钻石'), timeout=8)
        if kw2:
            ok = True
            break
        log(f'[!] 第 {i+1} 次点"我的钱包"没进去，重试')
    if not ok:
        log('[!] 我的钱包点了也进不去')
        return False
    log('[.] 点开了「我的钱包」')

    # 第二步：进「粉丝团」
    for i in range(3):
        kw, hits = _wait_text(hwnd, ('粉丝团',), timeout=6)
        if not hits:
            log('[!] 钱包页没找到"粉丝团"入口')
            return False
        hx, hy, _ = hits[0]
        dywin.click(hwnd, hx, hy)
        kw2, _ = _wait_text(hwnd, ('已加入的粉丝团', '去签到', '熄灭'), timeout=8)
        if kw2:
            log('[.] 点开了「粉丝团」')
            return True
        log(f'[!] 第 {i+1} 次点"粉丝团"没进去，重试')
    log('[!] 粉丝团点了没反应')
    return False


def leave_fans_club(hwnd, log=print):
    """签完从粉丝团/钱包页退出来；实在退不出去就重开，别把窗口丢在钱包里"""
    for p in BACK_POINTS[:3]:
        if cancelled():
            return
        _, scr = ocr_ui.grab(hwnd)
        if scr is None:
            return
        if scr.has('首页') and (scr.has('我') or scr.has('朋友')):
            log('[.] 已经回到首页')
            return
        dywin.click(hwnd, *p)
        time.sleep(1.6)
    _, scr = ocr_ui.grab(hwnd)
    if scr is not None and scr.has('首页') and (scr.has('我') or scr.has('朋友')):
        log('[.] 已经回到首页')
        return
    log('[.] 退不回首页，重开抖音收尾')
    ensure_bottom_nav(hwnd, tries=3, log=log)


def light_one(hwnd, x, y, log=print):
    """点亮灯牌：进入粉丝团详情 -> 点亮(1钻) -> 回列表

    ⚠️ 会花 1 钻（0.1 元），只给"送 1 个粉丝灯牌"任务用，签到流程绝不调用。
    """
    dywin.click(hwnd, x, y)
    time.sleep(2.6)
    _, scr = ocr_ui.grab(hwnd)
    if scr is None:
        return False
    for kw in ('我知道了', '知道了'):
        hits = scr.find(kw)
        if hits:
            dywin.click(hwnd, hits[0][0], hits[0][1])
            time.sleep(1.5)
            _, scr = ocr_ui.grab(hwnd)
            break
    hits = []
    if scr:
        hits = scr.find('点亮(1钻)') or scr.find('点亮（1钻）')
        if not hits:
            hits = [h for h in scr.find('点亮') if h[1] > 950]
    if not hits:
        key_back(hwnd, 1.2)
        return False
    dywin.click(hwnd, hits[0][0], hits[0][1])
    time.sleep(2.8)
    _, scr = ocr_ui.grab(hwnd)
    if scr:
        for kw in ('确认支付', '确认', '立即支付'):
            h2 = scr.find(kw)
            if h2:
                dywin.click(hwnd, h2[0][0], h2[0][1])
                time.sleep(3)
                break
    for _ in range(3):
        key_back(hwnd, 1.4)
        _, s3 = ocr_ui.grab(hwnd)
        if s3 and s3.has('已加入的粉丝团'):
            break
    return True


def scan_fans_clubs(hwnd):
    """扫描粉丝团列表

    两个独立维度：
      灯牌亮灭  —— 行右边写「已连续点亮N天」(亮) / 「已熄灭N天」(灭)
      今日签没签 —— 行左边第二行写「连签N天 >」(今天已签) / 「去签到 >」(今天没签)
    返回 [{name, lit, signed, status, x, y, btn_x, btn_y}]
    x/y 是「去签到」链接的位置，btn_x/btn_y 是右侧「查看/点亮」按钮
    """
    _, scr = ocr_ui.grab(hwnd)
    if scr is None:
        return []
    rows = []
    links = [i for i in (scr.find('去签到') + scr.find('连签')) if i[1] > 250]
    links.sort(key=lambda i: i[1])
    # 有「连签」的行没有「去签到」，补齐每行一个锚点
    for lx, ly, lt in links:
        above = [i for i in scr.items if 90 < i[1] < 330 and ly - 48 < i[2] < ly - 6
                 and '连签' not in i[0] and '去签到' not in i[0] and not i[0].isdigit()]
        right = [i for i in scr.items if 200 < i[1] < 500 and abs(i[2] - ly) < 20]
        name = max(above, key=lambda i: i[2])[0] if above else ''
        status = ''
        for cand in right:
            if ('点亮' in cand[0] or '熄灭' in cand[0]) and '连签' not in cand[0]:
                status = cand[0].split('连签')[0]
                break
        lit = ('已连续点亮' in status) or ('点亮' in status and '熄灭' not in status)
        if '熄灭' in status:
            lit = False
        btn = [i for i in scr.items if abs(i[2] - ly) < 45 and i[1] > 500
               and ('查看' in i[0] or '点亮' in i[0])]
        if not status:      # 没识别到状态，靠右侧按钮兜底
            lit = bool(btn and '查看' in btn[0][0])
        rows.append({'name': name, 'lit': lit, 'signed': '连签' in lt,
                     'status': status,
                     'x': lx, 'y': ly,
                     'btn_x': btn[0][1] if btn else lx,
                     'btn_y': btn[0][2] if btn else ly})
    # 兜底：如果这一版界面没有"去签到"链接，退回用右侧按钮
    if not rows:
        buttons = [b for b in (scr.find('点亮') + scr.find('查看')) if b[1] > 250]
        seen = []
        for bx, by, bt in sorted(buttons, key=lambda b: b[1]):
            if any(abs(by - y) < 50 for y in seen):
                continue
            seen.append(by)
            rows.append({'name': '', 'lit': bt == '查看', 'signed': False,
                         'status': '', 'x': bx, 'y': by})
    return rows


def scroll_clubs(hwnd, back=False, times=3):
    """粉丝团列表翻页 —— 用鼠标滚轮（列表页不认拖动，只认滚轮）

    back=False 往下看更多，True 滚回顶部
    """
    import win32api, win32gui
    hwnd = dywin._ensure(hwnd)          # 句柄失效时重新找，别整个任务崩掉
    if not hwnd:
        return False
    try:
        win32gui.GetWindowRect(hwnd)
        sx, sy = win32gui.ClientToScreen(hwnd, (380, 700))
    except Exception:
        return False
    delta = 120 if back else -120
    for _ in range(times):
        user32.PostMessageW(hwnd, 0x020A,
                           (delta & 0xFFFF) << 16,
                           win32api.MAKELONG(sx, sy))
        time.sleep(0.22)
    time.sleep(1.1)


def next_screen(hwnd, prev_names, tries=4):
    """往下滚一屏，返回新一屏的行；滚不动（到底）返回 None"""
    for _ in range(tries):
        scroll_clubs(hwnd, times=2)
        rows = scan_fans_clubs(hwnd)
        names = tuple(r['name'] for r in rows)
        if names and names != prev_names:
            return rows
    return None


def sign_by_name(hwnd, name, log=print):
    """按名字给某个主播签到（只在该主播灯牌亮着时执行）"""
    if not open_fans_club(hwnd, log=log):
        return None
    rows = scan_fans_clubs(hwnd)
    hit = [r for r in rows if name and (name in r['name'] or r['name'] in name)]
    if not hit:
        log(f'[签到] 列表里没有 {name}')
        return None
    r = hit[0]
    if not r['lit']:
        log(f'[签到] {name} 灯牌是灭的（{r["status"]}），跳过')
        return 'dark'
    return sign_one(hwnd, r['x'], r['y'], log=log)


def sign_one(hwnd, x, y, log=print):
    """对一个**灯牌亮着**的主播做签到（免费，需要点当日格子）

    实测流程：点「去签到」-> 关引导弹窗 -> 签到日历面板
              -> 面板里今日格子写着「待签到」，**必须点这个格子**才真正签到
              -> 点完：连续打卡+1天、本月已签到+1天、今日助力热度+1.1，扣 0 钻
    返回：'ok' 签成功 / 'already' 今天已签过 / 'fail' 失败
    """
    opened = False
    for attempt in range(2):
        if attempt:
            log('[签到] 签到面板没出来，再点一次「去签到」')
            dywin.click(hwnd, x, y)
            time.sleep(3.0)
        else:
            dywin.click(hwnd, x, y)
            time.sleep(2.8)
        _, scr = ocr_ui.grab(hwnd)
        if scr is None:
            return 'fail'
        # 关弹窗（玩法升级引导 / 新版本内测邀请 等）
        for _ in range(3):
            hit = None
            for kw in POPUP_OK:
                hit = scr.find(kw)
                if hit:
                    break
            if not hit:
                break
            dywin.click(hwnd, hit[0][0], hit[0][1])
            time.sleep(2.2)
            _, scr = ocr_ui.grab(hwnd)
            if scr is None:
                return 'fail'
        if scr.has('收起签到日历') or scr.has('连续打卡'):
            opened = True
            break

    if not opened:
        log('[签到] 没打开签到日历面板')
        _back_to_list(hwnd, log=log)
        return 'fail'

    before = _streak(scr)      # 点之前的"连续打卡 N 天"
    # 找今日格子的「待签到」；没露出来就往上滑
    cell = None
    for _ in range(3):
        hits = scr.find('待签到')
        if hits:
            cell = hits[0]
            break
        dywin.swipe(hwnd, 380, 1050, 380, 700, dur=0.45)
        time.sleep(1.6)
        _, scr = ocr_ui.grab(hwnd)
        if scr is None:
            break
        if before is None:
            before = _streak(scr)

    if not cell:
        # 格子写的是「未开播 / 未看播 / 已看播」，今天这家不用签或签不了
        log('[签到] 今日格子不是待签到（可能未开播），跳过')
        _back_to_list(hwnd, log=log)
        return 'already'

    # 点「待签到」所在格子（文字上方一点即格子中心）
    dywin.click(hwnd, cell[0], cell[1] - 38)
    time.sleep(3.0)
    _, s2 = ocr_ui.grab(hwnd)
    after = _streak(s2) if s2 else None
    done = bool(s2 and not s2.has('待签到'))
    if before is not None and after is not None and after <= before:
        done = False       # 天数没涨，基本等于没签上
    log(f'[签到] 连续打卡 {before} -> {after}，' + ('成功' if done else '没签上'))
    _back_to_list(hwnd, log=log)
    return 'ok' if done else 'fail'


def _streak(scr):
    """读"连续打卡"下面的天数，返回 int 或 None"""
    if scr is None:
        return None
    head = [i for i in scr.items if '连续打卡' in i[0]]
    if not head:
        return None
    hx, hy = head[0][1], head[0][2]
    cands = [i for i in scr.items
             if abs(i[1] - hx) < 90 and 15 < i[2] - hy < 80 and '天' in i[0]]
    if not cands:
        return None
    num = ''.join(ch for ch in cands[0][0] if ch.isdigit())
    return int(num) if num else None


def _back_to_list(hwnd, log=print):
    """收起签到面板回到粉丝团列表（千万别碰"主播开播提醒我"）"""
    for _ in range(4):
        key_back(hwnd, 1.3)
        if dismiss_modal(hwnd, log=log):      # 返回键在首页会触发「退出抖音」确认
            key_back(hwnd, 1.3)
        _, s = ocr_ui.grab(hwnd)
        if s and s.has('已加入的粉丝团'):
            return True
        # 有弹窗挡着就先关
        for kw in POPUP_OK:
            h2 = s.find(kw) if s else []
            if h2:
                dywin.click(hwnd, h2[0][0], h2[0][1])
                time.sleep(1.8)
                break
    return False


# ---------------------------------------------------------------- 需求3：开播检测
def live_channels(hwnd):
    """直播频道 -> 顶部"关注的主播"卡片行，返回 [{name, live, x, y}]"""
    to_home(hwnd)
    # 首页刚画出来时顶部频道栏可能还没排好，这时候点「直播」会点到视频上，先等它稳
    for _ in range(8):
        _, s = ocr_ui.grab(hwnd)
        if s is not None and s.has('精选'):
            break
        time.sleep(1.0)
    dywin.click(hwnd, *TAB_LIVE)
    scr = None
    for _ in range(10):          # 频道页加载有快有慢，轮询等"同城"出现
        time.sleep(1.2)
        _, scr = ocr_ui.grab(hwnd)
        if scr is not None and scr.has('精选') and scr.has('同城'):
            break
    if scr is None or not (scr.has('精选') and scr.has('同城')):
        return []
    out = []
    # "关注的主播"卡片行：头像下面贴着「直播中/连线中」角标，名字在角标正下方
    badges = [i for i in scr.items
              if ('直播中' in i[0] or '连线中' in i[0]) and 150 < i[2] < 400]
    for b in badges:
        bx, by = b[1], b[2]
        cands = [i for i in scr.items
                 if abs(i[1] - bx) < 70 and 0 < i[2] - by < 70
                 and '直播' not in i[0] and '连线' not in i[0] and 1 <= len(i[0]) <= 12]
        cands.sort(key=lambda i: i[2])
        name = cands[0][0] if cands else ''
        out.append({'name': name, 'live': True, 'x': bx, 'y': int(by + 8)})
    return out


def current_anchor(scr):
    """直播间顶部显示的主播名（左上角头像旁那一行）
    OCR 会把返回箭头、导航栏也读成一串字（例如「← 抖音」），这里清洗掉，别当成主播名"""
    if not scr:
        return ''
    bad = {'抖音', '会员', '直播广场', '推荐', '首页', '关注', '朋友', '直播',
           '搜索', '更多', '我', '消息', '商城', '游戏', '娱乐', '排行'}

    def clean(t):
        return re.sub(r'[^\u4e00-\u9fa5A-Za-z0-9]', '', t or '')

    cands = []
    for t, cx, cy, sc, box in scr.items:
        name = clean(t)
        if not (2 <= len(name) <= 12):
            continue
        if name in bad or '抖音' in name:
            continue
        if cy >= 110 or cx >= 320:
            continue
        cands.append((cy, name))
    if not cands:
        return ''
    cands.sort()
    return cands[0][1]


def enter_live_by_name(hwnd, name, log=print, chans=None):
    """在直播频道里按名字找主播并进入直播间
    chans: 已经取过的频道列表，一次巡检里复用，别每个主播都回首页点一遍"""
    # 已经待在这个主播的直播间里，就别退出去重进（之前会先 to_home，看起来像被踢出直播间）
    _, cur = ocr_ui.grab(hwnd)
    if cur is not None and in_room(cur) and name:
        if name in ' '.join(cur.texts()):
            log(f'[.] 已经在 {name} 的直播间里，直接开始')
            return True
    if chans is None:
        chans = live_channels(hwnd)
    cand = [c for c in chans if name and (name in c['name'] or c['name'] in name)] or \
           [c for c in chans if c['live']]
    if not cand:
        log(f'[!] 直播列表里没找到 {name}')
        return False
    c = cand[0]
    dywin.click(hwnd, c['x'], c['y'] - 45)
    time.sleep(6)
    _, scr = ocr_ui.grab(hwnd)
    ok_inside = bool(scr and not scr.has('团购'))
    log(f'[.] 进入直播间 {c["name"] or name}：{"成功" if ok_inside else "可能失败"}')
    return ok_inside


# ---------------------------------------------------------------- 需求2：看播 / 抢红包福袋
ROOM_KEYWORDS = ['福袋', '宠粉红包', '红包', '立即抢', '去领取', '开抢', '领取', '参与']

# 直播间左上角那排福袋/红包悬浮块（按 775x1332 实测标定，用相对比例适配尺寸）
GIFT_BOX = (0.00, 0.11, 0.30, 0.21)
GIFT_HIT_RATIO = 0.38        # 点击点取块上部，避开压在下面的倒计时文字
_GIFT_SEEN = {}              # 点过的块（按 bbox 记），45 秒内不重复点


def _pink_blobs(img, rel=GIFT_BOX, min_px=420):
    """左上角找粉色悬浮块（福袋是粉布袋，红包是粉信封）"""
    import numpy as np
    W, H = img.size
    x0, y0 = int(W * rel[0]), int(H * rel[1])
    x1, y1 = int(W * rel[2]), int(H * rel[3])
    a = np.array(img.convert('RGB')).astype(int)
    sub = a[y0:y1, x0:x1]
    R, G = sub[:, :, 0], sub[:, :, 1]
    m = (R > 165) & (G < 95) & ((R - G) > 105)
    ys, xs = np.nonzero(m)
    if len(xs) < min_px:
        return []
    order = np.argsort(xs)
    xs, ys = xs[order], ys[order]
    cuts = [0]
    for i in range(1, len(xs)):
        if xs[i] - xs[i - 1] > 12:
            cuts.append(i)
    cuts.append(len(xs))
    out = []
    for k in range(len(cuts) - 1):
        a0, a1 = cuts[k], cuts[k + 1]
        if a1 - a0 < min_px:
            continue
        sx, sy = xs[a0:a1], ys[a0:a1]
        bx0, bx1 = int(sx.min()) + x0, int(sx.max()) + x0
        by0, by1 = int(sy.min()) + y0, int(sy.max()) + y0
        out.append({'box': (bx0, by0, bx1, by1),
                    'cx': (bx0 + bx1) // 2,
                    'cy': int(by0 + (by1 - by0) * GIFT_HIT_RATIO)})
    return out


def _comment_needed(scr):
    """从「发送评论：11111」里取出要发的内容"""
    import re
    for t in scr.texts():
        m = re.search(r'评论[:：]?\s*([0-9A-Za-z\u4e00-\u9fa5]{1,20})', t)
        if m:
            return m.group(1)
    return ''


def _send_comment(hwnd, text, log=print):
    """在直播间底部评论框输入并发送"""
    if not text:
        return False
    dywin.click(hwnd, 120, 1289)
    time.sleep(1.0)
    dywin.input_text(hwnd, text, backspace=30)
    time.sleep(0.6)
    _, scr = ocr_ui.grab(hwnd)
    if scr:
        hits = scr.find('发送')
        if hits:
            dywin.click(hwnd, hits[-1][0], hits[-1][1])
            log(f'[福袋] 已发评论「{text}」')
            time.sleep(1.3)
            return True
    log('[福袋] 没找到发送按钮')
    return False


def _handle_gift(hwnd, log=print):
    """点开悬浮块之后，按弹窗内容决定怎么领"""
    _, scr = ocr_ui.grab(hwnd)
    if scr is None:
        return None
    joined = ' '.join(scr.texts())

    # 钻石红包：中间一个大「抢」
    if '红包' in joined and '福袋' not in joined:
        for x, y, t in scr.find('抢'):
            if 200 < y < 1120:
                dywin.click(hwnd, x, y)
                log(f'[红包] 点了「{t}」')
                time.sleep(1.6)
                return '红包'
        W, H = scr.img.size
        dywin.click(hwnd, W // 2, int(H * 0.52))
        log('[红包] 按中心位置点抢')
        time.sleep(1.6)
        return '红包'

    # 福袋
    if '福袋' in joined or '参与条件' in joined:
        if '已参加' in joined or '已参与' in joined:
            log('[福袋] 这个已经参加过了')
            return None
        need = _comment_needed(scr)
        btn = scr.find('去发表评论') or scr.find('发表评论')
        if btn:
            dywin.click(hwnd, btn[0][0], btn[0][1])
            log('[福袋] 点「去发表评论」')
            time.sleep(1.8)
            if need:
                _send_comment(hwnd, need, log)
            else:
                log('[福袋] 没读到要发的内容，先跳过')
            time.sleep(0.8)
            _, s2 = ocr_ui.grab(hwnd)
            if s2:
                for kw in ('参与福袋', '立即参与', '参与', '领取福袋', '开心收下'):
                    h = s2.find(kw)
                    if h:
                        dywin.click(hwnd, h[0][0], h[0][1])
                        log(f'[福袋] 点「{kw}」参加')
                        time.sleep(1.3)
                        break
            return '福袋'
        for kw in ('参与福袋', '立即参与', '参与', '领取福袋', '领取', '开心收下'):
            h = scr.find(kw)
            if h:
                dywin.click(hwnd, h[0][0], h[0][1])
                log(f'[福袋] 点「{kw}」')
                time.sleep(1.4)
                return '福袋'
    return None


def _close_overlay(hwnd, scr, log=print):
    """关掉直播间里的福袋/红包浮层。
    只点界面上的关闭类按钮；**绝不用 ESC** —— 直播间的 ESC 是"返回"，会直接退出直播间。
    找不到按钮就不关，下一轮继续按浮层处理，不影响看播。"""
    for kw in ('关闭', '我知道了', '知道了', '取消'):
        h = scr.find(kw)
        if h:
            dywin.click(hwnd, h[0][0], h[0][1])
            time.sleep(1.0)
            log(f'[红包] 关掉浮层「{kw}」')
            return True
    return False


def grab_gifts(hwnd, log=print):
    """扫左上角福袋/红包悬浮块，点开能领的；返回领到的类型列表"""
    global _GIFT_SEEN
    _, scr = ocr_ui.grab(hwnd)
    if scr is None:
        return []

    # 上一轮开的浮层还盖着，就先把它处理掉，别去点下面的悬浮块
    j0 = ' '.join(scr.texts())
    if '参与条件' in j0 or '去发表评论' in j0 or '已参加' in j0:
        log('[红包] 福袋弹窗还开着，接着处理')
        what = _handle_gift(hwnd, log)
        s2 = ocr_ui.read(scr.img)
        _close_overlay(hwnd, s2, log)
        return [what] if what else []

    blobs = _pink_blobs(scr.img)
    if not blobs:
        return []
    now = time.time()
    blobs = [b for b in blobs if now - _GIFT_SEEN.get(b['box'], 0) > 45]
    if not blobs:
        return []
    log(f'[红包] 左上角发现 {len(blobs)} 个悬浮块')
    got = []
    for b in blobs:
        _GIFT_SEEN[b['box']] = now
        dywin.click(hwnd, b['cx'], b['cy'])
        time.sleep(1.5)

        # 有些福袋第一次点击只把图标展成一条卡片（参与人数 / 价值 N 钻），要再点一次才进详情
        _, s1 = ocr_ui.grab(hwnd)
        if s1:
            j1 = ' '.join(s1.texts())
            if ('参与人数' in j1 or '价值' in j1) and '参与条件' not in j1:
                log('[红包] 卡片展开，再点一次进详情')
                dywin.click(hwnd, int((b['box'][0] + b['box'][2]) / 2 + (b['box'][2] - b['box'][0])), b['cy'])
                time.sleep(1.6)

        what = _handle_gift(hwnd, log)
        if what:
            got.append(what)
        # 领完把浮层收掉。绝不能用 ESC —— 直播间里 ESC 等于返回，直接退出直播间
        _, s = ocr_ui.grab(hwnd)
        if s:
            _close_overlay(hwnd, s, log)
        time.sleep(0.5)
        _, scr = ocr_ui.grab(hwnd)
        if scr is None or not in_room(scr):
            break
    return got



def room_poll(hwnd, log=print, clicks=None):
    """在直播间里扫一遍可点的红包/福袋/灯牌，返回命中的关键字"""
    # 先扫左上角悬浮块（钻石福袋 / 宠粉红包），这是主要入口
    try:
        got = grab_gifts(hwnd, log=log)
        if got:
            return got
    except Exception as e:
        log(f'[红包] 悬浮块扫描异常：{e}')

    _, scr = ocr_ui.grab(hwnd)
    if scr is None:
        return []
    hits = []
    for kw in ROOM_KEYWORDS:
        for x, y, t in scr.find(kw):
            if y < 250 or y > 1200:      # 只点中间安全区域
                continue
            dywin.click(hwnd, x, y)
            log(f'[红包] 点击了「{t}」')
            hits.append(t)
            time.sleep(1.6)
            break
        if hits:
            break
    # 第二段：点开后可能有"参与/立即参与/我知道了"
    if hits:
        _, scr2 = ocr_ui.grab(hwnd)
        if scr2:
            for kw in ('立即参与', '参与', '我知道了', '知道了', '开心收下'):
                h2 = scr2.find(kw)
                if h2:
                    dywin.click(hwnd, h2[0][0], h2[0][1])
                    log(f'[红包] 二次确认「{kw}」')
                    time.sleep(1.5)
                    break
    return hits


def send_lamp(hwnd, log=print):
    """在直播间里送 1 个粉丝灯牌（识别"点亮/送灯牌/粉丝灯牌"）"""
    _, scr = ocr_ui.grab(hwnd)
    if scr is None:
        return False
    for kw in ('送粉丝灯牌', '粉丝灯牌', '点亮灯牌', '点亮'):
        hits = scr.find(kw)
        if hits:
            dywin.click(hwnd, hits[0][0], hits[0][1])
            log(f'[灯牌] 点击「{kw}」')
            time.sleep(2)
            _, s2 = ocr_ui.grab(hwnd)
            if s2:
                for kw2 in ('赠送', '确认', '支付', '开心收下'):
                    h2 = s2.find(kw2)
                    if h2:
                        dywin.click(hwnd, h2[0][0], h2[0][1])
                        time.sleep(1.5)
                        break
            return True
    log('[灯牌] 没识别到灯牌按钮，跳过')
    return False


def watch_room(hwnd, minutes, on_event=None, log=print, grab=True, should_stop=None):
    """在直播间挂着：定时扫红包/福袋，直到时间到（should_stop 可以随时叫停）"""
    end = time.time() + minutes * 60
    log(f'[看播] 开始挂机 {minutes} 分钟')
    while time.time() < end:
        if should_stop and should_stop():
            log('[看播] 收到叫停，收工')
            return False
        left = int((end - time.time()) / 60)
        # 先确认还待在直播间，别掉出来了还空转十几分钟
        _, s0 = ocr_ui.grab(hwnd)
        if s0 is None or not in_room(s0):
            log('[看播] 已经不在直播间里了，提前收工')
            return False
        if grab:
            try:
                got = room_poll(hwnd, log=log)
                if got and on_event:
                    on_event('redpacket', got[0])
            except Exception as e:
                log(f'[!] 红包扫描异常：{e}')
        if on_event:
            on_event('progress', left)
        for _ in range(7):
            if time.time() >= end:
                break
            if should_stop and should_stop():
                log('[看播] 收到叫停，收工')
                return False
            time.sleep(8)
    log('[看播] 时间到')
    return True


def leave_room(hwnd):
    """退出直播间：点右上角 X，兜底按返回"""
    _, scr = ocr_ui.grab(hwnd)
    if in_room(scr):
        dywin.click(hwnd, *ROOM_CLOSE)
        time.sleep(2.0)
        _, scr = ocr_ui.grab(hwnd)
    if in_room(scr):
        key_back(hwnd, 1.5)
    return True


def light_by_fansclub(hwnd, name, log=print):
    """在粉丝团列表里找到指定主播并点亮灯牌（=送 1 个粉丝灯牌，1 钻）"""
    if not open_fans_club(hwnd, log=log):
        return False
    rows = scan_fans_clubs(hwnd)
    hit = [r for r in rows if name and (name in r['name'] or r['name'] in name)]
    if not hit:
        log(f'[灯牌] 粉丝团列表里没有 {name}')
        return False
    r = hit[0]
    ok = light_one(hwnd, r.get('btn_x', r['x']), r.get('btn_y', r['y']), log=log)
    log(f'[灯牌] {name} 点亮 -> {ok}')
    return ok


# ---------------------------------------------------------------- 后台化
def set_background(hwnd, on=True, log=print, alpha=255):
    """后台模式：窗口压到所有窗口之下（可见但不挡事、不抢焦点），仍正常渲染可截图"""
    import numpy as np
    if getattr(dywin, 'IS_ADB', False):
        return dywin.set_background(hwnd, on, log)
    hwnd = dywin._ensure(hwnd)
    if not hwnd:
        log('[!] 抖音窗口不见了，稍后重新拉起')
        return False
    try:
        if on:
            user32.SetWindowPos(hwnd, 1, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)
            if alpha < 255:
                import win32gui, win32con
                ex = win32gui.GetWindowLong(hwnd, win32con.GWL_EXSTYLE)
                win32gui.SetWindowLong(hwnd, win32con.GWL_EXSTYLE, ex | win32con.WS_EX_LAYERED)
                user32.SetLayeredWindowAttributes(hwnd, 0, alpha, 0x00000002)
        else:
            dywin.bring_visible(hwnd, 300, 60)
            user32.SetWindowPos(hwnd, 0, 300, 60, 0, 0, 0x0001 | 0x0004 | 0x0010)
    except Exception as e:
        log(f'[!] 后台模式设置失败：{e}')
        return False
    time.sleep(1.0)
    try:
        img = dywin.capture(hwnd)
    except Exception as e:
        log(f'[!] 截图失败：{e}')
        return False
    arr = np.array(img.convert('L'))
    if arr.mean() < 4:
        log('[!] 后台模式下画面全黑，改回普通显示')
        dywin.bring_visible(hwnd, 300, 60)
        return False
    return True