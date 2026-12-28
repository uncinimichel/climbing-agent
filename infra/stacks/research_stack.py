"""The research app online (2026-12-27). Built to cost little: it sleeps when nobody uses it.

  CloudFront            one address: the screens from a private bucket, /api/* to the server,
                        /wake to a small function that starts the server
  EC2 t4g.small         the same FastAPI app as on Michel's computer. No way in from the
                        internet: only CloudFront reaches it, over the private network. It
                        stops itself after 40 idle minutes (infra/research-server/idle.sh)
  Bedrock               the agents, through the server's own role: no key is stored
  Cognito               the login pool (stacks/login_stack.py), with a client of its own
  Private S3 bucket     a copy of the app's data every 10 minutes; versioned, kept when the
                        stack is deleted

Costs: about $0.019 an hour awake plus $0.005 for its address; asleep only the disk and the
bucket (about $2 a month). The agents are paid per use. See infra/research.sh.
"""
import os
from pathlib import Path

import aws_cdk as cdk
from aws_cdk import aws_apigatewayv2 as apigwv2
from aws_cdk import aws_certificatemanager as acm
from aws_cdk import aws_apigatewayv2_authorizers as authz
from aws_cdk import aws_apigatewayv2_integrations as integ
from aws_cdk import aws_cloudfront as cf
from aws_cdk import aws_cloudfront_origins as cfo
from aws_cdk import aws_cognito as cognito
from aws_cdk import aws_ec2 as ec2
from aws_cdk import aws_iam as iam
from aws_cdk import aws_lambda as lam
from aws_cdk import aws_s3 as s3
from aws_cdk import aws_s3_assets as assets
from aws_cdk import aws_s3_deployment as s3deploy
from aws_cdk import aws_ssm as ssm
from constructs import Construct

from stacks.login_stack import LOGIN_HOST, with_google

INFRA = Path(__file__).resolve().parents[1]
LOGIN_POOL = "eu-west-2_tc4axWcjI"          # stacks/login_stack.py
MODELS = ["anthropic.claude-sonnet-4-6", "anthropic.claude-sonnet-5-6"]    # the one in use: research/core/models.py
PARAMS = "/climbing-agent/research"
PORT = 8895
# The address people open (Michel, 2026-12-28). Its certificate and DNS records: research-address.yaml
HOST = "climbing-studio.micheluncini.com"
CERTIFICATE = "arn:aws:acm:us-east-1:166832185275:certificate/88acd297-e0f6-47e1-bab3-20cae9ada349"
# Google sends people back to one address, so CloudFront's own name forwards to it.
ONE_ADDRESS = """
function handler(event) {
  var r = event.request;
  if (r.headers.host && r.headers.host.value === '@HOST@') return r;
  return {statusCode: 302, statusDescription: 'Found', headers: {location: {value: 'https://@HOST@/'}}};
}
""".replace("@HOST@", HOST)
# Ubuntu 24.04 arm64 in London, 2026-12-27. Fixed: a newer image would replace the server.
# AWS makes this group (CloudFront-VPCOrigins-Service-SG) with the VPC's first private origin:
# only this account's CloudFront is in it. A brand-new VPC needs one deploy without the rule.
CLOUDFRONT_SG = "sg-07fa47208352f5539"
UBUNTU = "ami-0f9baca6ba9209fa4"

WAKE = """
import os, boto3, botocore
def handler(event, context):
    try:
        r = boto3.client('ec2').start_instances(InstanceIds=[os.environ['INSTANCE']])
        return {'state': r['StartingInstances'][0]['CurrentState']['Name']}
    except botocore.exceptions.ClientError as e:
        # still stopping: the page asks again
        return {'state': e.response['Error']['Code']}
"""

# Runs once, when the machine is made. Everything that can change lives in the app's bundle.
FIRST_BOOT = r"""
set -eux
export DEBIAN_FRONTEND=noninteractive
fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile
echo '/swapfile none swap sw 0 0' >> /etc/fstab
apt-get update && apt-get install -y python3-venv unzip curl
snap install aws-cli --classic
useradd --system --create-home --home-dir /var/lib/research --shell /usr/sbin/nologin research
mkdir -p /opt/research/releases
URL=$(/snap/bin/aws ssm get-parameter --region eu-west-2 --name @PARAMS@/config/APP_BUNDLE --query Parameter.Value --output text)
/snap/bin/aws s3 cp "$URL" /tmp/app.zip && mkdir -p /tmp/app && unzip -q /tmp/app.zip -d /tmp/app
bash /tmp/app/infra/research-server/install.sh
""".replace("@PARAMS@", PARAMS)


def _built(name: str) -> str:
    """research-build/ is made by infra/research.sh build and git-ignored. CI synth gets a
    stub; a deploy without a build fails loudly."""
    d = INFRA / "research-build" / name
    if not d.exists():
        if not os.environ.get("GITHUB_ACTIONS"):
            raise RuntimeError(f"{d} missing: run infra/research.sh build first")
        d.mkdir(parents=True)
        (d / ".ci-synth-stub").write_text("")
    return str(d)


class ResearchStack(cdk.Stack):
    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        data = s3.Bucket(
            self, "Data", bucket_name=f"climbing-agent-research-{self.account}",
            block_public_access=s3.BlockPublicAccess.BLOCK_ALL, encryption=s3.BucketEncryption.S3_MANAGED,
            enforce_ssl=True, versioned=True, removal_policy=cdk.RemovalPolicy.RETAIN,
            lifecycle_rules=[s3.LifecycleRule(noncurrent_version_expiration=cdk.Duration.days(60),
                                              abort_incomplete_multipart_upload_after=cdk.Duration.days(2))])
        bundle = assets.Asset(self, "App", path=_built("app"))

        def param(name, value):
            return ssm.StringParameter(self, f"P{name}", parameter_name=f"{PARAMS}/config/{name}", string_value=value)
        p_bundle = param("APP_BUNDLE", bundle.s3_object_url)

        vpc = ec2.Vpc.from_lookup(self, "Vpc", is_default=True)
        sg = ec2.SecurityGroup(self, "Sg", vpc=vpc, description="Research app: reached only from inside the VPC, by CloudFront",
                               allow_all_outbound=True)
        sg.add_ingress_rule(ec2.Peer.security_group_id(CLOUDFRONT_SG), ec2.Port.tcp(PORT), "CloudFront VPC origin")
        role = iam.Role(self, "ServerRole", role_name="ClimbingAgentResearchServer", assumed_by=iam.ServicePrincipal("ec2.amazonaws.com"),
                        managed_policies=[iam.ManagedPolicy.from_aws_managed_policy_name("AmazonSSMManagedInstanceCore")])
        data.grant_read_write(role, "data/*")
        bundle.grant_read(role)
        # these models, through their global profiles, and nothing else on Bedrock
        role.add_to_policy(iam.PolicyStatement(
            actions=["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"],
            resources=[r for m in MODELS for r in (f"arn:aws:bedrock:{self.region}:{self.account}:inference-profile/global.{m}",
                       f"arn:aws:bedrock:*::foundation-model/{m}", f"arn:aws:bedrock:::foundation-model/{m}")]))
        role.add_to_policy(iam.PolicyStatement(
            actions=["ssm:GetParameter", "ssm:GetParametersByPath"],
            resources=[f"arn:aws:ssm:{self.region}:{self.account}:parameter{PARAMS}/*"]))

        user_data = ec2.UserData.for_linux()
        user_data.add_commands(FIRST_BOOT)
        server = ec2.Instance(
            self, "Server", vpc=vpc, vpc_subnets=ec2.SubnetSelection(subnet_type=ec2.SubnetType.PUBLIC),
            instance_type=ec2.InstanceType("t4g.small"), security_group=sg, role=role, user_data=user_data,
            machine_image=ec2.MachineImage.generic_linux({self.region: UBUNTU}),
            associate_public_ip_address=True,      # for going out (pages, Bedrock); nothing may come in
            require_imdsv2=True,                   # a crawled address can never read the server's role
            credit_specification=ec2.CpuCredits.STANDARD,     # never a surprise CPU charge
            block_devices=[ec2.BlockDevice(device_name="/dev/sda1", volume=ec2.BlockDeviceVolume.ebs(
                16, encrypted=True, volume_type=ec2.EbsDeviceVolumeType.GP3))])
        server.node.add_dependency(p_bundle)
        cdk.Validations.of(server).acknowledge(cdk.Acknowledgment(
            id="CloudFormation-Validate::W9010", reason="fixed on purpose: a newer image would replace the server"))

        pool = cognito.UserPool.from_user_pool_id(self, "People", LOGIN_POOL)
        http = apigwv2.HttpApi(self, "WakeApi")

        wake = lam.Function(self, "Wake", runtime=lam.Runtime.PYTHON_3_12, handler="index.handler", code=lam.Code.from_inline(WAKE),
                            timeout=cdk.Duration.seconds(15), environment={"INSTANCE": server.instance_id})
        wake.add_to_role_policy(iam.PolicyStatement(actions=["ec2:StartInstances"], resources=[
            f"arn:aws:ec2:{self.region}:{self.account}:instance/{server.instance_id}"]))

        ui = s3.Bucket(self, "Ui", block_public_access=s3.BlockPublicAccess.BLOCK_ALL, enforce_ssl=True,
                       removal_policy=cdk.RemovalPolicy.DESTROY, auto_delete_objects=True)
        safe = cf.ResponseHeadersPolicy.SECURITY_HEADERS
        dist = cf.Distribution(
            self, "Cdn", comment="Climbing research app", default_root_object="index.html",
            domain_names=[HOST], certificate=acm.Certificate.from_certificate_arn(self, "Cert", CERTIFICATE),
            default_behavior=cf.BehaviorOptions(
                origin=cfo.S3BucketOrigin.with_origin_access_control(ui), response_headers_policy=safe,
                viewer_protocol_policy=cf.ViewerProtocolPolicy.REDIRECT_TO_HTTPS,
                function_associations=[cf.FunctionAssociation(
                    event_type=cf.FunctionEventType.VIEWER_REQUEST,
                    function=cf.Function(self, "OneAddress", code=cf.FunctionCode.from_inline(ONE_ADDRESS),
                                         runtime=cf.FunctionRuntime.JS_2_0))]),
            additional_behaviors={
                "/api/*": cf.BehaviorOptions(
                    origin=cfo.VpcOrigin.with_ec2_instance(server, http_port=PORT, protocol_policy=cf.OriginProtocolPolicy.HTTP_ONLY,
                                                           read_timeout=cdk.Duration.seconds(60),
                                                           # a sleeping server is noticed in 5 s, not 30
                                                           connection_attempts=1, connection_timeout=cdk.Duration.seconds(5)),
                    allowed_methods=cf.AllowedMethods.ALLOW_ALL, cache_policy=cf.CachePolicy.CACHING_DISABLED,
                    origin_request_policy=cf.OriginRequestPolicy.ALL_VIEWER, response_headers_policy=safe,
                    viewer_protocol_policy=cf.ViewerProtocolPolicy.HTTPS_ONLY),
                "/wake": cf.BehaviorOptions(
                    origin=cfo.HttpOrigin(f"{http.api_id}.execute-api.{self.region}.amazonaws.com"),
                    allowed_methods=cf.AllowedMethods.ALLOW_ALL, cache_policy=cf.CachePolicy.CACHING_DISABLED,
                    origin_request_policy=cf.OriginRequestPolicy.ALL_VIEWER_EXCEPT_HOST_HEADER,
                    viewer_protocol_policy=cf.ViewerProtocolPolicy.HTTPS_ONLY)})
        client = pool.add_client("ResearchWeb", prevent_user_existence_errors=True, id_token_validity=cdk.Duration.hours(1), access_token_validity=cdk.Duration.hours(1),
                                 refresh_token_validity=cdk.Duration.days(90), enable_token_revocation=True,   # remembered (Michel, 2026-12-28)
                                 **with_google(f"https://{HOST}"))
        http.add_routes(path="/wake", methods=[apigwv2.HttpMethod.POST], integration=integ.HttpLambdaIntegration("WakeInt", wake),
                        authorizer=authz.HttpUserPoolAuthorizer("WakeJwt", pool, user_pool_clients=[client]))
        s3deploy.BucketDeployment(
            self, "UiDeploy", destination_bucket=ui, distribution=dist, memory_limit=256,
            cache_control=[s3deploy.CacheControl.no_cache()],
            sources=[s3deploy.Source.asset(_built("web")),
                     s3deploy.Source.data("config.js", f"window.RESEARCH_CLOUD={{region:'{self.region}',clientId:'{client.user_pool_client_id}',login:'{LOGIN_HOST}'}};\n")])
        param("PUBLIC_HOST", HOST)
        param("USER_CLIENT", client.user_pool_client_id)
        param("USER_POOL", LOGIN_POOL)

        cdk.CfnOutput(self, "Url", value=f"https://{HOST}")
        cdk.CfnOutput(self, "CdnDomain", value=dist.domain_name)
        cdk.CfnOutput(self, "InstanceId", value=server.instance_id)
        cdk.CfnOutput(self, "DataBucket", value=data.bucket_name)
