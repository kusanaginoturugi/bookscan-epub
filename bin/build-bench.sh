# shellcheck shell=sh disable=SC2034
# Sourced by the build launchers from the repository root.
bench_component() {
  case $1 in
    ''|*[!a-zA-Z0-9._-]*|[!a-zA-Z0-9]*) echo "invalid bench path component: $1" >&2; exit 2 ;;
  esac
}

batch_paths() {
  tsv=data/build-assignments.tsv
  dir=work/batch
  [ -n "${BENCH:-}" ] || return 0
  bench_component "$1"
  bench_component "$BENCH"
  tsv=data/bench/$BENCH/$1.tsv
  dir=bench/$1/_batch/$BENCH
  [ -f "$tsv" ] || { echo "missing $tsv" >&2; exit 2; }
  awk -F '\t' -v host="$1" '
    /^#/ || $1 == "order" {next}
    {level = ($6 == "-" || $6 == "") ? "default" : $6}
    $14 != "" && $14 !~ /^[1-9][0-9]*$/ {
      print "invalid priority at line " NR; exit 2
    }
    used[$5,level,$8]++ || source[$5,level,$9]++ {
      print "duplicate book for model and effort at line " NR; exit 2
    }
    $3 != host || $1 !~ /^[0-9]+[a-z]?$/ || seen[$1]++ {
      print "wrong machine or invalid/duplicate order at line " NR; exit 2
    }
  ' "$tsv" >&2 || exit 2
}

bench_root() { # machine model effort slug
  bench_component "$2"
  bench_component "$4"
  level=${3:--}
  [ "$level" != - ] || level=default
  bench_component "$level"
  DATA_ROOT=$PWD/bench/$1/$2/$level/$BENCH
  export DATA_ROOT
  mkdir -p "$DATA_ROOT/work" "$DATA_ROOT/output" "$DATA_ROOT/review" "$DATA_ROOT/batch" || exit 1
  for name in input vendor .venv-ndl; do
    link=$DATA_ROOT/$name
    if [ ! -L "$link" ]; then
      ln -sT "$PWD/$name" "$link" || exit 1
    fi
    [ "$(readlink "$link")" = "$PWD/$name" ] || { echo "unexpected link: $link" >&2; exit 1; }
  done
}
