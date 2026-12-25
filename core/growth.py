"""Local companion state. No transcripts, executable model output or network timer here."""
import datetime as dt
import json
import threading
from collections import Counter
from pathlib import Path

from ai_brain import _atomic_json, _data

ROOT = Path(__file__).resolve().parents[1]
BOOK = json.loads((ROOT/'pet3d/everyday.json').read_text('utf-8'))
OUTFITS = json.loads((ROOT/'assets/3d/wardrobe/catalog.json').read_text('utf-8'))['outfits']
TOPS = {k:v['title'] for k,v in OUTFITS.items() if v['look']['top']==k}
TOPS['base'] = '经典小疯'
MOVES = {k:v['title'] for k,v in BOOK['actions'].items()}
MOVES['xiaoyemao'] = '小野猫'
FACES = {k:v['title'] for k,v in BOOK['expressions'].items()}
STYLES = {'calm':'安静陪伴','warm':'亲近一点','play':'活泼一点','normal':'顺其自然'}
EVENTS = ('pat','tap','knock','chat','outfit','move','face','quiet','welcome')
OPTIONS = {'learn':True,'reflect':False,'greet':False}

def initial():
    return dict(options=OPTIONS.copy(),days={},moves={},faces={},tops={},busy={},diary=[],
                until=0,last=0,mood=0,bond=0,style='normal',attempt='',usage={},status='')

class Growth:
    def __init__(self,path=None,clock=dt.datetime.now):
        self.path = path or _data('pet_growth.json')
        self.clock = clock
        self.lock = threading.RLock()
        self.generation = 0
        self.state = initial()
        self.error = ''
        try:
            raw = json.loads(Path(self.path).read_text('utf-8'))
            if not isinstance(raw,dict):
                raise ValueError()
            s = self.state
            for k,value in s.items():
                if type(raw.get(k)) is type(value):
                    s[k] = raw[k]
            s['options'] = {k:s['options'].get(k,v) is True for k,v in OPTIONS.items()}
            for key,catalog in [('moves',MOVES),('faces',FACES),('tops',TOPS),('busy',map(str,range(8)))]:
                s[key] = {k:s[key][k] for k in catalog if type(s[key].get(k)) is int}
            for day,row in s['days'].items():
                dt.date.fromisoformat(day)
                if not isinstance(row,dict) or not all(type(n) is int and 0<=n<=1000000 for n in row.values()):
                    raise ValueError()
                if not set(row).issubset(set(EVENTS)|{'h'+str(k) for k in range(24)}):
                    raise ValueError()
            if s['style'] not in STYLES or not all(type(v) is int for v in s['usage'].values()):
                raise ValueError()
            if s['attempt']:
                dt.date.fromisoformat(s['attempt'])
            s['diary'] = [x for x in s['diary'] if isinstance(x,str)][-7:]
        except FileNotFoundError:
            pass
        except (OSError,ValueError,TypeError):
            self.state = initial()
            self.error = '成长记录无法读取，已暂停写入。可重置记录后恢复。'

    def save(self):
        if self.error:
            return False
        try:
            _atomic_json(self.path,self.state)
            return True
        except OSError:
            self.error = '未能保存成长记录，已暂停反思。请检查数据目录权限。'
            return False

    def configure(self,**options):
        with self.lock:
            for k,v in options.items():
                if k in OPTIONS:
                    self.state['options'][k] = bool(v)
            if not self.state['options']['learn'] or not self.state['options']['reflect']:
                self.generation += 1
                self.state['options']['reflect'] = False
                self.state['style'] = 'normal'
            self.save()

    def reset(self):
        with self.lock:
            self.generation += 1
            # Retain only the billing guard so a reset cannot double charge.
            self.state = dict(initial(),attempt=self.state['attempt'],usage=self.state['usage'])
            self.error = ''
            self.save()

    def event(self,kind,key=''):
        with self.lock:
            s,now = self.state,self.clock()
            if not s['options']['learn'] or kind not in EVENTS or self.error:
                return
            day = now.date().isoformat()
            slot = str(now.hour//3)
            target = {'move':('moves',MOVES),'face':('faces',FACES),'outfit':('tops',TOPS)}.get(kind)
            if target:
                field,allowed = target
                if key not in allowed:
                    return
                counts = s[field]
                if counts.get(key,0)>=24:
                    counts.update({k:v//2 for k,v in counts.items()})
                counts[key] = counts.get(key,0)+1
            row = s['days'].setdefault(day,{})
            row[kind] = row.get(kind,0)+1
            hour = 'h'+str(now.hour)
            row[hour] = row.get(hour,0)+1
            for d in sorted(s['days'])[:-30]:
                del s['days'][d]
            stamp = int(now.timestamp())
            if kind in ('quiet','welcome'):
                quiet = kind=='quiet'
                s['until'] = stamp+3600 if quiet else 0
                s['busy'][slot] = min(5,s['busy'].get(slot,0)+1) if quiet else 0
            if stamp-s['last']>=10 or kind in ('quiet','knock','welcome','pat'):
                old = s['mood'] if stamp-s['last']<1800 else 0
                s['mood'] = max(-4,min(5,old+{'knock':-3,'quiet':-1,'pat':2}.get(kind,1)))
                if kind not in ('knock','quiet') and stamp-s['last']>=10:
                    s['bond'] = min(100,s['bond']+1)
                s['last'] = stamp
            self.save()

    def chat_event(self,text):
        if any(k in text for k in ('别吵','不要打扰','安静一会','我在忙','先别打扰')):
            self.event('quiet')
        elif any(k in text for k in ('忙完了','可以打扰','陪我玩')):
            self.event('welcome')
        else:
            self.event('chat')

    def snapshot(self):
        with self.lock:
            s,now = self.state,self.clock()
            stamp = now.timestamp()
            day = now.date().isoformat()
            hours = Counter()
            for d,row in s['days'].items():
                if 0 <= (now.date()-dt.date.fromisoformat(d)).days < 30:
                    hours.update({h:n for h,n in row.items() if h.startswith('h')})
            peak = int(hours.most_common(1)[0][0][1:]) if hours else None
            def fav(field,names):
                counts = s[field]
                return names[max(counts,key=counts.get)] if counts else '还在观察'
            mood = s['mood'] if stamp-s['last']<1800 else 0
            mute = s['until']>stamp
            busy = s['busy'].get(str(now.hour//3),0)>=2
            sleepy = now.hour<7 or now.hour>=23
            calm = mute or busy or sleepy
            recent = s['attempt'] and 0 <= (now.date()-dt.date.fromisoformat(s['attempt'])).days<=1
            style = 'calm' if calm else (s['style'] if recent and s['options']['reflect'] else 'normal')
            if style=='normal':
                if mood<0:
                    style='calm'
                elif s['bond']>=10 and (mood>=2 or peak==now.hour):
                    style='warm'
                elif mood>=2:
                    style='play'
            mood_text = ('安静陪伴' if mute or busy else '犯困' if sleepy else
                         '有点委屈' if mood<0 else '开心' if mood>=2 else '放松')
            weights = {k:1+min(4,n*.55) for field in ('moves','faces') for k,n in s[field].items()}
            for k in {'play':['RockSide','Squat','grin','wink_l'],'warm':['CheekRest','Nod','smile','shy','relaxed'],
                      'calm':['Think','sleepy' if sleepy else 'relaxed','CheekRest'],'normal':[]}[style]:
                weights[k] = weights.get(k,1)+2
            total = sum(s['days'].get(day,{}).get(k,0) for k in EVENTS)
            enabled = s['options']['learn'] and not self.error
            allow = s['options']['greet'] and not calm and style!='calm' and total>0
            profile = dict(weights=weights,quiet=mute,slow=style=='calm',greet=allow,
                           warm=style=='warm',familiar=peak==now.hour and hours['h'+str(peak)]>=3) if enabled else {}
            return dict(**s['options'],mood=mood_text,style=STYLES[style],bond=s['bond'],today=total,
                        move=fav('moves',MOVES),face=fav('faces',FACES),top=fav('tops',TOPS),
                        peak=f'{peak:02d} 点' if peak is not None else '还在观察',
                        mute=mute,busy=busy,profile=profile,diary=list(s['diary']),error=self.error,
                        status=s['status'],used=s['usage'].get(day,0),attempted=s['attempt']==day,
                        month=sum(n for d,n in s['usage'].items() if d.startswith(day[:7]) and n>=0),
                        unknown=any(n<0 for d,n in s['usage'].items() if d.startswith(day[:7])))

    def context(self):
        p = self.snapshot()
        if not p['profile']:
            return ''
        info = '当前心情{mood}，相处方式{style}，亲密度{bond}/100。'.format(**p)
        for label,k in [('常点动作','move'),('常选表情','face'),('常穿风格','top'),('常互动时段','peak')]:
            if p[k]!='还在观察':
                info += label+p[k]+'。'
        return '\n'+info+'参考这些信息自然回应，不主动念出数值。'

    def reflection(self,brain,manual=False):
        """Reserve one attempt before sending. Even a failed request can be billed."""
        with self.lock:
            s,now = self.state,self.clock()
            day = now.date().isoformat()
            if self.error or not all(s['options'][k] for k in ('learn','reflect')):
                return '反思未启用'
            if s['attempt']>=day:
                return '今天已经尝试过了'
            if not manual and now.hour<21:
                return '等待晚上 21 点'
            row = s['days'].get(day,{})
            counts = {k:min(9999,row[k]) for k in EVENTS if row.get(k)}
            if not counts:
                return '今天还没有互动'
            brain.reload()
            ok,reason = brain.configured()
            if not ok:
                return reason
            generation = self.generation
            s['attempt'] = day
            s['style'] = 'normal'
            s['usage'] = {d:n for d,n in s['usage'].items() if d.startswith(day[:7])}
            s['usage'][day] = -1
            s['status'] = day+' · 已请求，等待结果'
            if not self.save():
                return self.error
            request = [{'role':'system','content':'你是小疯。仅根据今天互动次数选择明天的相处方式。pat摸头，tap轻点，knock敲头，quiet勿扰，welcome欢迎互动。只返回JSON，style可选calm安静、warm亲近、play活泼、normal自然，note为一句不超过40字的中文观察，不编造经历。'},
                       {'role':'user','content':json.dumps(counts,separators=(',',':'))}]
        usage = {}
        result = None
        try:
            msg = brain._call_api(request,use_tools=False,timeout=25,max_tokens=160,usage=usage)
            parsed = json.loads(brain._message_text(msg).strip().removeprefix('```json').removesuffix('```').strip())
            if parsed['style'] in STYLES and isinstance(parsed['note'],str) and parsed['note'].strip():
                result = (parsed['style'],' '.join(parsed['note'].split())[:60])
        except Exception:
            pass
        with self.lock:
            s = self.state
            s['usage'][day] = usage.get('total_tokens',-1)
            if self.generation!=generation:
                s['status'] = day+' · 已丢弃结果'
            elif result is None:
                s['status'] = day+' · 接口失败或格式异常，今天不再请求'
            else:
                s['style'],note = result
                s['diary'] = [day+'  '+note]+s['diary'][:6]
                s['status'] = day+' · 已更新为'+STYLES[s['style']]
            self.save()
            return s['status']

    @staticmethod
    def propose_capability(title,reason):
        # Reserved for a future review UI. No installer or execution path.
        return {'title':str(title)[:48],'reason':str(reason)[:160],'status':'review_required'}
