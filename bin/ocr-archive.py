#!/usr/bin/env python3
"""Check OCR archives (ocr.tar.gz, yomitoku.tar.gz) by their contents before syncing.

Each archive has a manifest: work/searchable/.ocr-manifests/SLUG.STAGE.tsv, one
"path<TAB>sha256" line per file, with the archive's mtime. Comparing manifests
tells whether two machines hold the same OCR generation without downloading the
archives; tar timestamps and gzip headers do not matter.

usage:
  ocr-archive.py local ROOT
      Check that each book's expanded ocr/ and yomitoku/ match the manifest of
      its archive. Write a missing or stale manifest from the archive first.
  ocr-archive.py plan ROOT INCOMING LISTING OUT
      INCOMING/.ocr-manifests holds the remote manifests, LISTING is
      `rclone lsf -R --format pth` (tab-separated) of the remote archives and
      manifests. A remote manifest counts only when its mtime is its archive's.
      Stop on a conflict; else write to OUT the archives (SLUG/STAGE.tar.gz)
      that must be downloaded: those this machine lacks, and remote archives
      without a valid manifest whose bytes differ from the local one.
  ocr-archive.py verify ROOT STAGED
      Check the downloaded archives in STAGED against their remote manifest (or,
      without one, against this machine's files) and write their manifests to
      STAGED/.ocr-manifests.
  ocr-archive.py manifest ARCHIVE STAGE OUT
      Write the manifest of one archive.
  ocr-archive.py LOCAL_ROOT ARCHIVES_ROOT
      The older full check: every archive under ARCHIVES_ROOT against LOCAL_ROOT.
"""
import argparse
import hashlib
import os
from pathlib import Path, PurePosixPath
import sys
import tarfile

STAGES = ('ocr', 'yomitoku')
MANIFESTS = '.ocr-manifests'
CONFLICT_HELP = ('Sync stopped before copying metadata. Keep a backup of the whole book work directory; '
                 'choose one complete generation before retrying (see docs/maintenance.md).')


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


def manifest_path(root, slug, stage):
    return root / MANIFESTS / f'{slug}.{stage}.tsv'


def read_manifest(path):
    files = {}
    for line in path.read_text(encoding='utf-8').splitlines():
        name, _, sha = line.partition('\t')
        if not name or len(sha) != 64:
            raise ValueError(f'bad manifest line: {path}: {line!r}')
        files[name] = sha
    return files


def write_manifest(files, path, mtime=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_text(''.join(f'{name}\t{files[name]}\n' for name in sorted(files)), encoding='utf-8')
    if mtime is not None:
        os.utime(tmp, (mtime, mtime))
    os.replace(tmp, path)


def archives(root):
    if not root.is_dir():
        return
    for book in sorted(p for p in root.iterdir() if p.is_dir() and not p.name.startswith('.')):
        for stage in STAGES:
            yield book.name, stage, book / f'{stage}.tar.gz'


def conflict(what, other):
    raise ValueError(f'OCR generation conflict: {what} differs from {other}. {CONFLICT_HELP}')


def local(root):
    """Give every archive a manifest (with the archive's mtime); check expanded dirs against it."""
    for slug, stage, archive in archives(root):
        manifest = manifest_path(root, slug, stage)
        if archive.exists():
            mtime = archive.stat().st_mtime
            if not manifest.exists() or manifest.stat().st_mtime != mtime:
                write_manifest(archive_files(archive, stage), manifest, mtime)
        elif not manifest.exists():
            continue
        directory = archive.parent / stage
        if directory.exists() and directory_files(directory) != read_manifest(manifest):
            conflict(directory, archive if archive.exists() else manifest)


def file_md5(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'md5').hexdigest()


def plan(root, incoming, listing):
    """Return the remote archives to download, deciding from manifests and md5s only."""
    remote, times = {}, {}
    for line in listing.read_text(encoding='utf-8').splitlines():
        name, mtime, md5 = line.split('\t')
        times[name] = mtime
        parts = PurePosixPath(name).parts
        if len(parts) == 2 and parts[1] in (f'{s}.tar.gz' for s in STAGES):
            remote[name] = md5
    wanted = []
    for name in sorted(remote):
        slug, file = PurePosixPath(name).parts
        stage = file.removesuffix('.tar.gz')
        archive = root / slug / file
        theirs = manifest_path(incoming, slug, stage)
        # A manifest pushed with its archive has the archive's mtime. A different one
        # means the archive was replaced without it (an older sync-drive.sh): ignore it.
        if theirs.exists() and times.get(f'{MANIFESTS}/{theirs.name}') != times[name]:
            theirs.unlink()
        if theirs.exists():
            expected = read_manifest(theirs)
            mine = manifest_path(root, slug, stage)
            if archive.exists():  # local() has already given it a manifest
                if read_manifest(mine) != expected:
                    conflict(archive, f'the remote {name}')
                continue
            directory = root / slug / stage
            if directory.exists() and directory_files(directory) != expected:
                conflict(directory, f'the remote {name}')
            wanted.append(name)
        elif not archive.exists() or file_md5(archive) != remote[name]:
            wanted.append(name)  # no manifest yet: compare its contents after the download
    return wanted


def verify(root, staged):
    for archive in sorted(staged.glob('*/*.tar.gz')):
        stage = archive.name.removesuffix('.tar.gz')
        if stage not in STAGES:
            continue
        slug = archive.parent.name
        files = archive_files(archive, stage)
        theirs = manifest_path(staged, slug, stage)
        if theirs.exists():
            if read_manifest(theirs) != files:
                raise ValueError(f'remote archive {slug}/{archive.name} does not match its manifest; '
                                 'push it again from the machine that made it.')
        else:
            check_archive(root, staged, archive, stage, files)
        write_manifest(files, theirs, archive.stat().st_mtime)


def check_archive(local_root, archives_root, archive, stage, expected):
    local_archive = local_root / archive.relative_to(archives_root)
    # Even a newer local archive must agree: --update may keep it while
    # accepting newer TSVs from the other machine's different generation.
    if local_archive.exists() and local_archive != archive:
        if archive_files(local_archive, stage) != expected:
            raise ValueError(f'OCR generation conflict: {local_archive} differs from {archive}; '
                             'choose a complete generation before syncing (docs/maintenance.md).')
    directory = local_archive.parent / stage
    if directory.exists() and directory_files(directory) != expected:
        conflict(directory, archive)


def check(local_root, archives_root):
    for archive in sorted(archives_root.glob('*/*.tar.gz')):
        stage = archive.name.removesuffix('.tar.gz')
        if stage in STAGES:
            check_archive(local_root, archives_root, archive, stage, archive_files(archive, stage))


def main():
    args = sys.argv[1:]
    try:
        if args[:1] == ['local'] and len(args) == 2:
            local(Path(args[1]))
        elif args[:1] == ['plan'] and len(args) == 5:
            wanted = plan(Path(args[1]), Path(args[2]), Path(args[3]))
            Path(args[4]).write_text(''.join(f'{name}\n' for name in wanted), encoding='utf-8')
        elif args[:1] == ['verify'] and len(args) == 3:
            verify(Path(args[1]), Path(args[2]))
        elif args[:1] == ['manifest'] and len(args) == 4:
            archive = Path(args[1])
            write_manifest(archive_files(archive, args[2]), Path(args[3]), archive.stat().st_mtime)
        elif len(args) == 2 and not args[0] in ('local', 'plan', 'verify', 'manifest'):
            check(Path(args[0]), Path(args[1]))
        else:
            argparse.ArgumentParser(usage=__doc__).error('wrong arguments')
    except (ValueError, OSError, tarfile.TarError) as error:
        sys.exit(str(error))


if __name__ == '__main__':
    main()
