#!/usr/bin/env python3
"""CDK app entry point for Anda's Coffee Chat Matcher application.

Instantiates the CDK app and creates the CoffeeChatStack.

Requirements: 9.1
"""

import aws_cdk as cdk

from infrastructure.coffee_chat_stack import CoffeeChatStack


app = cdk.App()
CoffeeChatStack(app, "CoffeeChatStack", ses_sender_email="anda@pucci.ai")
app.synth()
