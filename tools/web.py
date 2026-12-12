# -*- coding: utf-8 -*-
"""直连某个页面的 CDP（比连浏览器级更省事）：web.js('...') 就能在页面里执行"""
import json
import re
import time
import urllib.request

import websocket

LIVE_ROOM = re.compile(r'live\.douyin\.com/\d')


class Page:
    def __init__(self, match='douyin.com', port=9333, tab=None, skip_live=False):
        self.port = port
        self.match = match
        self.skip_live = skip_live      # 别抢正在看的直播间那一页
        self.nid = 0
        if tab is not None:
            self.tab = tab
            self.ws = websocket.create_connection(tab['webSocketDebuggerUrl'], timeout=30,
                                                  max_size=128 * 1024 * 1024, suppress_origin=True)
        else:
            self._connect()

    def _connect(self):
        tabs = json.load(urllib.request.urlopen(f'http://127.0.0.1:{self.port}/json', timeout=10))
        tid = (getattr(self, 'tab', None) or {}).get('id')
        cand = []
        # 先按标签页 id 找回自己那一页（长时间挂着看播时不能连错）
        if tid:
            cand = [t for t in tabs if t.get('id') == tid]
        if not cand:
            pages = [t for t in tabs if t.get('type') == 'page']
            if self.skip_live:
                cand = [t for t in pages if self.match in (t.get('url') or '')
                        and not LIVE_ROOM.search(t.get('url') or '')]
            else:
                cand = [t for t in pages if self.match in (t.get('url') or '')]
        if not cand:
            pages = [t for t in tabs if t.get('type') == 'page']
            cand = [t for t in pages if not (self.skip_live and LIVE_ROOM.search(t.get('url') or ''))]
        if not cand:
            raise RuntimeError('没有可用的页面')
        self.tab = cand[0]
        self.ws = websocket.create_connection(self.tab['webSocketDebuggerUrl'], timeout=30,
                                              max_size=128 * 1024 * 1024, suppress_origin=True)

    def _alive(self):
        try:
            return self.ws.connected
        except Exception:
            return False

    def call(self, method, params=None, timeout=30, retry=True):
        if not self._alive():
            self._connect()
        self.nid += 1
        mid = self.nid
        try:
            self.ws.send(json.dumps({'id': mid, 'method': method, 'params': params or {}}))
        except Exception:
            if not retry:
                return {'error': 'closed'}
            self._connect()
            self.nid += 1
            mid = self.nid
            self.ws.send(json.dumps({'id': mid, 'method': method, 'params': params or {}}))
        end = time.time() + timeout
        while time.time() < end:
            try:
                d = json.loads(self.ws.recv())
            except websocket.WebSocketTimeoutException:
                continue
            except Exception:
                return {'error': 'recv-fail'}
            if d.get('id') == mid:
                return d
        return {'error': 'timeout'}

    def js(self, expr, timeout=30):
        r = self.call('Runtime.evaluate', {'expression': expr, 'returnByValue': True,
                                           'awaitPromise': True, 'userGesture': True},
                      timeout=timeout)
        try:
            return r['result']['result'].get('value')
        except Exception:
            return None

    def goto(self, url, wait=4):
        self.call('Page.navigate', {'url': url})
        time.sleep(wait)

    def collect(self, seconds=10):
        """收一段时间内的事件（需要先开对应 domain 的 enable）"""
        out = []
        end = time.time() + seconds
        self.ws.settimeout(1.0)
        while time.time() < end:
            try:
                out.append(json.loads(self.ws.recv()))
            except websocket.WebSocketTimeoutException:
                continue
            except Exception:
                break
        try:
            self.ws.settimeout(30)
        except Exception:
            pass
        return out

    def body(self, request_id):
        try:
            r = self.call('Network.getResponseBody', {'requestId': request_id}, timeout=15)
            return r['result'].get('body')
        except Exception:
            return None

    def close(self):
        try:
            self.ws.close()
        except Exception:
            pass


def new_tab(url, port=9333):
    """让后台 Chrome 新开一个标签页（不影响已经在用的页面）"""
    req = urllib.request.Request(f'http://127.0.0.1:{port}/json/new?{url}', method='PUT')
    return json.load(urllib.request.urlopen(req, timeout=20))


def close_tab(tab_id, port=9333):
    """关掉某个标签页"""
    return urllib.request.urlopen(f'http://127.0.0.1:{port}/json/close/{tab_id}', timeout=10).read()
