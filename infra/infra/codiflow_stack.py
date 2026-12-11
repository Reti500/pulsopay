import os
from pathlib import Path

from aws_cdk import (
    CfnOutput,
    Duration,
    RemovalPolicy,
    Stack,
    aws_apigatewayv2 as apigwv2,
    aws_apigatewayv2_integrations as apigwv2_integrations,
    aws_dynamodb as dynamodb,
    aws_lambda as _lambda,
)
from constructs import Construct


class CoDiFlowStack(Stack):
    """PulsoPay serverless infrastructure: DynamoDB, HTTP API Gateway, and Python Lambdas."""

    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        transactions_table = dynamodb.Table(
            self,
            "PeyCodiTransactions",
            table_name="PeyCodiTransactions",
            partition_key=dynamodb.Attribute(
                name="pey_reference",
                type=dynamodb.AttributeType.STRING,
            ),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            removal_policy=RemovalPolicy.RETAIN,
            point_in_time_recovery_specification=dynamodb.PointInTimeRecoverySpecification(
                point_in_time_recovery_enabled=True
            ),
        )

        transactions_table.add_global_secondary_index(
            index_name="OrderIdIndex",
            partition_key=dynamodb.Attribute(
                name="store_id",
                type=dynamodb.AttributeType.STRING,
            ),
            sort_key=dynamodb.Attribute(
                name="order_id",
                type=dynamodb.AttributeType.STRING,
            ),
            projection_type=dynamodb.ProjectionType.ALL,
        )

        tenants_table = dynamodb.Table(
            self,
            "PulsoPayTenants",
            table_name="PulsoPayTenants",
            partition_key=dynamodb.Attribute(
                name="store_id",
                type=dynamodb.AttributeType.STRING,
            ),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            removal_policy=RemovalPolicy.RETAIN,
            point_in_time_recovery_specification=dynamodb.PointInTimeRecoverySpecification(
                point_in_time_recovery_enabled=True
            ),
        )

        lambdas_dir = str(Path(__file__).resolve().parent.parent / "lambdas")
        wc_shared_secret = os.getenv("WC_SHARED_SECRET", "")
        allowed_callback_hosts = os.getenv("ALLOWED_CALLBACK_HOSTS", "")

        def create_lambda(
            fn_id: str,
            handler: str,
            extra_env: dict[str, str] | None = None,
            read_only: bool = False,
            grant_tenants_read: bool = False,
            grant_tenants_write: bool = False,
        ) -> _lambda.Function:
            env = {"TABLE_NAME": transactions_table.table_name}
            if grant_tenants_read or grant_tenants_write:
                env["TENANTS_TABLE_NAME"] = tenants_table.table_name
            if extra_env:
                env.update(extra_env)
            fn = _lambda.Function(
                self,
                fn_id,
                runtime=_lambda.Runtime.PYTHON_3_11,
                handler=handler,
                code=_lambda.Code.from_asset(lambdas_dir),
                timeout=Duration.seconds(15),
                environment=env,
            )
            if read_only:
                transactions_table.grant_read_data(fn)
            else:
                transactions_table.grant_read_write_data(fn)
            if grant_tenants_write:
                tenants_table.grant_read_write_data(fn)
            elif grant_tenants_read:
                tenants_table.grant_read_data(fn)
            return fn

        create_charge_fn = create_lambda(
            "CreateChargeFn",
            "create_charge.handler",
            extra_env={
                "WC_SHARED_SECRET": wc_shared_secret,
                "ALLOWED_CALLBACK_HOSTS": allowed_callback_hosts,
            },
            grant_tenants_read=True,
        )
        pey_webhook_fn = create_lambda(
            "PeyWebhookFn",
            "pey_webhook.handler",
            extra_env={
                "PEY_WEBHOOK_SECRET": os.getenv("PEY_WEBHOOK_SECRET", ""),
                "WC_SHARED_SECRET": wc_shared_secret,
            },
            grant_tenants_write=True,
        )
        check_status_fn = create_lambda("CheckStatusFn", "check_status.handler")
        get_savings_fn = create_lambda(
            "GetSavingsFn",
            "get_savings.handler",
            extra_env={"WC_SHARED_SECRET": wc_shared_secret},
            read_only=True,
            grant_tenants_read=True,
        )
        tenant_subscribe_fn = create_lambda(
            "TenantSubscribeFn",
            "tenant_billing.subscribe_handler",
            extra_env={
                "PLATFORM_PEY_API_KEY": os.getenv("PLATFORM_PEY_API_KEY", os.getenv("PEY_API_KEY", "")),
                "CLOUD_MONTHLY_PRICE_CENTS": os.getenv("CLOUD_MONTHLY_PRICE_CENTS", "1"),
                "CLOUD_YEARLY_PRICE_CENTS": os.getenv("CLOUD_YEARLY_PRICE_CENTS", "1"),
            },
        )
        tenant_activation_fn = create_lambda(
            "TenantActivationFn",
            "tenant_billing.activation_status_handler",
            grant_tenants_read=True,
        )

        cors_raw = os.getenv("ALLOWED_CORS_ORIGINS", "*")
        cors_origins = [o.strip() for o in cors_raw.split(",") if o.strip()] or ["*"]

        http_api = apigwv2.HttpApi(
            self,
            "CoDiFlowHttpApi",
            api_name="CoDiFlowHttpApi",
            cors_preflight=apigwv2.CorsPreflightOptions(
                allow_origins=cors_origins,
                allow_headers=[
                    "Content-Type",
                    "Accept",
                    "X-PulsoPay-Timestamp",
                    "X-PulsoPay-Signature",
                    "X-Demo-Secret",
                ],
                allow_methods=[
                    apigwv2.CorsHttpMethod.GET,
                    apigwv2.CorsHttpMethod.POST,
                    apigwv2.CorsHttpMethod.OPTIONS,
                ],
            ),
        )

        routes = [
            ("/charges", [apigwv2.HttpMethod.POST], "CreateChargeIntegration", create_charge_fn),
            ("/webhooks/pey", [apigwv2.HttpMethod.POST], "PeyWebhookIntegration", pey_webhook_fn),
            ("/charges/{reference}", [apigwv2.HttpMethod.GET], "CheckStatusIntegration", check_status_fn),
            ("/metrics/savings", [apigwv2.HttpMethod.GET], "GetSavingsIntegration", get_savings_fn),
            ("/tenants/subscribe", [apigwv2.HttpMethod.POST], "TenantSubscribeIntegration", tenant_subscribe_fn),
            ("/tenants/activation/{reference}", [apigwv2.HttpMethod.GET], "TenantActivationIntegration", tenant_activation_fn),
        ]

        if os.getenv("ENABLE_DEMO_ENDPOINT", "false").strip().lower() == "true":
            simulate_webhook_fn = create_lambda(
                "SimulateWebhookFn",
                "simulate_webhook.handler",
                extra_env={
                    "DEMO_SIMULATE_SECRET": os.getenv("DEMO_SIMULATE_SECRET", ""),
                    "WC_SHARED_SECRET": wc_shared_secret,
                },
                grant_tenants_write=True,
            )
            routes.append(
                (
                    "/dev/simulate-webhook",
                    [apigwv2.HttpMethod.POST],
                    "SimulateWebhookIntegration",
                    simulate_webhook_fn,
                )
            )

        for path, methods, integration_id, fn in routes:
            http_api.add_routes(
                path=path,
                methods=methods,
                integration=apigwv2_integrations.HttpLambdaIntegration(integration_id, fn),
            )

        CfnOutput(
            self,
            "ApiBaseUrl",
            value=http_api.api_endpoint,
            description="Base URL of the PulsoPay HTTP API Gateway",
        )
        CfnOutput(
            self,
            "TransactionsTableName",
            value=transactions_table.table_name,
            description="DynamoDB table name for CoDi transactions",
        )
        CfnOutput(
            self,
            "TenantsTableName",
            value=tenants_table.table_name,
            description="DynamoDB table name for multi-tenant licenses and secrets",
        )
