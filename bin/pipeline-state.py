#!/usr/bin/env python3
"""Inspect stage contracts, decide whether to run, and record verified completion."""
import argparse
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import sys

from bookscan.pipeline import Context, fingerprint, stages, VOICING_CODE, JUDGE_CODE, COMMON_CODE

# Retain the content-key CLI introduced before stage orchestration was extracted.
STAGES = {'voicing': VOICING_CODE, 'judge': JUDGE_CODE,
          'text': ('rebuild-text-layer.py',), 'final': ('finalize-trial-pdf.py',),
          'proofread': (*JUDGE_CODE, 'build-proofread-sample.py', 'bookscan/review/proofread.py',
                        'bookscan/review/templates/proofread.html')}


def stage_main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('needed', 'record', 'explain', 'status'))
    parser.add_argument('stage', nargs='?')
    parser.add_argument('--work', type=Path, required=True)
    for name in ('bin', 'review', 'text', 'final', 'original', 'ndl-src'):
        parser.add_argument('--' + name, type=Path)
    for name in ('glossary', 'model', 'url', 'prompt', 'series', 'title'):
        parser.add_argument('--' + name)
    for name in ('judge', 'yomitoku', 'stockmark'):
        parser.add_argument('--' + name, choices=('on', 'off'))
    args = parser.parse_args(argv)
    work = args.work.resolve()
    saved = {}
    path = work / f'{args.stage or "text"}.state.json'
    if args.action in ('status', 'explain') and path.exists():
        try:
            saved = json.loads(path.read_text()).get('context', {})
        except (ValueError, OSError):
            pass
    root = work.parent.parent.parent
    defaults = dict(work=work, bin=Path(__file__).resolve().parent,
                    review=root / 'review' / work.name, text=work / 'text-unfinalized.pdf',
                    final=work / 'final.pdf', original=work / 'original-head.pdf',
                    ndl_src=root / 'vendor/ndlocr-lite/src')
    values = {**defaults, **saved, 'work': work}
    for name in Context.__dataclass_fields__:
        value = getattr(args, name, None)
        if value is not None:
            values[name] = value
    for name in ('work', 'bin', 'review', 'text', 'final', 'original', 'ndl_src'):
        values[name] = Path(values[name]).resolve()
    ctx = Context(**values)
    definitions = stages(ctx)
    try:
        if args.action == 'status':
            print(json.dumps([stage.explain() for stage in definitions.values()], ensure_ascii=False, indent=2))
            return
        if args.stage not in definitions:
            parser.error('choose a stage: ' + ', '.join(definitions))
        stage = definitions[args.stage]
        if args.action == 'record':
            stage.record({key: str(value) if isinstance(value, Path) else value for key, value in asdict(ctx).items()})
        elif args.action == 'needed':
            print('run' if stage.explain()['needed'] else 'keep')
        else:
            print(json.dumps(stage.explain(), ensure_ascii=False, indent=2))
    except (OSError, ValueError) as error:
        parser.error(str(error))


def main():
    if len(sys.argv) > 1 and sys.argv[1] in ('needed', 'record', 'explain', 'status'):
        return stage_main(sys.argv[1:])
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--stage', choices=STAGES)
    parser.add_argument('--bin', type=Path, default=Path(__file__).resolve().parent)
    parser.add_argument('--identity', default='')
    parser.add_argument('paths', nargs='*', type=Path)
    args = parser.parse_args()
    paths = args.paths
    if args.stage:
        paths += [args.bin / name for name in (*STAGES[args.stage], *COMMON_CODE)]
    print(hashlib.sha256((args.identity + fingerprint(paths)).encode()).hexdigest())


if __name__ == '__main__':
    main()
