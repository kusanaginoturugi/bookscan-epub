"""Per-call counts only. Never store prompts, replies or server URLs."""
import json
from pathlib import Path
import time
from urllib.parse import urlsplit

_log = None


def configure(directory, stage):
    global _log
    _log = Path(directory) / (stage + '-usage.jsonl')


def read_reply(response, url, model):
    reply = json.load(response)
    if _log is not None:
        usage = reply.get('usage') or {}
        row = dict(time=int(time.time()), model=model,
                   local=urlsplit(url).hostname in ('127.0.0.1', 'localhost', '::1'),
                   input=usage.get('prompt_tokens'), output=usage.get('completion_tokens'))
        _log.parent.mkdir(parents=True, exist_ok=True)
        with _log.open('a', encoding='utf-8') as handle:
            handle.write(json.dumps(row) + '\n')
    return reply
