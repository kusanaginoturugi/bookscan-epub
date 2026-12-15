#!/usr/bin/env python3
"""Check the local build environment without starting OCR, Docker or LLM servers."""
import argparse
import importlib.metadata
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cuda', action='store_true', help='also check the CUDA package snapshot and ONNX provider')
    args = parser.parse_args()
    failed = []

    def report(name, ok, detail):
        print(f'{"OK" if ok else "FAIL"} {name}: {detail}')
        if not ok:
            failed.append(name)

    report('Python', sys.version_info[:2] == (3, 12), sys.version.split()[0] + ' (snapshot: 3.12)')
    for line in (ROOT / 'requirements/cuda.lock').read_text().splitlines():
        if not line or line.startswith('#'):
            continue
        name, expected = line.split('==')
        if not args.cuda and (name.startswith('nvidia-') or name == 'onnxruntime-gpu'):
            continue
        try:
            actual = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            actual = 'missing'
        report(name, actual == expected, f'{actual} (snapshot: {expected})')
    if not args.cuda:
        found = []
        for name in ('onnxruntime', 'onnxruntime-gpu'):
            try:
                found.append(f'{name}=={importlib.metadata.version(name)}')
            except importlib.metadata.PackageNotFoundError:
                pass
        report('ONNX Runtime', len(found) == 1, ', '.join(found) or 'missing')
    else:
        try:
            import onnxruntime
            providers = onnxruntime.get_available_providers()
            report('CUDA provider', 'CUDAExecutionProvider' in providers,
                   f'{providers} (GPU inference itself is not tested)')
        except ImportError as error:
            report('CUDA provider', False, str(error))
    for name in ('pdftoppm', 'pdfinfo', 'rclone', 'docker', 'curl', 'tar'):
        executable = shutil.which(name)
        report(name, executable is not None, executable or 'missing')
    java21 = Path('/usr/lib/jvm/java-21-openjdk/bin/java')
    java = os.environ.get('JAVA') or (str(java21) if java21.exists() else 'java')
    try:
        result = subprocess.run([java, '-version'], capture_output=True, text=True, timeout=10)
        version = (result.stderr or result.stdout).splitlines()[0]
        import re
        match = re.search(r'version "(\d+)', version)
        report('Java', result.returncode == 0 and bool(match) and int(match[1]) >= 21, version)
    except (OSError, subprocess.TimeoutExpired, IndexError) as error:
        report('Java', False, str(error))
    data = Path(os.environ.get('DATA_ROOT', ROOT))
    for name in ('ndlocr-lite', 'AozoraEpub3'):
        directory = data / 'vendor' / name
        result = subprocess.run(['git', '-C', str(directory), 'rev-parse', 'HEAD'], capture_output=True, text=True)
        report(name, result.returncode == 0, result.stdout.strip() or f'missing checkout: {directory}')
    for name in ('AozoraEpub3/AozoraEpub3.jar', '.venv-yomitoku/bin/yomitoku'):
        path = data / 'vendor' / name
        report(name, path.is_file(), str(path))
    return bool(failed)


if __name__ == '__main__':
    sys.exit(main())
