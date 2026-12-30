# Targets modules/notifier directly with the inputs the root would pass.

mock_provider "aws" {
  mock_data "aws_caller_identity" {
    defaults = { account_id = "123456789012" }
  }
  mock_data "aws_iam_policy_document" {
    defaults = { json = "{\"Version\":\"2012-10-17\",\"Statement\":[]}" }
  }
}

variables {
  env              = "prod"
  site_url         = "https://example.org"
  site_title       = "Example Family"
  from_address     = "no-reply@example.org"
  ses_identity_arn = "arn:aws:ses:us-east-1:123456789012:identity/example.org"
  alert_topic_arn  = "arn:aws:sns:us-east-1:123456789012:gramps-web-alerts"
  active           = true
  timezone         = "UTC"
  hour             = 8
  include_deceased = false
  event_types      = ["Birth"]
  share_post = {
    recipients = ["poster@example.net", "second@example.net"]
    roots      = ["I0001", "I0002"]
    days       = ["SUN"]
    asks       = ["birthday", "story"]
  }
}

run "one_day_at_the_default_hour" {
  command = plan
  module {
    source = "./modules/notifier"
  }

  assert {
    condition     = aws_scheduler_schedule.share[0].schedule_expression == "cron(0 8 ? * SUN *)"
    error_message = "The schedule must run on the share day at the hour."
  }
  assert {
    condition     = aws_scheduler_schedule.share[0].schedule_expression_timezone == "UTC"
    error_message = "The schedule must be read in the timezone."
  }
  assert {
    condition     = aws_scheduler_schedule.share[0].group_name == "gramps-web-notifier"
    error_message = "The schedule must be in the group the alarm watches."
  }
  assert {
    condition     = aws_scheduler_schedule.share[0].flexible_time_window[0].mode == "OFF"
    error_message = "The schedule must run on the minute."
  }
  assert {
    condition     = jsondecode(aws_scheduler_schedule.share[0].target[0].input) == { mode = "share" }
    error_message = "The schedule must ask for the share post."
  }
  assert {
    condition     = aws_scheduler_schedule.share[0].state == "ENABLED"
    error_message = "An awake site must run its schedule."
  }
}

run "a_sleeping_site_pauses_the_schedule" {
  command = plan
  module {
    source = "./modules/notifier"
  }
  variables {
    active = false
  }

  assert {
    condition     = aws_scheduler_schedule.share[0].state == "DISABLED"
    error_message = "A sleeping site cannot be read, so its schedule must not run."
  }
}

run "two_days_at_another_hour_in_a_timezone" {
  command = plan
  module {
    source = "./modules/notifier"
  }
  variables {
    hour     = 19
    timezone = "America/Toronto"
    share_post = {
      recipients = ["poster@example.net"]
      roots      = ["I0001"]
      days       = ["SUN", "WED"]
      asks       = []
    }
  }

  assert {
    condition     = aws_scheduler_schedule.share[0].schedule_expression == "cron(0 19 ? * SUN,WED *)"
    error_message = "The schedule must list every share day."
  }
  assert {
    condition     = aws_scheduler_schedule.share[0].schedule_expression_timezone == "America/Toronto"
    error_message = "The timezone must reach the schedule."
  }
  assert {
    condition     = aws_lambda_function.this.environment[0].variables.ASKS == ""
    error_message = "A post without asks must be given none."
  }
}

run "function_is_told_the_deployment" {
  command = plan
  module {
    source = "./modules/notifier"
  }

  assert {
    condition = aws_lambda_function.this.environment[0].variables == tomap({
      SITE_URL           = "https://example.org"
      SITE_TITLE         = "Example Family"
      FROM_ADDRESS       = "no-reply@example.org"
      USERNAME           = "notifier"
      PASSWORD_PARAMETER = "/gramps-web/prod/notifier-password"
      TIMEZONE           = "UTC"
      HOUR               = "8"
      SHARE_DAYS         = "SUN"
      ROOTS              = "I0001,I0002"
      RECIPIENTS         = "poster@example.net,second@example.net"
      INCLUDE_DECEASED   = "false"
      EVENT_TYPES        = "Birth"
      ASKS               = "birthday,story"
    })
    error_message = "The function must be given every setting the handler reads."
  }
  assert {
    condition = toset(data.archive_file.this.source[*].filename) == toset([
      "notifier.py", "tree.py", "post.py", "share.html", "share.txt",
    ])
    error_message = "The bundle must hold the runtime files and nothing else."
  }
  assert {
    condition = (
      aws_lambda_function.this.function_name == "gramps-web-notifier" &&
      aws_lambda_function.this.handler == "notifier.handler" &&
      aws_lambda_function.this.runtime == "python3.13" &&
      aws_lambda_function.this.architectures == tolist(["arm64"]) &&
      aws_lambda_function.this.memory_size == 256 &&
      aws_lambda_function.this.timeout == 120
    )
    error_message = "The function must run the handler on arm64 Python 3.13."
  }
}

run "role_sends_only_from_the_site_to_the_recipients" {
  command = plan
  module {
    source = "./modules/notifier"
  }

  assert {
    condition = one([
      for c in flatten(data.aws_iam_policy_document.this.statement[*].condition) :
      "${c.test} ${join(",", sort(c.values))}" if c.variable == "ses:Recipients"
    ]) == "ForAllValues:StringEquals poster@example.net,second@example.net"
    error_message = "The role must send to the recipients and no one else."
  }
  assert {
    condition = one([
      for c in flatten(data.aws_iam_policy_document.this.statement[*].condition) :
      "${c.test} ${join(",", c.values)}" if c.variable == "ses:FromAddress"
    ]) == "StringEquals no-reply@example.org"
    error_message = "The role must send from the site's address only."
  }
  assert {
    condition = toset(flatten(data.aws_iam_policy_document.this.statement[*].actions)) == toset([
      "ssm:GetParameter", "logs:CreateLogStream", "logs:PutLogEvents", "sns:Publish", "ses:SendEmail",
    ])
    error_message = "The role must hold only what the function uses."
  }
}

run "a_failed_run_is_reported_and_never_retried" {
  command = plan
  module {
    source = "./modules/notifier"
  }

  assert {
    condition     = aws_lambda_function_event_invoke_config.this.maximum_retry_attempts == 0
    error_message = "Lambda must not retry, or a post could be sent twice."
  }
  assert {
    condition     = aws_scheduler_schedule.share[0].target[0].retry_policy[0].maximum_retry_attempts == 0
    error_message = "Scheduler must not retry, or a post could be sent twice."
  }
  assert {
    condition     = aws_lambda_function_event_invoke_config.this.destination_config[0].on_failure[0].destination == var.alert_topic_arn
    error_message = "A failed run must be reported to the alert topic."
  }
  assert {
    condition = (
      aws_cloudwatch_metric_alarm.schedule_failed.alarm_name == "gramps-web-notifier-schedule-failed" &&
      aws_cloudwatch_metric_alarm.schedule_failed.namespace == "AWS/Scheduler" &&
      aws_cloudwatch_metric_alarm.schedule_failed.metric_name == "TargetErrorCount" &&
      aws_cloudwatch_metric_alarm.schedule_failed.dimensions == tomap({ ScheduleGroup = "gramps-web-notifier" }) &&
      aws_cloudwatch_metric_alarm.schedule_failed.treat_missing_data == "notBreaching" &&
      aws_cloudwatch_metric_alarm.schedule_failed.alarm_actions == toset([var.alert_topic_arn])
    )
    error_message = "A schedule that cannot invoke the function must raise an alarm."
  }
}

run "no_share_post_schedules_nothing_and_may_send_nothing" {
  command = plan
  module {
    source = "./modules/notifier"
  }
  variables {
    share_post = null
  }

  assert {
    condition     = length(aws_scheduler_schedule.share) == 0
    error_message = "Without a share post there must be no schedule."
  }
  assert {
    condition     = aws_lambda_function.this.environment[0].variables.ASKS == ""
    error_message = "Without a share post there must be no ask."
  }
  assert {
    condition     = !contains(flatten(data.aws_iam_policy_document.this.statement[*].actions), "ses:SendEmail")
    error_message = "Without recipients the role must not send mail."
  }
}
