param(
    [string]$StackName = "bookstore-dev",
    [string]$Region = "ap-southeast-1"
)

$ErrorActionPreference = "Stop"
$distDirectory = Join-Path $PSScriptRoot "dist"

if (-not (Test-Path (Join-Path $distDirectory "index.html"))) {
    throw "Build the storefront first with: npm run build"
}

$stackOutputsJson = & aws cloudformation describe-stacks `
    --stack-name $StackName `
    --region $Region `
    --query "Stacks[0].Outputs" `
    --output json
if ($LASTEXITCODE -ne 0) {
    throw "Could not read outputs for CloudFormation stack '$StackName'."
}

$outputMap = @{}
foreach ($output in ($stackOutputsJson | ConvertFrom-Json)) {
    $outputMap[$output.OutputKey] = $output.OutputValue
}

foreach ($requiredOutput in @("ApiBaseUrl", "UserPoolId", "UserPoolClientId", "FrontendBucketName", "FrontendDistributionId", "FrontendUrl")) {
    if (-not $outputMap.ContainsKey($requiredOutput) -or -not $outputMap[$requiredOutput]) {
        throw "CloudFormation output '$requiredOutput' is missing. Deploy the current template first."
    }
}

$runtimeConfig = [ordered]@{
    apiBaseUrl = $outputMap.ApiBaseUrl
    userPoolId = $outputMap.UserPoolId
    userPoolClientId = $outputMap.UserPoolClientId
}
$configJson = $runtimeConfig | ConvertTo-Json -Compress
$configPath = Join-Path $distDirectory "app-config.js"
Set-Content -Path $configPath -Value "window.APP_CONFIG = $configJson;" -Encoding utf8 -NoNewline

$bucketUri = "s3://$($outputMap.FrontendBucketName)"
& aws s3 sync $distDirectory $bucketUri `
    --region $Region `
    --delete `
    --cache-control "public,max-age=31536000,immutable" `
    --exclude "index.html" `
    --exclude "app-config.js"
if ($LASTEXITCODE -ne 0) {
    throw "Could not publish static assets to '$bucketUri'."
}

& aws s3 cp (Join-Path $distDirectory "index.html") "$bucketUri/index.html" `
    --region $Region `
    --content-type "text/html; charset=utf-8" `
    --cache-control "no-cache,max-age=0,must-revalidate"
if ($LASTEXITCODE -ne 0) {
    throw "Could not publish index.html to '$bucketUri'."
}

& aws s3 cp $configPath "$bucketUri/app-config.js" `
    --region $Region `
    --content-type "application/javascript; charset=utf-8" `
    --cache-control "no-cache,no-store,must-revalidate"
if ($LASTEXITCODE -ne 0) {
    throw "Could not publish app-config.js to '$bucketUri'."
}

& aws cloudfront create-invalidation `
    --distribution-id $outputMap.FrontendDistributionId `
    --paths "/*"
if ($LASTEXITCODE -ne 0) {
    throw "Could not invalidate CloudFront distribution '$($outputMap.FrontendDistributionId)'."
}

Write-Output "Storefront published. Open $($outputMap.FrontendUrl)"
