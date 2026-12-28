"""Who may sign in to the research app: one Cognito pool, with Google only.

It began inside the Curation Studio's stack (decision #40). The Studio was taken offline and
deleted on 28 Dec 2026; the pool stayed, because the research app uses it. AWS cannot rename a
stack or move a pool, so both keep their Studio names. The pool refuses to be deleted.
"""
import aws_cdk as cdk
from aws_cdk import aws_cognito as cognito
from aws_cdk import aws_iam as iam
from aws_cdk import aws_lambda as lam
from constructs import Construct

# The address of the pool's own sign-in pages; Google sends people back to it.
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


def with_google(origin: str) -> dict:
    """What an app's client needs so that Google is the only way in (Michel, 2026-12-28)."""
    return dict(
        # said out loud: left out, AWS would allow password sign-in (SRP) by default
        auth_flows=cognito.AuthFlow(user_password=False, user_srp=False),
        supported_identity_providers=[cognito.UserPoolClientIdentityProvider.GOOGLE],
        o_auth=cognito.OAuthSettings(
            flows=cognito.OAuthFlows(authorization_code_grant=True),
            scopes=[cognito.OAuthScope.OPENID, cognito.OAuthScope.EMAIL],
            callback_urls=[f"{origin}/"]),
    )


class LoginStack(cdk.Stack):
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
            removal_policy=cdk.RemovalPolicy.RETAIN,
            deletion_protection=True,
            lambda_triggers=cognito.UserPoolTriggers(pre_sign_up=listed),
        )
        # Google itself (its key) is set by infra/google-login.sh, so no secret is in a template
        pool.add_domain("Login", cognito_domain=cognito.CognitoDomainOptions(domain_prefix=LOGIN_PREFIX))
        cdk.CfnOutput(self, "UserPoolId", value=pool.user_pool_id)
