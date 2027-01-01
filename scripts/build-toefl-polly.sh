#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
export AWS_PROFILE="${AWS_PROFILE:-personal}"
export AWS_REGION="${AWS_REGION:-${AWS_DEFAULT_REGION:-ap-northeast-1}}"

split=${1-all}
out=output/TOEFL_100_CORE_PHRASES
if [ "$#" -gt 1 ]; then
  echo "使い方: $0 [5|10|all]" >&2
  exit 2
fi
case "$split" in
  all) ;;
  5|10) out="$out/by-$split" ;;
  *) echo "使い方: $0 [5|10|all]" >&2; exit 2 ;;
esac

exec poetry run python -m study_audio build data/TOEFL_100_CORE_PHRASES.csv \
  --en-engine polly --en-voice Joanna --mode listen --split "$split" \
  --out "$out"
