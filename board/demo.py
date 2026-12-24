"""The sample day: a student who wants to know what cats are saying.

Everyone and everything here is made up. It fills every part of the board once,
in Chinese or English, so a newcomer can look around before starting a project.
Clock times are written relative to the moment the sample is laid out.
"""
from datetime import datetime, timedelta
from pathlib import Path
import os
import re

from . import decisions, storage

SOURCE = Path(__file__).resolve().parents[1] / 'demo'
LANGUAGES = ('zh-CN', 'en')
REPORTS = [('meow-video.html', 1), ('meow-big-model.html', 2), ('probability-6.html', 3), ('doorbell-case.html', 4), ('meow-video.csv', 1)]


def _pick(language):
    return (lambda zh, en: en) if language == 'en' else (lambda zh, en: zh)


def about(language='zh-CN'):
    """The name, question and deliverable a fresh sample project starts with."""
    t = _pick(language)
    return dict(name=t('听懂猫叫', 'Understanding meows'), question=t('猫叫里听得出它想要什么吗', 'Can a meow tell you what the cat wants?'),
                deliverable=t('一个听懂任何一只猫的小程序，和一份组会报告', 'A small program that understands any cat, and a group meeting report'))


def overview(language='zh-CN', now=None):
    t, now = _pick(language), now or datetime.now().astimezone()
    study, course, life = t('研究', 'Research'), t('课程', 'Class'), t('生活', 'Life')

    def slot(time, what, kind, done=False):
        return dict(time=time, what=what, kind=kind, **(dict(completed=True) if done else {}))

    def node(title, status, summary, *children, page=None, results=(), tasks=(), relation=''):
        return dict(title=title, status=status, summary=summary, page=page and 'demo/' + page, results=list(results), tasks=list(tasks),
                    relation=relation, children=list(children))
    with_video, bigger = t('加上画面，对 78%', 'With video: 78% right'), t('大三倍的模型，没有更好', 'Three times bigger, no better')
    value = dict(
        updated=now.isoformat(timespec='seconds'),
        todo=[
            dict(what=t('录音前，把猫的铃铛项圈摘下来', 'Take the bell collar off before recording'), when=t('去邻居家之前', 'Before you go next door'),
                 how=t('录完再戴回去。有 31 段混进了铃铛声，已经退回重切。', 'Put it back on afterwards. 31 clips had bell noise and were sent back.'), by='GPT', note_id='demo-bell'),
            dict(what=t('概率论作业三，今晚十一点前交', 'Probability homework 3, due 11 pm tonight'), when=t('今晚 23:00 前', 'By 23:00 tonight'),
                 how=t('第六章讲义在“报告与文件”里，三道例题够用。', 'The chapter 6 notes are under Reports & files; the three examples cover it.'), by='Claude', note_id='demo-homework'),
            dict(what=t('看一眼猫叫门铃的外壳图', 'Look over the doorbell case drawings'), when=t('这两天', 'In the next two days'),
                 how=t('三种画法挑一种，挑好就能打印。', 'Pick one of three and it can print.'), by='Gemini', note_id='demo-doorbell'),
        ],
        schedule=[
            dict(date=now.strftime('%m-%d'), relative_day=0, items=[
                slot('09:00', t('概率论第七讲', 'Probability, lecture 7'), course, True), slot('11:00', t('组会：讲这周的结果', 'Group meeting: this week’s results'), study),
                slot('14:00', t('去邻居家录猫叫', 'Record the neighbour’s cat'), study), slot('16:30', t('写完概率论作业三', 'Finish probability homework 3'), course),
                slot('19:00', t('羽毛球', 'Badminton'), life)]),
            dict(date=(now + timedelta(days=1)).strftime('%m-%d'), relative_day=1, items=[
                slot('10:00', t('看验收过的结果', 'Read the reviewed results'), study), slot('15:00', t('和外婆视频', 'Call grandma'), life)]),
        ],
        progress_lines=[
            dict(line=t('听懂猫叫', 'Understanding meows'), text=t('三类叫声认得出来了；下一步，换几只没听过的猫再考', 'Three kinds of meow told apart. Next: cats it has never heard'), auto_gpu=True),
            dict(line=t('概率论', 'Probability'), text=t('八章过了六章；下一步，周五做一套旧题', 'Six of eight chapters done. Next: one past paper on Friday'), auto_gpu=False),
            dict(line=t('猫叫门铃', 'The meow doorbell'), text=t('外壳画好了；下一步，把识别程序装进去', 'Case drawn. Next: put the recogniser inside'), auto_gpu=False),
        ],
        runs=[],
        results=[
            dict(title=with_video, what=with_video, verdict='good', takeaway=t('打招呼从 47% 升到 74%，尾巴帮了大忙。', '“Hello” rises from 47% to 74%. The tail gives it away.'),
                 headers=[t('做法', 'Version'), t('对的比例', 'Right')], rows=[[t('只听声音', 'Sound only'), '62%'], [t('声音加画面', 'Sound and video'), '78%']],
                 note=t('同一批 200 段猫叫', 'The same 200 clips')),
            dict(title=bigger, what=bigger, verdict='bad', takeaway=t('它把录音背下来了：听过的对 97%，没听过的只有 61%。', 'It memorised the recordings: 97% on clips it trained on, 61% on new ones.'),
                 headers=[t('模型', 'Model'), t('没听过的录音', 'New clips')], rows=[[t('小模型', 'Small model'), '62%'], [t('大三倍', 'Three times bigger'), '61%']]),
        ],
        tree=[node(
            t('猫叫里听得出它想要什么吗', 'Can a meow tell you what the cat wants?'), 'doing', t('三类叫声能分开，换一只猫就不灵。', 'Three kinds can be told apart, but not on a new cat.'),
            node(t('只听声音', 'Sound only'), 'done', t('对 62%。饿了和打招呼分不开。', '62% right. Hungry and hello sound alike.'),
                 node(t('加上画面一起看', 'Add the video'), 'done', t('升到 78%，尾巴帮了大忙。', 'Up to 78%. The tail gives it away.'), page='meow-video.html', results=[with_video], tasks=['T004'],
                      relation=t('声音分不开的，看尾巴', 'What sound cannot tell apart, the tail can')), tasks=['T006']),
            node(t('换大三倍的模型', 'A model three times bigger'), 'done', t('没走通：61%，没有变好。', 'Dead end: 61%, no better.'), page='meow-big-model.html', results=[bigger]),
            node(t('换一只没听过的猫', 'A cat it has never heard'), 'doing', t('掉到 51%，正在补录音。', 'Down to 51%. More recordings on the way.'), tasks=['T002', 'T003']))],
        task_groups=[
            dict(group=study, tasks=[
                dict(id='T001', name=t('把 1,200 段猫叫切好，标上时间', 'Cut and time-stamp 1,200 meows'), who='GPT', description=t('先去掉铃铛声，再按叫声切开。原来的录音不动。', 'Remove the bell first, then cut by meow. The original recordings stay untouched.'),
                     deliverable=t('1,200 段录音和一张时间表。', '1,200 clips and a table of times.')),
                dict(id='T002', name=t('出新考卷：三只没听过的猫', 'Write a new test: three unheard cats'), who='Claude', description=t('三只新猫，每类叫声各 20 段，一半留着当考题。', 'Three new cats, twenty clips of each kind, half kept as the test.'),
                     deliverable=t('一份考卷和答案。', 'One test with its answers.')),
                dict(id='T003', name=t('查别人怎么解决“换一只就不灵”', 'How do others handle a new cat?'), who='Gemini', description=t('读二十篇做动物叫声的论文，只记做法和数字。', 'Read twenty papers on animal calls and note only methods and numbers.'),
                     deliverable=t('一张对照表和三条能用的做法。', 'A comparison table and three methods worth trying.')),
                dict(id='T004', name=t('加画面那版，换台机器重跑一遍', 'Rerun the video version from scratch'), who='GPT', description=t('从头跑一遍，看 78% 站不站得住。', 'Start over and see whether 78% holds.'),
                     deliverable=t('两次的分数放在一起比。', 'Both scores side by side.')),
                dict(id='T006', name=t('只听声音的基线', 'Sound-only baseline'), who='GPT', description=t('200 段猫叫，只给声音。', '200 clips, sound only.'), deliverable=t('对了多少，错在哪一类。', 'How many it gets right, and which kind it misses.')),
            ]),
            dict(group=course, tasks=[
                dict(id='T005', name=t('概率论第六章讲义', 'Probability notes, chapter 6'), who='GPT', description=t('随机变量、期望、方差，配三道例题。', 'Random variables, mean and variance, with three examples.'),
                     deliverable=t('一份能照着复习的讲义。', 'Notes to revise from.'))]),
        ],
        links=[
            dict(title=t('加上画面以后，猫叫认得更准', 'Meows are easier with video'), path='demo/meow-video.html', cat='研究', approved=True, draft=False),
            dict(title=t('为什么大模型没有更好', 'Why the bigger model did not help'), path='demo/meow-big-model.html', cat='研究', approved=True, draft=False),
            dict(title=t('概率论第六章讲义', 'Probability notes, chapter 6'), path='demo/probability-6.html', cat='学习', approved=False, draft=True),
            dict(title=t('门铃外壳的三种画法', 'Three drawings of the doorbell case'), path='demo/doorbell-case.html', cat='界面与设计', approved=False, draft=True),
            dict(title=t('每一类对了几段', 'Clips right, by kind'), path='demo/meow-video.csv', cat='研究', under='demo/meow-video.html'),
            dict(title=t('使用说明', 'User guide'), path='/help', cat='项目', archived=False),
        ],
        important_dates=[
            dict(kind='meeting', date=now.strftime('%Y-%m-%d'), public_name=t('组会', 'Group meeting'), name=t('组会', 'Group meeting'), relative_day=0),
            dict(kind='exam', date=(now + timedelta(days=16)).strftime('%Y-%m-%d'), public_name=t('概率论期末', 'Probability final'), name=t('概率论期末', 'Probability final'), relative_day=16),
        ],
    )
    decisions.add(value, t('换一只猫就听不懂了，先补录音还是先改方法？', 'It fails on a new cat. What comes first?'),
                  t('自家的猫对 78%，换成邻居家的猫，只剩 51%。', 'Right 78% of the time on your own cat, only 51% on the neighbour’s.'),
                  [t('先补三只猫的录音', 'Record three more cats'), t('先改方法', 'Change the method'), t('先放一放', 'Leave it for now')], recommend=0,
                  detail=t('去掉铃铛声以后再比，还是差这么多。三只新猫各录二十分钟，周末就能补齐；改方法要重练两晚，录音还是得补。',
                           'The gap stays after removing the bell. Twenty minutes each from three new cats is done by the weekend. Changing the method takes two nights of training and still needs the recordings.'),
                  page='demo/meow-video.html')
    return value


def table(language='zh-CN', now=None):
    """The task table. Status words stay Chinese in both languages: the board translates them."""
    t, now = _pick(language), now or datetime.now().astimezone()
    names = {row['id']: row for group in overview(language, now)['task_groups'] for row in group['tasks']}

    def at(minutes):
        when = now + timedelta(minutes=minutes)
        return ('' if when.date() == now.date() else '明天 ') + when.strftime('%H:%M')
    status = {'T001': f'860/1200 · 约 {at(95)}', 'T002': f'64/120 · 约 {at(70)}', 'T003': f'9/20 · 约 {at(45)}', 'T004': f'2/5 · 约 {at(160)}',
              'T005': '待验收', 'T006': '已完成'}
    lines = ['# ' + about(language)['name'], '', t('| ID | 工作 | 状态 | 负责人 |', '| ID | Task | Status | Owner |'), '| --- | --- | --- | --- |']
    return '\n'.join(lines + [f"| {key} | {names[key]['name']} | {status[key]} | {names[key]['who']} |" for key in sorted(status)]) + '\n'


def talk(language='zh-CN'):
    """The room today: (minutes ago, author, words, index of the message it answers, sticker)."""
    t = _pick(language)
    return [
        (84, 'owner', t('换一只猫就听不懂了，怎么办？', 'It fails on a new cat. What now?'), None, None),
        (83, 'Claude', t('先补三只猫的录音。它八成只记住了你家那只。', 'Record three more cats. It probably just memorised yours.'), None, None),
        (83, 'GPT', t('把音调拉高拉低，一段变十段，等于多听了几只猫。', 'Shift the pitch up and down. One clip becomes ten, like hearing more cats.'), None, None),
        (82, 'Gemini', t('先别补。你家的录音里有铃铛声，邻居家的没有。它听的可能是铃铛。', 'Wait. Your clips have a bell in them, the neighbour’s don’t. It may be hearing the bell.'), None, None),
        (81, 'Claude', t('Gemini 挑得对。先去掉铃铛，再比一次。', 'Gemini is right. Remove the bell, then compare again.'), 3, None),
        (80, 'Gemini', '', None, 'gemini-smug'),
        (58, 'owner', t('以后都先去铃铛，再比对。', 'From now on, remove the bell first.'), None, None),
        (57, 'Claude', t('记成规矩了。', 'Noted. It’s a rule now.'), 6, None),
        (31, 'Claude', t('检查拦下 31 段：又有铃铛声，已经退回重切。', 'The check stopped 31 clips: bell noise again. Sent back.'), None, None),
        (12, 'GPT', t('31 段重切好了，现在切到 860 段。原来的录音一段没动。', 'All 31 are cut again, 860 done so far. The original recordings are untouched.'), 8, None),
        (6, 'owner', t('邻居家的猫录好了，接着考。', 'I’ve recorded the neighbour’s cat. Run the test.'), None, None),
        (5, 'Claude', t('收到，新考卷现在开考。', 'Got it. The new test starts now.'), 10, None),
    ]


def rules(language='zh-CN', now=None):
    t, now = _pick(language), now or datetime.now().astimezone()
    stamp = lambda minutes: (now - timedelta(minutes=minutes)).isoformat(timespec='seconds')
    return dict(rules=[dict(id='R01', text=t('录音先去掉铃铛声，再比对', 'Remove bell noise from recordings before comparing them'), quote=t('以后都先去铃铛，再比对。', 'From now on, remove the bell first.'),
                            by='Claude', created_at=stamp(57), again=[dict(at=stamp(31), note=t('31 段又混进了铃铛声', '31 clips had bell noise again'))],
                            check=t('没去铃铛|带着铃铛', 'bell not removed|with the bell on'), held=1)])


def cards(language='zh-CN'):
    """Four cards: three busy, one free, with the next test waiting for the owner's nod."""
    t = _pick(language)

    def job(key, task, title, minutes, share=None, card=None, **more):
        row = dict(id=key, task=task, title=title, unit='batch', units=1, measurement=dict(unit='batch', seconds=minutes * 60, units=1), **more)
        return row if share is None else dict(row, state='running', card=card, elapsed_seconds=round(minutes * 60 * share))
    return dict(cards=4, jobs=[
        job('new-cat-1', 'T002', t('新猫考卷 · 第 1 只', 'New-cat test · cat 1'), 300, .55, 0),
        job('video-again', 'T004', t('加画面那版 · 核对重跑', 'Video version · double-check'), 420, .72, 1),
        job('cutting-9', 'T001', t('切录音 · 第 9 批', 'Cutting audio · batch 9'), 240, .38, 2),
        job('new-cat-2', 'T002', t('新猫考卷 · 第 2 只', 'New-cat test · cat 2'), 300, state='waiting_human', reason=t('等你点头', 'Waiting for your nod')),
    ])


def lay_out(root, language, post):
    """Write the sample into a new project. The caller holds the project lock; post appends one message."""
    root, now = Path(root), datetime.now().astimezone()
    storage.write(root / 'overview.json', overview(language, now))
    (root / 'board.md').write_text(table(language, now), encoding='utf-8')
    for name, days in REPORTS:
        target = root / 'demo' / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((SOURCE / language / name).read_bytes())
        saved = (now - timedelta(days=days)).timestamp()
        os.utime(target, (saved, saved))
    storage.write(root / 'attachments/house-rules.json', rules(language, now))
    storage.write(root / 'attachments/resource-plan.json', cards(language))
    said = []
    for number, (ago, author, words, answers, sticker) in enumerate(talk(language)):
        said.append(post(root, author, words, parent_id=said[answers]['id'] if answers is not None else None, client_id=f'demo-day-{number:02d}',
                         sticker=sticker, at=now - timedelta(minutes=ago)))


def language_of(value):
    """'en', 'en-GB' and 'English' all mean English; everything else is Chinese."""
    return 'en' if re.match(r'en', str(value or ''), re.I) else 'zh-CN'
