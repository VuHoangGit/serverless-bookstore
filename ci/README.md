# CI/CD pipeline

`pipeline.yaml` is a separate, opt-in CloudFormation stack. It creates a
CodeConnections GitHub connection, CodePipeline V2, a CodeBuild project, a
short-retention build log group, and a private artifact bucket. Nothing in the
main SAM stack creates or charges for these pipeline resources.

## Prerequisites

- The application stack must already exist and have successfully deployed the
  current `template.yaml`.
- Use a non-root identity with reviewed permissions to create the pipeline
  resources.
- Supply an existing CloudFormation execution role ARN. It must trust
  `cloudformation.amazonaws.com` and have only the permissions needed to update
  this application's resources. The build role can pass only that exact role.
- Read `FrontendBucketName` and `FrontendDistributionId` from the application
  stack outputs.
- Supply the GitHub repository as `owner/name`. The configured branch defaults
  to `dev`.

## Create and authorize the pipeline

The connection created by CloudFormation starts in `PENDING`. Open the
connection shown in the AWS Console and complete GitHub authorization before
expecting source changes to start a build. There is no API-only authorization
path. Creating the pipeline can incur CodePipeline, CodeBuild, S3, CloudWatch,
and data-transfer charges; Budgets are alerts, not a spending cap.

```powershell
aws cloudformation deploy `
  --template-file ci/pipeline.yaml `
  --stack-name bookstore-ci `
  --region ap-southeast-1 `
  --capabilities CAPABILITY_IAM `
  --parameter-overrides `
    RepositoryFullName=OWNER/REPOSITORY `
    BranchName=dev `
    ApplicationStackName=bookstore-dev `
    Stage=dev `
    TableName=books `
    CloudFormationExecutionRoleArn=arn:aws:iam::ACCOUNT_ID:role/BOOKSTORE_CFN_ROLE `
    FrontendBucketName=FRONTEND_BUCKET_OUTPUT `
    FrontendDistributionId=FRONTEND_DISTRIBUTION_OUTPUT
```

Replace every placeholder with real values before running the command. Do not
commit account IDs, role ARNs, or generated configuration to source control.
After the connection status is `AVAILABLE`, push a commit to the configured
branch and confirm the build and deploy in CodePipeline. This procedure has
not been run against AWS in this repository.

The CodeBuild role scopes S3 publishing to the supplied frontend bucket,
CloudFront invalidation to the supplied distribution, CloudFormation changes
to the configured application stack, and `iam:PassRole` to the supplied
execution role. Review the execution role's own policy separately; the
pipeline template intentionally does not create an unrestricted deployment
role.

## Build phases

`buildspec.yml` installs SAM CLI if it is absent, installs test dependencies,
validates the SAM template, runs unit tests and the frontend build, builds and
packages the SAM application, updates the application stack, writes public
runtime configuration, publishes the storefront, and invalidates CloudFront.

The application stack's `AlarmEmail` parameter is optional. When provided, a
recipient must confirm the SNS subscription from the confirmation email.

## Rollback and cleanup

For an application rollback, revert the release commit on the configured
branch and let the pipeline deploy that revision. If a CloudFormation update
fails, inspect stack events; CloudFormation normally rolls the failed update
back. A tested rollback is still pending because no AWS deployment exists.

Before removing the CI stack, disable the pipeline and empty the dedicated
artifact bucket, including noncurrent object versions; then delete the
`bookstore-ci` stack. The GitHub connection may need separate revocation in
the AWS Console. Do not run these cleanup steps until artifacts and audit
evidence are no longer needed.
