locals {
  forward_function_name = "gramps-web-mail-forward"
}

data "archive_file" "forward" {
  count = local.forward_count

  type        = "zip"
  source_file = "${path.module}/lambda/forward.py"
  output_path = "${path.module}/dist/forward.zip"
}

resource "aws_cloudwatch_log_group" "forward" {
  count = local.forward_count

  name              = "/aws/lambda/${local.forward_function_name}"
  retention_in_days = 30

  tags = {
    Name = local.forward_function_name
  }
}

resource "aws_lambda_function" "forward" {
  count = local.forward_count

  function_name    = local.forward_function_name
  role             = aws_iam_role.forward[0].arn
  runtime          = "python3.13"
  architectures    = ["arm64"]
  handler          = "forward.handler"
  filename         = data.archive_file.forward[0].output_path
  source_code_hash = data.archive_file.forward[0].output_base64sha256
  memory_size      = 256
  timeout          = 30

  # Without this the runtime can auto-create the log group first and
  # Terraform's create then conflicts.
  depends_on = [aws_cloudwatch_log_group.forward]

  environment {
    variables = {
      MAIL_BUCKET  = aws_s3_bucket.mail[0].id
      FORWARD_FROM = var.forward.address
      FORWARD_TO   = var.forward.to
      SITE_TITLE   = var.forward.site_title
    }
  }

  tags = {
    Name = local.forward_function_name
  }
}

resource "aws_lambda_permission" "forward" {
  count = local.forward_count

  statement_id   = "AllowSES"
  action         = "lambda:InvokeFunction"
  function_name  = aws_lambda_function.forward[0].function_name
  principal      = "ses.amazonaws.com"
  source_account = local.account_id
  source_arn     = local.rule_arn
}

resource "aws_lambda_function_event_invoke_config" "forward" {
  count = local.forward_count

  function_name = aws_lambda_function.forward[0].function_name

  destination_config {
    on_failure {
      destination = var.forward.alert_topic_arn
    }
  }

  # Lambda rejects a destination the role cannot yet publish to.
  depends_on = [aws_iam_role_policy.forward]
}
