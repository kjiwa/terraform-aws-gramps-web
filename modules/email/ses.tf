data "aws_partition" "current" {}
data "aws_region" "current" {}
data "aws_caller_identity" "current" {}

locals {
  region           = data.aws_region.current.region
  smtp_host        = "email-smtp.${local.region}.amazonaws.com"
  from_address     = "${var.from_local_part}@${var.primary_domain}"
  mail_from_domain = "${var.mail_from_subdomain}.${var.primary_domain}"
  account_id       = data.aws_caller_identity.current.account_id

  forward_count = var.forward == null ? 0 : 1

  # Fixed names, so the bucket policy and the Lambda permission can name the
  # rule's ARN before the rule exists: the rule itself depends on both.
  rule_set_name = "gramps-web-mail"
  rule_name     = "forward-privacy-contact"
  rule_arn      = "arn:${data.aws_partition.current.partition}:ses:${local.region}:${local.account_id}:receipt-rule-set/${local.rule_set_name}:receipt-rule/${local.rule_name}"

  # "Email Receiving endpoints", Amazon SES endpoints and quotas, AWS General Reference.
  receiving_regions = [
    "af-south-1", "ap-northeast-1", "ap-northeast-2", "ap-northeast-3", "ap-south-1",
    "ap-southeast-1", "ap-southeast-2", "ap-southeast-3", "ca-central-1", "eu-central-1",
    "eu-north-1", "eu-south-1", "eu-west-1", "eu-west-2", "eu-west-3", "il-central-1",
    "me-south-1", "sa-east-1", "us-east-1", "us-east-2", "us-west-1", "us-west-2",
  ]
}

resource "aws_sesv2_email_identity" "this" {
  email_identity = var.primary_domain
}

# Custom MAIL FROM gives SPF alignment under our own domain instead of
# amazonses.com. Reject behaviour means SES fails the send if the MX/SPF
# records are missing rather than silently falling back to the SES default.
resource "aws_sesv2_email_identity_mail_from_attributes" "this" {
  email_identity         = aws_sesv2_email_identity.this.email_identity
  mail_from_domain       = local.mail_from_domain
  behavior_on_mx_failure = "REJECT_MESSAGE"

  depends_on = [aws_route53_record.mail_from_mx, aws_route53_record.mail_from_spf]
}

resource "aws_ses_receipt_rule_set" "forward" {
  count = local.forward_count

  rule_set_name = local.rule_set_name

  lifecycle {
    precondition {
      condition     = contains(local.receiving_regions, local.region)
      error_message = "Forwarding privacy_contact_email needs a Region with SES email receiving. Deploy in one, or set privacy_contact_forward = false."
    }
  }
}

resource "aws_ses_active_receipt_rule_set" "forward" {
  count = local.forward_count

  rule_set_name = aws_ses_receipt_rule_set.forward[0].rule_set_name
}

resource "aws_ses_receipt_rule" "forward" {
  count = local.forward_count

  name          = local.rule_name
  rule_set_name = aws_ses_receipt_rule_set.forward[0].rule_set_name
  recipients    = [var.forward.address]
  enabled       = true
  scan_enabled  = true
  tls_policy    = "Optional"

  s3_action {
    bucket_name = aws_s3_bucket.mail[0].id
    position    = 1
  }

  lambda_action {
    function_arn    = aws_lambda_function.forward[0].arn
    invocation_type = "Event"
    position        = 2
  }

  # SES checks at rule creation that it may write and invoke.
  depends_on = [aws_s3_bucket_policy.mail, aws_lambda_permission.forward]
}
