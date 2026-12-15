"""Shared review page context; rendering has no writes or inference side effects."""
from dataclasses import dataclass
import html
import os
from pathlib import Path


@dataclass(frozen=True)
class ReviewContext:
    title: str
    output: Path
    human: Path | None = None


@dataclass(frozen=True)
class ReviewPage:
    html: str
    summary: str


def template(name):
    return (Path(__file__).parent / 'templates' / f'{name}.html').read_text(encoding='utf-8')


def toc_link(output):
    target = Path(__file__).resolve().parents[3] / 'artifacts.html'
    return html.escape(os.path.relpath(target, output.resolve()), quote=True)
