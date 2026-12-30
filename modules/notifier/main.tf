# Emails the weekly share post (lambda/notifier.py). It reads the tree through
# the app's API as a Gramps Web user of its own, so it needs no access to the
# data volume or the media bucket.

locals {
  name = "gramps-web-notifier"

  # Named one by one, so nothing else in lambda/ can change the bundle's hash.
  runtime_files = ["notifier.py", "tree.py", "post.py", "share.html", "share.txt"]
}

data "archive_file" "this" {
  type        = "zip"
  output_path = "${path.module}/dist/notifier.zip"

  dynamic "source" {
    for_each = local.runtime_files
    content {
      content  = file("${path.module}/lambda/${source.value}")
      filename = source.value
    }
  }
}

resource "aws_cloudwatch_log_group" "this" {
  name              = "/aws/lambda/${local.name}"
  retention_in_days = 30

  tags = {
    Name = local.name
  }
}

resource "aws_lambda_function" "this" {
  function_name    = local.name
  role             = aws_iam_role.this.arn
  runtime          = "python3.13"
  architectures    = ["arm64"]
  handler          = "notifier.handler"
  filename         = data.archive_file.this.output_path
  source_code_hash = data.archive_file.this.output_base64sha256
  memory_size      = 256
  timeout          = 120

  # Without this the runtime can auto-create the log group first and
  # Terraform's create then conflicts.
  depends_on = [aws_cloudwatch_log_group.this]

  environment {
    variables = {
      SITE_URL           = var.site_url
      SITE_TITLE         = var.site_title
      FROM_ADDRESS       = var.from_address
      USERNAME           = "notifier"
      PASSWORD_PARAMETER = aws_ssm_parameter.password.name
      TIMEZONE           = var.timezone
      HOUR               = tostring(var.hour)
      SHARE_DAYS         = var.share_post == null ? "" : join(",", var.share_post.days)
      ROOTS              = var.share_post == null ? "" : join(",", var.share_post.roots)
      RECIPIENTS         = var.share_post == null ? "" : join(",", var.share_post.recipients)
      INCLUDE_DECEASED   = tostring(var.include_deceased)
      EVENT_TYPES        = join(",", var.event_types)
      ASKS               = var.share_post == null ? "" : join(",", var.share_post.asks)
    }
  }

  tags = {
    Name = local.name
  }
}

# A failed run is reported and not retried, so a post is never sent twice.
resource "aws_lambda_function_event_invoke_config" "this" {
  function_name          = aws_lambda_function.this.function_name
  maximum_retry_attempts = 0

  destination_config {
    on_failure {
      destination = var.alert_topic_arn
    }
  }

  # Lambda rejects a destination the role cannot yet publish to.
  depends_on = [aws_iam_role_policy.this]
}
