#!/usr/bin/env python3
"""Select and sync a matched searchable PDF and EPUB, independently of mtimes."""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


def rows(path):
    with open(path, encoding='utf-8') as f:
        return list(csv.DictReader((s for s in f if not s.startswith('#')), delimiter='\t'))


def files(stem):
    if not stem or Path(stem).name != stem or '\n' in stem:
        raise ValueError(f'invalid book name: {stem!r}')
    return [f'searchable/{stem}.pdf', f'epub/{stem}.epub']


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'md5').hexdigest()


def eligible(stem, candidate, current, existing):
    if current:
        if current['source'] != candidate['source']:
            raise ValueError(f'{stem}: conflicting sources')
        if candidate['priority'] <= current['priority']:
            return False
    elif any(name in existing for name in files(stem)):
        print(f'{stem}: keeping unranked edition', file=sys.stderr)
        return False
    return True


def select(tsv, order, root):
    row, = [r for r in rows(tsv) if r['order'] == order]
    if not row.get('priority'):
        return
    priority = int(row['priority'])
    if priority <= 0:
        raise ValueError('priority must be positive')
    book, = [r for r in rows('data/bookscan-catalog.tsv') if r['source'] == row['source']]
    stem = book['title'] + (' - ' + book['author'] if book['author'] else '')
    names = files(stem)
    dest = Path('output')
    marker = dest / 'selected' / (stem + '.json')
    current = json.loads(marker.read_text()) if marker.exists() else None
    candidate = {k: row[k] for k in ('source', 'slug', 'machine', 'model', 'effort', 'order')}
    candidate.update(priority=priority, bench=root.name)
    if not eligible(stem, candidate, current, [n for n in names if (dest / n).exists()]):
        print(f'{stem}: keeping current edition')
        return
    if current and any(digest(dest / n) != current['md5'][n] for n in names):
        raise ValueError(f'{stem}: local edition modified')
    source = root / 'output'
    if any((source / n).stat().st_size == 0 for n in names):
        raise ValueError(f'{stem}: empty file')
    jar, = Path('vendor').glob('epubcheck.*/epubcheck-*/epubcheck.jar')
    subprocess.run(['java', '-jar', jar, '--failonwarnings', source / names[1]], check=True)
    marker.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest) as temp:
        staged = Path(temp)
        for name in names:
            (staged / name).parent.mkdir()
            (dest / name).parent.mkdir(exist_ok=True)
            shutil.copyfile(source / name, staged / name)
        candidate['md5'] = {n: digest(staged / n) for n in names}
        (staged / 'edition.json').write_text(json.dumps(candidate, ensure_ascii=False, indent=2) + '\n')
        for name in names:
            os.replace(staged / name, dest / name)
        os.replace(staged / 'edition.json', marker)
    print(f"{stem}: selected {row['model']} {row['effort']} ({priority})")


def listing(root):
    proc = subprocess.run(['rclone', 'lsjson', '-R', '--files-only', root], stdout=subprocess.PIPE)
    if proc.returncode == 3:
        return set()
    proc.check_returncode()
    return {item['Path'] for item in json.loads(proc.stdout)}


def read_marker(root, path):
    return json.loads(subprocess.check_output(['rclone', 'cat', f'{root}/{path}']))


def verify(root, record, names):
    for name in names:
        info = subprocess.check_output(['rclone', 'lsjson', '--stat', '--hash', '--hash-type',
                                        'md5', f'{root}/{name}'])
        if json.loads(info)['Hashes']['md5'] != record['md5'][name]:
            raise ValueError(f'{root}/{name}: edition checksum mismatch')


def sync(src, dst, options):
    incoming, existing = listing(src), listing(dst)
    markers = {n for n in incoming | existing if n.startswith('selected/') and n.endswith('.json')}
    if not markers:
        if incoming:
            subprocess.run(['rclone', 'copy', '--update', '--stats', '0', '--exclude',
                            '__pycache__/**', src, dst, *options], check=True)
        return
    normal = incoming - markers
    transfers = []
    for path in sorted(markers):
        stem = path[len('selected/'):-5]
        names = files(stem)
        normal.difference_update(names)
        if path not in incoming:
            continue
        candidate = read_marker(src, path)
        current = read_marker(dst, path) if path in existing else None
        if not eligible(stem, candidate, current, existing):
            continue
        verify(src, candidate, names)
        if current:
            verify(dst, current, names)
        transfers.append((path, names, candidate))

    def copy(paths, mode):
        subprocess.run(['rclone', 'copy', src, dst, mode, '--files-from-raw', '-',
                        '--stats', '0', *options], input=''.join(n + '\n' for n in paths),
                       text=True, check=True)

    if normal:
        copy(sorted(normal), '--update')
    for path, names, record in transfers:
        copy(names, '--checksum')
        if not {'--dry-run', '-n'}.intersection(options):
            verify(dst, record, names)
        copy([path], '--checksum')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest='action', required=True)
    pick = commands.add_parser('select')
    pick.add_argument('tsv')
    pick.add_argument('order')
    pick.add_argument('root', type=Path)
    transfer = commands.add_parser('sync')
    transfer.add_argument('src')
    transfer.add_argument('dst')
    transfer.add_argument('options', nargs=argparse.REMAINDER)
    args = parser.parse_args()
    os.chdir(Path(__file__).resolve().parent.parent)
    if args.action == 'select':
        select(args.tsv, args.order, args.root)
    else:
        sync(args.src, args.dst, args.options)
