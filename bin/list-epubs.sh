#!/bin/sh
# List the finished EPUBs with their original PDF and build date in
# data/epub-list.tsv. The date is the modification time of
# output/epub/書名 - 著者.epub (the last build; sync-drive.sh keeps it).
# Run after bin/sync-drive.sh pull so output/epub/ has every book.
#
# usage: bin/list-epubs.sh [OUTPUT_TSV]
set -eu

cd "$(dirname "$0")/.."
out=${1:-data/epub-list.tsv}
tmp=$out.tmp

for f in output/epub/*.epub; do
  [ -e "$f" ] || continue
  name=$(basename "$f" .epub)
  # Work dir as a fallback slug: work/epub/SLUG/書名 - 著者.txt
  guess=$(for t in work/epub/*/"$name.txt"; do [ -e "$t" ] && basename "$(dirname "$t")"; done | head -n 1)
  printf '%s\t%s\t%s\n' "$(date -r "$f" +%F)" "$name" "${guess:--}"
done | awk -F'\t' -v OFS='\t' '
  NR == FNR { if (FNR > 1) { src[$2] = $1; author[$2] = $3 }; next }
  FNR == 1 { print "source", "slug", "title", "author", "epub_date" }
  {
    name = $2; title = name; sub(/ - [^-]*$/, "", title)
    if (!(title in src)) { print "no catalog entry: " name > "/dev/stderr"; bad = 1; next }
    print src[title], $3, title, author[title], $1
  }
  END { exit bad }
' data/bookscan-catalog.tsv - > "$tmp.body" || { rm -f "$tmp.body"; exit 1; }

# Prefer the slug in data/epub-books.tsv (source → slug); else keep the work dir guess.
awk -F'\t' -v OFS='\t' '
  NR == FNR { if ($1 !~ /^#/ && $1 != "source") slug[$1] = $2; next }
  FNR == 1 { print; next }
  { if ($1 in slug) $2 = slug[$1]; print }
' data/epub-books.tsv "$tmp.body" | { IFS= read -r head; printf '%s\n' "$head"; sort -t "$(printf '\t')" -k5,5 -k3,3; } > "$tmp"
rm -f "$tmp.body"
mv "$tmp" "$out"
echo "$(($(wc -l < "$out") - 1)) books -> $out"
