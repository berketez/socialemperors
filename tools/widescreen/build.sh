#!/usr/bin/env bash
# Rebuilds assets/flash/SocialEmpires1.4.07sec_wide.swf from SocialEmpires1.4.07sec_fixed.swf: the method bodies listed
# in methods.txt are replaced by pcode/methods_new/*.pcode (made from pcode/methods_orig by build_pcode.py).
# Needs Python 3, Java and JPEXS FFDec (https://github.com/jindrapetrik/jpexs-decompiler):
#   FFDEC_JAR=/path/to/ffdec-cli.jar tools/widescreen/build.sh [output.swf]
set -euo pipefail
WS="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$WS/../.." && pwd)"
SRC="$REPO/assets/flash/SocialEmpires1.4.07sec_fixed.swf"
OUT="${1:-$REPO/assets/flash/SocialEmpires1.4.07sec_wide.swf}"
: "${FFDEC_JAR:?set FFDEC_JAR to the path of ffdec-cli.jar (JPEXS FFDec)}"
python3 "$WS/build_pcode.py"
ARGS="$(mktemp)"
trap 'rm -f "$ARGS"' EXIT
while read -r cls method body; do
	[ -n "$cls" ] || continue
	printf '%s\n%s\n%s\n' "$cls" "$WS/pcode/methods_new/$method.pcode" "$body"
done < "$WS/methods.txt" > "$ARGS"
java -jar "$FFDEC_JAR" -replace "$SRC" "$OUT" "$ARGS"
ls -la "$OUT"
