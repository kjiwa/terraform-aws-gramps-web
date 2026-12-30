# A group of its own, so the alarm in alarms.tf watches these schedules alone.
resource "aws_scheduler_schedule_group" "this" {
  name = local.name

  tags = {
    Name = local.name
  }
}

resource "aws_scheduler_schedule" "share" {
  count = var.share_post == null ? 0 : 1

  name       = "${local.name}-share"
  group_name = aws_scheduler_schedule_group.this.name

  schedule_expression          = "cron(0 ${var.hour} ? * ${join(",", var.share_post.days)} *)"
  schedule_expression_timezone = var.timezone
  state                        = var.active ? "ENABLED" : "DISABLED"

  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = aws_lambda_function.this.arn
    role_arn = aws_iam_role.scheduler.arn
    input    = jsonencode({ mode = "share" })

    retry_policy {
      maximum_retry_attempts = 0
    }
  }

  depends_on = [aws_iam_role_policy.scheduler]
}
