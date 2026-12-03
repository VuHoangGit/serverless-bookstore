# Serverless Bookstore

A serverless book catalogue hosted on CloudFront. Visitors can browse and
search books; verified Cognito users can upload book covers and delete only
their own books. The API uses API Gateway, Lambda, and on-demand DynamoDB.
Private S3 stores original and resized covers, with asynchronous resizing
through Pillow.

## Architecture

```mermaid
flowchart LR
    Browser -->|HTTPS| CloudFront -->|OAC| SiteBucket[(Private frontend S3)]
    Browser -->|Sign in / confirm email| Cognito
    Browser -->|Public GET /books| API[API Gateway]
    Browser -->|ID token: write / delete| API
    API --> Lambda --> Books[(DynamoDB)]
    Lambda --> Original[(Private original S3)]
    Original --> Resize[Resize Lambda] --> Resized[(Private resized S3)]
    Browser -->|Presigned form upload| Original
```

See [docs/architecture.md](docs/architecture.md) for security boundaries,
trade-offs, and cost-related constraints.
The optional CI/CD setup is documented in [ci/README.md](ci/README.md);
[`docs/cost-report.md`](docs/cost-report.md) is a blank, evidence-based report
template because no AWS usage has been measured.

## Requirements

- AWS CLI v2 configured with a suitable IAM identity; do not deploy with root
- AWS SAM CLI
- Python 3.12 and Docker Desktop (for the Linux-compatible Pillow layer on
  Windows)
- Node.js and npm for the storefront

The dev template creates AWS resources, including S3, Cognito, Lambda, API
Gateway, DynamoDB, SQS, and CloudFront. They may incur charges. AWS Budgets are
notifications, not spending caps, so zero cost cannot be guaranteed.

## Validate and test locally

Run from `serverless-bookstore/`:

```powershell
sam validate --lint
python -m pytest tests/unit -q
Set-Location frontend
npm ci
npm run build
```

The SAM build for Windows requires Docker to produce a Lambda-compatible Pillow
layer:

```powershell
Set-Location ..
sam build --use-container
```

## Deploy the backend

The default SAM configuration uses stack `bookstore-dev`, stage `dev`, and
region `ap-southeast-1`. Review the CloudFormation change set before approving:

```powershell
sam deploy
```

The deploy creates billable AWS resources. Do not proceed unless the CLI uses a
non-root identity, you have reviewed the change set, and you accept possible
charges. Budget alerts do not prevent charges.

## Publish the storefront

From `serverless-bookstore/` after a successful backend deployment:

```powershell
Set-Location frontend
npm ci
npm run build
.\deploy.ps1 -StackName bookstore-dev -Region ap-southeast-1
```

The script reads stack outputs, writes the public API and Cognito identifiers
to `dist/app-config.js`, uploads the frontend to the private asset bucket, and
creates a CloudFront invalidation. It does not deploy infrastructure. Open the
`FrontendUrl` CloudFormation output after the distribution is ready.

## Use the app

1. Open the `FrontendUrl` output.
2. Create an account with an email and a password containing at least eight
   characters, uppercase, lowercase, and a number.
3. Enter the verification code sent to the email address, then sign in.
4. Add a book with a JPG or PNG cover up to 5 MiB. Upload goes directly to S3
   using a short-lived presigned form.
5. Search titles/authors locally in the loaded catalogue. Only the book owner
   sees a delete button; the API independently checks ownership.

The storefront uses Cognito SRP and keeps its browser token storage in
`sessionStorage`. The REST API authorizer expects the Cognito ID token.
`GET /books` and `GET /health` are public; upload initialization, book
finalization, and deletion require authentication.

## Verify the API

The `ApiUrl` output ends in `/books`. A new table returns an empty array:

```powershell
$apiUrl = aws cloudformation describe-stacks --stack-name bookstore-dev --region ap-southeast-1 --query "Stacks[0].Outputs[?OutputKey=='ApiUrl'].OutputValue | [0]" --output text
curl.exe $apiUrl
```

See [docs/api-spec.md](docs/api-spec.md) for routes, authorization, and response
shapes, and [docs/test-plan.md](docs/test-plan.md) for local and cloud tests.
No AWS deployment or end-to-end cloud test is claimed by this repository state.
CloudWatch alarms, the operations dashboard, and X-Ray tracing are declared in
the SAM template. They require a deployment and traffic before their live
behavior can be verified. The optional GitHub pipeline also requires a
confirmed CodeConnections authorization and a reviewed CloudFormation
execution role.

## Cleanup

Only delete the dev stack after confirming its data and failure evidence can be
discarded. Empty the three S3 buckets first; CloudFormation cannot remove a
non-empty bucket:

```powershell
aws s3 rm s3://<OriginalBucketName> --recursive
aws s3 rm s3://<ResizedBucketName> --recursive
aws s3 rm s3://<FrontendBucketName> --recursive
sam delete --stack-name bookstore-dev --region ap-southeast-1
```

Never commit AWS credentials, `.env` files, generated frontend config for a
specific stack, `node_modules/`, or `.aws-sam/` build output.
