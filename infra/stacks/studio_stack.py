"""The browser Studio (decision #40 phase B) — everything ~pennies/month:

  CloudFront + private S3 bucket   the static Studio UI (index.html + config.js)
  HTTP API + Cognito JWT           the SAME FastAPI app the local Studio runs,
    + Lambda (Mangum)              in Lambda over the record bucket
  Cognito user pool                Michel + Dan, email+password (users created
                                   post-deploy via CLI; no self-signup), or Google
                                   for listed addresses (infra/google-login.sh)

The record bucket already exists (created outside CDK, deliberately never
managed by a stack so no teardown can touch the data). Photos flow browser↔S3
via presigned URLs — Lambda's 6MB payload cap never sees a crag photo.
Run infra/build_studio_assets.sh before deploying.
"""
import os
from pathlib import Path

import aws_cdk as cdk
from aws_cdk import aws_apigatewayv2 as apigwv2
from aws_cdk import aws_apigatewayv2_authorizers as authz
from aws_cdk import aws_apigatewayv2_integrations as integ
from aws_cdk import aws_cloudfront as cf
from aws_cdk import aws_cloudfront_origins as cfo
from aws_cdk import aws_cognito as cognito
from aws_cdk import aws_iam as iam
from aws_cdk import aws_lambda as lam
from aws_cdk import aws_s3 as s3
from aws_cdk import aws_s3_deployment as s3deploy
from constructs import Construct

RECORD_BUCKET = "climbing-agent-db-backups-166832185275"

# The address of the pool's own sign-in pages; Google sends people back to it. The research
# app uses the same pool and imports this name.
LOGIN_PREFIX = "climbing-research-166832185275"
LOGIN_HOST = f"{LOGIN_PREFIX}.auth.eu-west-2.amazoncognito.com"
ALLOWED_PARAM = "/climbing-agent/google-allowed"

# Asked the first time a Google address signs in. No list, or not on it: no login is made.
ONLY_LISTED = """
import os, boto3
def handler(event, context):
    if event['triggerSource'] == 'PreSignUp_ExternalProvider':
        listed = boto3.client('ssm').get_parameter(Name=os.environ['LIST'])['Parameter']['Value'].lower().split(',')
        email = (event['request']['userAttributes'].get('email') or '').strip().lower()
        if '@' not in email or email not in listed:
            raise Exception('this Google address is not on the list')
    return event
"""

INFRA = Path(__file__).resolve().parents[1]


def _asset_dir(name: str) -> str:
    """lambda-build/ and ui-build/ are gitignored build outputs. CI synth
    (no credentials, never deploys) gets an empty stub; a local deploy
    without building first must fail loudly, not ship a stub."""
    d = INFRA / name
    if not d.exists():
        if os.environ.get("GITHUB_ACTIONS"):
            d.mkdir(parents=True)
            (d / ".ci-synth-stub").write_text("")
        else:
            raise RuntimeError(f"{d} missing — run infra/build_studio_assets.sh first")
    return str(d)


def with_google(origin: str) -> dict:
    """What an app's client needs so its page can offer Google next to email and password."""
    return dict(
        supported_identity_providers=[cognito.UserPoolClientIdentityProvider.COGNITO,
                                      cognito.UserPoolClientIdentityProvider.GOOGLE],
        o_auth=cognito.OAuthSettings(
            flows=cognito.OAuthFlows(authorization_code_grant=True),
            scopes=[cognito.OAuthScope.OPENID, cognito.OAuthScope.EMAIL],
            callback_urls=[f"{origin}/"]),
    )


class StudioStack(cdk.Stack):
    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        listed = lam.Function(
            self, "OnlyListed", runtime=lam.Runtime.PYTHON_3_12, handler="index.handler",
            code=lam.Code.from_inline(ONLY_LISTED), memory_size=256, timeout=cdk.Duration.seconds(5),
            environment={"LIST": ALLOWED_PARAM},
        )
        listed.add_to_role_policy(iam.PolicyStatement(
            actions=["ssm:GetParameter"],
            resources=[f"arn:aws:ssm:{self.region}:{self.account}:parameter{ALLOWED_PARAM}"]))

        pool = cognito.UserPool(
            self, "Curators",
            user_pool_name="climbing-studio-curators",
            self_sign_up_enabled=False,
            sign_in_aliases=cognito.SignInAliases(email=True),
            password_policy=cognito.PasswordPolicy(min_length=12),
            account_recovery=cognito.AccountRecovery.EMAIL_ONLY,
            removal_policy=cdk.RemovalPolicy.DESTROY,
            lambda_triggers=cognito.UserPoolTriggers(pre_sign_up=listed),
        )
        # Google itself (its key) is set by infra/google-login.sh, so no secret is in a template
        pool.add_domain("Login", cognito_domain=cognito.CognitoDomainOptions(domain_prefix=LOGIN_PREFIX))

        # UI: private bucket behind CloudFront (OAC)
        ui_bucket = s3.Bucket(
            self, "Ui",
            block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
            removal_policy=cdk.RemovalPolicy.DESTROY,
            auto_delete_objects=True,
        )
        dist = cf.Distribution(
            self, "Cdn",
            default_behavior=cf.BehaviorOptions(
                origin=cfo.S3BucketOrigin.with_origin_access_control(ui_bucket),
                viewer_protocol_policy=cf.ViewerProtocolPolicy.REDIRECT_TO_HTTPS,
            ),
            default_root_object="index.html",
        )
        studio_origin = f"https://{dist.domain_name}"
        client = pool.add_client(
            "StudioWeb",
            auth_flows=cognito.AuthFlow(user_password=True, user_srp=True),
            prevent_user_existence_errors=True,   # same error for wrong-user and wrong-password
            id_token_validity=cdk.Duration.hours(12),
            # the UI never stores the refresh token (XSS blast radius), so
            # keep it barely longer than the IdToken it could mint
            refresh_token_validity=cdk.Duration.hours(24),
            **with_google(studio_origin),
        )

        record = s3.Bucket.from_bucket_name(self, "Record", RECORD_BUCKET)
        fn = lam.Function(
            self, "Api",
            function_name="ClimbingAgentStudioApi",
            runtime=lam.Runtime.PYTHON_3_12,
            architecture=lam.Architecture.X86_64,
            code=lam.Code.from_asset(_asset_dir("lambda-build")),
            handler="handler.handler",
            memory_size=1024,
            timeout=cdk.Duration.seconds(30),
            environment={
                "RECORD_BUCKET": RECORD_BUCKET,
                "UPLOAD_DIR": "/tmp/uploads",
                "ALLOWED_ORIGIN": studio_origin,
            },
        )
        # record/* only: the bucket also holds backups/ and dumps the Studio
        # has no business touching — even a bypassed authorizer can't reach them
        record.grant_read_write(fn, "record/*")

        api = apigwv2.HttpApi(
            self, "Http",
            cors_preflight=apigwv2.CorsPreflightOptions(
                allow_origins=[studio_origin],
                allow_methods=[apigwv2.CorsHttpMethod.ANY],
                allow_headers=["authorization", "content-type"],
                max_age=cdk.Duration.hours(1),
            ),
        )
        # explicit methods, NOT ANY: an ANY route also matches the CORS
        # preflight OPTIONS, which then dies on the JWT authorizer (401);
        # with no OPTIONS route, API Gateway answers preflights itself
        api.add_routes(
            path="/{proxy+}",
            methods=[apigwv2.HttpMethod.GET, apigwv2.HttpMethod.POST,
                     apigwv2.HttpMethod.PUT, apigwv2.HttpMethod.DELETE,
                     apigwv2.HttpMethod.PATCH],
            integration=integ.HttpLambdaIntegration("ApiInt", fn),
            authorizer=authz.HttpUserPoolAuthorizer("Jwt", pool, user_pool_clients=[client]),
        )

        s3deploy.BucketDeployment(
            self, "UiDeploy",
            destination_bucket=ui_bucket,
            distribution=dist,               # invalidate on redeploy
            sources=[
                s3deploy.Source.asset(_asset_dir("ui-build")),
                s3deploy.Source.data("config.js",
                    f"window.API_BASE='{api.api_endpoint}';"
                    f"window.COGNITO={{region:'eu-west-2',clientId:'{client.user_pool_client_id}',login:'{LOGIN_HOST}'}};"),
            ],
        )

        cdk.CfnOutput(self, "StudioUrl", value=studio_origin)
        cdk.CfnOutput(self, "ApiUrl", value=api.api_endpoint)
        cdk.CfnOutput(self, "UserPoolId", value=pool.user_pool_id)
        cdk.CfnOutput(self, "ClientId", value=client.user_pool_client_id)
