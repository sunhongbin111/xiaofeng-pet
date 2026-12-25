# -*- coding: utf-8 -*-
"""开播名单的「名字归一化 / 认人」规则 —— 桌宠与服务器共用同一份

为什么要单独成一个文件
    以前这套规则在桌宠里有三份拷贝（guild_ui / engine / live_monitor），
    服务器那边（lionheart-server/app）又有第四份，各改各的，
    「熊无敌」和「熊无敌（日常号）」被判成一个人的事故就是这么来的。

规则约定
    精确键 exact_key   只去 emoji、空格、大小写，括号内容保留。
                       「熊无敌（日常号）」和「熊无敌」是两个不同的人。
    宽松键 base_key    只剥「公会后缀」括号（狮心会 / MCN / 公会 ...），
                       「（日常号）」「（小号）」这类是人名的一部分，保留。
    same_person        先比精确键；不相等时，只在「一边带公会后缀、且短名
                       没有别人独占」的情况下才认成同一人。

改这里的任何一条，都要跟着跑一次发版命令，把规则同步到服务器：
    发布新版本.bat   →   runtime\\python.exe tools\\release.py 版本号 "说明"
"""
import re

# 昵称括号里出现这些词，才算「公会后缀」，比较名字时可以忽略
TAIL_WORDS = ('狮心会', 'MCN', 'mcn', '公会', '团队', '传媒', '工作室', '经纪')

_CN = '\u4e00-\u9fa5'


def exact_key(name):
    """精确键：保留括号内容，只统一掉 emoji / 空格 / 大小写"""
    s = re.sub(r'[^%sA-Za-z0-9（）()]' % _CN, '', name or '')
    return s.lower()


def base_key(name):
    """宽松键：只剥公会后缀括号，其它括号保留"""
    s = re.sub(r'[（(]([^)）]*)[)）]',
               lambda m: '' if any(w in m.group(1) for w in TAIL_WORDS) else m.group(0),
               name or '')
    s = re.sub(r'[^%sA-Za-z0-9]' % _CN, '', s)
    return s.lower()


def member_keys(names):
    """一组名字的精确键集合，用来判断某个短名是不是「专属于某一个人」"""
    out = set()
    for n in names or ():
        k = exact_key(n)
        if k:
            out.add(k)
    return out


def same_person(lib_name, live_name, keys=None):
    """库里的 lib_name 能不能对上实时名单里的 live_name

    keys 传「库里所有人的精确键集合」（member_keys(members)）。
    不传就退化成纯宽松比较（老行为，够用但不如带 keys 稳）。
    """
    a = exact_key(lib_name)
    b = exact_key(live_name)
    if not a or not b:
        return False
    if a == b:
        return True
    base = base_key(lib_name)
    if not base or base == a:
        # lib_name 本身没有公会后缀，就没有「对上短名」的资格
        return False
    if base != b:
        return False
    if keys is None:
        return True
    # 库里如果还有另一个人正好就叫这个短名，那就不是同一个人
    return base not in (set(keys) - {a})


def pick(names, live_name, keys=None):
    """从一堆名字里挑出与 live_name 对应的一条，挑不到返回 None"""
    for n in names or ():
        if same_person(n, live_name, keys):
            return n
    return None