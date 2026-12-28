#!/usr/bin/env bash
# "Sign in with Google" for the research app and the Curation Studio: who may use it, and the key.
#
#   ./google-login.sh key FILE.json   store the OAuth client file downloaded from Google in Cognito
#   ./google-login.sh allow EMAIL     let this Google address in
#   ./google-login.sh remove EMAIL    take it off the list and end its Google login
#   ./google-login.sh list
#
# The list is an AWS setting, not a file here: this repository is public. The pool asks it the
# first time an address signs in (stacks/studio_stack.py, ONLY_LISTED) and refuses everyone else.
# While the Google app is in "testing", an address must also be a test user there:
# https://console.cloud.google.com/auth/audience?project=research-desk-519107
set -euo pipefail
export AWS_PROFILE=${AWS_PROFILE:-admin} AWS_REGION=eu-west-2 AWS_PAGER=""
POOL=eu-west-2_tc4axWcjI; LIST=/climbing-agent/google-allowed
[ "$(aws sts get-caller-identity --query Account --output text)" = 166832185275 ] || { echo "wrong AWS account"; exit 1; }
now() { aws ssm get-parameter --name $LIST --query Parameter.Value --output text 2>/dev/null || true; }
email() { [[ "${1:-}" =~ ^[^[:space:]@,\"\\]+@[^[:space:]@,\"\\]+$ ]] || { echo "give an email address" >&2; exit 1; }; printf %s "$1" | tr '[:upper:]' '[:lower:]'; }
save() { aws ssm put-parameter --name $LIST --type String --overwrite --value "$1" >/dev/null; }

case "${1:-}" in
  key)
    [ -f "${2:-}" ] || { echo "give the JSON file from Google"; exit 1; }
    umask 077; f=$(mktemp); trap 'rm -f "$f"' EXIT
    if aws cognito-idp describe-identity-provider --user-pool-id $POOL --provider-name Google >/dev/null 2>&1; then op=update; else op=create; fi
    OP=$op POOL=$POOL python3 -I - "$2" > "$f" <<'PY'
import json, os, sys
w = json.load(open(sys.argv[1]))["web"]
d = {"UserPoolId": os.environ["POOL"], "ProviderName": "Google", "AttributeMapping": {"email": "email"},
     "ProviderDetails": {"client_id": w["client_id"], "client_secret": w["client_secret"], "authorize_scopes": "openid email"}}
if os.environ["OP"] == "create":
    d["ProviderType"] = "Google"
print(json.dumps(d))
PY
    aws cognito-idp $op-identity-provider --cli-input-json "file://$f" --query 'IdentityProvider.[ProviderName,AttributeMapping]' --output json
    echo "stored. Delete $2 now." ;;
  allow) e=$(email "${2:-}"); l=$(now); case ",$l," in *",$e,"*) ;; *) save "${l:+$l,}$e" ;; esac; now ;;
  remove)
    e=$(email "${2:-}"); l=$(now | tr ',' '\n' | grep -vxF "$e" | paste -sd, - || true)
    if [ -n "$l" ]; then save "$l"; else save "nobody"; fi
    # an address that already signed in has a login of its own: delete it, or it could come back
    for u in $(aws cognito-idp list-users --user-pool-id $POOL --filter "email = \"$e\"" --query "Users[?UserStatus=='EXTERNAL_PROVIDER'].Username" --output text); do
      aws cognito-idp admin-user-global-sign-out --user-pool-id $POOL --username "$u" || true
      aws cognito-idp admin-delete-user --user-pool-id $POOL --username "$u"; echo "its Google login is deleted (a page already open works for up to 12 hours)"
    done; now ;;
  list) now ;;
  *) sed -n 2,13p "$0" ;;
esac
