#!/usr/bin/env python3
"""Make room on the GPU by unloading models from the local llama-server, and put them back.

The OCR models, Stockmark-OCR (about 6GB) and the judge's LLM (about 8GB) do not fit on a
12GB card next to a model that is always loaded. `free` unloads every loaded model but
--keep and notes the names in STATE; `restore` unloads the build's own LLM (also when
nothing else was noted), loads the noted models again and removes STATE. A server that is
not on this machine, or not running, is left alone.

voice-input's ASR server is moved too: when it runs on the GPU ($XDG_RUNTIME_DIR/voice-input/
asr-device says cuda), `free` switches it to the CPU with `voice-inputctl asr device cpu`
and notes its setting; `restore` puts the setting back. Voice input keeps working meanwhile.

KEEP_MODELS=1 leaves everything alone. Failures only print a warning.

usage: gpu-models.py free STATE --url URL --llm MODEL [--keep MODEL]
       gpu-models.py restore STATE --url URL --llm MODEL
"""
import argparse
import json
import os
import shutil
import subprocess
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


ASR_NOTE = 'voice-input-asr-device='


def asr_on_gpu():
    runtime = os.environ.get('XDG_RUNTIME_DIR')
    device = Path(runtime, 'voice-input', 'asr-device') if runtime else None
    return (device is not None and device.exists() and device.read_text().strip() == 'cuda'
            and shutil.which('voice-inputctl') is not None)


def asr_setting():
    config = Path(os.environ.get('XDG_CONFIG_HOME') or Path.home() / '.config', 'voice-input', 'asr-device')
    return (config.read_text().strip() if config.exists() else '') or 'auto'


def set_asr(device):
    result = subprocess.run(['voice-inputctl', 'asr', 'device', device], capture_output=True, text=True)
    if result.returncode:
        print(f'warning: voice-inputctl asr device {device}: {result.stderr.strip()}')
    return result.returncode == 0


def llama(args, noted, save):
    """Unload (free) or put back (restore) llama-server's models. Return False to keep STATE."""
    if urllib.parse.urlsplit(args.url).hostname not in ('127.0.0.1', 'localhost', '::1'):
        return True
    base = args.url.rstrip('/').removesuffix('/v1')
    try:
        now = loaded(base)
    except (OSError, ValueError, KeyError) as error:
        if args.action == 'restore' and noted:
            print(f'warning: cannot reach {base} to load {", ".join(noted)} again: {error}')
            return False  # keep STATE: the next run of the same book tries again
        return True
    try:
        if args.action == 'free':
            names = [name for name in now if name != args.keep]
            noted += [name for name in names if name != args.llm and name not in noted]
            save()
            unload(base, names)
            if names:
                print(f'[{time.strftime("%T")}] unloaded from the GPU: {", ".join(names)}')
        else:
            unload(base, [args.llm] if args.llm in now else [])
            failed = load(base, [name for name in noted if name not in now])
            back = [name for name in noted if name not in failed]
            if back:
                print(f'[{time.strftime("%T")}] loaded again: {", ".join(back)}')
            if failed:
                others = [name for name in loaded(base) if name not in noted]
                print(f'warning: could not load again: {", ".join(failed)}'
                      + (f' (also on the GPU: {", ".join(others)})' if others else ''))
    except (OSError, ValueError, KeyError) as error:
        print(f'warning: {args.action} models at {base}: {error}')
        return False
    return True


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
    if args.action == 'restore' and not args.state.exists():
        return
    lines = args.state.read_text().splitlines() if args.state.exists() else []
    asr = [line for line in lines if line.startswith(ASR_NOTE)]
    noted = [line for line in lines if not line.startswith(ASR_NOTE)]

    def save():
        args.state.write_text(''.join(f'{line}\n' for line in asr + noted))

    if args.action == 'free':
        if not asr and asr_on_gpu():
            setting = asr_setting()
            if set_asr('cpu'):
                asr = [ASR_NOTE + setting]
                print(f'[{time.strftime("%T")}] moved voice-input ASR to the CPU')
        save()  # restore runs while the file exists, to unload the build's own LLM
        llama(args, noted, save)
        return
    done = llama(args, noted, save)
    # Last, so that an auto setting finds the GPU empty again.
    if asr:
        setting = asr[0].removeprefix(ASR_NOTE)
        if set_asr(setting):
            print(f'[{time.strftime("%T")}] voice-input ASR back to {setting}')
    if done:
        args.state.unlink()


if __name__ == '__main__':
    main()
