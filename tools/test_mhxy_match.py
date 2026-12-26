# -*- coding: utf-8 -*-
"""梦幻赛程：解析与界面冒烟测试（使用官方样例，不依赖网络）。"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))

import mhxy_match_api as api
import mhxy_match_ui as ui
import mhxy_balance_api as balance_api


SAMPLE_TIME = (
    '[2026-12-13 10:30:00]晋级赛第1场[少林寺] vs [] 战斗结果[少林寺]胜\n'
    '[2026-12-13 11:00:00]晋级赛第2场[紫禁城] vs [曲阜孔庙] 战斗结果[曲阜孔庙]胜\n'
    '[2026-12-20 20:51:55]决赛第4场[曲阜孔庙] vs [钓鱼岛] 战斗结果[曲阜孔庙]胜\n'
    '[2026-12-20 22:22:54]对抗蚩尤恶灵战斗结果玩家赢'
)


def test_parser():
    rows = api.parse_time_matches('{"data": ' + __import__('json').dumps(SAMPLE_TIME) + '}')
    assert len(rows) == 3, rows
    assert rows[0]['date'] == '2026-12-13' and rows[0]['result'] == '轮空', rows[0]
    assert rows[1]['winner'] == '曲阜孔庙' and rows[1]['result'] == '曲阜孔庙 胜', rows[1]
    assert rows[-1]['stage'] == '决赛' and rows[-1]['round'] == 4, rows[-1]
    picked = api.filter_matches(rows, '2026-12-20', '钓鱼岛')
    assert len(picked) == 1, picked
    sched_text = (
        '{"data": "晋级赛第2场对战表如下:\\n紫禁城,曲阜孔庙\\n少林寺,钓鱼岛\\n'
        '决赛第4场对战表如下:\\n曲阜孔庙,钓鱼岛\\n"}'
    )
    sched = api.parse_time_schedule(sched_text)
    assert len(sched) == 3 and sched[0]['stage'] == '晋级赛' and sched[-1]['round'] == 4, sched
    merged = api.merge_time_schedule(rows, sched)
    extra = [m for m in merged if m.get('pending')]
    assert len(extra) == 1, extra
    assert extra[0]['result'] == '待开赛' and extra[0]['date'] == '' and extra[0]['team1'] == '少林寺', extra[0]
    assert len(api.filter_matches(merged, '__pending__')) == 1
    print('PARSER_OK', rows[0]['result'], rows[-1]['result'], extra[0]['result'])


def test_star():
    ts = api.star_data('time_star')
    assert ts['kind'] == 'star' and len(ts['matches']) == 9, len(ts['matches'])
    d1 = api.filter_matches(ts['matches'], '2026-12-26')
    assert len(d1) == 3 and d1[0]['time'] == '14:00' and d1[1]['time'] == '16:00' and d1[2]['time'] == '18:30'
    assert '13:30' in d1[0]['team2'] and d1[0]['pending']
    d2 = api.filter_matches(ts['matches'], '2026-12-27')
    assert len(d2) == 2 and d2[0]['time'] == '16:00' and d2[1]['time'] == '18:30'
    cw = api.star_data('cw_star')
    assert len(cw['matches']) == 6
    c1 = api.filter_matches(cw['matches'], '2026-12-26')
    assert len(c1) == 2 and c1[0]['time'] == '14:00' and c1[1]['time'] == '16:00'
    print('STAR_OK', len(d1), len(d2), len(c1))


def test_feed_parser():
    legacy = '''
    <ul class="list-wrap"><li class="list">
      <a href="//xyq.163.com/wh/20261218/4907_1323267.html" title="2026年12月22日定期维护公告：全新资料片“筑梦成家”">
        <div class="pic"><img src="https://img/a.jpg"></div>
        <div class="channnel-title"><span class="sChannel">维护</span>
          <span class="sTitle">2026年12月22日定期维护公告：全新资料片“筑梦成家”</span>
          <span class="time">12/21</span></div>
        <div class="desc">亲爱的玩家朋友：为保证服务器运行稳定，本周维护后将上线全新资料片。</div>
      </a></li><li class="list">
      <a href="https://xyq.163.com/2027/yuandan/" title="[时间服]《梦幻西游》电脑版2027元旦节日专题">
        <span class="sChannel">专题</span><span class="time">12/21</span>
        <div class="desc">2027 元旦活动专题。</div></a></li></ul>'''
    items = api.parse_feed_list(legacy, 'time_update', __import__('datetime').date(2026, 12, 25))
    assert len(items) == 2 and items[0]['url'].startswith('https://xyq.163.com/wh/'), items
    assert items[0]['date'] == '2026-12-21' and items[0]['channel'] == '维护', items[0]
    cw = '''
    <div class="newlist"><a href="https://mhxy.163.com/news/update/20261218/43779_1323331.html" class="newitem">
      <div class="newimg"><img src="/img/a.jpg"></div>
      <div class="right"><div class="tit">[畅玩服]2026年12月22日定期维护公告 <span>2026-12-21</span></div>
      <div class="desc">畅玩服维护公告摘要。</div><div class="icon">维护公告</div></div></a></div>'''
    cw_items = api.parse_feed_list(cw, 'cw_update')
    assert len(cw_items) == 1 and cw_items[0]['date'] == '2026-12-21', cw_items
    assert cw_items[0]['image'] == 'https://mhxy.163.com/img/a.jpg', cw_items[0]
    # UTF-8 活动专题不能按域名误判成 GBK
    raw = '<!doctype html><html><head><meta charset="utf-8"/></head><body>活动</body></html>'.encode('utf-8')
    assert '活动' in api._decode_html(raw, 'https://xyq.163.com/2027/yuandan/')
    art_html = '''<h1 class="artTitle">测试维护公告</h1><span class="artDate">时间：2026-12-21</span>
      <div class="artText"><p>亲爱的玩家朋友：</p><h2>本周内容</h2><p>全新资料片上线。</p>
      <script>bad()</script></div>'''
    art = api.parse_article(art_html, 'https://xyq.163.com/wh/a.html')
    assert art['title'] == '测试维护公告' and art['date'] == '2026-12-21' and art['has_body'], art
    texts = [b['text'] for b in art['blocks']]
    assert '全新资料片上线。' in texts and not any('bad()' in t for t in texts), texts
    print('FEED_OK', len(items), len(cw_items), len(art['blocks']))


def test_ui():
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    from PySide6.QtCore import QObject
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])

    class Ctx:
        def __init__(self):
            self.pet = QObject()
        def log(self, *a):
            pass

    center = ui.MatchCenter(Ctx())
    center.cache['time'] = {
        'server': 'time', 'period': 245, 'title': '第245届武神坛之战',
        'matches': api.parse_time_matches('{"data": ' + __import__('json').dumps(SAMPLE_TIME) + '}') + [{
            'date': '', 'time': '', 'stage': '决赛', 'round': 4, 'round_text': '决赛第4场',
            'team1': '紫禁城', 'team2': '东海崂山', 'winner': '', 'result': '待开赛',
            'finished': False, 'pending': True, 'sort': '9999',
        }],
        'note': '时间为官方赛果记录时间。',
    }
    center.cache['cw'] = {
        'server': 'cw', 'period': 6, 'title': '畅玩服第6届武神坛之战',
        'matches': [{
            'date': '2026-12-20', 'time': '13:30', 'stage': '淘汰赛8进4', 'round': 2,
            'round_text': '淘汰赛8进4第2轮', 'team1': '此最相思', 'team2': '无与伦比',
            'winner': '此最相思', 'result': '此最相思 胜', 'finished': True,
        }],
        'ranks': [{'rank': 1, 'server': '此最相思', 'leader': 'x', 'score': 15}],
        'note': '官方网页公开淘汰赛对阵与赛果。',
    }
    center.cache['time_star'] = api.star_data('time_star')
    center.cache['cw_star'] = api.star_data('cw_star')
    center.open()
    app.processEvents()
    dlg = center.dialog
    # 默认对阵图模式：12/20 只有一场，按淘汰赛树绘制
    assert dlg._view == 'bracket' and dlg.scroll.isVisible(), dlg._view
    assert dlg.canvas.mode == 'tree' and dlg._current_stage == '决赛', (dlg.canvas.mode, dlg._current_stage)
    # 切到全部日期：时间服出现晋级赛 / 决赛两个阶段
    dlg.cmb_date.setCurrentIndex(dlg.cmb_date.findData(''))
    app.processEvents()
    assert len(dlg._stage_groups) == 2, [g[0] for g in dlg._stage_groups]
    dlg._select_stage('晋级赛')
    app.processEvents()
    assert dlg.canvas.mode == 'round' and dlg.canvas.round_matches, dlg.canvas.mode
    dlg._select_round(1)
    app.processEvents()
    assert dlg.canvas.round_matches and dlg.canvas.round_matches[0]['result'] == '轮空', dlg.canvas.round_matches
    # 待定 / 未开赛也能进对阵图
    dlg.cmb_date.setCurrentIndex(dlg.cmb_date.findData('__pending__'))
    app.processEvents()
    assert dlg.canvas.mode == 'tree', dlg.canvas.mode
    dlg.cmb_date.setCurrentIndex(dlg.cmb_date.findData('2026-12-20'))
    app.processEvents()
    # 列表模式仍可用
    dlg.btn_view_list.click()
    app.processEvents()
    assert dlg._view == 'list' and dlg.table.rowCount() == 1, (dlg._view, dlg.table.rowCount())
    dlg.btn_view_bracket.click()
    app.processEvents()
    assert dlg._view == 'bracket' and dlg.scroll.isVisible()
    dlg.cmb_server.setCurrentIndex(1)
    app.processEvents()
    assert dlg._data['server'] == 'cw' and dlg.canvas.mode == 'tree', dlg.canvas.mode
    # 明星赛：默认定位到明天的入围赛第一轮
    idx = dlg.cmb_server.findData('time_star')
    dlg.cmb_server.setCurrentIndex(idx)
    app.processEvents()
    assert dlg._data['server'] == 'time_star' and dlg.canvas.mode == 'round', dlg.canvas.mode
    assert dlg._current_stage == '入围赛' and dlg._current_round == 1, (dlg._current_stage, dlg._current_round)
    assert dlg.cmb_date.currentData() == '2026-12-26', dlg.cmb_date.currentData()
    assert len(dlg.canvas.round_matches) == 1 and dlg.canvas.round_matches[0]['time'] == '14:00', dlg.canvas.round_matches
    out = os.path.join(ROOT, 'shots')
    os.makedirs(out, exist_ok=True)
    dlg.grab().save(os.path.join(out, 'mhxy_match.png'))

    # 更新公告页：列表 + 正文阅读
    feed_item = {
        'title': '2026年12月22日定期维护公告：全新资料片“筑梦成家”', 'url': 'https://xyq.163.com/wh/a.html',
        'date': '2026-12-21', 'date_text': '12/21', 'desc': '亲爱的玩家朋友：为保证服务器运行稳定，本周维护后将上线全新资料片。',
        'image': '', 'channel': '维护',
    }
    center.feed_cache['time_update'] = {'kind': 'feed', 'feed': 'time_update', 'items': [feed_item], 'note': ''}
    center.article_cache[feed_item['url']] = {
        'kind': 'article', 'url': feed_item['url'], 'title': feed_item['title'], 'date': '2026-12-21',
        'blocks': [{'type': 'h2', 'text': '本周内容'}, {'type': 'p', 'text': '全新资料片“筑梦成家”上线。'}],
        'has_body': True,
    }
    dlg.tab_buttons[1].click()
    app.processEvents()
    up = dlg.update_page
    assert dlg.page_stack.currentIndex() == 1 and up.list.count() == 1, up.list.count()
    assert '全新资料片' in up.lbl_title.text() and '本周内容' in up.browser.toPlainText()
    assert up.btn_open.isEnabled()
    up.edit_search.setText('不存在的关键词')
    app.processEvents()
    assert up.list.count() == 0 and up.empty_lbl.isVisible()
    up.edit_search.clear()
    app.processEvents()
    assert up.list.count() == 1
    dlg.grab().save(os.path.join(out, 'mhxy_hub_update.png'))

    # 活动专题页：时间服 / 畅玩服切换
    act_t = {'title': '[时间服]2027元旦活动专题', 'url': 'https://xyq.163.com/2027/yuandan/',
             'date': '2026-12-21', 'desc': '2027 元旦活动。', 'channel': '专题'}
    act_c = {'title': '[畅玩服]2027元旦专题', 'url': 'https://mhxy.163.com/2027/yuandan/',
             'date': '2026-12-21', 'desc': '畅玩服元旦活动。', 'channel': '活动专题'}
    center.feed_cache['time_activity'] = {'kind': 'feed', 'feed': 'time_activity', 'items': [act_t], 'note': ''}
    center.feed_cache['cw_activity'] = {'kind': 'feed', 'feed': 'cw_activity', 'items': [act_c], 'note': ''}
    for it in (act_t, act_c):
        center.article_cache[it['url']] = {
            'kind': 'article', 'url': it['url'], 'title': it['title'], 'date': '2026-12-21',
            'blocks': [{'type': 'p', 'text': it['desc']}], 'has_body': False,
        }
    dlg.tab_buttons[2].click()
    app.processEvents()
    act = dlg.activity_page
    assert dlg.page_stack.currentIndex() == 2 and act.list.count() == 1
    assert '时间服' in act.lbl_title.text()
    act.btn_cw.click()
    app.processEvents()
    assert act.feed_key() == 'cw_activity' and '畅玩服' in act.lbl_title.text(), act.lbl_title.text()
    assert '官方活动专题页' in act.browser.toPlainText()
    dlg.grab().save(os.path.join(out, 'mhxy_hub_activity.png'))

    # 战斗改动页：门派 / 法宝灵宝 / 召唤兽 / 其他 归一到一个类别
    center.balance_cache['time'] = {
        'server': 'time', 'server_name': '时间服', 'title': '2026年10月门派调整',
        'short': '2026年10月', 'date': '2026-10-19', 'url': 'https://xyq.163.com/news/20261012/4999_1316352.html',
        'counts': {'门派': 2, '法宝·灵宝': 1, '召唤兽': 1, '其他': 1},
        'entries': [
            {'category': '门派', 'section': '经脉、门派法术及神器、法宝调整', 'sect': '大唐官府',
             'school': '浴血豪侠', 'name': '翩鸿', 'before': '翩鸿一击伤害提高35%。',
             'after': '翩鸿一击击倒玩家单位时驱散其所有增益状态。', 'effect': '', 'extra': '',
             'server_name': '时间服', 'source_title': '2026年10月门派调整', 'source_url': 'https://xyq.163.com/news/20261012/4999_1316352.html'},
            {'category': '门派', 'section': '经脉、门派法术及神器、法宝调整', 'sect': '方寸山',
             'school': '拘灵散修', 'name': '五雷咒', 'before': '对单个目标造成法术伤害。',
             'after': '对单个目标造成法术伤害并附加封印。', 'effect': '', 'extra': '',
             'server_name': '时间服', 'source_title': '2026年10月门派调整', 'source_url': 'https://xyq.163.com/news/20261012/4999_1316352.html'},
            {'category': '法宝·灵宝', 'section': '通用法宝调整', 'sect': '', 'school': '',
             'name': '河图洛书', 'before': '仅限封印流派使用。', 'after': '封印流派、特殊流派按新规则生效。',
             'effect': '', 'extra': '【法宝类型】辅助', 'server_name': '时间服',
             'source_title': '2026年10月门派调整', 'source_url': 'https://xyq.163.com/news/20261012/4999_1316352.html'},
            {'category': '召唤兽', 'section': '召唤兽技能调整', 'sect': '', 'school': '',
             'name': '超级驱鬼', 'before': '对鬼魂术之敌伤害提高100%。', 'after': '对鬼魂术之敌伤害提高150%。',
             'effect': '', 'extra': '', 'server_name': '时间服',
             'source_title': '2026年10月门派调整', 'source_url': 'https://xyq.163.com/news/20261012/4999_1316352.html'},
            {'category': '其他', 'section': '装备特效调整', 'sect': '', 'school': '',
             'name': '专注', 'before': '法术有15%几率不消耗魔法。', 'after': '每回合15%几率进入专注。',
             'effect': '', 'extra': '说明：', 'server_name': '时间服',
             'source_title': '2026年10月门派调整', 'source_url': 'https://xyq.163.com/news/20261012/4999_1316352.html'},
        ],
    }
    dlg.tab_buttons[3].click()
    app.processEvents()
    bp = dlg.balance_page
    assert dlg.page_stack.currentIndex() == 3 and bp.list.count() == 5
    assert bp.lbl_title.text() == '翩鸿' and bp.before_text.text() and bp.after_text.text()
    # 门派下拉：两个门派选项 + 全部门派
    assert bp.combo_sect.isVisible() and bp.combo_sect.isEnabled()
    assert bp.combo_sect.count() == 3, [bp.combo_sect.itemText(i) for i in range(bp.combo_sect.count())]
    assert bp.combo_sect.itemData(1) == '大唐官府' and bp.combo_sect.itemData(2) == '方寸山'
    bp.combo_sect.setCurrentIndex(bp.combo_sect.findData('方寸山'))
    app.processEvents()
    assert bp.list.count() == 1 and bp.lbl_title.text() == '五雷咒', (bp.list.count(), bp.lbl_title.text())
    assert '1 / 5' in bp.lbl_count.text()
    dlg.grab().save(os.path.join(out, 'mhxy_balance_sect_filter.png'))
    bp.combo_sect.setCurrentIndex(0)
    app.processEvents()
    assert bp.list.count() == 5
    bp.cat_buttons['法宝·灵宝'].click()
    app.processEvents()
    assert bp.list.count() == 1 and bp.lbl_title.text() == '河图洛书', (bp.list.count(), bp.lbl_title.text())
    assert not bp.combo_sect.isVisible() and bp.combo_sect.currentIndex() == 0
    bp.edit_search.setText('不存在')
    app.processEvents()
    assert bp.list.count() == 0
    bp.edit_search.clear()
    bp.cat_buttons['全部'].click()
    app.processEvents()
    assert bp.list.count() == 5
    dlg.grab().save(os.path.join(out, 'mhxy_balance.png'))

    center.stop()
    print('UI_OK')


def test_balance_parser():
    time_html = '''
    <h2>通用法宝调整</h2>
    <p><strong>河图洛书</strong></p>
    <p><strong>【调整前】</strong>仅限封印流派使用。</p>
    <p><strong>【调整后】</strong>封印流派佩戴：封印命中率提高12%。</p>
    <p>【法宝类型】辅助</p>
    <h2>召唤兽技能调整</h2>
    <p><strong>超级驱鬼</strong></p>
    <p><strong>【调整前】</strong>伤害提高100%。</p>
    <p><strong>【调整后】</strong>伤害提高150%。</p>
    <h2>经脉、门派法术及神器、法宝调整</h2>
    <p><strong>大唐官府</strong></p>
    <table>
      <tr><td>流派</td><td>技能 / 经脉名称</td><td>效果描述</td></tr>
      <tr><td>浴血豪侠</td><td>翩鸿</td><td>【调整前】旧效果</td></tr>
      <tr><td>【调整后】新效果</td></tr>
      <tr><td>绮袖流连</td><td>对敌方5个单位发动物理攻击。</td></tr>
      <tr><td>狂怒斗兽</td><td>狂怒</td><td>每次鹰击后可能获得增幅效果。</td></tr>
      <tr><td>六道魍魉</td><td>删除</td><td>锢魂术</td></tr>
    </table>
    '''
    spec = dict(balance_api.BALANCE_SOURCES['time'])
    rows, sections = balance_api.parse_balance_html(time_html, spec)
    assert [r['category'] for r in rows] == ['门派', '门派', '门派', '门派', '法宝·灵宝', '召唤兽'], rows
    assert rows[0]['sect'] == '大唐官府' and rows[0]['school'] == '浴血豪侠'
    assert rows[0]['name'] == '翩鸿' and rows[0]['before'] == '旧效果' and rows[0]['after'] == '新效果'
    assert rows[1]['name'] == '绮袖流连' and rows[1]['school'] == '浴血豪侠' and '5个单位' in rows[1]['effect']
    assert rows[2]['school'] == '狂怒斗兽' and rows[2]['name'] == '狂怒' and '增幅' in rows[2]['effect']
    assert rows[3]['name'] == '删除 · 锢魂术' and rows[3]['effect'] == '锢魂术'
    assert rows[4]['name'] == '河图洛书' and '增加100%' not in rows[4]['before']
    assert rows[5]['name'] == '超级驱鬼' and rows[5]['after'] == '伤害提高150%。'

    cw_html = '''
    <h2>门派调整说明：</h2>
    <h3>大唐官府</h3>
    <table>
      <tr><td>大唐官府</td><td>原名称：突刺</td><td>原效果：当前气血≥90%时伤害提高5%。</td></tr>
      <tr><td>新名称：破血</td><td>新效果：消耗5%气血并随机获得一个效果。</td></tr>
    </table>
    <h2>灵宝系统</h2>
    <table><tr><td>门派</td><td>名称</td><td>效果</td></tr>
      <tr><td>大唐官府</td><td>断穹巨剑</td><td>灵元消耗：1/3/7</td></tr></table>
    <h2>帮派调整</h2><p>非战斗内容不进入本类别。</p>
    '''
    spec = dict(balance_api.BALANCE_SOURCES['cw'])
    rows, sections = balance_api.parse_balance_html(cw_html, spec)
    assert len(rows) == 2, rows
    assert rows[0]['name'] == '突刺 → 破血' and rows[0]['sect'] == '大唐官府'
    assert rows[0]['before'].startswith('当前气血') and rows[0]['after'].startswith('消耗5%')
    assert rows[1]['category'] == '法宝·灵宝' and rows[1]['sect'] == '大唐官府'
    assert '门派灵宝' in rows[1]['section']
    print('BALANCE_OK')


if __name__ == '__main__':
    test_parser()
    test_star()
    test_feed_parser()
    test_balance_parser()
    test_ui()