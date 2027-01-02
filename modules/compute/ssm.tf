resource "random_password" "flask_secret" {
  length  = 64
  special = false
}

resource "aws_ssm_parameter" "flask_secret" {
  name        = "/gramps-web/${var.env}/flask-secret"
  description = "Flask SECRET_KEY for Gramps Web. Generated once; ignore_changes prevents rotation."
  type        = "SecureString"
  value       = random_password.flask_secret.result

  lifecycle {
    ignore_changes = [value]
  }

  tags = {
    Name = "gramps-web-flask-secret"
  }
}

# Shared secret CloudFront sends to the origin in X-Origin-Verify (modules/edge).
# The proxy (build/app/bundle/nginx.conf) accepts origin_secret and every
# origin_secret_extra value, and answers 403 to anything else only when
# origin_secret_enforce is true; otherwise it logs the mismatch. The deploy
# hook renders all three parameters into the proxy's map files, so a change
# reaches nginx at the next deploy (README, "Origin secret").
resource "random_password" "origin_secret" {
  length  = 48
  special = false
}

locals {
  origin_secret = coalesce(var.origin_secret, random_password.origin_secret.result)
}

resource "aws_ssm_parameter" "origin_secret" {
  name        = "/gramps-web/${var.env}/origin-secret"
  description = "Value of the X-Origin-Verify header CloudFront sends to the origin. Read by the CodeDeploy after_install hook."
  type        = "SecureString"
  value       = local.origin_secret

  tags = {
    Name = "gramps-web-origin-secret"
  }
}

resource "aws_ssm_parameter" "origin_secret_extra" {
  count = length(var.origin_secret_extra) > 0 ? 1 : 0

  name        = "/gramps-web/${var.env}/origin-secret-extra"
  description = "Comma-separated further values the proxy accepts in X-Origin-Verify, for rotation."
  type        = "SecureString"
  value       = join(",", var.origin_secret_extra)

  tags = {
    Name = "gramps-web-origin-secret-extra"
  }
}

resource "aws_ssm_parameter" "origin_secret_mode" {
  name        = "/gramps-web/${var.env}/origin-secret-mode"
  description = "enforce: the proxy answers 403 without a valid X-Origin-Verify. log: it only logs the mismatch."
  type        = "String"
  value       = var.origin_secret_enforce ? "enforce" : "log"

  tags = {
    Name = "gramps-web-origin-secret-mode"
  }
}

resource "aws_ssm_parameter" "user_activity" {
  name        = "/gramps-web/${var.env}/user-activity"
  description = "on: the proxy writes the activity log for the status page's Activity card. off: it does not."
  type        = "String"
  value       = var.user_activity ? "on" : "off"

  tags = {
    Name = "gramps-web-user-activity"
  }
}

# Gramps Web's frontend runtime config (window.grampsjsConfig -- see the root
# frontend variable in variables.tf for the full
# option-by-option rationale). Built by merging conditional single-key maps
# so an unset option is *absent* from config.js rather than present with a
# zero/empty value -- upstream's own default only takes effect when the key
# is missing entirely. jsonencode below does all the JSON escaping; nothing
# here does string concatenation. hideRegisterLink comes from api.registration
# alone -- upstream treats registration-disabled and link-hidden as two
# separately scoped settings, but this stack has one tree and one frontend, so
# the two always move together and a single mode decides both.
locals {
  frontend_config = merge(
    var.frontend.hide_dna_link ? { hideDNALink = true } : {},
    var.api.registration == "open" ? {} : { hideRegisterLink = true },
    var.frontend.login_redirect == "" ? {} : { loginRedirect = var.frontend.login_redirect },
    var.frontend.map_base_style_light == "" ? {} : { mapBaseStyleLight = var.frontend.map_base_style_light },
    var.frontend.map_base_style_dark == "" ? {} : { mapBaseStyleDark = var.frontend.map_base_style_dark },
    var.frontend.map_ohm_style == "" ? {} : { mapOhmStyle = var.frontend.map_ohm_style },
    var.frontend.plugins_enabled ? {} : { pluginsEnabled = false },
  )
}

# Whole frontend runtime config, authored here rather than by the shell so
# jsonencode does all quoting/escaping -- build/app/bundle/scripts/
# after_install.sh fetches this parameter straight to /app/static/config.js
# with no parsing or validation on its end. Its name reaches the instance as
# SSM_FRONTEND_CONFIG_PARAM in instance.env (launch_template.tf), a resource
# reference rather than a derivation, so a rename here needs no matching shell
# change. Kept as a sibling of gramps-env's path below (both under
# /gramps-web/${var.env}/) by convention regardless -- see the launch
# template's precondition.
resource "aws_ssm_parameter" "frontend_config" {
  name        = "/gramps-web/${var.env}/frontend-config"
  description = "Whole window.grampsjsConfig object, as a ready-to-use JS assignment statement, consumed by the CodeDeploy after_install hook and written verbatim to /app/static/config.js."
  type        = "String"
  value       = "window.grampsjsConfig = ${jsonencode(local.frontend_config)}"

  tags = {
    Name = "gramps-web-frontend-config"
  }
}

locals {
  oidc_client_ids = { for name, provider in var.oidc : name => provider.client_id if provider != null }
}

# The operator puts each provider's client secret here; the deploy hook refuses
# the placeholder.
resource "aws_ssm_parameter" "oidc_client_secret" {
  for_each = local.oidc_client_ids

  name        = "/gramps-web/${var.env}/oidc-${each.key}-client-secret"
  description = "OAuth client secret for ${each.key} sign-in. Set with aws ssm put-parameter --overwrite."
  type        = "SecureString"
  value       = "REPLACE_ME"

  lifecycle {
    ignore_changes = [value]
  }

  tags = {
    Name = "gramps-web-oidc-${each.key}-client-secret"
  }
}

# Every Gramps Web API setting this stack sets, as one non-secret KEY=value
# table -- upstream's own keys, unprefixed, exactly as they'd appear in
# config.cfg. null means "leave unset" (upstream's own default applies);
# every optional field in var.api/var.llm defaults to null for exactly this
# reason. Secrets (SECRET_KEY, EMAIL_HOST_PASSWORD, the OIDC client secrets)
# are deliberately NOT here
# -- they're SecureStrings fetched individually and written straight to
# secrets.env by the CodeDeploy after_install hook (see docker-compose.yml
# and after_install.sh), never touching a plain String parameter.
locals {
  gramps_env = merge(
    {
      TREE                              = var.api.tree
      TREE_ID                           = var.api.tree_id
      BASE_URL                          = var.base_url
      MEDIA_BASE_DIR                    = "s3://${var.media_bucket_name}"
      EMAIL_HOST                        = var.smtp.host
      EMAIL_PORT                        = var.smtp.port
      EMAIL_USE_STARTTLS                = var.smtp.use_starttls
      EMAIL_HOST_USER                   = var.smtp.username
      DEFAULT_FROM_EMAIL                = var.smtp.from_address
      REGISTRATION_DISABLED             = var.api.registration == "closed"
      DISABLE_TELEMETRY                 = var.api.disable_telemetry
      PILLOW_MAX_IMAGE_PIXELS           = var.api.pillow_max_image_pixels
      MAX_THUMBNAIL_FILE_BYTES          = var.api.max_thumbnail_file_bytes
      LOG_LEVEL                         = var.api.log_level
      RATE_LIMIT_MEDIA_ARCHIVE          = var.api.rate_limit_media_archive
      CORS_ORIGINS                      = var.api.cors_origins
      CELERY_CONFIG__broker_url         = "redis://valkey:6379/0"
      CELERY_CONFIG__result_backend     = "redis://valkey:6379/0"
      RATELIMIT_STORAGE_URI             = "redis://valkey:6379/1"
      THUMBNAIL_CACHE_CONFIG__CACHE_DIR = "/app/cache/thumbnail_cache" # EBS-backed cache dir so thumbnails survive deploys and Spot reclaims.
    },
    var.llm.enabled ? {
      LLM_MODEL              = "bedrock:${var.llm.model_id}"
      LLM_MAX_REQUESTS       = var.llm.max_requests
      LLM_MAX_TOKENS         = var.llm.max_tokens
      LLM_MAX_CONTEXT_LENGTH = var.llm.max_context_length
      LLM_SYSTEM_PROMPT      = var.llm.system_prompt != "" ? var.llm.system_prompt : null
    } : {},
    # In-app stored backups need a directory that survives Spot reclaims: the
    # EBS data volume.
    {
      BACKUP_DIR = "/app/backups"
    },
    { OIDC_ENABLED = length(local.oidc_client_ids) > 0 ? true : null },
    { for name, client_id in local.oidc_client_ids : "OIDC_${upper(name)}_CLIENT_ID" => client_id },
    var.api.extra,
  )
}

# Read by build/app/bundle/scripts/origin_cert.sh, which derives this name as a
# sibling of the gramps-env parameter. The ARN comes from modules/edge, whose
# validation resource gates this parameter on the certificate being issued.
resource "aws_ssm_parameter" "origin_certificate_arn" {
  name        = "/gramps-web/${var.env}/origin-certificate-arn"
  description = "ARN of the exportable ACM certificate the instance serves TLS with, consumed by the origin_cert.sh deploy-time export."
  type        = "String"
  value       = var.origin_certificate_arn

  tags = {
    Name = "gramps-web-origin-certificate-arn"
  }
}

# Runtime-only knobs read by the AMI-baked watchdog timers (build/ami/
# health-watchdog.sh, rightsize-watchdog.sh) via load_runtime_env() in
# /usr/local/lib/gramps-runtime.sh. Split out of instance.env so that flipping
# one of these doesn't render a new launch template and force an instance
# refresh -- the watchdogs pick the change up on their own poll instead.
# Ready-to-source KEY=value lines, same verbatim-fetch contract as gramps_env.
resource "aws_ssm_parameter" "instance_runtime" {
  name        = "/gramps-web/${var.env}/instance-runtime"
  description = "Runtime-only instance config (STATUS_HOST_METRICS, STATUS_VOLUME_METRICS, RIGHTSIZE_MIN_UPTIME_HOURS), as ready-to-source KEY=value lines, polled by the AMI-baked watchdog timers. Changing it never touches the launch template or forces an instance replacement."
  type        = "String"
  value = join("\n", [
    "STATUS_HOST_METRICS=${var.status_host_metrics}",
    "STATUS_VOLUME_METRICS=${var.status_volume_metrics}",
    "RIGHTSIZE_MIN_UPTIME_HOURS=${var.rightsize_min_uptime_hours}",
  ])

  tags = {
    Name = "gramps-web-instance-runtime"
  }
}

# Compose reads gramps-env as an env_file: inside double quotes it reads
# backslash escapes and expands $name, and passes anything else through, the
# \u escapes jsonencode writes for <, > and & included.
locals {
  gramps_env_quoted = {
    for k, v in local.gramps_env : k => "\"${replace(replace(replace(replace(replace(replace(v,
    "\\", "\\\\"), "\"", "\\\""), "$", "\\$"), "\n", "\\n"), "\r", "\\r"), "\t", "\\t")}\""
    if v != null && startswith(jsonencode(v), "\"")
  }

  gramps_env_file = join("\n", concat(
    ["# rendered by terraform from var.api / var.llm / var.oidc; do not edit"],
    [for k in sort(keys(local.gramps_env)) : "GRAMPSWEB_${k}=${lookup(local.gramps_env_quoted, k, jsonencode(local.gramps_env[k]))}" if local.gramps_env[k] != null],
  ))

  # UTF-8 bytes: base64 writes 4 characters for 3 bytes, less one per "=".
  gramps_env_base64 = base64encode(local.gramps_env_file)
  gramps_env_bytes  = length(local.gramps_env_base64) * 3 / 4 - (length(local.gramps_env_base64) - length(replace(local.gramps_env_base64, "=", "")))
}

resource "aws_ssm_parameter" "gramps_env" {
  name        = "/gramps-web/${var.env}/gramps-env"
  description = "Non-secret Gramps Web API env (GRAMPSWEB_* KEY=value lines, upstream keys), consumed by the CodeDeploy after_install hook via docker compose's env_file:."
  type        = "String"
  value       = local.gramps_env_file

  tags = {
    Name = "gramps-web-env"
  }

  lifecycle {
    precondition {
      condition     = local.gramps_env_bytes <= 4096
      error_message = "gramps-env is over 4,096 bytes, the limit of a Standard SSM parameter. llm.system_prompt is the usual cause; shorten it or api.extra."
    }
  }
}
