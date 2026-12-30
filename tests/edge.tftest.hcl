# Targets modules/edge directly with the inputs the root would pass.

mock_provider "aws" {
  mock_data "aws_partition" {
    defaults = { partition = "aws" }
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
}

override_resource {
  target          = aws_acm_certificate.this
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
  target          = aws_acm_certificate.origin
  override_during = plan
  values = {
    arn = "arn:aws:acm:us-east-2:123456789012:certificate/11111111-1111-1111-1111-111111111111"
    domain_validation_options = [
      { domain_name = "origin.example.org", resource_record_name = "_o.origin.example.org.", resource_record_type = "CNAME", resource_record_value = "o.acm.example." },
    ]
  }
}

override_resource {
  target          = aws_cloudfront_response_headers_policy.security
  override_during = plan
  values          = { id = "00000000-0000-0000-0000-00000000aaaa" }
}

variables {
  env              = "prod"
  primary_domain   = "example.org"
  redirect_domains = []
  eip_public_ip    = "192.0.2.10"
  origin_secret    = "origin-secret-for-tests"
  zone_ids         = { "example.org" = "Z0000000000000TEST" }
}

run "origin_certificate_is_exportable_for_the_origin_host" {
  command = plan
  module {
    source = "./modules/edge"
  }
  providers = {
    aws           = aws
    aws.us_east_1 = aws.us_east_1
  }

  assert {
    condition     = aws_acm_certificate.origin.domain_name == "origin.example.org"
    error_message = "The origin certificate must name origin.<primary_domain>."
  }
  assert {
    condition     = aws_acm_certificate.origin.options[0].export == "ENABLED"
    error_message = "The origin certificate must be exportable; the instance exports it at deploy time."
  }
  assert {
    condition     = aws_acm_certificate.origin.validation_method == "DNS"
    error_message = "The origin certificate must validate over DNS."
  }
  assert {
    condition     = contains(keys(aws_route53_record.cert_validation), "origin.example.org:origin.example.org")
    error_message = "The origin certificate's validation record must be created."
  }
}

run "primary_distribution_reaches_the_origin_over_https" {
  command = plan
  module {
    source = "./modules/edge"
  }
  providers = {
    aws           = aws
    aws.us_east_1 = aws.us_east_1
  }

  assert {
    condition = alltrue([
      for o in aws_cloudfront_distribution.primary.origin :
      o.custom_origin_config[0].origin_protocol_policy == "https-only" if o.origin_id == "ec2-origin"
    ])
    error_message = "The ec2-origin must use https-only."
  }

  # The origin certificate names origin.<primary_domain>; a forwarded viewer
  # Host would be checked against it instead and fail the handshake.
  assert {
    condition     = aws_cloudfront_distribution.primary.default_cache_behavior[0].origin_request_policy_id == "b689b0a8-53d0-40ab-baf2-68738e2966ac"
    error_message = "The default behavior must use AllViewerExceptHostHeader."
  }
}

run "redirect_distribution_reaches_the_origin_over_https" {
  command = plan
  module {
    source = "./modules/edge"
  }
  providers = {
    aws           = aws
    aws.us_east_1 = aws.us_east_1
  }

  assert {
    condition = alltrue([
      for d in aws_cloudfront_distribution.redirect : alltrue([
        for o in d.origin : o.custom_origin_config[0].origin_protocol_policy == "https-only" if o.origin_id == "ec2-origin"
      ])
    ])
    error_message = "The redirect distributions' ec2-origin must use https-only."
  }
}

run "ec2_origin_carries_the_secret_header" {
  command = plan
  module {
    source = "./modules/edge"
  }
  providers = {
    aws           = aws
    aws.us_east_1 = aws.us_east_1
  }

  assert {
    condition = alltrue([
      for o in aws_cloudfront_distribution.primary.origin :
      length([for h in o.custom_header : h if h.name == "X-Origin-Verify"]) == 1 if o.origin_id == "ec2-origin"
    ])
    error_message = "The primary distribution's ec2-origin must send X-Origin-Verify, which the proxy requires."
  }
  assert {
    condition = alltrue([
      for o in aws_cloudfront_distribution.primary.origin :
      length(o.custom_header) == 0 if o.origin_id != "ec2-origin"
    ])
    error_message = "Only the EC2 origin may receive the secret; the S3, status and caller origins must not."
  }
}

run "security_headers_policy_sets_hsts_nosniff_referrer_and_frame_ancestors" {
  command = plan
  module {
    source = "./modules/edge"
  }
  providers = {
    aws           = aws
    aws.us_east_1 = aws.us_east_1
  }

  assert {
    condition     = aws_cloudfront_response_headers_policy.security.security_headers_config[0].strict_transport_security[0].access_control_max_age_sec >= 31536000
    error_message = "HSTS must last at least a year."
  }
  assert {
    condition     = aws_cloudfront_response_headers_policy.security.security_headers_config[0].content_type_options[0].override
    error_message = "X-Content-Type-Options: nosniff must be set."
  }
  assert {
    condition     = aws_cloudfront_response_headers_policy.security.security_headers_config[0].referrer_policy[0].referrer_policy == "strict-origin-when-cross-origin"
    error_message = "A referrer policy must be set."
  }
  assert {
    condition     = strcontains(aws_cloudfront_response_headers_policy.security.security_headers_config[0].content_security_policy[0].content_security_policy, "frame-ancestors")
    error_message = "A frame-ancestors CSP must be set."
  }
  assert {
    condition = anytrue([
      for h in aws_cloudfront_response_headers_policy.security.custom_headers_config[0].items :
      h.header == "X-Robots-Tag" && h.value == "noindex" && h.override
    ])
    error_message = "X-Robots-Tag: noindex must be set, so search engines drop the site."
  }
}

run "privacy_page_is_off_by_default" {
  command = plan
  module {
    source = "./modules/edge"
  }
  providers = {
    aws           = aws
    aws.us_east_1 = aws.us_east_1
  }

  assert {
    condition     = length(aws_cloudfront_function.privacy_index) == 0
    error_message = "Without the privacy page there must be no rewrite function."
  }
  assert {
    condition = alltrue([
      for b in aws_cloudfront_distribution.primary.ordered_cache_behavior :
      !startswith(b.path_pattern, "/_privacy")
    ])
    error_message = "Without the privacy page no behavior may claim /_privacy."
  }
}

run "privacy_page_is_served_from_the_static_origin" {
  command = plan
  module {
    source = "./modules/edge"
  }
  providers = {
    aws           = aws
    aws.us_east_1 = aws.us_east_1
  }
  variables {
    privacy_page = true
  }

  assert {
    condition = one([
      for b in aws_cloudfront_distribution.primary.ordered_cache_behavior :
      b.target_origin_id if b.path_pattern == "/_privacy*"
    ]) == "errors-s3"
    error_message = "/_privacy* must be served from the error-pages bucket."
  }
  assert {
    condition = one([
      for b in aws_cloudfront_distribution.primary.ordered_cache_behavior :
      one(b.function_association).event_type if b.path_pattern == "/_privacy*"
    ]) == "viewer-request"
    error_message = "/_privacy* must run the index rewrite at viewer-request."
  }
  assert {
    condition = index(
      aws_cloudfront_distribution.primary.ordered_cache_behavior[*].path_pattern, "/_privacy*"
    ) < index(aws_cloudfront_distribution.primary.ordered_cache_behavior[*].path_pattern, "*.js")
    error_message = "/_privacy* must match before the static-asset patterns."
  }
}

run "app_and_static_behaviors_carry_the_headers_policy" {
  command = plan
  module {
    source = "./modules/edge"
  }
  providers = {
    aws           = aws
    aws.us_east_1 = aws.us_east_1
  }

  assert {
    condition     = aws_cloudfront_distribution.primary.default_cache_behavior[0].response_headers_policy_id == aws_cloudfront_response_headers_policy.security.id
    error_message = "The default behavior must attach the security headers policy."
  }
  assert {
    condition = alltrue([
      for b in aws_cloudfront_distribution.primary.ordered_cache_behavior :
      b.response_headers_policy_id == aws_cloudfront_response_headers_policy.security.id
      if b.target_origin_id == "ec2-origin" || b.target_origin_id == "errors-s3"
    ])
    error_message = "Every behavior on the EC2 origin or the error pages must attach the security headers policy."
  }
}

run "share_page_is_off_by_default" {
  command = plan
  module {
    source = "./modules/edge"
  }
  providers = {
    aws           = aws
    aws.us_east_1 = aws.us_east_1
  }

  assert {
    condition     = length(aws_cloudfront_function.share_index) == 0
    error_message = "Without the share page there must be no rewrite function."
  }
  assert {
    condition = alltrue([
      for b in aws_cloudfront_distribution.primary.ordered_cache_behavior :
      !startswith(b.path_pattern, "/_share")
    ])
    error_message = "Without the share page no behavior may claim /_share."
  }
}

run "share_page_is_served_from_the_static_origin" {
  command = plan
  module {
    source = "./modules/edge"
  }
  providers = {
    aws           = aws
    aws.us_east_1 = aws.us_east_1
  }
  variables {
    privacy_page = true
    share_page   = true
  }

  assert {
    condition = one([
      for b in aws_cloudfront_distribution.primary.ordered_cache_behavior :
      b.target_origin_id if b.path_pattern == "/_share*"
    ]) == "errors-s3"
    error_message = "/_share* must be served from the error-pages bucket."
  }
  assert {
    condition = one([
      for b in aws_cloudfront_distribution.primary.ordered_cache_behavior :
      one(b.function_association).event_type if b.path_pattern == "/_share*"
    ]) == "viewer-request"
    error_message = "/_share* must run the index rewrite at viewer-request."
  }
  assert {
    condition = (
      index(aws_cloudfront_distribution.primary.ordered_cache_behavior[*].path_pattern, "/_privacy*") + 1 ==
      index(aws_cloudfront_distribution.primary.ordered_cache_behavior[*].path_pattern, "/_share*")
    )
    error_message = "/_share* must follow /_privacy*."
  }
  assert {
    condition = index(
      aws_cloudfront_distribution.primary.ordered_cache_behavior[*].path_pattern, "/_share*"
    ) < index(aws_cloudfront_distribution.primary.ordered_cache_behavior[*].path_pattern, "*.js")
    error_message = "/_share* must match before the static-asset patterns."
  }
}
