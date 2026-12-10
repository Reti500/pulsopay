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

        def create_stub_lambda(fn_id: str, route_name: str) -> _lambda.Function:
            fn = _lambda.Function(
                self,
                fn_id,
                runtime=_lambda.Runtime.PYTHON_3_11,
                handler="stub_handler.handler",
                code=_lambda.Code.from_asset(lambdas_dir),
                timeout=Duration.seconds(10),
                environment={
                    "TABLE_NAME": transactions_table.table_name,
                    "ROUTE_NAME": route_name,
                },
            )
            transactions_table.grant_read_write_data(fn)
            return fn

        create_charge_fn = create_stub_lambda("CreateChargeFn", "POST /charges")
        pey_webhook_fn = create_stub_lambda("PeyWebhookFn", "POST /webhooks/pey")
        check_status_fn = create_stub_lambda("CheckStatusFn", "GET /charges/{reference}")
        get_savings_fn = create_stub_lambda("GetSavingsFn", "GET /metrics/savings")
        simulate_webhook_fn = create_stub_lambda(
            "SimulateWebhookFn", "POST /dev/simulate-webhook"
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
