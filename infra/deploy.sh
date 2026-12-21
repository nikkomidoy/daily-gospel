#!/usr/bin/env bash
# Builds the image and creates or updates the AWS stack.
# Usage: DOMAIN_NAME=gospel.example.com [HOSTED_ZONE_ID=Z...] [AWS_PROFILE=...] infra/deploy.sh
set -euo pipefail
cd "$(dirname "$0")/.."

: "${DOMAIN_NAME:?Set DOMAIN_NAME, for example gospel.example.com}"
STACK_NAME="${STACK_NAME:-daily-gospel}"
REGION="${AWS_REGION:-$(aws configure get region || true)}"
: "${REGION:?Set AWS_REGION, or a default region with: aws configure}"
export AWS_REGION="$REGION"

ACCOUNT="$(aws sts get-caller-identity --query Account --output text)"
REGISTRY="$ACCOUNT.dkr.ecr.$REGION.amazonaws.com"
IMAGE="$REGISTRY/$STACK_NAME:$(date -u +%Y%m%d%H%M%S)"

echo "Account $ACCOUNT, region $REGION, stack $STACK_NAME, https://$DOMAIN_NAME"
read -r -p "This creates resources that cost money. Continue? [y/N] " answer
[[ "$answer" == [yY] ]] || exit 1

aws ecr describe-repositories --repository-names "$STACK_NAME" >/dev/null 2>&1 ||
  aws ecr create-repository --repository-name "$STACK_NAME" \
    --image-scanning-configuration scanOnPush=true >/dev/null
aws ecr get-login-password | docker login --username AWS --password-stdin "$REGISTRY"
docker buildx build --platform linux/arm64 --provenance=false --tag "$IMAGE" --push .

# Settings not passed here keep the values from the previous deploy.
parameters=("DomainName=$DOMAIN_NAME" "ImageUri=$IMAGE")
[[ -n "${HOSTED_ZONE_ID:-}" ]] && parameters+=("HostedZoneId=$HOSTED_ZONE_ID")
[[ -n "${TIME_ZONE:-}" ]] && parameters+=("TimeZone=$TIME_ZONE")
[[ -n "${MIN_TASKS:-}" ]] && parameters+=("MinTasks=$MIN_TASKS")
[[ -n "${MAX_TASKS:-}" ]] && parameters+=("MaxTasks=$MAX_TASKS")

aws cloudformation deploy --stack-name "$STACK_NAME" --template-file infra/cloudformation.yaml \
  --capabilities CAPABILITY_IAM --no-fail-on-empty-changeset --parameter-overrides "${parameters[@]}"
aws cloudformation describe-stacks --stack-name "$STACK_NAME" \
  --query "Stacks[0].Outputs[].[OutputKey,OutputValue]" --output table
