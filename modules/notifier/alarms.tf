# A run that fails is reported by the function's on_failure destination; this
# covers a schedule that cannot invoke the function at all.
resource "aws_cloudwatch_metric_alarm" "schedule_failed" {
  alarm_name          = "${local.name}-schedule-failed"
  alarm_description   = "EventBridge Scheduler could not invoke ${local.name}, so a post was not sent."
  namespace           = "AWS/Scheduler"
  metric_name         = "TargetErrorCount"
  dimensions          = { ScheduleGroup = aws_scheduler_schedule_group.this.name }
  statistic           = "Sum"
  period              = 86400
  evaluation_periods  = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  threshold           = 1
  treat_missing_data  = "notBreaching"
  alarm_actions       = [var.alert_topic_arn]
  ok_actions          = [var.alert_topic_arn]
}
