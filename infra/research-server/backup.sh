#!/usr/bin/env bash
# A copy of the data in the private bucket (every version is kept 60 days). Never deletes there.
set -eu
[ -f /var/lib/research/.restored ] || exit 0
exec /snap/bin/aws s3 sync --only-show-errors --region eu-west-2 --exclude "_cache/*" --exclude "_trace/*" \
  /var/lib/research/data s3://climbing-agent-research-166832185275/data
