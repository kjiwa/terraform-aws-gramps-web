# Where the CloudWatch agent (build/ami/install.sh) ships codedeploy-agent's
# log, /var/log/gramps-deploy.log, and cloud-init's two logs -- the only
# instance-side visibility into what happened during a launch that never
# reaches app-level health checks (a hung CodeDeploy Install, a stuck
# cloud-init). One group, not four: the four log_stream_name values (set in
# the agent config) already disambiguate by source and instance ID.
resource "aws_cloudwatch_log_group" "instance" {
  name              = "/gramps-web/instance"
  retention_in_days = 30

  tags = {
    Name = "gramps-web-instance"
  }
}

# Token requests the proxy logs (build/app/bundle/nginx.conf). The name is
# fixed: the AMI's agent config writes to it (build/ami/install.sh).
resource "aws_cloudwatch_log_group" "user_activity" {
  count = var.user_activity ? 1 : 0

  name              = "/gramps-web/user-activity"
  retention_in_days = 365

  tags = {
    Name = "gramps-web-user-activity"
  }
}
