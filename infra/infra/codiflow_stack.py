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
    """Base infrastructure for CoDiFlow (Phase 1): DynamoDB, HTTP API Gateway, and Lambda stubs."""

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
            removal_policy=RemovalPolicy.DESTROY,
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

        lambdas_dir = str(Path(__file__).resolve().parent.parent / "lambdas")

        def create_lambda(
            fn_id: str,
            handler: str,
            route_name: str | None = None,
            extra_env: dict[str, str] | None = None,
        ) -> _lambda.Function:
            env = {"TABLE_NAME": transactions_table.table_name}
            if route_name:
                env["ROUTE_NAME"] = route_name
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
            transactions_table.grant_read_write_data(fn)
            return fn

        create_charge_fn = create_lambda("CreateChargeFn", "create_charge.handler")
        pey_webhook_fn = create_lambda(
            "PeyWebhookFn",
            "pey_webhook.handler",
            extra_env={
                "PEY_WEBHOOK_SECRET": os.getenv("PEY_WEBHOOK_SECRET", ""),
                "WC_SHARED_SECRET": os.getenv("WC_SHARED_SECRET", ""),
            },
        )
        check_status_fn = create_lambda("CheckStatusFn", "check_status.handler")
        get_savings_fn = create_lambda("GetSavingsFn", "get_savings.handler")
        simulate_webhook_fn = create_lambda(
            "SimulateWebhookFn",
            "simulate_webhook.handler",
            extra_env={
                "DEMO_SIMULATE_SECRET": os.getenv("DEMO_SIMULATE_SECRET", ""),
                "WC_SHARED_SECRET": os.getenv("WC_SHARED_SECRET", ""),
            },
        )

        http_api = apigwv2.HttpApi(
            self,
            "CoDiFlowHttpApi",
            api_name="CoDiFlowHttpApi",
            cors_preflight=apigwv2.CorsPreflightOptions(
                allow_origins=["*"],
                allow_headers=["*"],
                allow_methods=[apigwv2.CorsHttpMethod.ANY],
            ),
        )

        routes = [
            ("/charges", [apigwv2.HttpMethod.POST], "CreateChargeIntegration", create_charge_fn),
            ("/webhooks/pey", [apigwv2.HttpMethod.POST], "PeyWebhookIntegration", pey_webhook_fn),
            ("/charges/{reference}", [apigwv2.HttpMethod.GET], "CheckStatusIntegration", check_status_fn),
            ("/metrics/savings", [apigwv2.HttpMethod.GET], "GetSavingsIntegration", get_savings_fn),
            (
                "/dev/simulate-webhook",
                [apigwv2.HttpMethod.POST],
                "SimulateWebhookIntegration",
                simulate_webhook_fn,
            ),
        ]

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
            description="Base URL of the CoDiFlow HTTP API Gateway",
        )
        CfnOutput(
            self,
            "TransactionsTableName",
            value=transactions_table.table_name,
            description="DynamoDB table name for CoDi transactions",
        )
