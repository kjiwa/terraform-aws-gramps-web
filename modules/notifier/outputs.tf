output "password_ssm_path" {
  description = "SSM SecureString parameter name holding the service user's password."
  value       = aws_ssm_parameter.password.name
}
