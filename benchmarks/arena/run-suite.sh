#!/bin/sh
# Run the arena suite against one Anthropic model.
#
#   benchmarks/arena/run-suite.sh <haiku|sonnet|opus> <out-dir> <spend-cap-usd> [extra `soma arena run` flags]
#
# Examples:
#   run-suite.sh haiku  ~/.local/share/soma-arena/suite-haiku  30 --repeats 3
#   run-suite.sh sonnet ~/.local/share/soma-arena/pilot-sonnet 8  --per-category 1
#   run-suite.sh haiku  out 15 --contestants hermes --hermes-reasoning-effort low   # matched-effort arm
#
# The API key is read from SOMA_ARENA_ANTHROPIC_API_KEY (see ~/.local/share/soma-arena/arena.env);
# contestants never see it. Prices are Anthropic's list prices in USD per million tokens; the
# proxy uses them for the spend cap and the cost columns.
set -eu
model=$1 out=$2 cap=$3
shift 3
case $model in
  haiku)  id=claude-haiku-5-5  in=0.10 cached=0.01 output=0.50 ;;
  sonnet) id=claude-sonnet-5-5 in=2    cached=0.10 output=10 ;;
  opus)   id=claude-opus-5-5   in=4    cached=0.20 output=20 ;;
  *) echo "unknown model $model (haiku, sonnet, opus)" >&2; exit 2 ;;
esac
root=$(cd "$(dirname "$0")/../.." && pwd)
data=${SOMA_ARENA_DATA:-$HOME/.local/share/soma-arena}
# SOMA_ARENA_PLATFORM=bedrock runs the same models through Claude in Amazon Bedrock (the
# bedrock-mantle Messages endpoint) with a Bedrock API key in AWS_BEARER_TOKEN_BEDROCK. The global
# endpoint is priced like the Anthropic API; a regional one costs 10% more (adjust the prices).
base=https://api.anthropic.com/v1 keyenv=SOMA_ARENA_ANTHROPIC_API_KEY
if [ "${SOMA_ARENA_PLATFORM:-anthropic}" = bedrock ]; then
  base=https://bedrock-mantle.${AWS_REGION:-us-east-1}.api.aws/anthropic/v1
  keyenv=AWS_BEARER_TOKEN_BEDROCK
  id=anthropic.$id
fi
exec "${SOMA_BIN:-$root/bin/soma}" arena run \
  --base-url "$base" --model "$id" --api-key-env "$keyenv" \
  --price-in "$in" --price-cached "$cached" --price-out "$output" \
  --tier full --packs "$root/benchmarks/arena/packs" --packs "$data/packs/exercism" \
  --hermes-bin "${HERMES_BIN:-$HOME/.local/bin/hermes}" --hermes-home "$data/hermes-home/.hermes" \
  --jobs "${SOMA_ARENA_JOBS:-4}" --keep --spend-cap-usd "$cap" --out "$out" "$@"
