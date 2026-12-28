#!/usr/bin/env bash
# The research app online: one command for everything. Uses the AWS profile `admin`.
#
#   ./research.sh deploy          build and deploy (also after a code change; then `restart`)
#   ./research.sh push-data       first time only: copy research-data/ to the private bucket
#   ./research.sh pull-data DIR   copy the server's data into a NEW folder on this computer
#   ./research.sh key NAME        store a key for the server (typed, never shown), e.g. SERPER_API_KEY, EXA_API_KEY
#   ./research.sh address         its certificate and DNS records (once; research-address.yaml)
#   ./research.sh status | wake | sleep | restart | log
#   ./research.sh destroy         remove everything except the data bucket
#
# Two separate copies: what you do online and what you do on this computer do not mix.
set -euo pipefail
cd "$(dirname "$0")"
export AWS_PROFILE=${AWS_PROFILE:-admin} AWS_REGION=eu-west-2 AWS_PAGER=""
ACCOUNT=166832185275; STACK=ClimbingAgentResearch; BUCKET=climbing-agent-research-$ACCOUNT; P=/climbing-agent/research
[ "$(aws sts get-caller-identity --query Account --output text)" = "$ACCOUNT" ] || { echo "wrong AWS account: this is not Michel's ($ACCOUNT)"; exit 1; }
out() { aws cloudformation describe-stacks --stack-name $STACK --query "Stacks[0].Outputs[?OutputKey=='$1'].OutputValue" --output text; }
run() { # a command on the server, through AWS's own channel (no open port)
  local id; id=$(aws ssm send-command --instance-ids "$(out InstanceId)" --document-name AWS-RunShellScript --parameters "$(python3 -c 'import json,sys; print(json.dumps({"commands": [sys.argv[1]]}))' "$1")" --query Command.CommandId --output text)
  aws ssm wait command-executed --command-id "$id" --instance-id "$(out InstanceId)" 2>/dev/null || true
  aws ssm get-command-invocation --command-id "$id" --instance-id "$(out InstanceId)" --query '[StandardOutputContent,StandardErrorContent]' --output text; }

build() {
  # only files git tracks, plus the record's own JSON (private, so never in git; needed to read places already curated)
  rm -rf research-build; mkdir -p research-build/app
  git -C .. archive HEAD research ingest corpus/tools infra/research-server | tar -x -C research-build/app
  rm -rf research-build/app/research/tests research-build/app/research/design
  mv research-build/app/research/web research-build/web; mkdir research-build/app/research/web
  rsync -a --include '*/' --include '*.json' --exclude '*' --prune-empty-dirs ../corpus/record research-build/app/corpus/
  git -C .. rev-parse --short HEAD > research-build/app/VERSION
}

case "${1:-}" in
  build) build ;;
  deploy)
    [ -z "$(git -C .. status --porcelain -- research ingest infra | grep -v '^??')" ] || { echo "commit your changes first: the server gets what is committed"; exit 1; }
    build; export PATH="$PWD/.venv/bin:$PATH"
    npx --yes aws-cdk@2 deploy $STACK --exclusively --require-approval never --outputs-file research-outputs.json ;;
  push-data)
    if aws s3api head-object --bucket $BUCKET --key data/_complete >/dev/null 2>&1; then echo "the server already has its data: not overwritten"; exit 1; fi
    # never the passphrase file, nor what can be made again
    aws s3 sync --only-show-errors ../research-data s3://$BUCKET/data --exclude "_settings/*" --exclude "_cache/*" \
      --exclude "_experiments/*" --exclude "_loops/*" --exclude "_reviews/*" --exclude "_from_chat/*" --exclude "_jobs/*" --exclude "_usage/*" --exclude "_trace/*" --exclude "_chats/*" --exclude "*.DS_Store"
    date -u | aws s3 cp - s3://$BUCKET/data/_complete ;;
  pull-data) [ -n "${2:-}" ] && [ ! -e "$2" ] || { echo "give a new folder"; exit 1; }; aws s3 sync --only-show-errors s3://$BUCKET/data "$2" ;;
  key)
    [[ "${2:-}" =~ ^[A-Z][A-Z0-9_]+$ ]] || { echo "usage: ./research.sh key SERPER_API_KEY"; exit 1; }
    read -rsp "$2 (not shown): " v; echo; [ -n "$v" ]
    f=$(mktemp); trap 'rm -f "$f"' EXIT
    N="$P/env/$2" V="$v" python3 -c 'import json,os; print(json.dumps({"Name": os.environ["N"], "Value": os.environ["V"], "Type": "SecureString", "Overwrite": True}))' > "$f"
    aws ssm put-parameter --cli-input-json "file://$f" >/dev/null; echo "stored. Run ./research.sh restart if the server is awake." ;;
  address)
    H=climbing-studio.micheluncini.com
    Z=$(aws route53 list-hosted-zones-by-name --dns-name micheluncini.com --query "HostedZones[?Name=='micheluncini.com.']|[0].Id" --output text)
    aws cloudformation deploy --region us-east-1 --stack-name climbing-research-address --template-file research-address.yaml \
      --parameter-overrides Host=$H ZoneId="${Z##*/}" CdnDomain="$(out CdnDomain)" --no-fail-on-empty-changeset
    aws cloudformation describe-stacks --region us-east-1 --stack-name climbing-research-address --query 'Stacks[0].Outputs[0].OutputValue' --output text ;;
  status)
    echo "address: $(out Url)"; aws ec2 describe-instances --instance-ids "$(out InstanceId)" --query 'Reservations[0].Instances[0].State.Name' --output text ;;
  wake) aws ec2 start-instances --instance-ids "$(out InstanceId)" --query 'StartingInstances[0].CurrentState.Name' --output text ;;
  sleep) run "systemctl stop research; /usr/local/sbin/research-backup && systemctl poweroff" ;;
  restart) run "systemctl restart --no-block research; echo restarting" ;;
  log) run "journalctl -u research -n 60 --no-pager; tail -5 /var/log/cloud-init-output.log" ;;
  destroy) read -rp "Type destroy to remove the online app (its data bucket stays): " a; [ "$a" = destroy ]
    build; PATH="$PWD/.venv/bin:$PATH" npx --yes aws-cdk@2 destroy $STACK --exclusively --force ;;
  *) sed -n 2,15p "$0" ;;
esac
