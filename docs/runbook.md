# Runbook — Sprint 1

## Deploy

From `serverless-bookstore/`, validate, build, and deploy using the defaults in
`samconfig.toml`:

```powershell
sam validate --lint
sam build
sam deploy
```

Review the CloudFormation change set before approving it. The deployment uses
the `bookstore-dev` stack in `ap-southeast-1`.

## Verify the API

Read `ApiUrl` and `TableName` from the CloudFormation stack outputs, then call
the API URL:

```powershell
$apiUrl = aws cloudformation describe-stacks --stack-name bookstore-dev --region ap-southeast-1 --query "Stacks[0].Outputs[?OutputKey=='ApiUrl'].OutputValue | [0]" --output text
curl.exe $apiUrl
```

Expected response for a new table:

```json
[]
```

The table uses on-demand billing. Its physical name is `books-dev`.

## Logs

```powershell
sam logs -n ListDataFunction --stack-name bookstore-dev --region ap-southeast-1
```

Errors include the request ID and route in the Lambda log. API error responses
use `{"error":"Internal server error","requestId":"..."}`.

## Cleanup

After confirming that the dev table's data can be discarded:

```powershell
sam delete --stack-name bookstore-dev --region ap-southeast-1
```

The table is deleted with the stack by design; do not use this procedure for a
stack containing data that must be retained.

## Errors observed

| Symptom | Cause | Fix | Time |
|---|---|---|---|
| Unit-test collection failed with `ModuleNotFoundError: boto3` | Test dependencies had not been installed in the local Python environment | Installed the declared dependencies with `python -m pip install -r tests/requirements.txt` | Not tracked |

Record each additional real issue here as: symptom → cause → fix → time spent.
