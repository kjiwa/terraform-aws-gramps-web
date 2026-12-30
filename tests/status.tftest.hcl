# Targets modules/status directly with the inputs the root would pass.

mock_provider "aws" {
  mock_data "aws_caller_identity" {
    defaults = { account_id = "123456789012", arn = "arn:aws:iam::123456789012:user/test" }
  }
  mock_data "aws_region" {
    defaults = { region = "us-east-1", name = "us-east-1" }
  }
  mock_data "aws_partition" {
    defaults = { partition = "aws" }
  }
  mock_data "aws_iam_policy_document" {
    defaults = { json = "{\"Version\":\"2012-10-17\",\"Statement\":[]}" }
  }
}

variables {
  primary_domain                   = "example.org"
  min_role                         = "admin"
  asg_name                         = "gramps-web"
  codedeploy_app_name              = "gramps-web"
  codedeploy_deployment_group_name = "gramps-web"
  deliberate_deployment_creators   = ["user"]
  codepipeline_name                = "gramps-web"
  source_repo                      = "example/gramps-web"
  ecr_repository_name              = "gramps-web"
  ecr_repository_arn               = "arn:aws:ecr:us-east-1:123456789012:repository/gramps-web"
  ebs_volume_id                    = "vol-0123456789abcdef0"
  media_bucket_name                = "gramps-web-media"
  llm                              = { enabled = false, model_id = "", region = "us-east-1", max_requests = 0, max_tokens = 0, max_context_length = 0 }
  gramps_web_version               = "26.1.0"
  monthly_budget_usd               = 0
  cost_enabled                     = false
  host_metrics_enabled             = false
  volume_metrics_enabled           = false
  public_reliability               = false
  distribution_arn                 = "arn:aws:cloudfront::123456789012:distribution/E0000000000000"
  episodes_log_group               = "/gramps-web/episodes"
  spot_interruptions_log_group     = "/gramps-web/spot"
  disabled_panels                  = []
}

run "unset_backup_values_are_null" {
  command = plan
  module {
    source = "./modules/status"
  }

  assert {
    condition     = var.backup_vault_name == null && var.backup_copy_vault_arn == null && var.backup_dest_reader_role_arn == null
    error_message = "An unset vault name, copy vault ARN and reader role ARN must be null, not an empty string."
  }
}

run "backup_with_a_local_vault_plans_without_a_copy_vault" {
  command = plan
  module {
    source = "./modules/status"
  }
  variables {
    backup_vault_name = "gramps-web-backup"
    backup_mode       = "local"
  }

  assert {
    condition     = var.backup_copy_vault_arn == null && var.backup_dest_reader_role_arn == null
    error_message = "A local backup has no copy vault and no reader role."
  }
}

run "page_title_names_the_product" {
  command = plan
  module {
    source = "./modules/status"
  }

  assert {
    condition     = strcontains(templatefile("modules/status/config.js.tpl", { disabled = var.disabled_panels }), "title: 'Gramps Web status'")
    error_message = "config.js must set the page title, or the status page falls back to the bare 'Status' and the tab and heading name no product."
  }
}

run "user_activity_off_attaches_no_plugin_policy" {
  command = plan
  module {
    source = "./modules/status"
  }

  assert {
    condition     = length(data.aws_iam_policy_document.user_activity) == 0 && local.plugin_policy_json == null
    error_message = "No plugin policy without an activity log group."
  }
  assert {
    condition     = local.user_activity_log_group_env == ""
    error_message = "The plugin must see no activity log group."
  }
}

run "user_activity_on_lets_the_plugin_query_that_group_only" {
  command = plan
  module {
    source = "./modules/status"
  }
  variables {
    user_activity_log_group = "/gramps-web/user-activity"
  }

  assert {
    condition = (
      length(data.aws_iam_policy_document.user_activity[0].statement) == 1 &&
      data.aws_iam_policy_document.user_activity[0].statement[0].actions == toset(["logs:StartQuery", "logs:GetQueryResults"]) &&
      data.aws_iam_policy_document.user_activity[0].statement[0].resources == toset(["arn:aws:logs:us-east-1:123456789012:log-group:/gramps-web/user-activity:*"])
    )
    error_message = "The plugin policy must allow Logs Insights queries on the activity log group alone."
  }
  assert {
    condition     = local.plugin_policy_json == data.aws_iam_policy_document.user_activity[0].json
    error_message = "The query grant must be the plugin policy the core attaches."
  }
  assert {
    condition     = local.user_activity_log_group_env == "/gramps-web/user-activity"
    error_message = "The plugin must be told which group to query."
  }
}

run "no_oidc_provider_tells_the_plugin_of_none" {
  command = plan
  module {
    source = "./modules/status"
  }

  assert {
    condition     = local.oidc_providers_env == ""
    error_message = "The plugin must see no sign-in provider."
  }
}

run "oidc_providers_reach_the_plugin" {
  command = plan
  module {
    source = "./modules/status"
  }
  variables {
    oidc_providers = ["google", "microsoft"]
  }

  assert {
    condition     = local.oidc_providers_env == "google,microsoft"
    error_message = "The plugin must be told which providers are configured."
  }
}

run "no_notifier_tells_the_plugin_of_none" {
  command = plan
  module {
    source = "./modules/status"
  }

  assert {
    condition     = local.notifier_env == ""
    error_message = "The plugin must see no weekly post."
  }
}

run "the_notifier_reaches_the_plugin" {
  command = plan
  module {
    source = "./modules/status"
  }
  variables {
    notifier = true
  }

  assert {
    condition     = local.notifier_env == "1"
    error_message = "The plugin must be told the weekly post signs in."
  }
}
