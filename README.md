# Serverless Bookstore

Sprint 1 lays the foundation for the bookstore API: an AWS SAM stack, an
on-demand DynamoDB table, and a public `GET /books` endpoint.

## Requirements

- AWS CLI v2 with credentials for the target account
- AWS SAM CLI
- Python 3.12
- Docker Desktop is optional for native Python dependencies; this sprint has
  none

## Validate and test locally

Run these commands from `serverless-bookstore/`:

```powershell
sam validate --lint
sam build
python -m pytest tests/unit -q
```

To run the API locally, start it with a table name configured in the local
environment. The local Lambda still requires AWS credentials and a DynamoDB
table with that name:

```powershell
$env:TABLE_NAME = "books-dev"
sam local start-api --region ap-southeast-1
```

## Deploy

The default SAM configuration uses stack `bookstore-dev`, stage `dev`, and
region `ap-southeast-1`. Review the change set when prompted:

```powershell
sam build
sam deploy
```

The `ApiUrl` output is the complete `GET /books` URL. A newly created table
returns an empty JSON array:

```powershell
$apiUrl = aws cloudformation describe-stacks --stack-name bookstore-dev --region ap-southeast-1 --query "Stacks[0].Outputs[?OutputKey=='ApiUrl'].OutputValue | [0]" --output text
curl.exe $apiUrl
```

## Cleanup

The dev stack's DynamoDB table is intentionally disposable. After saving any
data you need, remove the stack and its resources:

```powershell
sam delete --stack-name bookstore-dev --region ap-southeast-1
```

Never commit AWS credentials, `.env` files, or `.aws-sam/` build output.
