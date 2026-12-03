# Test plan — Sprints 2–5

## Local automated tests

Run from `serverless-bookstore/`:

```powershell
python -m pytest tests/unit -q
```

| Case | Expected | Local result |
|---|---|---|
| Empty DynamoDB scan | `GET /books` returns 200 and `[]` | Pass |
| Private image in catalogue | Response contains a 900-second presigned GET URL | Pass |
| Unsupported upload MIME type | Upload initialization returns 400 and creates no form | Pass |
| JPG/PNG upload initialization | Form expires in 900 seconds and constrains MIME and size to 1–5 MiB | Pass |
| Invalid price | Finalization returns 400 before checking S3 | Pass |
| Missing uploaded object | Finalization returns 400 | Pass |
| S3 access denied | Finalization returns 500, not a misleading missing-upload response | Pass |
| MIME spoof / bad file signature | Finalization returns 400 and does not create a record | Pass |
| Valid JPG and PNG objects | Finalization checks S3 metadata and signatures, then writes the record | Pass |
| Missing Cognito subject at finalization | Handler returns 401 without reading S3 or DynamoDB | Pass |
| Resize width limit | 800x200 source produces a 400x100 JPEG thumbnail | Pass |
| Palette PNG transparency | Transparent pixels are flattened onto a white JPEG background | Pass |
| Resize format mismatch | Worker rejects bytes that do not match the `.jpg`/`.png` extension | Pass |
| Resize before metadata finalization | Worker waits briefly, then raises for Lambda retry rather than losing the event | Pass |
| Resize during book deletion | Worker discards the thumbnail when the record is marked `deleting` | Pass |
| Oversized object reaches worker | Worker rejects it before downloading the object | Pass |
| Delete owned book | Handler marks the record, deletes original and thumbnail objects, then deletes the record | Pass |
| Delete missing book | Handler returns 404 and does not call S3 | Pass |
| Delete another user's book | Handler returns 403 without changing the record or objects | Pass |
| Missing Cognito subject at deletion | Handler returns 401 without reading or deleting data | Pass |
| S3 cleanup fails | Handler returns 500 and retains the hidden `deleting` record for retry | Pass |
| Health endpoint | `GET /health` returns the configured version | Pass |
| Catalogue during deletion | Records marked `deleting` are not returned | Pass |

These are mocked unit tests (32 passed at the last run). The 5-MiB limit is
checked in the generated presigned policy; no real S3 upload or AWS integration
test has been performed.

## Local frontend checks

| Case | Expected | Local result |
|---|---|---|
| Vite production build | Static storefront bundle compiles | Pass |
| Responsive layout at 375 px and 1440 px | No horizontal overflow | Pass |
| Local storefront load with missing AWS config | Shows a configuration notice and no console errors | Pass |

## Cloud acceptance tests — pending deployment

| Case | Expected | Actual |
|---|---|---|
| Open `FrontendUrl` | CloudFront serves the app over HTTPS from the private asset bucket | Not run |
| Sign up and confirm email | Cognito issues a user session after email verification | Not run |
| Call protected routes without token | API Gateway returns 401 | Not run |
| Call protected routes with invalid/expired token | API Gateway returns 401 and the storefront requests sign-in | Not run |
| Add a book as a verified user | Final record contains that user's Cognito `sub` | Not run |
| Delete another user's book | API returns 403; storefront hides the other owner's delete button | Not run |
| Search a loaded catalogue | Results narrow immediately without another API request | Not run |
| Upload a 6-MB image | S3 rejects the form because it exceeds the signed size condition | Not run |
| Upload a PDF | API rejects the upload-url request with 400 | Not run |
| Upload a 1-MB JPG/PNG and finalize | S3 stores it privately; API returns 201 and `GET /books` returns a temporary image URL | Not run |
| Upload an image after finalization | Thumbnail appears in the resized bucket within the target time | Not run |
| Corrupt an uploaded image | Async retry exhausts and message is visible in the resize DLQ | Not run |
| Delete a book | Record and both objects disappear; missing objects do not block cleanup | Not run |
| Access the image without a presigned URL | S3 denies access | Not run |
| Delete the dev stack | Table and all empty buckets are removed | Not run |
| CloudWatch dashboard | Six widgets show API and all five Lambda metric groups after traffic | Not run |
| API 5xx alarm | Rate above 1% over five minutes changes alarm state | Not run |
| Lambda error alarm | A function error changes alarm state | Not run |
| SNS email delivery | Recipient confirms subscription and receives an alarm notification | Not run |
| X-Ray service map | Sampled API/Lambda trace appears in the service map | Not run |
| GitHub pipeline | Authorized source push runs tests, deploys, publishes frontend, and invalidates CloudFront | Not run |
| Pipeline rollback | Reverting a commit restores the previous application revision | Not run |

No Sprint 2, 3, or 4 resource has been deployed. Do not treat the local
results as proof of AWS integration or billing behavior.

## Infrastructure checks

- `sam validate --lint --template-file template.yaml`: pass after adding
  monitoring resources.
- `sam validate --lint --template-file ci/pipeline.yaml`: pass for the optional
  pipeline stack.
- `ci/buildspec.yml`: YAML parsing and required-phase check pass.
- CloudWatch dashboard body parses as JSON and contains six widgets.
- `git diff --check`: pass.
- Local working-tree pattern scan found no common AWS/GitHub key patterns or
  IAM wildcard `Resource` values; this is not a full Git-history secret scan.
- `frontend/deploy.ps1`: PowerShell parser reported no syntax errors.
- `sam build --use-container`: not completed because Docker Desktop is not
  installed/running in this environment. Pillow needs a Linux-compatible
  runtime package; do not use a Windows-built Pillow wheel for Lambda.
- The template now declares X-Ray tracing, 14-day Lambda log retention,
  CloudWatch metrics/dashboard/alarms, and an optional SNS email subscription.
  Their live behavior is unverified until deployment.
- `ci/pipeline.yaml` and `ci/buildspec.yml` are local IaC/build definitions only.
  The CodeConnections authorization, pipeline execution role, builds, and
  deployments have not been created or tested in AWS.
- `cfn-guard` 3.4.0 with AWS Guard Rules Registry S3 rules for blocked public
  access, server-side encryption, and HTTPS-only bucket policies: all pass.
  This is a focused check of those three controls, not a full compliance audit.
