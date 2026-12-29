# Root runs assert the gating local; module runs target modules/email, whose
# resources a root assertion cannot reach. Those runs are targeted because a
# mock cannot fill the identity's dkim_signing_attributes block, which the DKIM
# records index.

mock_provider "aws" {
  mock_data "aws_partition" {
    defaults = { partition = "aws" }
  }
  mock_data "aws_caller_identity" {
    defaults = { account_id = "123456789012", arn = "arn:aws:iam::123456789012:user/test" }
  }
  mock_data "aws_region" {
    defaults = { region = "us-east-1", name = "us-east-1" }
  }
  mock_data "aws_availability_zones" {
    defaults = { names = ["us-east-1a", "us-east-1b"] }
  }
  mock_data "aws_route53_zone" {
    defaults = { zone_id = "Z0000000000000TEST" }
  }
  mock_data "aws_ami" {
    defaults = { id = "ami-0123456789abcdef0" }
  }
  mock_data "aws_iam_policy_document" {
    defaults = { json = "{\"Version\":\"2012-10-17\",\"Statement\":[]}" }
  }
}

mock_provider "aws" {
  alias = "us_east_1"
  mock_data "aws_partition" {
    defaults = { partition = "aws" }
  }
  mock_data "aws_iam_policy_document" {
    defaults = { json = "{\"Version\":\"2012-10-17\",\"Statement\":[]}" }
  }
  mock_data "aws_caller_identity" {
    defaults = { account_id = "123456789012", arn = "arn:aws:iam::123456789012:user/test" }
  }
  mock_data "aws_region" {
    defaults = { region = "us-east-1", name = "us-east-1" }
  }
}

override_module {
  target = module.email
  outputs = {
    smtp_host              = "email-smtp.us-east-1.amazonaws.com"
    smtp_username          = "AKIATEST"
    from_address           = "gramps@example.org"
    smtp_password_ssm_path = "/gramps-web/prod/smtp-password"
    smtp_port              = 587
    smtp_use_starttls      = true
  }
}

override_resource {
  target          = module.edge.aws_acm_certificate.this
  override_during = plan
  values = {
    arn = "arn:aws:acm:us-east-1:123456789012:certificate/00000000-0000-0000-0000-000000000000"
    domain_validation_options = [
      { domain_name = "example.org", resource_record_name = "_a.example.org.", resource_record_type = "CNAME", resource_record_value = "a.acm.example." },
      { domain_name = "www.example.org", resource_record_name = "_b.example.org.", resource_record_type = "CNAME", resource_record_value = "b.acm.example." },
    ]
  }
}

override_resource {
  target          = module.edge.aws_acm_certificate.origin
  override_during = plan
  values = {
    arn = "arn:aws:acm:us-east-1:123456789012:certificate/11111111-1111-1111-1111-111111111111"
    domain_validation_options = [
      { domain_name = "origin.example.org", resource_record_name = "_o.origin.example.org.", resource_record_type = "CNAME", resource_record_value = "o.acm.example." },
    ]
  }
}

variables {
  primary_domain = "example.org"
  alert_email    = "ops@example.net"
  repo_url       = "https://github.com/kjiwa/terraform-aws-gramps-web"
  source_branch  = "release-0.9"
}

run "address_at_the_primary_domain_forwards" {
  command = plan
  providers = {
    aws           = aws
    aws.us_east_1 = aws.us_east_1
  }
  variables {
    privacy_contact_email = "privacy@example.org"
  }

  assert {
    condition     = local.privacy_forward
    error_message = "An address at primary_domain must be forwarded by default."
  }
}

run "switch_off_forwards_nothing" {
  command = plan
  providers = {
    aws           = aws
    aws.us_east_1 = aws.us_east_1
  }
  variables {
    privacy_contact_email   = "privacy@example.org"
    privacy_contact_forward = false
    alert_email             = "ops@example.org"
  }

  assert {
    condition     = !local.privacy_forward
    error_message = "privacy_contact_forward = false must leave the domain's mail alone, whatever alert_email is."
  }
}

run "address_at_another_domain_forwards_nothing" {
  command = plan
  providers = {
    aws           = aws
    aws.us_east_1 = aws.us_east_1
  }
  variables {
    privacy_contact_email = "privacy@notexample.org"
  }

  assert {
    condition     = !local.privacy_forward
    error_message = "An address outside primary_domain is not the deployment's to receive."
  }
}

run "empty_address_forwards_nothing" {
  command = plan
  providers = {
    aws           = aws
    aws.us_east_1 = aws.us_east_1
  }

  assert {
    condition     = !local.privacy_forward
    error_message = "Without a contact address there is nothing to forward."
  }
}

run "alert_email_at_the_primary_domain_cannot_receive_the_forward" {
  command = plan
  providers = {
    aws           = aws
    aws.us_east_1 = aws.us_east_1
  }
  variables {
    privacy_contact_email = "privacy@example.org"
    alert_email           = "ops@example.org"
  }
  expect_failures = [var.privacy_contact_forward]
}

run "local_part_too_long_for_a_reply_address_fails" {
  command = plan
  providers = {
    aws           = aws
    aws.us_east_1 = aws.us_east_1
  }
  variables {
    privacy_contact_email = "privacy-and-data-contact@example.org"
  }
  expect_failures = [var.privacy_contact_forward]
}

run "longest_local_part_forwards" {
  command = plan
  providers = {
    aws           = aws
    aws.us_east_1 = aws.us_east_1
  }
  variables {
    privacy_contact_email = "privacy-or-data-contact@example.org"
  }

  assert {
    condition     = local.privacy_forward
    error_message = "A 23-character local part leaves room for the reply label and must be forwarded."
  }
}

run "long_local_part_is_allowed_when_not_forwarded" {
  command = plan
  providers = {
    aws           = aws
    aws.us_east_1 = aws.us_east_1
  }
  variables {
    privacy_contact_email   = "privacy-and-data-contact@example.org"
    privacy_contact_forward = false
  }

  assert {
    condition     = !local.privacy_forward
    error_message = "The local-part limit applies only to a forwarded address."
  }
}

run "forwarding_receives_the_one_address" {
  command = plan
  module {
    source = "./modules/email"
  }
  plan_options {
    target = [
      aws_ses_receipt_rule.forward,
      aws_route53_record.inbound_mx,
      aws_s3_bucket_lifecycle_configuration.mail,
      aws_iam_role_policy.forward,
    ]
  }
  variables {
    env      = "prod"
    zone_ids = { "example.org" = "Z0000000000000TEST" }
    forward = {
      address         = "privacy@example.org"
      to              = "ops@example.net"
      site_title      = "Example Family"
      alert_topic_arn = "arn:aws:sns:us-east-1:123456789012:gramps-web-alerts"
    }
  }

  assert {
    condition     = aws_ses_receipt_rule.forward[0].recipients == toset(["privacy@example.org"])
    error_message = "The receipt rule must accept the privacy address and no other."
  }
  assert {
    condition = (
      aws_route53_record.inbound_mx[0].name == "example.org" &&
      aws_route53_record.inbound_mx[0].type == "MX" &&
      aws_route53_record.inbound_mx[0].records == toset(["10 inbound-smtp.us-east-1.amazonaws.com"])
    )
    error_message = "The apex MX must point at SES receiving in the module's region."
  }
  assert {
    condition     = aws_s3_bucket_lifecycle_configuration.mail[0].rule[0].expiration[0].days == 30
    error_message = "Stored mail must expire after 30 days."
  }
  assert {
    condition     = aws_lambda_function.forward[0].environment[0].variables.SITE_TITLE == "Example Family"
    error_message = "The function must be given the site title a relayed reply is sent under."
  }
  assert {
    condition = contains(
      flatten(data.aws_iam_policy_document.forward[0].statement[*].actions),
      "s3:ListBucket",
    )
    error_message = "The function must be able to list the mail bucket, or an expired original reads as access denied."
  }
}

run "no_forward_leaves_the_domain_without_inbound_mail" {
  command = plan
  module {
    source = "./modules/email"
  }
  plan_options {
    target = [
      aws_ses_receipt_rule.forward,
      aws_route53_record.inbound_mx,
      aws_s3_bucket_lifecycle_configuration.mail,
    ]
  }
  variables {
    env      = "prod"
    zone_ids = { "example.org" = "Z0000000000000TEST" }
  }

  assert {
    condition = (
      length(aws_ses_receipt_rule.forward) == 0 &&
      length(aws_route53_record.inbound_mx) == 0 &&
      length(aws_s3_bucket_lifecycle_configuration.mail) == 0
    )
    error_message = "Without forward, there must be no receipt rule, MX record or mail bucket."
  }
}
