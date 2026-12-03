# AWS cost report

## Status

No AWS application or CI/CD stack has been deployed from this repository, so
there is no project-specific Cost Explorer history to report. Do not record
`$0` as measured project cost; this is **missing usage data**, not a verified
zero-cost result. AWS Budgets send alerts and do not cap or stop charges.

## Measured spend

Complete this table from Cost Explorer after the project has run. Record the
date range, region, account scope, cost metric, and extraction date. Keep the
account ID out of screenshots and shared reports.

| Period (UTC) | Region | Cost Explorer metric | Actual USD | Source/export | Notes |
|---|---|---|---:|---|---|
| | ap-southeast-1 | UnblendedCost | | | |
| | ap-southeast-1 | UnblendedCost | | | |
| | ap-southeast-1 | UnblendedCost | | | |
| | ap-southeast-1 | UnblendedCost | | | |

Extraction date: **not yet recorded**  
Stack deployed during these periods: **no**

## Scale scenarios

Do not fill projections until there is measured usage. For each service, record
the measured unit cost and request/storage/data-transfer volume, then show the
assumption and formula used for 10x and 100x traffic. Fixed charges and
non-linear pricing must be recalculated from current AWS pricing rather than
multiplied blindly.

| Service | Measured baseline volume | Measured USD | 10x assumptions and estimate | 100x assumptions and estimate |
|---|---:|---:|---|---|
| Lambda | | | | |
| API Gateway | | | | |
| DynamoDB | | | | |
| S3 / transfer | | | | |
| CloudFront | | | | |
| Cognito | | | | |
| CloudWatch / X-Ray | | | | |
| CodePipeline / CodeBuild (if enabled) | | | | |
| **Total** | | | | |

## Cost controls to verify

- DynamoDB uses on-demand billing; S3 and CloudWatch retention are bounded by
  lifecycle/retention settings.
- The CI pipeline is separate and opt-in; its CodePipeline, CodeBuild, artifact
  storage, logs, and invalidations can incur charges.
- CloudFront, Cognito, X-Ray, CloudWatch metrics/alarms, and data transfer
  charges depend on region and usage. Review current AWS pricing before
  deployment.
- Empty the stack's S3 buckets before stack deletion. Confirm remaining
  resources and billing after cleanup; a budget alert is not a hard limit.
