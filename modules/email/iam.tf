resource "aws_iam_user" "smtp" {
  name = "gramps-web-ses-smtp"

  tags = {
    Name = "gramps-web-ses-smtp"
  }
}

# SES SMTP cannot authenticate with the instance role, so a dedicated user
# with a long-lived key is required. Scope to our identity and From address.
data "aws_iam_policy_document" "smtp_send" {
  statement {
    sid       = "SESSend"
    effect    = "Allow"
    actions   = ["ses:SendRawEmail"]
    resources = [aws_sesv2_email_identity.this.arn]

    condition {
      test     = "StringEquals"
      variable = "ses:FromAddress"
      values   = [local.from_address]
    }
  }
}

resource "aws_iam_user_policy" "smtp_send" {
  name   = "ses-send"
  user   = aws_iam_user.smtp.name
  policy = data.aws_iam_policy_document.smtp_send.json
}

resource "aws_iam_access_key" "smtp" {
  user = aws_iam_user.smtp.name
}

data "aws_iam_policy_document" "forward_assume" {
  count = local.forward_count

  statement {
    effect  = "Allow"
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "forward" {
  count = local.forward_count

  name               = local.forward_function_name
  assume_role_policy = data.aws_iam_policy_document.forward_assume[0].json

  tags = {
    Name = local.forward_function_name
  }
}

data "aws_iam_policy_document" "forward" {
  count = local.forward_count

  statement {
    sid       = "OwnLogs"
    effect    = "Allow"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.forward[0].arn}:*"]
  }

  statement {
    sid       = "ReadMail"
    effect    = "Allow"
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.mail[0].arn}/*"]
  }

  # Without it S3 answers access denied for an expired message, which the
  # function could not tell from a real denial.
  statement {
    sid       = "ListMail"
    effect    = "Allow"
    actions   = ["s3:ListBucket"]
    resources = [aws_s3_bucket.mail[0].arn]
  }

  statement {
    sid       = "SESSend"
    effect    = "Allow"
    actions   = ["ses:SendRawEmail"]
    resources = [aws_sesv2_email_identity.this.arn]

    condition {
      test     = "StringEquals"
      variable = "ses:FromAddress"
      values   = [var.forward.address]
    }
  }

  statement {
    sid       = "ReportFailure"
    effect    = "Allow"
    actions   = ["sns:Publish"]
    resources = [var.forward.alert_topic_arn]
  }
}

resource "aws_iam_role_policy" "forward" {
  count = local.forward_count

  name   = local.forward_function_name
  role   = aws_iam_role.forward[0].id
  policy = data.aws_iam_policy_document.forward[0].json
}
