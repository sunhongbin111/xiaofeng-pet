# -*- coding: utf-8 -*-
"""任务引擎：每日签到 / 看播 20 分钟 / 送灯牌 / 抢红包福袋 / 开播提醒

全部在后台线程里跑，通过 on_event 回调给桌宠 UI 播报。
"""
import os, json, time, threading, traceback, datetime, re
import robot
import ocr_ui
import dywin

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
try:
    from app_paths import data as _data, log as _log
except Exception:
    _data = lambda n: os.path.join(ROOT, n)
    _log = lambda n: os.path.join(ROOT, n)
CONFIG_PATH = _data('config.json')
STATE_PATH = _data('state.json')
LOG_PATH = _log('app.log')


def load_config():
    with open(CONFIG_PATH, 'r', encoding='utf-8') as f:
        return json.load(f)


from live_rules import TAIL_WORDS as _TAIL_WORDS  # noqa: F401
import live_rules


def _nkey(name):
    """昵称归一化：只剥公会后缀（狮心会这类），「（日常号）」是人名的一部分，保留

    规则统一放在 live_rules 里，服务器端用的是同一份文件。
    """
    return live_rules.base_key(name)


def _same_person(a, b):
    return live_rules.same_person(a, b)


def save_config(cfg):
    with open(CONFIG_PATH, 'w', encoding='utf-8') as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)


def load_state():
    if os.path.exists(STATE_PATH):
        try:
            with open(STATE_PATH, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception:
            pass
    return {'last_sign_date': '', 'signed': {}, 'lamp': {}, 'live_seen': {}, 'watch': {}}


def save_state(st):
    with open(STATE_PATH, 'w', encoding='utf-8') as f:
        json.dump(st, f, ensure_ascii=False, indent=2)


class Engine(threading.Thread):
    def __init__(self, on_event=None):
        super().__init__(daemon=True)
        self.on_event = on_event or (lambda kind, payload=None: None)
        self.cfg = load_config()
        self.state = load_state()
        self._stop = False
        self._abort = False
        self._paused = False
        self.busy = False
        self.status = '待机'
        self.signed_today = set()   # 今天已签过到的主播名
        self._manual = False        # 这一轮是你手动点的（才会出声提醒）
        self._manual_running = False  # 手动任务同一时间只跑一个
        self._app_fail_at = 0.0     # 上次打不开抖音的时间，用来冷却
        self._watch_retry_at = 0.0  # 一个主播都没开播时，隔一会儿再找，别 30 秒撞一次
        self._quiet_until = 0.0     # 你手动派完活之后，这段时间内我不自动去碰抖音

    # ---------------------------------------------------------- 基础设施
    def emit(self, kind, payload=None):
        try:
            self.on_event(kind, payload)
        except Exception:
            pass

    def log(self, msg):
        line = f'[{datetime.datetime.now():%H:%M:%S}] {msg}'
        print(line, flush=True)
        try:
            with open(LOG_PATH, 'a', encoding='utf-8') as f:
                f.write(line + '\n')
        except Exception:
            pass
        self.emit('log', msg)

    def say(self, text, mood='idle'):
        self.log(f'[气泡] {text}')
        self.emit('say', (text, mood))

    def set_status(self, s):
        # 状态没变就别再发一次：每发一次桌面端都要切一次动画，会把敬礼之类的演出打断
        if s == self.status:
            return
        self.status = s
        self.emit('status', s)

    def stop(self):
        self._stop = True

    def abort(self):
        """叫停当前这一轮任务（睡觉指令用），不动引擎本身"""
        self._abort = True
        try:
            self.set_status('待机')
        except Exception:
            pass

    def toggle_pause(self):
        self._paused = not self._paused
        self.emit('paused', self._paused)
        return self._paused

    def hard_stop(self):
        """真停：把正在跑的签到/看播/巡检当场掐掉，也不再接着跑下一轮。
        以前只设 _paused，跑在里面的任务根本不看这个标志，所以"暂停"是假的。"""
        was_busy = bool(self.busy)
        self._abort = True          # 任务内部的循环都看这个标志
        self._paused = True         # 主循环看这个，停完不再自动起活
        try:
            robot.cancel()          # 连"等页面/重开抖音/滚列表"这种长活儿也当场掐断
        except Exception:
            pass
        self.log(f'[停止] 掐掉当前任务{"（正在跑）" if was_busy else ""}')
        self.set_status('停止中' if was_busy else '待机')
        self.emit('paused', True)
        if was_busy:
            # 等它真的退出来（签到一屏一屏点，最多十几秒），别在 UI 线程里卡着
            def _wait():
                for _ in range(80):
                    if not self.busy:
                        break
                    time.sleep(0.5)
                self.set_status('待机')
                self.log('[停止] 已经停下来了')
            threading.Thread(target=_wait, daemon=True).start()
        return True

    def resume_work(self):
        self._abort = False
        self._paused = False
        try:
            robot.uncancel()
        except Exception:
            pass
        self.set_status('待机')
        self.log('[停止] 继续待命')
        self.emit('paused', False)
        return True

    # ---------------------------------------------------------- 主循环
    def run(self):
        self.log('引擎启动')
        if not self.cfg.get('app', {}).get('enabled', False):
            self.log('应用宝自动化已关闭（app.enabled=false），只保留网页功能')
            self.set_status('待机')
            return
        self.say('我上线啦，抖音的事交给我～', 'wave')
        while not self._stop:
            try:
                if self._paused:
                    time.sleep(2)
                    continue
                # 你刚手动喊过活儿：这 10 分钟里我不自己巡检/看播/翻列表，
                # 免得上一个任务刚干完，抖音就被我接着点来点去（看着像乱点）
                if time.time() < self._quiet_until:
                    time.sleep(10)
                    continue
                now = datetime.datetime.now()
                cfg = self.cfg
                # 0) 静默时段：夜里不打扰（不碰抖音）
                qh = cfg.get('schedule', {}).get('quiet_hours')
                hhmm = now.strftime('%H:%M')
                if qh and len(qh) == 2 and qh[0] <= qh[1] and qh[0] <= hhmm <= qh[1]:
                    time.sleep(30)
                    continue
                if qh and len(qh) == 2 and qh[0] > qh[1] and (hhmm >= qh[0] or hhmm <= qh[1]):
                    time.sleep(30)
                    continue
                # 1) 每日自动签到（config.tasks.auto_sign 关掉后，只在喊它时签）
                tasks_cfg = cfg.get('tasks', {})
                sign_at = cfg.get('schedule', {}).get('sign_time', '09:00')
                hh, mm = [int(x) for x in sign_at.split(':')]
                today = now.strftime('%Y-%m-%d')
                if (tasks_cfg.get('auto_sign', True)
                        and (now.hour, now.minute) >= (hh, mm)
                        and self.state.get('last_sign_date') != today):
                    self.do_daily_sign()
                    self.state['last_sign_date'] = today
                    save_state(self.state)
                # 2) 开播巡检（config.tasks.auto_detect 关掉后，只有你喊才巡检）
                poll = cfg.get('schedule', {}).get('live_poll_minutes', 20)
                last = self.state.get('live_seen', {}).get('_last_poll', 0)
                if tasks_cfg.get('auto_detect', True) and time.time() - last >= poll * 60 and not self.busy:
                    self.do_detect_live()
                    self.state.setdefault('live_seen', {})['_last_poll'] = time.time()
                    save_state(self.state)
                # 3) 到点看播
                if not self.busy and tasks_cfg.get('auto_watch', True):
                    self.maybe_watch()
                # 4) 挂机抢福袋
                if not self.busy and tasks_cfg.get('auto_hangout', True):
                    self.maybe_hangout()
            except Exception:
                self.log('主循环异常：\n' + traceback.format_exc()[-500:])
            for _ in range(30):
                if self._stop:
                    break
                time.sleep(1)

    # ---------------------------------------------------------- 各任务
    def _app(self):
        # 应用宝那套（旧 App 自动化）默认关闭，绝不自动跑；
        # 只有你右键手动点「粉丝团签到（钱包）」时，_manual 才放行这一次
        if not self.cfg.get('app', {}).get('enabled', False) and not self._manual:
            return None
        # 打不开抖音就别每 30 秒撞一次、也别一直弹气泡；但你手动点的要立刻照做
        if not self._manual and time.time() - self._app_fail_at < 600:
            return None
        self.set_status('启动抖音')
        hwnd = robot.ensure_app(log=self.log)
        if not hwnd:
            self._app_fail_at = time.time()
            self.set_status('待机')
            if self._manual:
                self.say('应用宝白屏了，重启一下它我就能签到', 'sleep')
            return None
        self._app_fail_at = 0.0
        if self.cfg.get('app', {}).get('background', True):
            robot.set_background(hwnd, True, log=self.log)
        return hwnd

    def do_daily_sign(self):
        if not self._manual and not self.cfg.get('tasks', {}).get('sign', True):
            return
        self.busy = True
        try:
            self.set_status('粉丝团签到')
            self.say('去抖音钱包里签到啦', 'wave')
            hwnd = self._app()
            if not hwnd:
                return
            robot.dismiss_modal(hwnd, log=self.log)
            ok = False
            for attempt in range(2):
                if self._abort:
                    self.log('[签到] 收到停止指令，不进了')
                    return
                if robot.open_fans_club(hwnd, log=self.log):
                    ok = True
                    break
                self.log(f'[签到] 第 {attempt+1} 次没进到粉丝团，退回去再来一遍')
                robot.close_popups(hwnd, log=self.log)
                time.sleep(2.0)
            if not ok:
                self.say('没找到粉丝团入口，签到没做成', 'sleep')
                return
            done = set()
            signed = 0
            fail = 0
            lit_seen = 0
            reenter_fail = 0
            # 粉丝团有很多屏，先用滚轮滚回顶部，再从前往后一屏屏签
            robot.scroll_clubs(hwnd, back=True, times=30)
            time.sleep(1.2)
            for _ in range(30):
                if self._stop or self._abort:
                    self.log('[签到] 收到停止指令，这一轮就到这儿')
                    break
                rows = robot.scan_fans_clubs(hwnd)
                lit_seen += sum(1 for r in rows if r['lit'])
                if any(r['lit'] or r['signed'] for r in rows):
                    self.log('[签到] 本屏 %d 行：%s' % (
                        len(rows), [(r['name'], r['lit'], r['signed']) for r in rows][:8]))
                # 只给"灯牌亮着且今天还没签"的主播签到
                todo = [r for r in rows if r['lit'] and not r['signed']
                        and r['name'] and r['name'] not in done]
                if not todo:
                    # 这一屏没有要签的了，往下翻一屏
                    names = tuple(r['name'] for r in rows)
                    nxt = robot.next_screen(hwnd, names)
                    if nxt is None:
                        break          # 到底了
                    continue
                r = todo[0]
                done.add(r['name'])
                res = robot.sign_one(hwnd, r['x'], r['y'], log=self.log)
                self.log(f'签到 {r["name"]}({r["status"]}) -> {res}')
                if res == 'ok':
                    signed += 1
                    self.signed_today.add(r['name'])
                    fail = 0
                elif res == 'already':
                    self.signed_today.add(r['name'])
                    fail = 0
                else:
                    fail += 1
                    if fail >= 3:
                        break
                time.sleep(1.2)
                _, scr = ocr_ui.grab(hwnd)
                if not (scr and scr.has('已加入的粉丝团')):
                    # 不在列表页就退回去重进；连着重进两次都失败就别再撞了，
                    # 否则会一直点抖音（看起来像乱点）
                    if robot.open_fans_club(hwnd, log=self.log):
                        reenter_fail = 0
                    else:
                        reenter_fail += 1
                        if reenter_fail >= 2:
                            self.log('[签到] 连着两次退不回粉丝团列表，先收手')
                            break
            if signed:
                self.say(f'签到完成，{signed} 个主播打卡成功', 'happy')
            elif done or lit_seen:
                self.log(f'[签到] 翻到 {lit_seen} 个亮着牌子的，今天都签过了')
                self.say('亮牌子的主播今天都签过了', 'happy')
            else:
                self.log('[签到] 列表里灯牌全是熄灭状态，按规矩不点亮（点亮要花钻）')
                self.say('灯牌都熄着呢，点亮要花钻，我按你的规矩没动', 'sleep')
            # 收尾：从粉丝团/钱包页轻轻退出来，别留在里面继续点
            if not self._stop:
                try:
                    robot.leave_fans_club(hwnd, log=self.log)
                except Exception:
                    pass
            # 干完了：这句台词由桌面端播（疯少音色 + 睡觉动画），被打断时不播
            if not self._stop:
                self.log('[签到] 干完了，说一句就睡')
                self.emit('sign_done', '小疯干完了，小疯要去睡觉了')
        except Exception:
            self.log('签到异常：\n' + traceback.format_exc()[-500:])
        finally:
            self.busy = False
            # 签完别马上接着巡检/看播：给抖音 10 分钟安生，不然看着像我在乱点
            self._quiet_until = max(self._quiet_until, time.time() + 600)
            self.set_status('待机')

    def do_detect_live(self):
        if self.busy and not self._manual:
            return
        anchors = [a['name'] for a in self.cfg.get('anchors', []) if a.get('enabled', True)]
        if not anchors:
            return
        self.set_status('巡检开播')
        hwnd = self._app()
        if not hwnd:
            return
        chans = robot.live_channels(hwnd)
        live_names = [c['name'] for c in chans if c['live'] and c['name']]
        self.log(f'直播中：{live_names}')
        for a in anchors:
            # 只做归一化后相等，不能用包含判断：「熊无敌」会把「熊无敌（日常号）」也带进来
            if any(_same_person(a, n) for n in live_names):
                key = f'{a}_{datetime.date.today()}'
                if not self.state['live_seen'].get(key):
                    self.state['live_seen'][key] = True
                    save_state(self.state)
                    self.say(f'{a} 开播啦！快去看～', 'shout')
                    self.emit('live', a)
                # 打卡只在开播期间才计，主播一上线就顺手把粉丝团签了
                if a not in self.signed_today:
                    try:
                        r = robot.sign_by_name(hwnd, a, log=self.log)
                        if r == 'ok':
                            self.signed_today.add(a)
                            self.log(f'{a} 开播中，粉丝团已签到')
                    except Exception:
                        self.log('补签异常：\n' + traceback.format_exc()[-300:])
        # 返回首页，别停在直播页
        robot.to_home(hwnd)

    def maybe_watch(self, manual=False):
        """按顺序给配置的主播各看 N 分钟；正看着的那个排第一，先不打扰你
        manual=True 表示是你手动点的（语音/菜单），这时不受看播时段限制"""
        if not self.cfg.get('tasks', {}).get('watch', True):
            return
        # 正在跑你手动点的活儿（比如签到），别插一脚把抖音切走
        if self.busy and not manual:
            return
        # 刚才一轮一个都没开播：歇 10 分钟再找，别每 30 秒去点一遍抖音
        if not manual and time.time() < self._watch_retry_at:
            return
        cur = ''
        want = [a['name'] for a in self.cfg.get('anchors', []) if a.get('enabled', True)]
        try:
            w0 = robot.dywin.find_douyin_window()
            if w0:
                _, s0 = robot.ocr_ui.grab(w0[0])
                if robot.in_room(s0):
                    cur = robot.current_anchor(s0)
        except Exception:
            pass
        # 你正看着的是名单外的直播间：这次先不动，免得把你踢出去
        if cur and want and cur not in want:
            self.log(f'[看播] 你正在看「{cur}」，不在看播名单里，这次先不动，免得把你踢出直播间')
            self.say(f'你在看 {cur}，我就在这儿陪着', 'idle')
            return

        anchors = list(self.cfg.get('anchors', []))
        if cur and cur in want:
            anchors.sort(key=lambda a: 0 if a.get('name') == cur else 1)
            self.log(f'[看播] 你正在看「{cur}」，先给它补时长，再轮其他主播')

        today = datetime.date.today().isoformat()
        ran = done = outtime = 0
        chans = None          # 本轮只取一次直播频道列表，别每个主播都回首页点一遍
        for a in anchors:
            if self._stop:
                return
            if self._abort:
                self.log('[看播] 睡觉指令到了，后面的主播今天不看了')
                return
            if not a.get('enabled', True):
                continue
            name = a['name']
            key = f'{name}_{today}'
            if self.state.get('watch', {}).get(key):
                done += 1
                continue
            now = datetime.datetime.now()
            st = self.cfg.get('schedule', {}).get('watch_start', '10:00')
            et = self.cfg.get('schedule', {}).get('watch_end', '23:30')
            if not manual and not (st <= now.strftime('%H:%M') <= et):
                outtime += 1
                continue
            self.busy = True
            minutes = int(a.get('watch_minutes', self.cfg.get('watch', {}).get('minutes', 20)))
            try:
                self.set_status(f'看播：{name}')
                ran += 1
                hwnd = self._app()
                if not hwnd:
                    return
                if chans is None:
                    chans = robot.live_channels(hwnd)
                if not robot.enter_live_by_name(hwnd, name, log=self.log, chans=chans):
                    continue
                if self.cfg.get('tasks', {}).get('send_lamp', True) and not self.state.get('lamp', {}).get(key):
                    if robot.send_lamp(hwnd, log=self.log):
                        self.state.setdefault('lamp', {})[key] = True
                        save_state(self.state)
                self.say(f'在 {name} 直播间待 {minutes} 分钟，红包我盯着', 'idle')
                ok = robot.watch_room(hwnd, minutes,
                                      on_event=self._room_event,
                                      log=self.log,
                                      grab=self.cfg.get('tasks', {}).get('grab_redpacket', True),
                                      should_stop=lambda: self._abort)
                if ok:
                    self.state.setdefault('watch', {})[key] = True
                    save_state(self.state)
                    robot.leave_room(hwnd)
                    self.say(f'{name} 的 {minutes} 分钟完成', 'happy')
                else:
                    self.log(f'{name} 看播中途掉线，这次不算完成')
                # 刚看完播，主播肯定在播，这时把粉丝团签到补上（只有牌亮着才签）
                if name not in self.signed_today:
                    try:
                        if robot.sign_by_name(hwnd, name, log=self.log) == 'ok':
                            self.signed_today.add(name)
                            self.log(f'{name} 签到成功')
                    except Exception:
                        self.log('签到异常：\n' + traceback.format_exc()[-300:])
            except Exception:
                self.log('看播异常：\n' + traceback.format_exc()[-400:])
            finally:
                self.busy = False
                self.set_status('待机')
        if ran == 0 and manual:
            if done:
                self.log('[看播] 名单里这几位今天都看完了')
                self.say('今天这几位都看完了', 'happy')
            else:
                self.log('[看播] 手动点了但没开工')
                self.say('这会儿没找到能看的直播间，可能要等他们开播', 'sleep')
        elif ran == 0:
            # 自动巡看：一个都没开播，10 分钟后再来，别一直点抖音
            self._watch_retry_at = time.time() + 600
            self.log('[看播] 名单里这会儿都没开播，10 分钟后再看')

    def _room_event(self, kind, payload):
        if kind == 'redpacket':
            self.say(f'抢到「{payload}」！', 'hongbao')
            self.emit('redpacket', payload)
        elif kind == 'progress':
            self.emit('progress', payload)

    def maybe_hangout(self):
        """看完播后去设置的直播间挂着抢福袋"""
        if not self.cfg.get('tasks', {}).get('hangout', True):
            return
        if self.busy and not self._manual:
            return
        rooms = [r for r in self.cfg.get('hangout_rooms', []) if r.get('enabled', True)]
        if not rooms:
            return
        today = datetime.date.today().isoformat()
        anchors = [a for a in self.cfg.get('anchors', []) if a.get('enabled', True)]
        all_done = all(self.state.get('watch', {}).get(f'{a["name"]}_{today}') for a in anchors) if anchors else True
        if not all_done:
            return
        for r in rooms:
            key = f'{r["name"]}_{today}'
            if self.state.get('watch', {}).get('hang_' + key):
                continue
            self.busy = True
            try:
                self.set_status(f'挂机：{r["name"]}')
                hwnd = self._app()
                if not hwnd:
                    return
                if not robot.enter_live_by_name(hwnd, r['name'], log=self.log):
                    self.state.setdefault('watch', {})['hang_' + key] = True
                    continue
                mins = int(r.get('minutes', self.cfg.get('watch', {}).get('hangout_minutes', 60)))
                self.say(f'任务都完成啦，去 {r["name"]} 挂着抢福袋', 'idle')
                robot.watch_room(hwnd, mins, on_event=self._room_event, log=self.log, grab=True,
                                 should_stop=lambda: self._abort)
                self.state.setdefault('watch', {})['hang_' + key] = True
                save_state(self.state)
                robot.leave_room(hwnd)
            except Exception:
                self.log('挂机异常：\n' + traceback.format_exc()[-400:])
            finally:
                self.busy = False
                self.set_status('待机')

    # ---------------------------------------------------------- 手动入口
    def run_once(self, task):
        # 连着喊两句「签到」不要开两个线程抢同一个抖音窗口
        if self._manual_running:
            self.log(f'[手动] 上一件还忙着呢，{task} 这次不重复开')
            return
        self._manual_running = True

        def job():
            # 你说的话优先：先把正在跑的自动任务叫停，别两个线程一起抢抖音窗口
            if self.busy:
                self.log('[手动] 先让正在跑的任务停下来')
                self._abort = True
                for i in range(60):          # 最多等 30 秒，看播一屏一屏翻，退得慢
                    if not self.busy:
                        break
                    if i and i % 20 == 0:
                        self.log(f'[手动] 还在等上一轮收尾（{i//2} 秒）')
                    time.sleep(0.5)
            self.busy = True
            self._abort = False
            try:
                robot.uncancel()     # 上一轮要是被停过，这次派活得重新放开急停
            except Exception:
                pass
            self._manual = True
            try:
                if task == 'sign':
                    self.do_daily_sign()
                elif task == 'live':
                    self.do_detect_live()
                elif task == 'watch':
                    self.maybe_watch(manual=True)
                elif task == 'hangout':
                    self.maybe_hangout()
            finally:
                self.busy = False
                self._manual = False
                self._manual_running = False
                # 手动任务干完，给我 10 分钟安静：别立刻接着巡检/看播去点抖音
                self._quiet_until = time.time() + 600
                self.set_status('待机')
        threading.Thread(target=job, daemon=True).start()