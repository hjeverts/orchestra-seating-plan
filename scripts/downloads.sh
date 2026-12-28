#!/usr/bin/env bash
# Shows how often each release was downloaded from GitHub, and keeps the numbers of every day it is
# run in a CSV file. GitHub itself only gives the total up to now.
#
#   scripts/downloads.sh           record the numbers of today and show them
#   scripts/downloads.sh --quiet   only record, for running it automatically
#
# Needs the GitHub command line tool (gh), signed in. The file is downloads.csv in
# ~/.local/share/orchestra-seating-downloads; set DOWNLOADS_FILE for another place.
set -euo pipefail

repo=hjeverts/orchestra-seating-plan
file=${DOWNLOADS_FILE:-${XDG_DATA_HOME:-$HOME/.local/share}/orchestra-seating-downloads/downloads.csv}

fail() { echo "Error: $*" >&2; exit 1; }

quiet=false
case "${1:-}" in
    "") ;;
    --quiet) quiet=true ;;
    -h|--help) sed -n '2,9p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) fail "unknown argument $1" ;;
esac
command -v gh >/dev/null || fail "gh is not installed; see https://cli.github.com"

# One line per download, newest release first. Drafts and the checksums say nothing about users.
today=$(date +%F)
rows=$(gh api --paginate "repos/$repo/releases" --jq '
    .[] | select(.draft | not) | .tag_name as $tag | .assets[] | select(.name != "SHA256SUMS")
    | "'"$today"',\($tag),\(.name),\(.download_count)"') || fail "GitHub did not give the numbers"
[[ -n "$rows" ]] || fail "GitHub gave no downloads"

# Running it again on the same day replaces the numbers of that day. The new file is complete
# before it takes the place of the old one, so stopping halfway loses nothing.
mkdir -p "$(dirname "$file")"
new=$(mktemp "$file.XXXXXX")
trap 'rm -f "$new"' EXIT
{
    echo "date,version,file,downloads"
    if [[ -f "$file" ]]; then awk -F, -v today="$today" 'NR > 1 && $1 != today' "$file"; fi
    echo "$rows"
} >"$new"
mv "$new" "$file"
if $quiet; then exit 0; fi

# "New" is the difference with the last earlier day in the file.
awk -F, -v today="$today" '
    NR == 1 { next }
    $1 != today { if ($1 != before) { split("", old); before = $1 } old[$2] += $4; next }
    {
        if (!($2 in total)) versions[++count] = $2
        system_name = $3 ~ /linux/ ? "linux" : $3 ~ /win/ ? "windows" : "macos"
        number[$2, system_name] += $4
        total[$2] += $4
    }
    function line(name, linux, windows, macos, all, added) {
        printf "%-10s %7s %8s %7s %7s", name, linux, windows, macos, all
        if (before != "") printf " %7s", added
        print ""
    }
    END {
        line("Version", "Linux", "Windows", "macOS", "Total", "New")
        for (i = 1; i <= count; i++) {
            v = versions[i]
            line(v, number[v, "linux"] + 0, number[v, "windows"] + 0, number[v, "macos"] + 0,
                 total[v], "+" (total[v] - old[v]))
            linux += number[v, "linux"]; windows += number[v, "windows"]
            macos += number[v, "macos"]; all += total[v]; added += total[v] - old[v]
        }
        line("All", linux, windows, macos, all, "+" added)
        if (before != "") print "\nNew: since " before
    }' "$file"
echo
echo "Kept in $file"
