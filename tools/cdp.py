# -*- coding: utf-8 -*-
"""极简 CDP 客户端：给抖音网页版做接口侦察用。"""
import json, time, urllib.request
import websocket


class CDP:
    def __init__(self, port=9333):
        info = json.load(urllib.request.urlopen(f'http://127.0.0.1:{port}/json/version', timeout=10))
        self.ws = websocket.create_connection(info['webSocketDebuggerUrl'], timeout=10,
                                              max_size=64 * 1024 * 1024, suppress_origin=True)
        self.nid = 0
        self.sid = None
        self.buf = []

    def _recv(self, timeout):
        self.ws.settimeout(timeout)
        try:
            return json.loads(self.ws.recv())
        except Exception:
            return None

    def call(self, method, params=None, timeout=30):
        self.nid += 1
        mid = self.nid
        msg = {'id': mid, 'method': method, 'params': params or {}}
        if self.sid:
            msg['sessionId'] = self.sid
        self.ws.send(json.dumps(msg))
        end = time.time() + timeout
        while time.time() < end:
            d = self._recv(1.0)
            if d is None:
                continue
            if d.get('id') == mid:
                return d
            self.buf.append(d)
        return {'error': 'timeout'}

    def drain(self, seconds):
        """收一段时间的事件，返回列表"""
        out = self.buf[:]
        self.buf = []
        end = time.time() + seconds
        while time.time() < end:
            d = self._recv(min(1.0, max(0.05, end - time.time())))
            if d:
                out.append(d)
        return out

    def open_tab(self, url='about:blank'):
        r = self.call('Target.createTarget', {'url': url})
        tid = r['result']['targetId']
        r = self.call('Target.attachToTarget', {'targetId': tid, 'flatten': True})
        self.sid = r['result']['sessionId']
        return tid

    def goto(self, url, wait=3):
        self.call('Page.navigate', {'url': url})
        time.sleep(wait)

    def js(self, expr, timeout=20):
        r = self.call('Runtime.evaluate', {'expression': expr, 'returnByValue': True,
                                           'awaitPromise': True}, timeout=timeout)
        try:
            return r['result']['result'].get('value')
        except Exception:
            return None

    def close(self):
        try:
            self.ws.close()
        except Exception:
            pass
