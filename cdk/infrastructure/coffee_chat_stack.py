"""AWS CDK stack for Anda's Coffee Chat Matcher application.

Provisions all resources in a single deployable stack: DynamoDB tables,
Lambda functions, API Gateway REST API, and S3 bucket for frontend hosting.
All resources use RemovalPolicy.DESTROY for easy teardown.

Requirements: 6.1, 6.2, 6.3, 6.4, 6.5, 6.6, 9.1, 9.2, 9.3, 9.4, 9.5, 9.6
"""

from aws_cdk import (
    CfnOutput,
    Duration,
    RemovalPolicy,
    Stack,
    aws_apigateway as apigw,
    aws_certificatemanager as acm,
    aws_cloudfront as cloudfront,
    aws_cloudfront_origins as origins,
    aws_dynamodb as dynamodb,
    aws_iam as iam,
    aws_lambda as _lambda,
    aws_s3 as s3,
    aws_s3_deployment as s3deploy,
)
from constructs import Construct


class CoffeeChatStack(Stack):
    """Single CDK stack for Anda's Coffee Chat Matcher application.

    Provisions:
        - Signup_Table (DynamoDB, PK: event_id, SK: email)
        - Match_Table (DynamoDB, PK: event_id, SK: match_id)
        - Match_History_Table (DynamoDB, PK: event_name, SK: timestamp)
        - Event_Config_Table (DynamoDB, PK: event_id)
        - 9 Lambda functions (signup, get_signups, match, get_results,
          export_matches, reset, history, event_config, events)
        - API Gateway REST API with CORS
        - S3 bucket for frontend static hosting
        - IAM permissions and CfnOutputs

    Args:
        scope: CDK app or parent construct.
        construct_id: Logical ID for this stack.
        ses_sender_email: Verified SES sender email address.
        **kwargs: Additional Stack keyword arguments.
    """

    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        ses_sender_email: str = "noreply@example.com",
        domain_name: str = "coffee.pucci.ai",
        **kwargs,
    ) -> None:
        """Initialize the CoffeeChatStack with all resources."""
        super().__init__(scope, construct_id, **kwargs)

        # --- DynamoDB Tables ---
        signup_table = self._create_signup_table()
        match_table = self._create_match_table()
        match_history_table = self._create_match_history_table()
        event_config_table = self._create_event_config_table()

        # --- Lambda Functions ---
        lambda_env: dict[str, str] = {
            "SIGNUP_TABLE_NAME": signup_table.table_name,
            "MATCH_TABLE_NAME": match_table.table_name,
            "SES_SENDER_EMAIL": ses_sender_email,
            "SENDER_EMAIL": ses_sender_email,
        }

        signup_fn = self._create_lambda(
            "SignupHandler",
            handler="backend.handlers.signup_handler.handler",
            environment={
                **lambda_env,
                "EVENT_CONFIG_TABLE_NAME": event_config_table.table_name,
            },
        )
        get_signups_fn = self._create_lambda(
            "GetSignupsHandler",
            handler="backend.handlers.get_signups_handler.handler",
            environment=lambda_env,
        )
        # email_sender runs outside API Gateway — 5-minute timeout for large events
        email_sender_fn = _lambda.Function(
            self,
            "EmailSenderHandler",
            runtime=_lambda.Runtime.PYTHON_3_12,
            handler="backend.handlers.email_sender_handler.handler",
            code=_lambda.Code.from_asset("../build/lambda_package"),
            environment={
                "SENDER_EMAIL": ses_sender_email,
            },
            timeout=Duration.minutes(5),
            memory_size=256,
        )

        match_fn = self._create_lambda(
            "MatchHandler",
            handler="backend.handlers.match_handler.handler",
            environment={
                **lambda_env,
                "EVENT_CONFIG_TABLE_NAME": event_config_table.table_name,
                "EMAIL_SENDER_FUNCTION_NAME": email_sender_fn.function_name,
            },
        )
        get_results_fn = self._create_lambda(
            "GetResultsHandler",
            handler="backend.handlers.get_results_handler.handler",
            environment=lambda_env,
        )

        export_matches_fn = self._create_lambda(
            "ExportMatchesHandler",
            handler="backend.handlers.export_matches_handler.handler",
            environment={
                "SIGNUP_TABLE_NAME": signup_table.table_name,
                "MATCH_TABLE_NAME": match_table.table_name,
                "EVENT_CONFIG_TABLE_NAME": event_config_table.table_name,
            },
        )
        reset_fn = self._create_lambda(
            "ResetHandler",
            handler="backend.handlers.reset_handler.handler",
            environment={
                "SIGNUP_TABLE_NAME": signup_table.table_name,
                "MATCH_TABLE_NAME": match_table.table_name,
                "MATCH_HISTORY_TABLE_NAME": match_history_table.table_name,
                "EVENT_CONFIG_TABLE_NAME": event_config_table.table_name,
            },
        )
        history_fn = self._create_lambda(
            "HistoryHandler",
            handler="backend.handlers.history_handler.handler",
            environment={
                "MATCH_HISTORY_TABLE_NAME": match_history_table.table_name,
            },
        )
        event_config_fn = self._create_lambda(
            "EventConfigHandler",
            handler="backend.handlers.event_config_handler.handler",
            environment={
                "EVENT_CONFIG_TABLE_NAME": event_config_table.table_name,
            },
        )
        events_fn = self._create_lambda(
            "EventsHandler",
            handler="backend.handlers.events_handler.handler",
            environment={
                "EVENT_CONFIG_TABLE_NAME": event_config_table.table_name,
            },
        )

        # --- IAM Permissions ---
        signup_table.grant_read_write_data(signup_fn)
        signup_table.grant_read_data(get_signups_fn)

        # Signup handler: read event config for domain validation
        event_config_table.grant_read_data(signup_fn)
        signup_table.grant_read_data(match_fn)
        signup_table.grant_read_data(get_results_fn)

        match_table.grant_read_write_data(match_fn)
        match_table.grant_read_data(get_results_fn)

        match_fn.add_to_role_policy(
            iam.PolicyStatement(
                actions=["ses:SendEmail", "ses:SendRawEmail"],
                resources=["*"],
            )
        )

        # email_sender: SES permissions for sending match notification emails
        email_sender_fn.add_to_role_policy(
            iam.PolicyStatement(
                actions=["ses:SendEmail", "ses:SendRawEmail"],
                resources=["*"],
            )
        )

        # match_handler: permission to invoke email_sender asynchronously
        email_sender_fn.grant_invoke(match_fn)

        # Event config read for match_fn (event name in emails)
        event_config_table.grant_read_data(match_fn)

        # Export matches: read signup, match, and event config tables
        signup_table.grant_read_data(export_matches_fn)
        match_table.grant_read_data(export_matches_fn)
        event_config_table.grant_read_data(export_matches_fn)

        # Reset: read/write signup + match (for delete), write history, read config
        signup_table.grant_read_write_data(reset_fn)
        match_table.grant_read_write_data(reset_fn)
        match_history_table.grant_read_write_data(reset_fn)
        event_config_table.grant_read_data(reset_fn)

        # History: read from match history table
        match_history_table.grant_read_data(history_fn)

        # Event config: read/write for GET and PUT
        event_config_table.grant_read_write_data(event_config_fn)

        # Events: read/write for POST (create) and GET (list)
        event_config_table.grant_read_write_data(events_fn)

        # --- API Gateway ---
        api = self._create_api_gateway(
            signup_fn, get_signups_fn, match_fn, get_results_fn,
        )

        # --- Admin API Routes ---
        # GET /export-matches
        export_matches_resource = api.root.add_resource("export-matches")
        export_matches_resource.add_method(
            "GET",
            apigw.LambdaIntegration(export_matches_fn),
        )

        # POST /reset
        reset_resource = api.root.add_resource("reset")
        reset_resource.add_method(
            "POST",
            apigw.LambdaIntegration(reset_fn),
        )

        # GET /history
        history_resource = api.root.add_resource("history")
        history_resource.add_method(
            "GET",
            apigw.LambdaIntegration(history_fn),
        )

        # GET /event-config, PUT /event-config
        event_config_resource = api.root.add_resource("event-config")
        event_config_resource.add_method(
            "GET",
            apigw.LambdaIntegration(event_config_fn),
        )
        event_config_resource.add_method(
            "PUT",
            apigw.LambdaIntegration(event_config_fn),
        )

        # POST /events, GET /events
        events_resource = api.root.add_resource("events")
        events_resource.add_method(
            "POST",
            apigw.LambdaIntegration(events_fn),
        )
        events_resource.add_method(
            "GET",
            apigw.LambdaIntegration(events_fn),
        )
        events_resource.add_method(
            "DELETE",
            apigw.LambdaIntegration(events_fn),
        )

        # --- S3 Frontend Bucket (private, accessed via CloudFront OAI) ---
        frontend_bucket = self._create_frontend_bucket()

        # --- ACM Certificate for custom domain (DNS validation) ---
        certificate = acm.Certificate(
            self,
            "SiteCertificate",
            domain_name=domain_name,
            validation=acm.CertificateValidation.from_dns(),
        )

        # --- CloudFront Distribution ---
        distribution = cloudfront.Distribution(
            self,
            "SiteDistribution",
            default_behavior=cloudfront.BehaviorOptions(
                origin=origins.S3BucketOrigin.with_origin_access_control(
                    frontend_bucket,
                ),
                viewer_protocol_policy=cloudfront.ViewerProtocolPolicy.REDIRECT_TO_HTTPS,
            ),
            domain_names=[domain_name],
            certificate=certificate,
            default_root_object="signup.html",
            error_responses=[
                cloudfront.ErrorResponse(
                    http_status=403,
                    response_http_status=200,
                    response_page_path="/signup.html",
                    ttl=Duration.seconds(0),
                ),
                cloudfront.ErrorResponse(
                    http_status=404,
                    response_http_status=200,
                    response_page_path="/signup.html",
                    ttl=Duration.seconds(0),
                ),
            ],
        )

        # --- Deploy frontend files to S3 (invalidate CloudFront cache) ---
        s3deploy.BucketDeployment(
            self,
            "DeployFrontend",
            sources=[s3deploy.Source.asset("../frontend")],
            destination_bucket=frontend_bucket,
            distribution=distribution,
            distribution_paths=["/*"],
        )

        # --- Outputs ---
        CfnOutput(
            self,
            "ApiUrl",
            value=api.url,
            description="Anda's Coffee Chat Matcher API Gateway URL",
        )
        CfnOutput(
            self,
            "WebsiteUrl",
            value=f"https://{domain_name}",
            description="Anda's Coffee Chat Matcher website URL",
        )
        CfnOutput(
            self,
            "CloudFrontDomain",
            value=distribution.distribution_domain_name,
            description="CloudFront domain — create a CNAME from "
            f"{domain_name} to this value in Infomaniak DNS",
        )
        CfnOutput(
            self,
            "CertificateArn",
            value=certificate.certificate_arn,
            description="ACM certificate ARN (check AWS Console for "
            "DNS validation CNAME records to add in Infomaniak)",
        )

    # ------------------------------------------------------------------
    # Private helper methods
    # ------------------------------------------------------------------

    def _create_signup_table(self) -> dynamodb.Table:
        """Create the Signup_Table with composite key (event_id, email).

        Uses event_id as partition key and email as sort key to isolate
        attendee data per event for multi-tenancy support.

        Returns:
            dynamodb.Table: The provisioned Signup_Table.
        """
        return dynamodb.Table(
            self,
            "SignupTable",
            partition_key=dynamodb.Attribute(
                name="event_id",
                type=dynamodb.AttributeType.STRING,
            ),
            sort_key=dynamodb.Attribute(
                name="email",
                type=dynamodb.AttributeType.STRING,
            ),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            removal_policy=RemovalPolicy.DESTROY,
            point_in_time_recovery_specification=dynamodb.PointInTimeRecoverySpecification(
                point_in_time_recovery_enabled=True,
            ),
        )

    def _create_match_table(self) -> dynamodb.Table:
        """Create the Match_Table with composite key (event_id, match_id).

        Uses event_id as partition key and match_id as sort key to isolate
        match data per event for multi-tenancy support.

        Returns:
            dynamodb.Table: The provisioned Match_Table.
        """
        return dynamodb.Table(
            self,
            "MatchTable",
            partition_key=dynamodb.Attribute(
                name="event_id",
                type=dynamodb.AttributeType.STRING,
            ),
            sort_key=dynamodb.Attribute(
                name="match_id",
                type=dynamodb.AttributeType.STRING,
            ),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            removal_policy=RemovalPolicy.DESTROY,
            point_in_time_recovery_specification=dynamodb.PointInTimeRecoverySpecification(
                point_in_time_recovery_enabled=True,
            ),
        )

    def _create_match_history_table(self) -> dynamodb.Table:
        """Create the Match_History_Table with composite key.

        Uses event_name as partition key and timestamp as sort key
        to support querying history by event and sorting by time.

        Returns:
            dynamodb.Table: The provisioned Match_History_Table.
        """
        return dynamodb.Table(
            self,
            "MatchHistoryTable",
            partition_key=dynamodb.Attribute(
                name="event_name",
                type=dynamodb.AttributeType.STRING,
            ),
            sort_key=dynamodb.Attribute(
                name="timestamp",
                type=dynamodb.AttributeType.STRING,
            ),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            removal_policy=RemovalPolicy.DESTROY,
            point_in_time_recovery_specification=dynamodb.PointInTimeRecoverySpecification(
                point_in_time_recovery_enabled=True,
            ),
        )

    def _create_event_config_table(self) -> dynamodb.Table:
        """Create the Event_Config_Table with event_id as partition key.

        Stores one record per event, keyed by event_id, containing the
        event_name, status, and created_at attributes for multi-tenancy.

        Returns:
            dynamodb.Table: The provisioned Event_Config_Table.
        """
        return dynamodb.Table(
            self,
            "EventConfigTable",
            partition_key=dynamodb.Attribute(
                name="event_id",
                type=dynamodb.AttributeType.STRING,
            ),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            removal_policy=RemovalPolicy.DESTROY,
            point_in_time_recovery_specification=dynamodb.PointInTimeRecoverySpecification(
                point_in_time_recovery_enabled=True,
            ),
        )

    def _create_lambda(
        self,
        construct_id: str,
        handler: str,
        environment: dict[str, str],
    ) -> _lambda.Function:
        """Create a Lambda function with standard configuration.

        Args:
            construct_id: Logical ID for the Lambda construct.
            handler: Dotted handler path (e.g. backend.handlers.signup_handler.handler).
            environment: Environment variables dict.

        Returns:
            _lambda.Function: The provisioned Lambda function.
        """
        return _lambda.Function(
            self,
            construct_id,
            runtime=_lambda.Runtime.PYTHON_3_12,
            handler=handler,
            code=_lambda.Code.from_asset("../build/lambda_package"),
            environment=environment,
            timeout=Duration.seconds(30),
            memory_size=256,
        )

    def _create_api_gateway(
        self,
        signup_fn: _lambda.Function,
        get_signups_fn: _lambda.Function,
        match_fn: _lambda.Function,
        get_results_fn: _lambda.Function,
    ) -> apigw.RestApi:
        """Create the API Gateway REST API with all routes and CORS.

        Args:
            signup_fn: Lambda for POST /signup.
            get_signups_fn: Lambda for GET /signups.
            match_fn: Lambda for POST /match.
            get_results_fn: Lambda for GET /results.

        Returns:
            apigw.RestApi: The provisioned REST API.
        """
        api = apigw.RestApi(
            self,
            "CoffeeChatApi",
            rest_api_name="CoffeeChatMatcherApi",
            deploy_options=apigw.StageOptions(
                throttling_rate_limit=100,
                throttling_burst_limit=50,
            ),
            default_cors_preflight_options=apigw.CorsOptions(
                allow_origins=apigw.Cors.ALL_ORIGINS,
                allow_methods=apigw.Cors.ALL_METHODS,
                allow_headers=["Content-Type"],
            ),
        )

        # POST /signup
        signup_resource = api.root.add_resource("signup")
        signup_resource.add_method(
            "POST",
            apigw.LambdaIntegration(signup_fn),
        )

        # GET /signups
        signups_resource = api.root.add_resource("signups")
        signups_resource.add_method(
            "GET",
            apigw.LambdaIntegration(get_signups_fn),
        )

        # POST /match
        match_resource = api.root.add_resource("match")
        match_resource.add_method(
            "POST",
            apigw.LambdaIntegration(match_fn),
        )

        # GET /results
        results_resource = api.root.add_resource("results")
        results_resource.add_method(
            "GET",
            apigw.LambdaIntegration(get_results_fn),
        )

        # Add CORS headers to gateway error responses (4XX, 5XX)
        # This ensures browsers get CORS headers even when Lambda crashes
        for response_type in [
            apigw.ResponseType.DEFAULT_4_XX,
            apigw.ResponseType.DEFAULT_5_XX,
        ]:
            api.add_gateway_response(
                f"cors-{response_type.response_type}",
                type=response_type,
                response_headers={
                    "Access-Control-Allow-Origin": "'*'",
                    "Access-Control-Allow-Headers": "'Content-Type'",
                    "Access-Control-Allow-Methods": "'OPTIONS,GET,POST,PUT'",
                },
            )

        return api

    def _create_frontend_bucket(self) -> s3.Bucket:
        """Create the S3 bucket for frontend hosting via CloudFront.

        The bucket is private; CloudFront OAC handles access.

        Returns:
            s3.Bucket: The provisioned S3 bucket.
        """
        return s3.Bucket(
            self,
            "FrontendBucket",
            auto_delete_objects=True,
            removal_policy=RemovalPolicy.DESTROY,
        )
