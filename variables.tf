variable "primary_domain" {
  description = "Canonical apex domain (string). Every other entry in domains, and every www. host, 301s to it. Its Route 53 hosted zone must already exist."
  type        = string
}

variable "alert_email" {
  description = "Address that receives site DOWN/RECOVERED notices and Spot interruption alerts (string). Confirm the SNS subscription email after the first apply."
  type        = string
  validation {
    condition     = can(regex("^[^@[:space:]]+@[^@[:space:]]+\\.[^@[:space:]]+$", var.alert_email))
    error_message = "alert_email must be a valid email address."
  }
}

variable "domains" {
  description = "Apex domains served (list of strings), or null to serve only primary_domain. Each needs an existing public Route 53 hosted zone, such as keel's dns module creates."
  type        = list(string)
  default     = null
  validation {
    condition     = var.domains == null || contains(var.domains, var.primary_domain)
    error_message = "domains must include primary_domain."
  }
  validation {
    condition     = var.domains == null || alltrue([for d in var.domains : d == lower(d)])
    error_message = "Domain names must be lowercase because they flow into S3 bucket names."
  }
  validation {
    condition     = var.domains == null || length(var.domains) == length(distinct(var.domains))
    error_message = "domains must not contain duplicates."
  }
}

variable "env" {
  description = "Environment name (string) that namespaces SSM parameter paths and the CodeDeploy deployment group. Fixed resource names mean one deployment per AWS account."
  type        = string
  default     = "prod"
  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{0,19}$", var.env))
    error_message = "env must be 1 to 20 characters of lowercase letters, digits and hyphens, starting with a letter."
  }
}

variable "active" {
  description = "Whether the site runs (bool). False sleeps it: zero instances and no canary alarms, all data kept; public IPv4, KMS keys, the hosted zone, ECR, EBS, and the origin certificate still bill (about 10 to 16 USD per month, between the README's estimated and measured Cost columns); waking takes about five minutes."
  type        = bool
  default     = true
}

variable "az" {
  description = "Availability zone of the instance and data volume (string), or null for the region's first available zone. Changing it on a live deployment replaces the volume (docs/az-move.md)."
  type        = string
  default     = null
}

variable "ami_ids" {
  description = "Base AMI ID per architecture (map with keys arm64 and x86_64), or null (the default) to seed the launch templates with the newest self-owned AMI tagged Name=gramps-web-base and let each build advance them (README, \"Base AMI\"). A pin is read when a launch template is created: changing it replaces the templates and starts an instance refresh, and while it is set the builds do not run on their own and nothing is adopted. Rolling back is repinning the Auto Scaling group to an older template version. The AMIs come from the build project this module creates."
  type        = map(string)
  default     = null
  validation {
    condition     = var.ami_ids == null || sort(keys(var.ami_ids)) == tolist(["arm64", "x86_64"])
    error_message = "ami_ids must be null or have exactly the keys arm64 and x86_64."
  }
  validation {
    condition     = var.ami_ids == null || alltrue([for v in values(var.ami_ids) : can(regex("^ami-[0-9a-f]+$", v))])
    error_message = "ami_ids values must be AMI IDs matching ^ami-[0-9a-f]+$."
  }
}

variable "ami_max_age_days" {
  description = "Age in days (number, at least 1) beyond which a running instance's AMI makes the build that adopts a newer one start an instance refresh. The refresh replaces the only instance: expect an outage of several minutes (a Spot reclaim measured a median of 180 s; a refresh also waits for the replacement's CodeDeploy hook, unmeasured). Younger instances pick the new AMI up at their next replacement. Builds run weekly, so values under 7 act at the first build past the limit. Ignored while ami_ids is set."
  type        = number
  default     = 14
  validation {
    condition     = var.ami_max_age_days >= 1 && floor(var.ami_max_age_days) == var.ami_max_age_days
    error_message = "ami_max_age_days must be a whole number of at least 1."
  }
}

variable "ami_auto_build" {
  description = "Build the base AMI weekly and when the app image for gramps.version is pushed (bool). Each build runs CodeBuild for about ten minutes plus two short builder instances and stores one AMI per architecture until superseded (cost unverified: not measured). false leaves builds to aws codebuild start-build. Ignored (no automatic builds) while ami_ids is set."
  type        = bool
  default     = true
}

variable "origin_secret" {
  description = "Value CloudFront sends to the origin in X-Origin-Verify (string of 32 to 64 letters and digits), or null (the default) to generate one that never changes. Set it only to rotate (README, \"Origin secret\")."
  type        = string
  default     = null
  sensitive   = true
  validation {
    condition     = var.origin_secret == null || can(regex("^[A-Za-z0-9]{32,64}$", var.origin_secret))
    error_message = "origin_secret must be 32 to 64 characters, letters and digits only."
  }
}

variable "origin_secret_extra" {
  description = "Further X-Origin-Verify values the proxy accepts (list of strings), for rotation (README, \"Origin secret\"). Empty accepts only origin_secret."
  type        = list(string)
  default     = []
  sensitive   = true
  validation {
    condition     = alltrue([for v in var.origin_secret_extra : can(regex("^[A-Za-z0-9]{32,64}$", v))])
    error_message = "Every origin_secret_extra value must be 32 to 64 characters, letters and digits only."
  }
}

variable "origin_secret_enforce" {
  description = "Whether the origin proxy answers 403 to a request without a valid X-Origin-Verify (bool). false, the default, only logs the mismatch so that an upgrade can never lock the site out; set true after confirming CloudFront's header arrives (README, \"Origin secret\"). Takes effect at the next deploy."
  type        = bool
  default     = false
}

variable "site_title" {
  description = "Site name shown on error pages (string), or empty to use primary_domain."
  type        = string
  default     = ""
}

variable "data_volume_gib" {
  description = "Size of the gp3 data volume in GiB (number), billed per GiB-month. Raising it is in place; lowering it is not (scripts/azmove.sh shrink)."
  type        = number
  default     = 5
  validation {
    condition     = var.data_volume_gib >= 1 && var.data_volume_gib == floor(var.data_volume_gib)
    error_message = "data_volume_gib must be a whole number of GiB, at least 1."
  }
}

variable "data_volume_snapshot_id" {
  description = "EC2 snapshot ID to create the data volume from (string), or null for an empty volume. First apply only: on a live deployment it plans a refused replace (docs/restore.md)."
  type        = string
  default     = null
}

variable "media_bucket_name" {
  description = "S3 bucket name for media (string, globally unique), or empty to derive gramps-web-media-<account-id>."
  type        = string
  default     = ""
}

variable "backup" {
  description = "AWS Backup of the data volume and media bucket (object), billed per GiB-month of recovery points. mode is local, cross_region (adds a copy in region, default us-east-2, with a second vault and key), cross_account (copies into a vault account_id owns under dest_vault_name; docs/cross-account-backup.md), or disabled. retention_days is in days (0 for remote_retention_days means the same as local); schedule is a cron or rate expression in UTC."
  type = object({
    mode                  = optional(string, "local")
    region                = optional(string, "")
    account_id            = optional(string)
    retention_days        = optional(number, 7)
    remote_retention_days = optional(number, 0)
    dest_vault_name       = optional(string, "gramps-web-backup-replica")
    schedule              = optional(string, "cron(0 3 * * ? *)")
  })
  default = {}
  validation {
    condition     = contains(["local", "cross_region", "cross_account", "disabled"], var.backup.mode)
    error_message = "backup.mode must be one of: local, cross_region, cross_account, disabled."
  }
  validation {
    condition     = var.backup.mode != "cross_account" || can(regex("^[0-9]{12}$", var.backup.account_id))
    error_message = "backup.mode = cross_account requires backup.account_id, a 12-digit AWS account ID."
  }
  validation {
    condition     = var.backup.mode != "cross_account" || var.backup.dest_vault_name != ""
    error_message = "backup.mode = cross_account requires backup.dest_vault_name to match the destination account's vault name."
  }
  validation {
    condition     = var.backup.retention_days >= 1 && var.backup.retention_days == floor(var.backup.retention_days)
    error_message = "backup.retention_days must be a whole number of days, at least 1."
  }
  validation {
    condition     = var.backup.remote_retention_days >= 0 && var.backup.remote_retention_days == floor(var.backup.remote_retention_days)
    error_message = "backup.remote_retention_days must be a whole number of days, where 0 matches retention_days."
  }
  validation {
    condition     = can(regex("^(cron|rate)\\(.*\\)$", var.backup.schedule))
    error_message = "backup.schedule must be an AWS Backup cron(...) or rate(...) expression."
  }
}

variable "monthly_budget_usd" {
  description = "Monthly budget in USD (number) that the status page cost panel compares spend against. Set the alerting budget itself in keel's finops module."
  type        = number
  default     = 50
  validation {
    condition     = var.monthly_budget_usd > 0
    error_message = "monthly_budget_usd must be positive."
  }
}

variable "spot" {
  description = "Spot capacity (object). enabled runs Spot only at a fraction of the On-Demand price, and each reclaim costs an outage plus an alert email. Measured on a prod deployment, 2026-10-21 to 2026-11-11: 10 reclaims (about 3 a week), a median outage of 4 minutes, p90 6 minutes, range 2 to 7. allocation_strategy is price-capacity-optimized, capacity-optimized or lowest-price; rightsize needs lowest-price."
  type = object({
    enabled             = optional(bool, false)
    allocation_strategy = optional(string, "price-capacity-optimized")
  })
  default = {}
  validation {
    condition     = contains(["price-capacity-optimized", "capacity-optimized", "lowest-price"], var.spot.allocation_strategy)
    error_message = "spot.allocation_strategy must be one of: price-capacity-optimized, capacity-optimized, lowest-price."
  }
}

variable "rightsize" {
  description = "Scale-back to the cheapest Spot pool (object); off unless schedule is set. schedule is a systemd OnCalendar expression, optionally with a timezone suffix, and applies on the next instance replacement. min_uptime_hours is the churn bound between forced replacements."
  type = object({
    schedule         = optional(string)
    min_uptime_hours = optional(number, 3)
  })
  default = {}
  validation {
    condition     = var.rightsize.schedule == null || trimspace(var.rightsize.schedule) != ""
    error_message = "rightsize.schedule must be null or a systemd OnCalendar expression (see systemd.time(7))."
  }
  validation {
    condition     = var.rightsize.schedule == null || !var.spot.enabled || var.spot.allocation_strategy == "lowest-price"
    error_message = "Rightsize chases the lowest price and would undo a capacity-aware allocator, so rightsize.schedule with spot.enabled requires spot.allocation_strategy = lowest-price."
  }
  validation {
    condition     = var.rightsize.min_uptime_hours == floor(var.rightsize.min_uptime_hours) && var.rightsize.min_uptime_hours >= 1
    error_message = "rightsize.min_uptime_hours must be a whole number of hours, at least 1."
  }
}

variable "cpu_credits" {
  description = "T-instance CPU credit mode (string): standard caps CPU at baseline, unlimited bursts at extra cost."
  type        = string
  default     = "standard"
  validation {
    condition     = contains(["standard", "unlimited"], var.cpu_credits)
    error_message = "cpu_credits must be standard or unlimited."
  }
}

variable "instance_requirements" {
  description = "Override of the ASG instance spec (object), or null to derive the spec (2 vCPU, 4 GiB memory floor). See modules/compute/variables.tf for the shape."
  type = object({
    vcpu_min             = number
    vcpu_max             = optional(number, 2)
    memory_mib_min       = number
    allowed_types_arm64  = optional(list(string), [])
    allowed_types_x86_64 = optional(list(string), [])
  })
  default = null
}

variable "dmarc_rua" {
  description = "mailto: URI for DMARC aggregate reports (string), or empty to omit the rua tag."
  type        = string
  default     = ""
}

variable "repo_url" {
  description = "HTTPS GitHub clone URL of the repo the builds pull build/ and scripts/ from (string). Required: your fork, since the CodeConnections app installs only on accounts you control."
  type        = string
  validation {
    condition     = can(regex("^https://github\\.com/[A-Za-z0-9-]+/[A-Za-z0-9._-]+$", var.repo_url))
    error_message = "repo_url must be an HTTPS GitHub clone URL (https://github.com/owner/repo[.git]) because the pipeline's owner/repo is derived from it."
  }
}

variable "source_branch" {
  description = "Branch of repo_url the builds pull (string). CodePipeline sources a branch, never a tag, so use the release-<major>.<minor> branch matching the module ref. Builds run its build/ and scripts/ with deploy permissions."
  type        = string
}

variable "gramps" {
  description = "Gramps Web build (object). version is the upstream grampsweb image tag; base_image its repository without a tag; addons are addons-source directory names baked in; web_repo and web_ref optionally replace the frontend with a fork build (web_ref pins a commit); addons_source_repo is the addons Git URL."
  type = object({
    version            = optional(string, "26.12.2")
    base_image         = optional(string, "ghcr.io/gramps-project/grampsweb")
    addons             = optional(list(string), [])
    addons_source_repo = optional(string, "https://github.com/gramps-project/addons-source.git")
    web_repo           = optional(string, "")
    web_ref            = optional(string, "")
  })
  default = {}
  validation {
    condition     = can(regex("^[0-9]+\\.[0-9]+\\.[0-9]+$", var.gramps.version))
    error_message = "gramps.version must be a semver-style release tag such as 26.11.0."
  }
  validation {
    condition     = can(regex("^[a-zA-Z0-9][a-zA-Z0-9._/-]*$", var.gramps.base_image))
    error_message = "gramps.base_image must be a container image reference without a tag."
  }
  validation {
    condition     = alltrue([for a in var.gramps.addons : can(regex("^[A-Za-z0-9._-]+$", a))])
    error_message = "gramps.addons names must match ^[A-Za-z0-9._-]+$, the directory names in addons-source."
  }
  validation {
    condition     = var.gramps.web_repo == "" || var.gramps.web_ref != ""
    error_message = "gramps.web_ref is required when gramps.web_repo is set."
  }
}

variable "status" {
  description = "Operational status page at /_status (object); off unless enabled. min_role is the lowest Gramps Web role that may view it (nobody locks it). host_metrics adds disk and memory panels and a disk alarm, billed per custom metric and alarm per month. volume_metrics adds exact byte metrics, needs host_metrics and a base-AMI rebuild. cost adds a Cost Explorer panel at 0.01 USD per call on a Lambda cold start. public_reliability serves redacted uptime history at /_status/public and cannot combine with min_role nobody. user_activity adds a card of each user's last activity and sign-in counts, from proxy token requests, app loads and provider sign-ins kept 365 days in CloudWatch and billed per GB stored and scanned; it needs min_role owner or admin, takes effect at the next deploy and needs an AMI built at or after this release. The status Lambda reserves 10 concurrent executions and Lambda keeps 100 unreserved, so the account's Lambda concurrency quota must be at least 110; new accounts often start at 10, so request an increase first."
  type = object({
    enabled            = optional(bool, false)
    min_role           = optional(string, "owner")
    host_metrics       = optional(bool, false)
    volume_metrics     = optional(bool, false)
    cost               = optional(bool, false)
    public_reliability = optional(bool, false)
    user_activity      = optional(bool, false)
  })
  default = {}
  validation {
    condition     = contains(["guest", "member", "contributor", "editor", "owner", "admin", "nobody"], var.status.min_role)
    error_message = "status.min_role must be one of: guest, member, contributor, editor, owner, admin, nobody."
  }
  validation {
    condition     = !(var.status.min_role == "nobody" && var.status.public_reliability)
    error_message = "status.public_reliability cannot be true when status.min_role is nobody, because a public route would defeat the lock."
  }
  validation {
    condition     = !var.status.volume_metrics || var.status.host_metrics
    error_message = "status.volume_metrics requires status.host_metrics, because the byte series ship inside the host metrics payload."
  }
  validation {
    condition     = !var.status.user_activity || var.status.enabled
    error_message = "status.user_activity requires status.enabled, because the status page is the only reader of the activity log."
  }
  validation {
    condition     = !var.status.user_activity || contains(["owner", "admin"], var.status.min_role)
    error_message = "status.user_activity requires status.min_role owner or admin, because the card lists every user and is cached across viewers."
  }
}

variable "oidc" {
  description = "Sign-in with Google and Microsoft (object); each provider is off unless its client_id is set. No AWS cost, and password sign-in stays on. Each set provider's client secret must be put into its SSM parameter (/gramps-web/<env>/oidc-<provider>-client-secret) before the next deploy, which fails while it holds the placeholder. An identity not linked to an existing account creates a disabled account that an owner approves."
  type = object({
    google    = optional(object({ client_id = string }))
    microsoft = optional(object({ client_id = string }))
  })
  default = {}
  validation {
    condition = alltrue([
      for provider in [var.oidc.google, var.oidc.microsoft] :
      provider == null || can(regex("^[^[:space:]]+$", provider.client_id))
    ])
    error_message = "A set oidc provider needs a client_id that is not empty and holds no whitespace, because it lands on one line of a plain SSM parameter."
  }
}

variable "privacy_contact_email" {
  description = "Address printed on the public privacy page at /_privacy/ (string), or empty to serve no page. The page states what sign-in shares and how to ask for removal, and is the privacy link a Google sign-in client needs before it can be published. It is readable signed out, so use an address meant to be public. Takes effect at the next scripts/deploy.sh web."
  type        = string
  default     = ""
  validation {
    condition     = var.privacy_contact_email == "" || can(regex("^[^@[:space:]]+@[^@[:space:]]+\\.[^@[:space:]]+$", var.privacy_contact_email))
    error_message = "privacy_contact_email must be empty or a valid email address, because the page links it as a mailto address."
  }
}

variable "privacy_contact_forward" {
  description = "Whether SES receives mail for privacy_contact_email, forwards it to alert_email, and sends a reply from alert_email on to the writer as privacy_contact_email (bool). Applies only when that address is at primary_domain. The forward's sender shows the one address a reply will reach. A reply is sent on for 30 days, while the received mail is kept in S3; it reaches that address alone (Cc is dropped) under the site title, without the headers that name alert_email, and with its text unchanged. It is sent on only when SES finds that it passes DMARC for alert_email's domain, and otherwise comes back to alert_email as forwarded mail. Mail SES marks as spam or virus is not forwarded, an automatic reply from alert_email is dropped, and a forward or reply that fails is reported to the alert topic. Set false when the domain already has a mail service: forwarding adds an MX record at primary_domain and makes its receipt rule set the Region's active one. Needs a Region with SES email receiving; about 0.10 USD per 1,000 messages."
  type        = bool
  default     = true
  validation {
    condition = (
      !var.privacy_contact_forward ||
      !endswith(lower(var.privacy_contact_email), "@${lower(var.primary_domain)}") ||
      !endswith(lower(var.alert_email), "@${lower(var.primary_domain)}")
    )
    error_message = "alert_email must not be at primary_domain while privacy_contact_email is forwarded, because the forward would be delivered back to this domain's own receiving. Use an alert_email elsewhere or set privacy_contact_forward = false."
  }

  validation {
    condition = (
      !var.privacy_contact_forward ||
      !endswith(lower(var.privacy_contact_email), "@${lower(var.primary_domain)}") ||
      length(split("@", var.privacy_contact_email)[0]) <= 23
    )
    error_message = "The part of privacy_contact_email before the @ must be at most 23 characters while it is forwarded, because a reply address adds a 41-character label to it and SMTP allows 64. Use a shorter address or set privacy_contact_forward = false."
  }
}

variable "notifications" {
  description = "Email notices about the family tree (object); off unless enabled. share_post sends recipients, on each of its days at hour, one email holding a post to share with the family: an archive photo, the event_types (Birth, Marriage, Death) falling before the next share day for the families of roots (Gramps IDs, their relatives and partners), and what was added since the last one; enabled requires it. share_post.asks (birthday, story, photo, wedding_date, invitation) adds one request of the family to each post, rotating over the listed kinds; an ask alone sends no post. include_deceased lists the dead too, and Death requires it. Private records are left out, and so is anyone whose death event, or reference to it, is private. timezone is an IANA name that EventBridge Scheduler checks at apply; hour and the post's dates are read in it. Create the Gramps Web user notifier with the Member role and the password held in the SSM parameter that the notifier_password_ssm_path output names. Billed: one Lambda run and one email per share day, one CloudWatch alarm per month and one standard SSM parameter. The share page at /_share/ is public and holds no data; it appears at the next scripts/deploy.sh web, and from the next scripts/deploy.sh gramps the proxy marks the notifier's requests, so the status page's activity card leaves its accepted sign-ins out of the sign-in count."
  type = object({
    enabled          = optional(bool, false)
    timezone         = optional(string, "UTC")
    hour             = optional(number, 8)
    include_deceased = optional(bool, false)
    event_types      = optional(list(string), ["Birth"])
    share_post = optional(object({
      recipients = list(string)
      roots      = list(string)
      days       = optional(list(string), ["SUN"])
      asks       = optional(list(string), [])
    }))
  })
  default = {}
  validation {
    condition     = var.notifications.hour == floor(var.notifications.hour) && var.notifications.hour >= 0 && var.notifications.hour <= 23
    error_message = "notifications.hour must be a whole number from 0 to 23, because it is the hour field of the schedule."
  }
  validation {
    condition = (
      length(var.notifications.event_types) > 0 &&
      length(var.notifications.event_types) == length(distinct(var.notifications.event_types)) &&
      alltrue([for t in var.notifications.event_types : contains(["Birth", "Marriage", "Death"], t)])
    )
    error_message = "notifications.event_types must list Birth, Marriage or Death, each once, because the post has a section for each of these and no other."
  }
  validation {
    condition     = var.notifications.include_deceased || !contains(var.notifications.event_types, "Death")
    error_message = "notifications.event_types can hold Death only with include_deceased, because the remembrance section lists only the dead."
  }
  validation {
    condition     = !var.notifications.enabled || var.notifications.share_post != null
    error_message = "notifications.enabled requires notifications.share_post, because the share post is the only notice sent and the function and its alarm would be billed for nothing."
  }
  validation {
    condition     = var.notifications.share_post == null || var.notifications.enabled
    error_message = "notifications.share_post requires notifications.enabled, because nothing sends the post while notifications are off."
  }
  validation {
    condition = var.notifications.share_post == null || (
      length(var.notifications.share_post.days) > 0 &&
      length(var.notifications.share_post.days) == length(distinct(var.notifications.share_post.days)) &&
      alltrue([for d in var.notifications.share_post.days : contains(["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"], d)])
    )
    error_message = "notifications.share_post.days must list MON to SUN names, each once, because they are the weekday field of the schedule."
  }
  validation {
    condition = var.notifications.share_post == null || (
      length(var.notifications.share_post.asks) == length(distinct(var.notifications.share_post.asks)) &&
      alltrue([for a in var.notifications.share_post.asks : contains(["birthday", "story", "photo", "wedding_date", "invitation"], a)])
    )
    error_message = "notifications.share_post.asks must list birthday, story, photo, wedding_date or invitation, each once, because the post has a request for each of these and no other."
  }
  validation {
    condition = var.notifications.share_post == null || (
      length(var.notifications.share_post.recipients) > 0 &&
      alltrue([for r in var.notifications.share_post.recipients : can(regex("^[^@[:space:],]+@[^@[:space:],]+\\.[^@[:space:],]+$", r))])
    )
    error_message = "notifications.share_post.recipients must list at least one email address, because the post is sent to them and to no one else."
  }
  validation {
    condition = var.notifications.share_post == null || (
      length(var.notifications.share_post.roots) > 0 &&
      alltrue([for r in var.notifications.share_post.roots : can(regex("^[^[:space:],]+$", r))])
    )
    error_message = "notifications.share_post.roots must list at least one Gramps ID without whitespace or commas, because they reach the function as one comma-separated list."
  }
}

variable "frontend" {
  description = "Gramps Web browser config, window.grampsjsConfig (object). Empty strings keep the upstream default and omit the key. The map style fields are MapLibre style URLs for the light map, dark map and OpenHistoricalMap overlay. plugins_enabled lets a tree owner install plugins, which each user then agrees to run in their browser with their own access (Gramps Web 26.12.2 and later); false turns them off and drops them from the privacy page, so set it too for an older gramps.version or a fork without plugins. A change takes effect at the next scripts/deploy.sh gramps, and on the privacy page at the next web."
  type = object({
    hide_dna_link        = optional(bool, false)
    login_redirect       = optional(string, "")
    map_base_style_light = optional(string, "")
    map_base_style_dark  = optional(string, "")
    map_ohm_style        = optional(string, "")
    plugins_enabled      = optional(bool, true)
  })
  default = {}
  validation {
    condition = alltrue([
      for v in [var.frontend.map_base_style_light, var.frontend.map_base_style_dark, var.frontend.map_ohm_style] :
      v == "" || can(regex("^https?://", v))
    ])
    error_message = "frontend map style fields must be empty (upstream default) or a URL starting with http:// or https://."
  }
}

variable "api" {
  description = "Non-secret Gramps Web API settings (object). registration is open, unlisted (open endpoint, no sign-up link) or closed. tree_id is required when tree is not main. Unset (null) fields keep upstream defaults. extra passes other upstream keys without the GRAMPSWEB_ prefix and is stored in a plain SSM parameter, so never put secrets in it."
  type = object({
    tree                     = optional(string, "main")
    tree_id                  = optional(string)
    registration             = optional(string, "open")
    disable_telemetry        = optional(bool, false)
    pillow_max_image_pixels  = optional(number)
    max_thumbnail_file_bytes = optional(number)
    log_level                = optional(string)
    rate_limit_media_archive = optional(string)
    cors_origins             = optional(string)
    extra                    = optional(map(string), {})
  })
  default = {}

  validation {
    condition     = contains(["open", "unlisted", "closed"], var.api.registration)
    error_message = "api.registration must be one of: open, unlisted, closed."
  }

  validation {
    condition     = var.api.tree == "main" || var.api.tree_id != null
    error_message = "api.tree_id is required when api.tree is not main, because changing the tree alone on a live deployment silently creates an empty tree. Set tree_id to the current tree's directory name first."
  }

  validation {
    condition     = alltrue([for k in keys(var.api.extra) : can(regex("^[A-Z][A-Z0-9_]*(__[A-Za-z0-9_]+)*$", k))])
    error_message = "api.extra keys must be bare upstream settings in upper snake case, such as CORS_ORIGINS or CELERY_CONFIG__broker_url."
  }

  validation {
    condition = alltrue([
      for k in keys(var.api.extra) :
      !contains([
        "TREE", "TREE_ID", "SECRET_KEY", "USER_DB_URI", "MEDIA_BASE_DIR", "STATIC_PATH", "BASE_URL",
        "SEARCH_INDEX_DB_URI", "RATELIMIT_STORAGE_URI", "REGISTRATION_DISABLED", "DISABLE_TELEMETRY",
        "PILLOW_MAX_IMAGE_PIXELS", "MAX_THUMBNAIL_FILE_BYTES", "LOG_LEVEL", "RATE_LIMIT_MEDIA_ARCHIVE",
        "CORS_ORIGINS", "DEFAULT_FROM_EMAIL", "BACKUP_DIR",
      ], k) &&
      !startswith(k, "EMAIL_") &&
      !startswith(k, "CELERY_CONFIG") &&
      !startswith(k, "LLM_") &&
      !startswith(k, "OIDC_")
    ])
    error_message = "api.extra cannot set a key this module derives: TREE, TREE_ID, REGISTRATION_DISABLED, DISABLE_TELEMETRY, PILLOW_MAX_IMAGE_PIXELS, MAX_THUMBNAIL_FILE_BYTES, LOG_LEVEL, RATE_LIMIT_MEDIA_ARCHIVE and CORS_ORIGINS have api fields; SECRET_KEY, USER_DB_URI, MEDIA_BASE_DIR, STATIC_PATH, BASE_URL, SEARCH_INDEX_DB_URI, RATELIMIT_STORAGE_URI, BACKUP_DIR are fixed; DEFAULT_FROM_EMAIL and EMAIL_* come from SES; CELERY_CONFIG* is queue wiring; LLM_* is the llm variable; OIDC_* is the oidc variable."
  }

  validation {
    condition     = alltrue([for k in keys(var.api.extra) : !can(regex("_PASSWORD$|_SECRET$|_API_KEY$|_TOKEN$|_DSN$", k))])
    error_message = "api.extra keys must not look like secrets (_PASSWORD, _SECRET, _API_KEY, _TOKEN, _DSN) because the values land in a plain SSM String parameter."
  }

  validation {
    condition     = alltrue([for v in values(var.api.extra) : !strcontains(v, "\n")])
    error_message = "api.extra values must not contain a newline because each becomes one KEY=value line."
  }

  validation {
    condition     = var.api.pillow_max_image_pixels == null || (var.api.pillow_max_image_pixels >= 0 && var.api.pillow_max_image_pixels == floor(var.api.pillow_max_image_pixels))
    error_message = "api.pillow_max_image_pixels must be null or a non-negative integer."
  }

  validation {
    condition     = var.api.max_thumbnail_file_bytes == null || (var.api.max_thumbnail_file_bytes >= 0 && var.api.max_thumbnail_file_bytes == floor(var.api.max_thumbnail_file_bytes))
    error_message = "api.max_thumbnail_file_bytes must be null or a non-negative integer."
  }

  validation {
    condition     = var.api.log_level == null || contains(["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"], var.api.log_level)
    error_message = "api.log_level must be null or one of: DEBUG, INFO, WARNING, ERROR, CRITICAL."
  }

  validation {
    condition     = var.api.cors_origins != "*"
    error_message = "api.cors_origins must not be a wildcard because this is a single-origin deployment; name the specific origins."
  }
}

variable "llm" {
  description = "AI chat assistant on Bedrock (object); off unless enabled, and billed per token when on. model_id is the Bedrock model or inference-profile ID without the bedrock: prefix; region is the invocation region (empty for the module's region). max_requests, max_tokens and max_context_length bound each chat run; system_prompt replaces the built-in agent prompt; it shares one 4,096-byte SSM parameter with the other Gramps Web settings. hourly_token_alarm is the token count per hour that alarms to alert_email, 0 to disable. The privacy page describes the assistant from the next scripts/deploy.sh web after enabled changes."
  type = object({
    enabled            = optional(bool, false)
    model_id           = optional(string, "us.anthropic.claude-haiku-4-5-20251001-v1:0")
    region             = optional(string, "")
    max_requests       = optional(number, 15)
    max_tokens         = optional(number, 200000)
    max_context_length = optional(number, 50000)
    system_prompt      = optional(string, "")
    hourly_token_alarm = optional(number, 3000000)
  })
  default = {}
  validation {
    condition     = can(regex("^[A-Za-z0-9._:-]+$", var.llm.model_id)) && !startswith(var.llm.model_id, "bedrock:")
    error_message = "llm.model_id must be a bare Bedrock model or inference-profile ID."
  }
  validation {
    condition = alltrue([
      for v in [var.llm.max_requests, var.llm.max_tokens, var.llm.max_context_length] :
      v == floor(v) && v > 0
    ])
    error_message = "llm.max_requests, llm.max_tokens and llm.max_context_length must be positive integers."
  }
  validation {
    condition     = !strcontains(var.llm.system_prompt, "\n")
    error_message = "llm.system_prompt must not contain a newline because it becomes one KEY=value line."
  }
}

variable "additional_origins" {
  description = "Extra CloudFront origins on the primary distribution (map of origin ID to object), for serving content beside the app. See modules/edge/variables.tf for the shape."
  type = map(object({
    domain_name              = string
    origin_access_control_id = optional(string)
  }))
  default = {}
}

variable "additional_cache_behaviors" {
  description = "Extra ordered cache behaviors on the primary distribution (list of objects) that route paths to additional_origins. See modules/edge/variables.tf for the shape and the paths that must not be overlapped."
  type = list(object({
    path_pattern             = string
    target_origin_id         = string
    allowed_methods          = optional(list(string), ["GET", "HEAD"])
    cache_policy_id          = optional(string, "658327ea-f89d-4fab-a63d-7e88639e58f6")
    origin_request_policy_id = optional(string)
    function_associations = optional(list(object({
      event_type   = string
      function_arn = string
    })), [])
  }))
  default = []
}
