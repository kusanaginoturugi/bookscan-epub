"""TSV contracts shared by conversion and review tools (UTF-8, named columns)."""
import csv
from pathlib import Path
import tempfile

LINES = ('page', 'line_id', 'vertical', 'box', 'final')
RUBY_ALIGNED = ('id', 'page', 'line_id', 'char_pos', 'base')
RUBY_DECISIONS = ('source', 'src_id', 'choice', 'page', 'line_id', 'char_pos',
                  'mbase', 'base', 'ruby', 'tail')
CORRECTIONS = ('id', 'page', 'line_id', 'left', 'from', 'to', 'right')
JUDGE_HUMAN = ('id', 'page', 'line_id', 'left', 'from', 'to', 'right', 'verdict')


def read_tsv(path, *, required=(), optional=True, quoting=csv.QUOTE_MINIMAL):
    """Read rows, distinguishing an optional missing file from malformed data.

    Empty strings are valid cells. Required columns must be present on every
    row; optional trailing columns retain DictReader's None values for legacy
    hand-written TSVs. An empty table with the required header is valid.
    """
    if path is None:
        if optional:
            return []
        raise ValueError('missing TSV path')
    path = Path(path)
    if optional and not path.exists():
        return []
    with path.open(encoding='utf-8', newline='') as handle:
        reader = csv.DictReader(handle, delimiter='\t', quoting=quoting)
        fields = reader.fieldnames or []
        missing = set(required) - set(fields)
        if missing:
            raise ValueError(f'{path}: missing columns: {", ".join(sorted(missing))}')
        if len(fields) != len(set(fields)):
            raise ValueError(f'{path}: duplicate column names')
        rows = []
        for row in reader:
            if None in row or any(row.get(name) is None for name in required):
                raise ValueError(f'{path}:{reader.line_num}: wrong number of cells')
            rows.append(row)
        return rows


def write_tsv(path, columns, rows, *, extrasaction='ignore', quoting=csv.QUOTE_MINIMAL):
    """Atomically replace a TSV after all rows have been serialized successfully."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', newline='',
                                         dir=path.parent, prefix=f'.{path.name}.', suffix='.tmp',
                                         delete=False) as handle:
            partial = Path(handle.name)
            writer = csv.DictWriter(handle, columns, delimiter='\t', lineterminator='\n',
                                    extrasaction=extrasaction, quoting=quoting)
            writer.writeheader()
            writer.writerows(rows)
        partial.replace(path)
    finally:
        if partial is not None:
            partial.unlink(missing_ok=True)
