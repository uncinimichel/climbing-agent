#!/usr/bin/env bash
# Before every start (as root): the newest app, its settings, and on a new server the data.
set -eu
R=eu-west-2; P=/climbing-agent/research; D=/var/lib/research; B=s3://climbing-agent-research-166832185275/data
aws=/snap/bin/aws
get() { $aws ssm get-parameter --region $R --name "$P/config/$1" --query Parameter.Value --output text; }

url=$(get APP_BUNDLE); name=$(basename "$url" .zip)
if [ "$(readlink /opt/research/current || true)" != "/opt/research/releases/$name" ]; then
  rm -rf "/opt/research/releases/$name.new"
  $aws s3 cp --only-show-errors "$url" /opt/research/app.zip
  unzip -q /opt/research/app.zip -d "/opt/research/releases/$name.new"
  rm -rf "/opt/research/releases/$name"; mv "/opt/research/releases/$name.new" "/opt/research/releases/$name"
  chmod -R a+rX "/opt/research/releases/$name"
  ln -sfn "/opt/research/releases/$name" /opt/research/current
  ls -1dt /opt/research/releases/*/ | tail -n +4 | xargs -r rm -rf
  bash /opt/research/current/infra/research-server/install.sh update     # the service and timers of this version
  exec /usr/local/sbin/research-prepare     # this version's settings, not those of the script that is running
fi
# outside the block above, so an install that failed is tried again
req=/opt/research/current/infra/research-server/requirements.txt
if ! cmp -s "$req" /opt/research/requirements.txt; then
  [ -d /opt/research/venv ] || python3 -m venv /opt/research/venv
  /opt/research/venv/bin/pip install -q -r "$req"
  PLAYWRIGHT_BROWSERS_PATH=/opt/research/browsers /opt/research/venv/bin/playwright install --with-deps chromium > /dev/null
  cp "$req" /opt/research/requirements.txt
fi

umask 027
{
  echo RESEARCH_AUTH=cognito
  echo RESEARCH_BIND=0.0.0.0
  echo "RESEARCH_PUBLIC_HOST=$(get PUBLIC_HOST)"
  echo "RESEARCH_USER_POOL=$(get USER_POOL)"
  echo "RESEARCH_USER_CLIENT=$(get USER_CLIENT)"
  echo RESEARCH_MODEL_BACKENDS=bedrock
  echo RESEARCH_BEDROCK_ROLE=1
  echo RESEARCH_BEDROCK_MONTHLY_USD=3   # Michel, 2026-12-28: his AWS budget is $5 a month
  echo RESEARCH_DATA_DIR=$D/data
  echo PLAYWRIGHT_BROWSERS_PATH=/opt/research/browsers
  echo AWS_REGION=$R
  # keys Michel adds with infra/research.sh key NAME (search services, or a Bedrock key)
  $aws ssm get-parameters-by-path --region $R --path "$P/env" --with-decryption --query 'Parameters[].[Name,Value]' --output text \
    | while IFS=$'\t' read -r n v; do [ -n "$n" ] && [ "$n" != None ] && echo "$(basename "$n")=$v"; done || true
} > /run/research.env.new
mv /run/research.env.new /run/research.env

if [ ! -f $D/.restored ]; then
  $aws s3api head-object --region $R --bucket climbing-agent-research-166832185275 --key data/_complete >/dev/null   # not uploaded yet: tried again in 30 s
  $aws s3 sync --only-show-errors $B $D/data --exclude _complete
  chown -R research:research $D
  touch $D/.restored
fi
