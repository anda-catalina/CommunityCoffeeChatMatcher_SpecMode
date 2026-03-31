---
inclusion: always
---
## Python Standards
- All Lambda handler functions must include structured logging using `aws_lambda_powertools`
- All DynamoDB operations must be wrapped in try/except with specific error handling for `ClientError`
- Use type hints on all function signatures
- Use snake_case for all Python identifiers

## CDK Standards  
- All DynamoDB tables must have point-in-time recovery enabled
- All Lambda functions must have a timeout set (max 30 seconds for API handlers)
- All Lambda functions must define memory size explicitly
- API Gateway must have throttling configured
- All resources must have RemovalPolicy.DESTROY for easy teardown
- S3 buckets must have auto_delete_objects=True

## Security
- Never log email addresses in plain text — mask them in logs
- All API endpoints must validate input before processing