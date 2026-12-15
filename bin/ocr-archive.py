#!/usr/bin/env python3
"""Check OCR archive contents before synchronizing per-book metadata.

Only regular files and directories are allowed. Compare contents, not tar
timestamps: extracted files may have different mtimes on another machine.
"""
import argparse
import hashlib
from pathlib import Path, PurePosixPath
import sys
import tarfile


def digest(stream):
    return hashlib.file_digest(stream, 'sha256').hexdigest()


def archive_files(path, stage):
    files = {}
    with tarfile.open(path, 'r:gz') as archive:
        for member in archive:
            name = PurePosixPath(member.name)
            if (name.is_absolute() or '..' in name.parts or not name.parts
                    or name.parts[0] != stage or not (member.isdir() or member.isfile())):
                raise ValueError(f'unsafe archive member: {path}: {member.name}')
            if member.isfile():
                key = str(name.relative_to(stage))
                if key in files:
                    raise ValueError(f'duplicate archive member: {path}: {member.name}')
                with archive.extractfile(member) as stream:
                    files[key] = digest(stream)
    return files


def directory_files(path):
    files = {}
    for entry in sorted(path.rglob('*')):
        if entry.is_symlink():
            raise ValueError(f'symlink in OCR directory: {entry}')
        if entry.is_file():
            with entry.open('rb') as stream:
                files[entry.relative_to(path).as_posix()] = digest(stream)
    return files


def check(local_root, archives_root):
    for archive in sorted(archives_root.glob('*/*.tar.gz')):
        stage = archive.name.removesuffix('.tar.gz')
        if stage not in ('ocr', 'yomitoku'):
            continue
        local_archive = local_root / archive.relative_to(archives_root)
        expected = archive_files(archive, stage)
        # Even a newer local archive must agree: --update may keep it while
        # accepting newer TSVs from the other machine's different generation.
        if local_archive.exists() and local_archive != archive:
            if archive_files(local_archive, stage) != expected:
                raise ValueError(f'OCR generation conflict: {local_archive} differs from {archive}; '
                                 'choose a complete generation before syncing (docs/maintenance.md).')
        directory = local_archive.parent / stage
        if directory.exists() and directory_files(directory) != expected:
            raise ValueError(
                f'OCR generation conflict: {directory} differs from {archive}. '
                'Sync stopped before copying metadata. Keep a backup of the whole book work directory; '
                'choose one complete generation before retrying (see docs/maintenance.md).')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('local_root', type=Path)
    parser.add_argument('archives_root', type=Path)
    args = parser.parse_args()
    try:
        check(args.local_root, args.archives_root)
    except (ValueError, OSError, tarfile.TarError) as error:
        sys.exit(str(error))


if __name__ == '__main__':
    main()
