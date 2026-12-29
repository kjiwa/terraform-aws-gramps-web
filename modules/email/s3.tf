# Received mail, held until the forwarder reads it. force_destroy because
# held mail would otherwise block turning forwarding off.
resource "aws_s3_bucket" "mail" {
  count = local.forward_count

  bucket        = "gramps-web-mail-${local.account_id}"
  force_destroy = true

  tags = {
    Name = "gramps-web-mail"
  }
}

resource "aws_s3_bucket_public_access_block" "mail" {
  count = local.forward_count

  bucket                  = aws_s3_bucket.mail[0].id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "mail" {
  count = local.forward_count

  bucket = aws_s3_bucket.mail[0].id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "mail" {
  count = local.forward_count

  bucket = aws_s3_bucket.mail[0].id

  rule {
    id     = "expire-mail"
    status = "Enabled"
    filter {}
    expiration {
      days = 30
    }
    abort_incomplete_multipart_upload {
      days_after_initiation = 7
    }
  }
}

data "aws_iam_policy_document" "mail" {
  count = local.forward_count

  statement {
    sid       = "AllowSESPuts"
    effect    = "Allow"
    actions   = ["s3:PutObject"]
    resources = ["${aws_s3_bucket.mail[0].arn}/*"]
    principals {
      type        = "Service"
      identifiers = ["ses.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [local.account_id]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceArn"
      values   = [local.rule_arn]
    }
  }

  # TLS-only.
  statement {
    sid       = "DenyInsecureTransport"
    effect    = "Deny"
    actions   = ["s3:*"]
    resources = [aws_s3_bucket.mail[0].arn, "${aws_s3_bucket.mail[0].arn}/*"]
    principals {
      type        = "*"
      identifiers = ["*"]
    }
    condition {
      test     = "Bool"
      variable = "aws:SecureTransport"
      values   = ["false"]
    }
  }
}

resource "aws_s3_bucket_policy" "mail" {
  count = local.forward_count

  bucket = aws_s3_bucket.mail[0].id
  policy = data.aws_iam_policy_document.mail[0].json
}
