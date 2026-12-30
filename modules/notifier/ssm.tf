resource "random_password" "password" {
  length  = 64
  special = false
}

resource "aws_ssm_parameter" "password" {
  name        = "/gramps-web/${var.env}/notifier-password"
  description = "Password of the Gramps Web user notifier. Generated once; set it on that user."
  type        = "SecureString"
  value       = random_password.password.result

  lifecycle {
    ignore_changes = [value]
  }

  tags = {
    Name = "gramps-web-notifier-password"
  }
}
