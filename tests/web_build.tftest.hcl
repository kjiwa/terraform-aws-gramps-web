# Targets modules/web-build directly with the inputs the root would pass.

mock_provider "aws" {
  mock_data "aws_caller_identity" {
    defaults = { account_id = "123456789012" }
  }
  mock_data "aws_iam_policy_document" {
    defaults = { json = "{\"Version\":\"2012-10-17\",\"Statement\":[]}" }
  }
}

variables {
  repo_url           = "https://github.com/example/gramps-web"
  site_title         = "Example Family"
  status_public_page = false
  primary_domain     = "example.org"
  privacy_contact    = ""
  oidc_providers     = []
  user_activity      = false
  plugins_enabled    = true
  assistant          = false
  share_page         = false
  errors_bucket_name = "example-org-error-pages"
  errors_bucket_arn  = "arn:aws:s3:::example-org-error-pages"
  distribution_id    = "E0000000000000"
  connection_arn     = "arn:aws:codeconnections:us-east-1:123456789012:connection/00000000-0000-0000-0000-000000000000"
  codebuild_image    = "aws/codebuild/amazonlinux-aarch64-standard:3.0"
}

run "no_contact_address_builds_no_privacy_page" {
  command = plan
  module {
    source = "./modules/web-build"
  }

  assert {
    condition = alltrue([
      for v in aws_codebuild_project.web.environment[0].environment_variable :
      !contains(["PRIVACY_CONTACT_EMAIL", "OIDC_PROVIDERS"], v.name)
    ])
    error_message = "Empty privacy inputs must be left out of the build, which publishes no page without a contact address."
  }
}

run "privacy_page_facts_reach_the_build" {
  command = plan
  module {
    source = "./modules/web-build"
  }
  variables {
    privacy_contact = "privacy@example.org"
    oidc_providers  = ["google", "microsoft"]
    user_activity   = true
    plugins_enabled = false
    assistant       = true
  }

  assert {
    condition = {
      for v in aws_codebuild_project.web.environment[0].environment_variable :
      v.name => v.value if contains(["PRIMARY_DOMAIN", "PRIVACY_CONTACT_EMAIL", "OIDC_PROVIDERS", "USER_ACTIVITY", "PLUGINS_ENABLED", "ASSISTANT"], v.name)
      } == {
      PRIMARY_DOMAIN        = "example.org"
      PRIVACY_CONTACT_EMAIL = "privacy@example.org"
      OIDC_PROVIDERS        = "google,microsoft"
      USER_ACTIVITY         = "true"
      PLUGINS_ENABLED       = "false"
      ASSISTANT             = "true"
    }
    error_message = "The build must receive the domain, the contact address, the providers that are on and the activity, plugin and assistant switches."
  }
}

run "share_page_off_is_left_out_of_the_build" {
  command = plan
  module {
    source = "./modules/web-build"
  }

  assert {
    condition = alltrue([
      for v in aws_codebuild_project.web.environment[0].environment_variable : v.name != "SHARE_PAGE"
    ])
    error_message = "Without the share page the build must not publish one."
  }
}

run "share_page_reaches_the_build" {
  command = plan
  module {
    source = "./modules/web-build"
  }
  variables {
    share_page = true
  }

  assert {
    condition = one([
      for v in aws_codebuild_project.web.environment[0].environment_variable : v.value if v.name == "SHARE_PAGE"
    ]) == "1"
    error_message = "With the share page on, the build must be told to publish it."
  }
}
