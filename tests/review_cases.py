"""Synthetic review data shared by renderer regression tests."""
from pathlib import Path
from bookscan.review.common import ReviewContext

ROOT = Path(__file__).resolve().parents[1]


def cases():
    view = ReviewContext('架空の本 <&>', ROOT / 'review/refactor-fixture',
                         ROOT / 'work/refactor-fixture/human choices.tsv')
    key = ('バス', 'パス')
    place = (0, 0, 2)
    voicing = dict(
        lines=[dict(page=1, text='バス')], order=[key],
        pairs={key: {'yomi': {(0, 0): 'パス'}, 'stock': {}}},
        occurrences={'バス': [place], 'パス': []}, human={key: 'パス'},
        auto={key: 'both'}, auto_source={key: 'llm'}, notes={key: '注記 <&>'},
        fixes={place: ('パス', 'auto-margin')}, fix_items=[('バス→パス', [place])],
        fix_sources={'バス→パス': {'auto-margin'}}, fix_verdicts={'バス→パス': 'reject'},
        examples={key: [place], ('fix:', 'バス→パス'): [place]}, yomitoku={1: 'パス'}, stockmark={})
    items = []
    for n, decision in enumerate(('split', 'yomitoku', 'ndl')):
        items.append(dict(id=f'h{n}', page=1, line_id=n, index=n, start=0, end=1,
                          left='', ndl='ヘ', yomitoku='へ', right='行く', line='ヘ行く',
                          first='A', second='A', decision=decision, model='synthetic',
                          human_snippet='へ行く'))
    items[1].update(first='rule-crop', reason='人工テスト <&>')
    judge = dict(items=items, human={'h2': {'verdict': 'custom', 'to': 'へ', 'propagated': 'word'}},
                 lines=[dict(page=1, text='ヘ行く')] * 3, counts={'judge': 3, 'same': 2}, model='fake-model')
    proofread = dict(picked=[dict(id='p1', page=1, line_id=2, final='東京', raw='東亰',
                                 yomitoku='東京', margin='東亰')],
                     eligible=20, seed=123, human={'p1': {'truth': '東京', 'choice': 'set'}},
                     low_maps={'p1': {1: ('亰', 0.25)}})
    return view, dict(voicing=voicing, judge=judge, proofread=proofread)
