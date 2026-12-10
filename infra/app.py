#!/usr/bin/env python3
import os

import aws_cdk as cdk

from infra.codiflow_stack import CoDiFlowStack

app = cdk.App()

CoDiFlowStack(
    app,
    "CoDiFlowStack",
    env=cdk.Environment(
        account=os.getenv("CDK_DEFAULT_ACCOUNT"),
        region=os.getenv("CDK_DEFAULT_REGION"),
    ),
)

app.synth()
