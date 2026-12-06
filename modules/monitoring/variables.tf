variable "active" {
  description = "If false the environment is asleep: the canary schedule and the alarm-notification rule are disabled so a deliberately-empty ASG does not page anyone. Re-enabling sends one RECOVERED notice once the site is back."
  type        = bool
}

variable "backup_enabled" {
  description = "Whether AWS Backup is running in this environment (var.backup.mode != disabled at the root). Gates the backup-failure alert rule."
  type        = bool
}

variable "primary_domain" {
  description = "Apex domain serving the site. The canary probes https://<primary_domain>/."
  type        = string
}

variable "asg_name" {
  description = "Auto Scaling Group name. Used to look up the replacement instance after an outage."
  type        = string
}

variable "alert_email" {
  description = "Email address that receives DOWN/RECOVERED notices. Confirm the SNS subscription email after the first apply."
  type        = string
}

variable "codedeploy_app_name" {
  description = "CodeDeploy application name. Queried for cause attribution: an outage starting near a deployment's createTime is attributed to it."
  type        = string
}

variable "codedeploy_deployment_group_name" {
  description = "CodeDeploy deployment group name. Paired with codedeploy_app_name for the deploy cause-attribution query."
  type        = string
}

variable "host_metrics_enabled" {
  description = "Whether the instance publishes disk/memory metrics (status.host_metrics at the root). Gates the data-volume disk alarm."
  type        = bool
}

variable "volume_metrics_enabled" {
  description = "Whether the instance publishes the DiskUsedBytes/DiskTotalBytes pair (status.volume_metrics at the root) instead of DiskUsedPercent. Selects the disk alarm's metric source."
  type        = bool
}

variable "deliberate_deployment_creators" {
  description = "CodeDeploy creator values that count as a deliberate deploy for cause attribution (modules/compute)."
  type        = list(string)
}

variable "markers" {
  description = "Cause-attribution marker parameters (modules/compute), keyed rightsize, health_watchdog and backup_snapshot, each { name, arn }. Read by the availability Lambda; the ARNs scope its ssm:GetParameter grant."
  type = map(object({
    name = string
    arn  = string
  }))
}
