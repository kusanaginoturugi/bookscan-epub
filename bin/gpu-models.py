#!/usr/bin/env python3
"""Make room on the GPU by unloading models from the local llama-server, and put them back.

The OCR models, Stockmark-OCR (about 6GB) and the judge's LLM (about 8GB) do not fit on a
12GB card next to a model that is always loaded. `free` unloads every loaded model but
--keep and notes the names in STATE; `restore` unloads the build's own LLM, loads the noted
models again and removes STATE. A server that is not on this machine, or not running, is
left alone, and so is everything with KEEP_MODELS=1. Failures only print a warning.

usage: gpu-models.py free STATE --url URL --llm MODEL [--keep MODEL]
       gpu-models.py restore STATE --url URL --llm MODEL
"""
import argparse
import json
import os
import time
import urllib.parse
import urllib.request
from pathlib import Path


def call(base, path, model=None, timeout=60):
    data = json.dumps({'model': model}).encode() if model else None
    request = urllib.request.Request(base + path, data, {'Content-Type': 'application/json'})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.load(response)


def loaded(base):
    """Names of the models in memory; none for a server without the router's model list."""
    return [m['id'] for m in call(base, '/v1/models', timeout=5)['data']
            if (m.get('status') or {}).get('value') in ('loaded', 'loading')]


def unload(base, names):
    for name in names:
        call(base, '/models/unload', name)
    # The memory is free only when the model's process has ended.
    end = time.monotonic() + 30
    while names and set(names) & set(loaded(base)):
        if time.monotonic() > end:
            raise OSError('models are still loaded after 30 seconds')
        time.sleep(0.5)


def load(base, names):
    """Load the models and wait for the end of it. Return those that did not make it:
    llama-server answers at once, and a full GPU shows only when the model's process dies."""
    for name in names:
        call(base, '/models/load', name)
    end = time.monotonic() + 60
    while True:
        status = {m['id']: (m.get('status') or {}).get('value') for m in call(base, '/v1/models', timeout=5)['data']}
        if 'loading' not in [status.get(name) for name in names] or time.monotonic() > end:
            return [name for name in names if status.get(name) in (None, 'unloaded', 'loading')]
        time.sleep(0.5)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('free', 'restore'))
    parser.add_argument('state', type=Path)
    parser.add_argument('--url', required=True, help='OpenAI-compatible URL, ending in /v1')
    parser.add_argument('--llm', required=True, help="the build's own LLM (never put back)")
    parser.add_argument('--keep', help='leave this model loaded')
    args = parser.parse_args()
    if os.environ.get('KEEP_MODELS'):
        return
    if urllib.parse.urlsplit(args.url).hostname not in ('127.0.0.1', 'localhost', '::1'):
        return
    base = args.url.rstrip('/').removesuffix('/v1')
    noted = args.state.read_text().splitlines() if args.state.exists() else []
    if args.action == 'restore' and not noted:
        return
    try:
        now = loaded(base)
    except (OSError, ValueError, KeyError) as error:
        if noted:
            print(f'warning: cannot reach {base} to load {", ".join(noted)} again: {error}')
        return
    try:
        if args.action == 'free':
            names = [name for name in now if name != args.keep]
            new = [name for name in names if name != args.llm and name not in noted]
            if new:
                args.state.write_text(''.join(f'{name}\n' for name in noted + new))
            unload(base, names)
            if names:
                print(f'[{time.strftime("%T")}] unloaded from the GPU: {", ".join(names)}')
        else:
            unload(base, [args.llm] if args.llm in now else [])
            failed = load(base, [name for name in noted if name not in now])
            args.state.unlink()
            back = [name for name in noted if name not in failed]
            if back:
                print(f'[{time.strftime("%T")}] loaded again: {", ".join(back)}')
            if failed:
                others = [name for name in loaded(base) if name not in noted]
                print(f'warning: could not load again: {", ".join(failed)}'
                      + (f' (also on the GPU: {", ".join(others)})' if others else ''))
    except (OSError, ValueError, KeyError) as error:
        print(f'warning: {args.action} models at {base}: {error}')


if __name__ == '__main__':
    main()
