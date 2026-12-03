# Architecture — Sprints 2–4

```mermaid
flowchart LR
    Browser -->|GET /books| API[API Gateway REST API]
    API -->|GET| List[ListData Lambda]
    List -->|Scan| DB[(DynamoDB books)]
    List -->|Sign GET, 900 s| Browser
    Browser -->|POST /books/upload-url| API
    API -->|POST| Write[WriteData Lambda]
    Write -->|Sign POST, 900 s| Browser
    Browser -->|HTTPS form POST| Original[(Private original S3 bucket)]
    Browser -->|POST /books metadata| API
    Write -->|HeadObject| Original
    Write -->|PutItem| DB
    Original -->|ObjectCreated: original/*.jpg, *.png| Resize[ResizeImage Lambda]
    Resize -->|GetItem / check deletion state| DB
    Resize -->|Put JPEG thumbnail| Resized[(Private resized S3 bucket)]
    Resize -->|Retries exhausted| DLQ[SQS resize DLQ]
    Browser -->|DELETE /books/{id}| API
    API -->|DELETE| Delete[DeleteData Lambda]
    Delete -->|Mark deleting; delete item| DB
    Delete -->|Delete original + thumbnail| Original
    Delete -->|Delete thumbnail| Resized
    API -->|GET /health| Health[HealthCheck Lambda]
    API -->|Metrics and traces| CW[CloudWatch + X-Ray]
    GitHub -->|Source connection| Pipeline[CodePipeline + CodeBuild]
    Pipeline -->|SAM deploy + frontend publish| CloudFront
```

## Service choices

- **API Gateway REST API** routes the catalogue and write requests to their
  Lambda handlers and provides the existing CORS configuration. It is retained
  as the project's established API front door; a Lambda Function URL would not
  provide the same multi-route API structure.
- **Lambda** keeps short-lived HTTP handlers on demand without managing
  servers. The S3 upload bypasses Lambda because base64-encoded images can
  exceed the synchronous request payload limit.
- **DynamoDB on-demand** stores book metadata without provisioning idle
  capacity; a relational database would add operational setup unnecessary for
  the current key-value catalogue.
- **Private S3 buckets with presigned POST/GET** keep images out of public
  access while allowing the browser to upload directly. This avoids proxying
  image bytes through API Gateway and Lambda.
- **The resized bucket** is separate from the source bucket so generated
  thumbnails cannot recursively trigger the resize function.
- **S3 ObjectCreated + Lambda** resize images asynchronously so image processing
  does not delay book creation. Lambda retries failures and routes exhausted
  invocations to an encrypted SQS dead-letter queue. The original bucket event
  filters only `original/*.jpg` and `original/*.png`; output goes to a different
  bucket, preventing recursive invocation.
- **Pillow** is isolated in a Lambda layer, keeping image dependencies out of
  the other function packages. The worker validates file format, byte size,
  image dimensions, and the final resized output.
- **Deletion state** coordinates asynchronous image work with DELETE requests.
  A book is hidden while marked `deleting`; the thumbnail worker checks that
  state before and after writing, avoiding a late thumbnail for a deleted book.
- **Cognito user pools** verify email and issue browser-session tokens. The
  REST API authorizer protects upload initialization, book finalization, and
  deletion; `write_data` binds each record to the authenticated `sub`, and
  `delete_data` enforces ownership server-side.
- **CloudFront with Origin Access Control** serves the static frontend over
  HTTPS while the S3 asset bucket remains private. The distribution uses its
  default hostname and certificate; custom domains and ACM are not configured.
- **CloudFront response headers** enforce a restrictive content security
  policy, HSTS, content-type protection, and clickjacking protection.
- **`GET /health`** reports API reachability only; it does not claim that S3 or
  DynamoDB is healthy.
- **CloudWatch and X-Ray** collect Lambda and API-stage traces, retain Lambda
  logs for 14 days, provide a six-widget operations dashboard, and alert on API
  5xx rate and Lambda errors through SNS. An email subscription is optional
  and must be confirmed by its recipient.
- **CodePipeline and CodeBuild** are defined in the separate, opt-in
  `ci/pipeline.yaml` stack. The pipeline builds/tests the app, deploys the SAM
  stack, and publishes the storefront. GitHub authorization and the
  CloudFormation execution role remain prerequisites.

## Security and lifecycle constraints

- All three application buckets (original images, resized images, and frontend
  assets) block public access, use SSE-S3, and deny non-HTTPS requests. The
  optional CI stack has a separate private, encrypted artifact bucket.
- The frontend bucket grants `s3:GetObject` only to the CloudFront distribution
  ARN (`AWS:SourceArn`); the CloudFront origin signs requests with OAC/SigV4.
- Lambda policies use exact actions and exact table/queue ARNs. S3 object
  permissions are limited to the required `original/`, `resized/`, or frontend
  object paths; the suffix wildcard is required because each key is generated
  at runtime, and no policy grants access to all AWS resources.
- Upload forms are valid for 15 minutes and constrain object key, MIME type,
  and size. Download URLs expire after 15 minutes.
- User-pool MFA and threat-protection features are not configured in this
  demo. Add MFA and evaluate Cognito threat protection before production use.
- S3 access logging, CloudTrail S3 data events, and per-request S3 CloudWatch
  metrics are not enabled in the dev template. Enable the required observability
  controls for production and review their request, log-storage, and event
  pricing first.
- Development buckets, user pool, and table are configured for stack deletion.
  Empty all three S3 buckets before `sam delete`; CloudFormation does not empty
  buckets.
- CloudWatch Logs encrypts data at rest by default; Lambda log groups have a
  14-day retention period. X-Ray tracing, CloudWatch metrics/alarms, dashboard
  storage, and SNS delivery can incur usage-based charges.
- Budgets provide alerts, not a spending cap. This design has not been deployed
  to AWS and no cloud cost or integration result is claimed. Dashboard metrics,
  alarm delivery, X-Ray service maps, pipeline runs, and cleanup remain
  unverified in a live account.

Review current [S3 pricing](https://aws.amazon.com/s3/pricing/),
[CloudFront pricing](https://aws.amazon.com/cloudfront/pricing/), and
[Cognito pricing](https://aws.amazon.com/cognito/pricing/) before deployment;
charges depend on region, requests, data transfer, and usage.
