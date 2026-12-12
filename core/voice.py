# -*- coding: utf-8 -*-
"""离线语音唤醒 + 口令识别（Vosk 中文小模型，不联网、不上传）

用法跟小爱同学一样：先喊「小疯同学」，它回一句「我在！」，这之后才听命令；
没喊它之前说什么都不理。
命令：签到 / 巡检 / 看播 / 福袋 / 暂停 / 继续 / 下班
"""
import os, re, sys, time, threading

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_MODEL = os.path.join(ROOT, 'models', 'vosk-model-small-cn-0.22')


def short_path(path):
    """vosk 的 C++ 层打不开含中文的路径：整个搬到 %LOCALAPPDATA% 下的纯英文目录再用"""
    if all(ord(c) < 128 for c in path):
        return path
    import shutil
    base = os.path.join(os.environ.get('LOCALAPPDATA') or os.path.expanduser('~'),
                        'XiaoFengPet', 'vosk')
    try:
        if not os.path.isdir(base) or len(os.listdir(base)) < 4:
            os.makedirs(os.path.dirname(base), exist_ok=True)
            shutil.copytree(path, base, dirs_exist_ok=True)
        return base
    except Exception:
        return path

SAMPLE_RATE = 16000

# 唤醒短语：喊「小疯同学」才应（Vosk 容易把名字听成近音，"同学"用来锁住句式）
WAKE_SUFFIX = '同学'
AWAKE_SECONDS = 10        # 应声之后留给命令的时间窗，超时就回到只听唤醒词

# 唤醒词：只说「出列」就够（Vosk 小模型常把它听成这些近音，一并收着）
WAKE_WORDS = ('出列', '出了', '除了', '初恋', '杵列', '出击')

# 叫名字就应一声（Vosk 容易把「小疯」听成别的近音，都收着）
CALL_NAMES = ('小风', '小疯', '小丰', '小峰', '小凤', '晓峰')

# 唤醒后的命令词 -> 动作
COMMANDS = [
    ('quit',     ('下班', '退出', '关掉', '再见', '休息吧')),
    ('sleep',    ('睡觉', '睡了', '困了', '歇着')),
    ('pause',    ('暂停', '停一下', '歇会', '别动')),
    ('resume',   ('继续', '开工', '接着干', '回来')),
    # 「签到」这两个字 Vosk 小模型经常听岔，近音一并收着
    ('sign',     ('签到', '签个到', '签到了', '打卡', '签豆', '签动', '签定', '签道',
                  '钱到', '千到', '前到', '打咖', '签卡')),
    ('live',     ('巡检', '寻检', '寻见', '谁开播', '开播没有', '看看开播')),
    ('watch',    ('看播', '看直播', '去直播间', '看二十分钟')),
    ('hangout',  ('福袋', '挂机', '抢福袋', '守着')),
    ('salute',   ('敬礼', '敬个礼', '进礼', '敬里', '敬立')),
]


# 小模型的发音词典里根本没有这些词：放进词表会被 Vosk 直接忽略（启动时刷一屏
# WARNING），还白白跟真正的命令词抢词格，让「签到」更容易被听成别的词
MISSING_IN_MODEL = {
    '小疯', '出了', '杵列', '睡了', '困了', '停一下', '接着干',
    '签个到', '签到了', '签豆', '签动', '签道', '钱到', '千到', '前到', '打咖', '签卡',
    '寻检', '寻见', '谁开播', '开播没有', '看看开播', '看播', '看直播',
    '去直播间', '看二十分钟', '抢福袋', '守着', '敬个礼', '进礼', '敬里', '敬立',
}

# 词表核心只留最常用的几条命令。词越少，词格竞争越轻：
# 之前 57 个词的时候，说「小风」会被听成「下班」，「别动」「出击」这类还会被
# 环境音误触出来
CORE_VOCAB = ('签到', '打卡', '睡觉', '暂停', '继续', '开工', '退出', '巡检', '福袋', '挂机', '敬礼')

# 听力度阈值（词级置信度的最小值）
CONF_WAKE = 0.20     # 叫名字 / 喊「出列」：误触发只是多应一声，宽松点
CONF_CMD = 0.62      # 没唤醒时下命令：宁可不办，也别被直播声带去签个到
CONF_CMD_AWAKE = 0.45  # 刚喊过「出列」的 12 秒内，配合着说，放宽些
MIN_PEAK = 200       # 这一段声音的峰值，太轻的气声当没听见


def build_vocab(call_names=None):
    """词表模式用的白名单。
    小模型自由识别时会把环境里的话听成一堆碎片（"问题""的""你要小心啊"），
    限定词表后这些全归到 [unk]，命令词反而听得准（实测 5/5 全对）。"""
    v = (list(call_names or CALL_NAMES) + list(WAKE_WORDS)
         + list(CORE_VOCAB) + [WAKE_SUFFIX, '[unk]'])
    return [w for w in dict.fromkeys(v) if w not in MISSING_IN_MODEL]


def _norm(text):
    return re.sub(r'[\s，。、,.!！?？]', '', text or '')


def _to16k(indata, sr_in):
    """把设备原生采样率的 block 转成 16k mono int16 数组（整数倍用均值抽取，其余线性插值）"""
    import numpy as np
    a = np.frombuffer(bytes(indata), dtype='<i2').astype(np.float32)
    if sr_in == SAMPLE_RATE or len(a) == 0:
        return a.astype('<i2')
    if sr_in % SAMPLE_RATE == 0:
        k = sr_in // SAMPLE_RATE
        a = a[:len(a) // k * k].reshape(-1, k).mean(axis=1)
    else:
        n = max(1, int(len(a) * SAMPLE_RATE / sr_in))
        a = np.interp(np.linspace(0, len(a) - 1, n), np.arange(len(a)), a)
    return np.clip(a, -32768, 32767).astype('<i2')


class Voice:
    def __init__(self, on_wake=None, on_command=None, log=print,
                 model_dir=None, device=None, on_warning=None,
                 on_say=None, call_names=None, replies=None, vocab=None):
        self.on_wake = on_wake or (lambda: None)
        self.on_command = on_command or (lambda cmd: None)
        self.on_warning = on_warning or (lambda msg: None)
        self.on_say = on_say or (lambda text: None)
        self.call_names = tuple(call_names or CALL_NAMES)
        self.replies = dict(replies or {})
        self.vocab = list(vocab) if vocab else build_vocab(self.call_names)
        self.log = log
        self.model_dir = model_dir or DEFAULT_MODEL
        self.device = device
        self._stop = False
        self._active_until = 0.0
        self._mute_until = 0.0     # 自己说话的这段时间，别把自己的声音当命令
        self._thread = None
        self.ok = False
        self.level = 0            # 最近一次峰值，调试麦克风用
        self._peak = 0
        self._warned = False
        self._n = 0
        self._paused = False       # 麦克风接收开关
        self._sens = 2             # 1 低 / 2 中 / 3 高
        self.min_peak = MIN_PEAK

    # ------------------------------------------------------------ 生命周期
    def start(self):
        if not os.path.isdir(self.model_dir):
            self.log(f'[语音] 找不到模型目录 {self.model_dir}')
            return False
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        return True

    def stop(self):
        self._stop = True

    def arm(self, seconds=AWAKE_SECONDS):
        """唤醒后进入听命令状态"""
        self._active_until = time.time() + seconds

    def mute(self, seconds):
        """静音一小段：自己刚说的话别被麦克风收回来"""
        self._mute_until = max(self._mute_until, time.time() + seconds)

    def set_paused(self, flag):
        """麦克风接收开关：关掉后照样收流，但一律不认，也不报「没声音」"""
        self._paused = bool(flag)
        self._peak = 0
        self.level = 0
        self._n = 1
        if not self._paused:
            self._warned = False

    def is_paused(self):
        return bool(getattr(self, '_paused', False))

    def set_sensitivity(self, level):
        """灵敏度：1 低（要大声）/ 2 中（默认）/ 3 高（小声也听）"""
        try:
            lv = int(level)
        except Exception:
            lv = 2
        self._sens = lv if lv in (1, 2, 3) else 2
        self.min_peak = {1: 400, 2: MIN_PEAK, 3: 100}[self._sens]

    def sensitivity(self):
        return int(getattr(self, '_sens', 2))

    def is_awake(self):
        return time.time() < self._active_until

    # ------------------------------------------------------------ 主循环
    def _loop(self):
        try:
            import sounddevice as sd
            from vosk import Model, KaldiRecognizer, SetLogLevel
            SetLogLevel(-1)
        except Exception as e:
            self.log(f'[语音] 依赖缺失：{e}')
            return
        try:
            model = Model(short_path(self.model_dir))
        except Exception as e:
            self.log(f'[语音] 模型加载失败：{e}')
            return

        # 词表模式：只认名单里的词，环境里的闲聊/直播台词归到 [unk]，不会乱触发
        rec = None
        if self.vocab:
            try:
                import json as _json
                rec = KaldiRecognizer(model, SAMPLE_RATE, _json.dumps(self.vocab, ensure_ascii=False))
                # 要每个词的置信度：听岔的词 conf 很低，用它挡误触发
                rec.SetWords(True)
                self.log(f'[语音] 词表模式，{len(self.vocab)} 个词（环境闲聊自动过滤）')
            except Exception as e:
                self.log(f'[语音] 词表模式不可用（{e}），退回自由识别')
                rec = None
        if rec is None:
            rec = KaldiRecognizer(model, SAMPLE_RATE)
            rec.SetWords(False)
        self.ok = True
        if self._paused:
            self.log('[语音] 麦克风接收是关着的（右键菜单里能打开），先不收音')
        else:
            self.log('[语音] 听筒已开，等你说「小疯同学」')

        try:
            native = int(sd.query_devices(self.device, 'input')['default_samplerate'] or 48000)
        except Exception:
            native = 48000
        native = native or 48000

        def callback(indata, frames, t, status):
            try:
                if self._paused:
                    return
                a = _to16k(indata, native)
                self._n += 1
                try:
                    pk = int(abs(a).max()) if len(a) else 0
                    self._peak = max(self._peak, pk)
                    self._utt_peak = max(getattr(self, '_utt_peak', 0), pk)
                    self.level = self._peak
                except Exception:
                    pass
                # 3 秒内一直没声音 -> 提醒一次（耳机静音 / 输入音量 0）
                if (not self._warned) and self._n > 12 and time.time() - self._t0 > 3:
                    if self._peak < 120:
                        self._warned = True
                        self.log(f'[语音] 麦克风没有收到声音（峰值{self._peak}）')
                        try:
                            self.on_warning('麦克风收不到声音，检查耳机麦克风静音键和系统输入音量')
                        except Exception:
                            pass
                    self._peak = 0
                    self._n = 1
                if rec.AcceptWaveform(a.tobytes()):
                    utt = getattr(self, '_utt_peak', 0)
                    self._utt_peak = 0
                    self._handle(rec.Result(), utt)
            except Exception as e:
                self.log(f'[语音] 识别异常：{e}')

        while not self._stop:
            try:
                with sd.RawInputStream(samplerate=native, blocksize=max(1024, native // 4),
                                       device=self.device, dtype='int16',
                                       channels=1, callback=callback):
                    self._t0 = time.time()
                    while not self._stop:
                        time.sleep(0.2)
            except Exception as e:
                self.log(f'[语音] 麦克风打不开：{e}，10 秒后重试')
                time.sleep(10)

    def _say(self, text):
        """让桌宠用疯少的音色回一句"""
        self.log(f'[语音] 回话：「{text}」')
        self.mute(2.5)          # 自己说的这句别被收音收回来
        try:
            self.on_say(text)
        except Exception as e:
            self.log(f'[语音] on_say 出错：{e}')

    # ------------------------------------------------------------ 文本处理
    def _handle(self, res_json, peak=0):
        import json
        try:
            obj = json.loads(res_json)
        except Exception:
            return
        text = _norm(obj.get('text', ''))
        if not text:
            return
        # 这一段声音太轻（气声 / 远处杂音）：当没听见
        if peak < getattr(self, 'min_peak', MIN_PEAK):
            return
        # 词级置信度：取最小的那个，最难听清的一个词决定整句可不可信
        ws = obj.get('result') or []
        conf = min([float(w.get('conf', 0)) for w in ws]) if ws else 0.0
        # 把听到的原话记下来：以后"我说了它没反应"能直接看它到底听成了啥
        if len(text) <= 20:
            self.log(f'[语音] 听到：「{text}」(conf={conf:.2f})')
        # 自己刚说完话的那几秒，别把自己的声音听成命令
        if time.time() < self._mute_until:
            return
        awake = time.time() < self._active_until

        # ---- 1. 唤醒判定：只认「小疯同学」「小疯」「出列」，长句子不认 ----
        kind = ''
        if any(w in text for w in WAKE_WORDS) and len(text) <= 12:
            kind = 'word'                              # 出列 / 九九四二一
        elif WAKE_SUFFIX in text and any(n in text for n in self.call_names) and len(text) <= 14:
            kind = 'name'                              # 小疯同学
        elif text.strip() == WAKE_SUFFIX:
            kind = 'suffix'                            # 名字没听清，只听见「同学」
        elif len(text) <= 5 and any(n in text for n in self.call_names):
            kind = 'name'                              # 只喊「小疯」（"同学"没听清时兜底）
        if kind:
            if kind == 'word':
                gate = CONF_WAKE
            elif kind == 'suffix':
                gate = 0.55                            # 「同学」是常用词，单独出现要稳一点
            else:
                gate = 0.18                            # 名字在词表外，Vosk 给的 conf 天生就低
            if conf < gate:
                self.log(f'[语音] 像在喊我但没把握：「{text}」(conf={conf:.2f})，再喊一次')
                return
            self.log(f'[语音] 唤醒：「{text}」')
            self.arm(AWAKE_SECONDS + 3)                # 多给 3 秒，补上它应声占掉的时间
            self.mute(3.0)                             # 它马上要应一声，别自激
            try:
                self.on_wake()
            except Exception as e:
                self.log(f'[语音] on_wake 出错：{e}')
            # 「小疯同学签到」一口气说完的，顺手办掉
            rest = text
            for w in list(WAKE_WORDS) + [WAKE_SUFFIX] + list(self.call_names):
                rest = rest.replace(w, '')
            if rest:
                self._match_cmd(rest, conf=conf)
            return

        # ---- 2. 没喊它：什么都不做（以前这里会按高置信度直接执行，所以像一直开着）----
        if not awake:
            if len(text) <= 12:
                self.log(f'[语音] 没喊我，先不应：「{text}」')
            return

        # ---- 3. 喊过之后的时间窗里，才听命令 ----
        if conf < CONF_CMD_AWAKE:
            self.log(f'[语音] 这句没把握（conf={conf:.2f}），先不动')
            return
        self._match_cmd(text, conf=conf)

    def _match_cmd(self, text, force=False, conf=1.0):
        if not text:
            return
        # 自定义「听到 X 就回一句」（config.voice.replies，随时可加）
        for kw, reply in self.replies.items():
            if kw and kw in text and reply:
                self._say(reply)
                break
        for cmd, words in COMMANDS:
            for w in words:
                if w in text:
                    self.log(f'[语音] 命令：「{text}」-> {cmd}')
                    self.arm(AWAKE_SECONDS)      # 连着说也行
                    try:
                        self.on_command(cmd)
                    except Exception as e:
                        self.log(f'[语音] on_command 出错：{e}')
                    return
        if force:
            self.log(f'[语音] 没听懂这句命令：「{text}」')


if __name__ == '__main__':
    def wake():
        print('>>> 唤醒')

    def cmd(c):
        print('>>> 命令', c)

    v = Voice(on_wake=wake, on_command=cmd, log=print)
    v.start()
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        v.stop()
