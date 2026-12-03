# Runbook — Serverless Bookstore

## Deploy

From `serverless-bookstore/`, validate, build, and deploy using the defaults in
`samconfig.toml`. To subscribe an email address to alarms, set the optional
`AlarmEmail` parameter when deploying; the recipient must confirm the SNS
subscription from their inbox. Pillow contains native code, so on Windows
build with Docker to produce a Lambda-compatible layer:

```powershell
sam validate --lint
sam build --use-container
sam deploy
```

Review the CloudFormation change set before approving it. The deployment uses
the `bookstore-dev` stack in `ap-southeast-1`.
Use an IAM identity, not the root user. Deployment creates resources that may
incur charges; Budgets notify but do not stop spending.

## CI/CD deployment

The optional pipeline lives in [`../ci/README.md`](../ci/README.md) and
[`../ci/pipeline.yaml`](../ci/pipeline.yaml). Bootstrap the application stack
first; the pipeline stack requires the GitHub repository, a dedicated
CloudFormation execution role, and the frontend bucket/distribution outputs.
After creating the CodeConnections resource, authorize it in the AWS Console
until its status is `AVAILABLE`. The pipeline validates, tests, builds,
deploys, publishes the storefront, and invalidates CloudFront. Do not treat
the pipeline as operational until a push produces a successful live build.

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

## Publish the storefront

Build the static frontend and publish it to the private asset bucket described
by the stack outputs. The script writes the public API/Cognito values into the
runtime config, syncs the build to S3, and invalidates CloudFront:

```powershell
Set-Location frontend
npm ci
npm run build
.\deploy.ps1 -StackName bookstore-dev -Region ap-southeast-1
```

This script writes S3 objects and creates a CloudFront invalidation. It does not
deploy or modify CloudFormation resources. Open the `FrontendUrl` output after
the distribution finishes deploying.

## Create a book

Sign in to Cognito first. The frontend obtains an ID token through Amplify and
attaches it to `POST /books/upload-url`, `POST /books`, and DELETE requests.
Follow the two requests and direct S3 form upload described in
[`api-spec.md`](api-spec.md). If finalization returns 400, confirm the image
upload completed with the exact returned `id` and `contentType`. A 500 from
finalization can indicate an S3 or DynamoDB permission/service issue; inspect
the request ID in the Lambda logs rather than treating it as a missing image.
An attempt to delete another user's book must return 403.

## Logs

```powershell
sam logs -n ListDataFunction --stack-name bookstore-dev --region ap-southeast-1
sam logs -n ResizeImageFunction --stack-name bookstore-dev --region ap-southeast-1
sam logs -n DeleteDataFunction --stack-name bookstore-dev --region ap-southeast-1
```

Application logs are one JSON object with `level`, `message`, `requestId`, and
`route`; processing logs may also include `durationMs` and `errorType`. API
error responses use `{"error":"Internal server error","requestId":"..."}`.
Lambda log groups retain events for 14 days. The CloudWatch dashboard output
shows API request/error counts, API latency p95, Lambda invocations/errors,
Lambda duration p95, throttles, concurrency, and alarm state. X-Ray tracing is
enabled for Lambda and the API stage; use the X-Ray service map to inspect
sampled requests. Data will not appear until the stack is deployed and receives
traffic.

The API alarm evaluates 5xx percentage over five-minute periods and fires when
the rate is greater than 1%; the Lambda alarm fires on any reported function
error. If `AlarmEmail` was supplied, confirm the SNS subscription before
expecting email. An alarm with no confirmed subscriber is visible in CloudWatch
but cannot deliver email.

## Resize failures

An S3 ObjectCreated event is asynchronous. The write request does not wait for
Pillow; failed invocations are retried and then sent to the SQS
`ResizeDeadLetterQueue`. Inspect the failed message and the
`ResizeImageFunction` log entry before replaying. The queue is part of the
disposable dev stack and should be drained/exported before deleting it if the
failure evidence is still needed.

## Delete failures

The delete handler marks a book `deleting` before removing S3 objects. A failed
S3 or DynamoDB call returns 500 and leaves the record hidden from `GET /books`.
Retry the same `DELETE /books/{id}`; it is safe to repeat and completes cleanup
when the failed service call recovers. Do not manually clear the status while
the cleanup is incomplete.

## Cleanup

After confirming that the dev table's data can be discarded, empty both image
buckets and the frontend asset bucket. CloudFormation cannot delete a
non-empty S3 bucket:

```powershell
aws s3 rm s3://<OriginalBucketName> --recursive
aws s3 rm s3://<ResizedBucketName> --recursive
aws s3 rm s3://<FrontendBucketName> --recursive
sam delete --stack-name bookstore-dev --region ap-southeast-1
```

The table is deleted with the stack by design; do not use this procedure for a
stack containing data that must be retained.

## Errors observed

| Symptom | Cause | Fix | Time |
|---|---|---|---|
| Unit-test collection failed with `ModuleNotFoundError: boto3` | Test dependencies had not been installed in the local Python environment | Installed the declared dependencies with `python -m pip install -r tests/requirements.txt` | Not tracked |

Record each additional real issue here as: symptom → cause → fix → time spent.

## Common failure modes

These are diagnostic scenarios, not claims that each failure has occurred in
this project.

| Symptom | Likely cause | First check |
|---|---|---|
| `sam validate --lint` rejects the template | Invalid YAML, SAM property, or CloudFormation resource property | Read the exact line and validate before deploying |
| Pillow layer fails to build on Windows | Docker is not running or build is using a Windows wheel | Start Docker Desktop and run `sam build --use-container` |
| CloudFormation rejects an S3 bucket name | Name is already used globally or violates S3 naming rules | Inspect the failed resource event and use a unique stack name |
| Stack deletion fails on an S3 bucket | Bucket still contains current objects | Empty the exact stack-owned bucket, then retry deletion |
| Protected API call returns 401 | ID token absent, expired, or not accepted by the Cognito authorizer | Sign in again and check the request Authorization header |
| Delete returns 403 | The caller does not own the book | Verify the record's `ownerSub`; do not bypass the server-side check |
| Lambda/API returns 5xx | Handler, IAM, or downstream AWS service failure | Use request ID and CloudWatch logs, then inspect API/Lambda metrics |
| Alarm is ALARM but no email arrives | SNS email subscription is pending or absent | Confirm the subscription email and inspect SNS subscription status |
| Pipeline source action does not start | CodeConnections is still `PENDING` or repository/branch parameters do not match | Complete GitHub authorization and verify connection/repository/branch |
| Pipeline deploy fails with `AccessDenied` | Build role cannot pass the execution role or the supplied role lacks resource permissions | Check the named role and scoped CloudFormation/IAM permissions; do not broaden to `*` |

## Rollback

For a failed CloudFormation update, inspect stack events and wait for its
automatic rollback to finish before retrying. To intentionally revert an
application release, revert the release commit on the pipeline branch so the
pipeline deploys the previous source state. For a manual release, deploy the
known-good commit or tag using the same reviewed change-set process.

No live deployment or rollback has been performed, so rollback timing and
recovery are not yet verified.

## Local security sweep status

A working-tree text scan found no matches for common AWS access-key IDs,
GitHub token prefixes, AWS secret-key assignments, or private-key headers. A
scan of the current text configuration found no IAM `Resource: "*"` entries.
The application templates declare public-access blocks for all three
application buckets. These are local source checks only: no deployed bucket
was queried, and the check does not prove that every secret format or prior
Git revision is clean. `gitleaks`, `trufflehog`, and `git-secrets` were not
available for a full history scan; run an approved history scanner before
publishing the repository.
