# Changelog

All notable changes are recorded here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project follows [Semantic Versioning](https://semver.org/). Until 1.0.0, a minor release may include breaking changes.

## [1.25.0] - 2027-01-02

### Fixed

- With `llm.enabled`, the privacy page did not mention the AI assistant. It now says what a question sends to the model, that the records looked up can be about other relatives, what Amazon does with them and that conversations stay in the browser after sign-out.

### Upgrade

- Move the module ref to `v1.25.0` and `source_branch` to `release-1.25`. `terraform init`, apply, then `scripts/deploy.sh --root <root> web` for the new privacy page. The plan updates the pipeline's source branch and the build projects. It changes no launch template or Auto Scaling group, so it starts no instance refresh.

## [1.24.0] - 2027-01-02

### Added

- `frontend.plugins_enabled` (true by default) turns Gramps Web's frontend plugins off when false, by setting `pluginsEnabled: false` in the frontend config. Plugins are on in Gramps Web 26.12.2 and later: a tree owner installs one, and each user agrees before it runs in their browser with their own access to the tree. With an older `gramps.version`, or a `web_repo` fork without plugins, set it to false so the privacy page does not describe them.

### Fixed

- The privacy page said the site's information was given to no one. It now says that maps and place search come from services outside the site, which see the browser's internet address and the area or place name looked up, and, unless `plugins_enabled` is false, what a plugin can do.

### Upgrade

- Move the module ref to `v1.24.0` and `source_branch` to `release-1.24`. `terraform init`, apply, then `scripts/deploy.sh --root <root> web` for the new privacy page. Setting `plugins_enabled = false` also needs `scripts/deploy.sh --root <root> gramps`. The plan updates the pipeline's source branch and the build projects. It changes no launch template or Auto Scaling group, so it starts no instance refresh.

## [1.23.2] - 2027-01-02

### Changed

- `gramps.version` defaults to 26.12.2, which ships Gramps Web API 3.27.4. The upgrade from 26.12.0 changes no database schema. Gramps Web 26.12.2 turns frontend plugins on: a tree owner sees a Plugins tab and can install one, and each user agrees before it runs in their browser. Upstream turns them off with `pluginsEnabled: false` in the frontend config, which the `frontend` input has no field for.

### Upgrade

- Move the module ref to `v1.23.2`; `source_branch` stays `release-1.23`, which moves with the tag. `terraform init`, then apply, then `scripts/deploy.sh --root <root> gramps`. A root that sets `gramps.version` sees no change from the new default. One that follows the default gets the new version in the build projects, the AMI build's trigger and, with the status page on, the status function, and runs it after the deploy. The apply changes no launch template or Auto Scaling group, so it starts no instance refresh. A rollback needs no restore. A root coming from before 1.12.0 still crosses that release's database migration.

## [1.23.1] - 2026-12-31

### Fixed

- A Gramps Web setting holding `<`, `>`, `&` or `$` did not reach the container as written, whether from `api.extra`, `llm.system_prompt` or any other value of the `gramps-env` parameter. Terraform's `jsonencode` wrote the first three as `\u003c`, `\u003e` and `\u0026`, which Docker Compose passes through as that text, and Compose replaced `$name` with nothing. A string is now written with only a backslash, a double quote and a dollar sign escaped, and a newline, carriage return or tab as `\n`, `\r` or `\t`.
- A `gramps-env` over 4,096 bytes, the limit of the Standard SSM parameter that holds it, fails at plan with an error naming `llm.system_prompt`. It failed at apply before.

### Upgrade

- Move the module ref to `v1.23.1`; `source_branch` stays `release-1.23`, which moves with the tag. `terraform init`, then apply. The plan changes the `gramps-env` parameter only if a setting holds one of those characters, and the corrected value reaches the container at the next `scripts/deploy.sh --root <root> gramps`. Otherwise it changes nothing.

## [1.23.0] - 2026-12-31

### Changed

- The [Activity card](docs/status-page.md#activity-card) shows a user as active at their first app load after a sign-in, not at their first token refresh up to 15 minutes later. The proxy also logs each `GET /api/metadata/` the app answers 200, and the card counts it as activity.
- A provider sign-in to an account no owner has enabled is counted in a new row, "Sign-ins held for approval in 30 days", shown with a provider configured. It no longer counts as a failed sign-in.

### Fixed

- The activity log names a user only when the `Authorization` header is one whole bearer token. Given any other header the app can accept a token from the query string, so a signed-in user could have had a line logged, and the card show activity, under another user's ID.

### Upgrade

- Move the module ref to `v1.23.0` and `source_branch` to `release-1.23`. `terraform init`, apply, then `scripts/deploy.sh --root <root> gramps`, which gives the proxy its new configuration. The plan updates the pipeline's source branch and the build projects and, with `status.user_activity` on, the status function's code and the description of the activity switch's parameter. It changes no launch template or Auto Scaling group, so it starts no instance refresh, and the instance's AMI need not change. Lines logged before the deploy stay as they are, so a user who signed in and left within 15 minutes appears as active at their next visit.

## [1.22.0] - 2026-12-29

### Added

- `notifications.share_post.asks` (empty by default) ends the [weekly share post](README.md#asking-for-help) with one request of the family, the kinds taking turns: a missing birthday, a story, a missing photo, a missing wedding date or a general invitation.

### Changed

- The notifier function's log line for a sent post names the kind of request, or `no ask`.

### Upgrade

- Move the module ref to `v1.22.0` and `source_branch` to `release-1.22`. `terraform init`, then apply; no deploy is needed. The plan updates the pipeline's source branch and the build projects, and with `notifications` on the notifier function, which gets new code and an `ASKS` environment variable that stays empty until `share_post.asks` is set. It changes no launch template or Auto Scaling group, so it starts no instance refresh.

## [1.21.0] - 2026-12-29

### Changed

- The share page shows the post only to a signed-in reader, and has buttons that copy its photo and its text.
- The post's headings are marked for WhatsApp bold; the email and the share page show them bold.
- The weekly post's email has one button, "Open to share", and says that opening the post needs a sign-in.

### Removed

- The "Share text only" WhatsApp link, from the email and the share page.

### Upgrade

- Move the module ref to `v1.21.0` and `source_branch` to `release-1.21`. `terraform init`, then apply, then `scripts/deploy.sh --root <root> web`; no `gramps` deploy is needed. The plan updates the pipeline's source branch and the build projects, and with `notifications` on the notifier function's code. It changes no launch template or Auto Scaling group, so it starts no instance refresh.

## [1.20.0] - 2026-12-29

### Added

- `notifications` (off by default) emails a [weekly share post](README.md#weekly-share-post): an archive photo, upcoming birthdays and, if set, anniversaries and remembrances, and what was added to the tree.
- The share page at `/_share/`, which shares the post and its photo from a phone.
- The `notifier_password_ssm_path` and `share_url` outputs.

### Changed

- With `notifications` on, the [Activity card](docs/status-page.md#activity-card) leaves the weekly post's accepted sign-ins out of its sign-in count, and that row's caption says so; a refused one still counts as failed.
- The function that serves the privacy page's index now serves any `/_<name>` page, and `additional_cache_behaviors` must not overlap `/_share*`.

### Upgrade

- Move the module ref to `v1.20.0` and `source_branch` to `release-1.20`. `terraform init`, then apply; no deploy is needed. With `notifications` unset the plan updates the pipeline's source branch and the build projects, with `privacy_contact_email` set the privacy page's CloudFront function, and with the status page on the status function and its environment, which gains an empty `NOTIFIER`. It changes no launch template or Auto Scaling group, so it starts no instance refresh.
- To turn the post on, follow [Weekly share post](README.md#weekly-share-post): `scripts/deploy.sh --root <root> web` publishes the share page, and `scripts/deploy.sh --root <root> gramps` is needed only for the proxy to mark the notifier's sign-ins.

## [1.19.1] - 2026-12-29

### Fixed

- A deploy that changed the proxy's `nginx.conf`, `nginx-main.conf` or `activity.js` did not reach a running proxy, which kept the files it started with until the instance was replaced. The proxy mounted each as a single file, which stays bound to the file the container started with, and CodeDeploy removes and recreates the files it installs, so the reload read the old ones. On an instance launched before v1.16.0 the proxy therefore logs no provider sign-in for the Activity card, and its container log holds each provider callback's query string, authorization code included. The deploy now fills one directory, `proxy/` beside the compose file, that the proxy mounts as its `/etc/nginx`; the origin secret maps and the activity switch are rendered there too. The proxy test rewrote files in place, so it never saw this.

### Upgrade

- Move the module ref to `v1.19.1`; `source_branch` stays `release-1.19`, which moves with the tag. `terraform init`, apply, then deploy. No Terraform resource changes: the fix is in the deploy bundle and takes effect at the deploy, which recreates the proxy once and with it drops the old container's log.

## [1.19.0] - 2026-12-28

### Changed

- A reply from `alert_email` to mail forwarded from the privacy contact address now [reaches the writer as that address](README.md#sign-in-providers), under the site title and without `alert_email` in its headers. Before, Reply answered from the `alert_email` mailbox itself. The forward's sender now shows the address a reply will reach beside the writer's name.
- An automatic reply from `alert_email`, such as a vacation response, is dropped.
- With forwarding on, the part of `privacy_contact_email` before the `@` is limited to 23 characters, which leaves room for the label a reply address adds.

### Upgrade

- Move the module ref to `v1.19.0` and `source_branch` to `release-1.19`. `terraform init`, then apply; no deploy is needed. The plan updates the pipeline's source branch and the build projects, and with forwarding on the forwarding function and its role policy. It changes no launch template or Auto Scaling group, so it starts no instance refresh. Replies to mail forwarded before the upgrade still go to the writer from the `alert_email` mailbox.

## [1.18.0] - 2026-12-28

### Added

- `privacy_contact_forward` (on by default): SES receives mail for a `privacy_contact_email` at `primary_domain` and [forwards it to `alert_email`](README.md#sign-in-providers), so the address the privacy page prints needs no mailbox. A failed forward is reported to the alert topic.

### Upgrade

- Move the module ref to `v1.18.0` and `source_branch` to `release-1.18`. `terraform init`, then apply; no deploy is needed. The plan updates the pipeline's source branch and the build projects. With `privacy_contact_email` at `primary_domain` it also adds an MX record at `primary_domain`, an SES receipt rule set that becomes the Region's active one, a mail bucket and the forwarding function, and it is refused while `alert_email` is at `primary_domain` too. Set `privacy_contact_forward = false` where the domain has a mail service. It changes no launch template or Auto Scaling group, so it starts no instance refresh.

## [1.17.0] - 2026-12-28

### Added

- `privacy_contact_email` (empty by default) serves a public [privacy page](README.md#sign-in-providers) at `/_privacy/`, the privacy policy link a Google sign-in client needs before it can be published. The page names the providers set in `oidc` and prints the address for removal requests.
- The `privacy_url` output: the link to enter for a provider's client.

### Changed

- CloudFront sends `X-Robots-Tag: noindex` with the app, its static assets, the error pages and the privacy page, so search engines drop the site as they next crawl it.
- The error pages' footer and countdown text meet a 4.5:1 contrast ratio in both themes, the retry button is 44px tall, and a long site title wraps in the header.

### Upgrade

- Move the module ref to `v1.17.0` and `source_branch` to `release-1.17`. `terraform init`, apply, then `scripts/deploy.sh --root <root> web`. The plan updates the security headers policy, the pipeline's source branch and the build projects; with `privacy_contact_email` set it also adds a CloudFront function and one cache behavior on the primary distribution. It changes no launch template or Auto Scaling group, so it starts no instance refresh.

## [1.16.0] - 2026-12-28

### Added

- `oidc` (empty by default) adds [sign-in with Google and Microsoft](README.md#sign-in-providers) beside password sign-in. Each set provider gets the SecureString parameter `/gramps-web/<env>/oidc-<provider>-client-secret`, and a deploy fails while it holds the placeholder.
- The `oidc_callback_urls` output: the redirect URI to register with each provider.
- The [Activity card](docs/status-page.md#activity-card) counts provider sign-ins. The proxy logs provider callbacks, and with a provider configured each sign-in row's caption gives the count per method.

### Changed

- The header comment of the `gramps-env` parameter names `var.oidc`, so the parameter shows a change in every stack's plan.
- The status page core moves to status-page `v0.19.1`: a list's label column takes at most half its list, so a long name on the Activity card wraps and leaves the values their room.

### Upgrade

- Move the module ref to `v1.16.0` and `source_branch` to `release-1.16`. `terraform init`, apply, then `scripts/deploy.sh --root <root> gramps`. With `oidc` unset the plan updates the `gramps-env` parameter, the pipeline's source branch, the build projects and, with the status page on, the status function, its environment and the page's shell object. It changes no launch template or Auto Scaling group, so it starts no instance refresh.

## [1.15.2] - 2026-12-28

### Changed

- The Activity card folds the users with no activity into one closed group, "No activity in 365 days (N)", each row a name and its role. The count rows and the users with activity stay open.
- The status page core moves to status-page `v0.19.0`, which adds the groups.

### Upgrade

- Move the module ref to `v1.15.2`; `source_branch` stays `release-1.15`. `terraform init`, then apply: the plan changes the status function and the page's shell object.

## [1.15.1] - 2026-12-28

### Changed

- The Activity card: users who share a full name carry their username in brackets; the count rows have captions that say what they measure; dates read `UTC`; a Users row reads "Unavailable" when the site's user list cannot be read, where the rows used to vanish; and a role the module does not know reads `role <n>`.

### Upgrade

- Move the module ref to `v1.15.1`; `source_branch` stays `release-1.15`, which moves with the tag. `terraform init`, then apply: the plan changes the status function only.

## [1.15.0] - 2026-12-28

### Added

- `status.user_activity` (off by default) adds an [Activity card](docs/status-page.md#activity-card) to the status page: each user's last activity and sign-in counts. The proxy logs token requests, and the CloudWatch agent ships them to the `/gramps-web/user-activity` log group, kept 365 days. It needs `status.min_role` `owner` or `admin`.
- With the switch off too: the proxy loads the njs module from a main config the bundle ships (`nginx-main.conf`) and mounts `/var/log/gramps`; the AMI installs logrotate with a policy for the activity log, and its CloudWatch agent config gains that file; the SSM parameter `/gramps-web/<env>/user-activity` is always created; and the status function's environment gains `USER_ACTIVITY_LOG_GROUP`.

### Upgrade

- Move the module ref to `v1.15.0` and `source_branch` to `release-1.15`, and set `status.user_activity` if you want the card. `terraform init -upgrade`, then apply. The plan creates the SSM parameter and updates the status function, the pipeline's source branch and the build projects. With the switch on it also creates the log group, grants the instance role writes to it and grants the status function queries on it. It replaces nothing and changes no launch template or Auto Scaling group, so it starts no instance refresh.
- After the apply, which the AMI build and the deploy both depend on, build the AMI (`aws codebuild start-build --project-name gramps-web-ami`), wait for it and any instance refresh it starts, then `scripts/deploy.sh --root <root> gramps`. The deploy reads the switch. The agent config and rotation are part of the AMI, so an instance on an older AMI deploys and logs to its local file but ships nothing until it is replaced ([turning the card on](docs/status-page.md#activity-card)).

## [1.14.1] - 2026-12-25

### Changed

- terraform-aws-status-page v0.18.2 (`aa734e6`). The status function's reliability and changes sections make their log, CodeDeploy and metric reads concurrently, not one after another.

### Upgrade

- Move the module ref to `v1.14.1`; `source_branch` stays `release-1.14`, which moves with the tag. `terraform init`, then apply: the plan changes the status function only.

## [1.14.0] - 2026-12-25

### Removed

- `dnf-automatic` from the base AMI and its smoke check. AL2023 holds a running instance at its image's repository version, so it installed nothing; the image is the patch path.

### Changed

- terraform-aws-status-page v0.18.1 (`7fc1dab`), pinned by commit SHA with the tag in a trailing comment. The status function runs at 1024 MB and reads CodeDeploy deployment details concurrently, so an uncached status request takes under 5 s, not 7 to 9.
- Move `source_branch` along with the tag (`release-1.14`).

### Upgrade

- `terraform init -upgrade`, then apply. The plan changes the status function, the pipeline's source branch and the build projects' environment. It changes no launch template or Auto Scaling group, so it starts no instance refresh. No deploy is needed. The next AMI build produces an image without the timer; a running instance keeps its inert timer until it is replaced.

## [1.13.0] - 2026-12-24

### Changed

- terraform-aws-status-page v0.18.0 (`7ae32b6`), pinned by commit SHA with the tag in a trailing comment. The `gramps-web-availability` CloudWatch dashboard is no longer created (v0.17.0): a dashboard past the free three costs 3 USD a month and the status page shows the same data. The saved Logs Insights queries stay.
- `scripts/adopt-amis.sh` keeps the newest two launch template versions, not five, plus the default and the pinned one, so `scripts/clean-amis.sh` can free the AMIs and snapshots of the rest. It also keeps any version on a running instance's AMI, so the AMI the instance booted from outlasts a refresh that replaces it.
- Move `source_branch` along with the tag (`release-1.13`).

### Upgrade

- `terraform init -upgrade`, then apply. The plan destroys the `gramps-web-availability` dashboard and updates the availability function, its role policy, the pipeline's source branch and the build projects' environment. It changes no launch template or Auto Scaling group, so it starts no instance refresh. Then `scripts/deploy.sh --root <root> gramps`.
- The deploy in the step above pushes the app image, which starts an AMI build. That build deletes launch template versions beyond the newest two, except the default, the pinned one and any on a running instance's AMI, then runs `scripts/clean-amis.sh --delete`, which deregisters the AMIs no version or instance references and deletes their snapshots. Neither is reversible, so a rollback reaches only the versions kept: to keep an older AMI, copy it before deploying.

## [1.12.1] - 2026-12-16

### Fixed

- The web and celery containers no longer migrate the user database at the same time. The app image's entrypoint runs `user migrate` before it execs, and both containers use that image, so a version bump with a migration started two migrations against one SQLite file within milliseconds of each other. A one-shot `grampsweb_migrate` service now runs the entrypoint first, and both containers start only after it exits 0. `docker compose up -d` waits for it (a few seconds with nothing to migrate) and fails if the migration fails. Docker's own restart of the containers after a reboot does not read `depends_on`.

### Upgrade

- Move the module ref to `v1.12.1`; `source_branch` stays `release-1.12`, which moves with the tag. There is no Terraform change. Deploy with `scripts/deploy.sh --root <root> gramps`.

## [1.12.0] - 2026-12-16

### Changed

- `gramps.version` defaults to 26.12.0, which ships Gramps Web API 3.27.0. That API adds a nullable `users.person_handle` column and migrates the user database when the container starts.
- terraform-aws-status-page v0.16.1 (`3c3a32b`), pinned by commit SHA with the tag in a trailing comment. The availability function runs with 512 MB where it had 128: at 128 MB the probe was CPU-throttled and `LatencyMs` measured the function. v0.16.0 (also new here) adds an optional `ami_refresh` marker that this module does not set.
- Toolchain pins: Packer 1.16.3, Terraform 1.17.3, tflint 0.66.0.
- Move `source_branch` along with the tag (`release-1.12`).

### Upgrade

- A deployment that follows the default crosses a database migration: take `scripts/backup.sh --root <root> snapshot` before the deploy ([Upgrading Gramps Web](README.md#upgrading-gramps-web)). Rolling back to an earlier version needs that snapshot restored.
- `terraform init -upgrade`, then apply. The plan updates the build projects' environment, the pipeline's source branch and the availability function's memory. It changes no launch template or Auto Scaling group, so it starts no instance refresh. Then `scripts/deploy.sh --root <root> gramps`.
- `LatencyMs` steps down at the apply (measured: p50 71 to 35 ms), so the status page's latency chart shows a discontinuity there.

## [1.11.0] - 2026-12-08

### Changed

- The status page's `config.js` sets `title: 'Gramps Web status'`, so the tab and heading read "Gramps Web status" where they read "Status". The sibling apps already name themselves ("The Lounge status", "eggdrop status").
- terraform-aws-status-page v0.15.0 (`a5253bb`) and keel v0.12.0 (`b7d8e4f`), pinned by commit SHA with the tag in a trailing comment. The keel `data-volume` module is unchanged since v0.5.0. The status page adds optional suite and font features that this module does not set, so it renders as before.
- `instance_requirements.allowed_types_arm64` and `allowed_types_x86_64` default to `[]` when omitted, so an override sets only the fields it changes.
- Move `source_branch` along with the tag (`release-1.11`).

### Upgrade

- `terraform init -upgrade`, then apply. The plan updates the status shell's `config.js` and `status.html` objects. It changes no launch template or Auto Scaling group, so it starts no instance refresh.

## [1.10.0] - 2026-12-05

### Changed

- keel v0.5.0 (`468f70d`) and terraform-aws-status-page v0.13.0 (`ed7d8cf`), pinned by commit SHA with the tag in a trailing comment. The status page gains a favicon route (`/_status/icon.svg`), a Downtime column in Changes (`down_s`, measured from `SiteUp`) with a caption on Incidents, a "Reclaim warnings" table in the Spot section, ranges and a `deliberate` flag read from the payload, Retry on every retryable failure, error notes that never carry exception text, and fixes to overflow at narrow widths and contrast on custom primary colors.
- The status assets bucket gains versioning and SSE-S3 encryption, and the `codedeploy:...:deployment:*` IAM resource is gone from both Lambdas' policies.
- `modules/storage` sets `s3_recovery_enabled = true` on the data volume, so the two AWS Backup S3 policies stay attached to the backup role.
- Unset backup values are `null` instead of `""`: `backup.account_id` has no default, and the status page receives `null` for the vault name when backups are disabled, for the copy vault ARN when no copy exists, and for the reader role ARN outside `cross_account`. `backup.account_id = ""` is still accepted outside `cross_account`.
- `modules/compute` exports one `markers` output and `modules/monitoring` takes one `markers` variable in place of the six `last_*_param_{name,arn}` pairs.
- `examples/minimal` pins keel v0.5.0 by SHA, drops the `aws.us_east_1` alias from the `dns` call, and pins Terraform `~> 1.15` and the AWS provider exactly.
- Frontend dependency updates in `build/web` (the CloudFront error pages).
- Move `source_branch` along with the tag (`release-1.10`).

### Upgrade

- `terraform init -upgrade`, then apply. The plan updates the status Lambda's and the availability Lambda's code, environment and policies, and adds versioning and encryption to the status assets bucket. It changes no launch template or Auto Scaling group, so it starts no instance refresh.
- A cached `/public` response keeps the old payload shape for up to 300 s after the apply.
- The error pages carry the updated frontend dependencies once `scripts/deploy.sh --root <root> web` runs; the apply does not build them.

## [1.9.0] - 2026-11-20

### Changed

- `modules/status`, `modules/availability` and `modules/monitoring` use terraform-aws-status-page v0.9.0. The status page gains 44 px touch targets, scoped captions, the running image's age, a note when a newer image is adopted at the next replacement, and median recovery. v0.8.0 (also new here) lists every instance on the page and attributes Spot reclaims per instance; this module runs one.
- The status Lambda's policy gains `ec2:DescribeLaunchTemplateVersions`.
- Move `source_branch` along with the tag (`release-1.9`).

### Upgrade

- `terraform init -upgrade`, then apply. The plan updates the status Lambda's code, environment and policy, and the availability Lambda's code. It changes no launch template or Auto Scaling group, so it starts no instance refresh.
- An availability state written by v0.7.x with a Spot warning not yet attributed is ignored once; the outage it was for is attributed by the other checks.

## [1.8.1] - 2026-11-20

### Fixed

- The proxy refused to start with the module's own origin secret. nginx stores each key of the secret map in a hash bucket of `map_hash_bucket_size` bytes, 64 by default, and the 48-character secret does not fit: `could not build map_hash, you should increase map_hash_bucket_size: 64`. The new proxy container restarted in a loop and the first v1.8.0 deploy failed at ApplicationStart (502 until CodeDeploy rolled back). `nginx.conf` sets `map_hash_bucket_size 128;`, and `origin_secret` and `origin_secret_extra` values are now limited to 32 to 64 letters and digits, which fit (the cap is new in 1.8.1; v1.8.0 accepted any length). The proxy test of v1.8.0 used a short secret, so it never loaded a real one.
- `application_start.sh` runs `nginx -t` on the new `nginx.conf` and the rendered maps in a throwaway container before it touches the running proxy, so a configuration nginx rejects fails the deploy with the nginx error while the old proxy keeps serving. After `up -d` it fails, with the proxy's last 30 log lines, if the proxy is not running or restarted during the deploy, or if `nginx -t` or the reload fails inside it. `PROXY_WAIT_SECONDS` must be a number.
- The build role allowed `ssm:StartSession` on the wrong SSM document (`AWS-StartSSHSession`); Packer's session_manager communicator opens `AWS-StartPortForwardingSession`, so every AMI build failed with AccessDenied. The `PackerSessionDocument` statement now names it.
- The AMI root volume is now encrypted (`encrypted = true` on the Packer builder's root device mapping, default EBS key), so new AMI snapshots are encrypted.

### Added

- `scripts/tests/test_proxy_stack.sh` brings the real compose file up in Docker with the rendered origin secret maps, runs `application_start.sh` and `validate_service.sh`, and checks the proxy stays up and answers on 443 and the loopback listener in log mode and, after a recreate with changed maps, in enforce mode. The pre-commit script-test hook also runs when `nginx.conf` or `docker-compose.yml` changes.

### Upgrade

- Move the module ref to `v1.8.1`; `source_branch` stays `release-1.8`, which moves with the tag. The plan updates only the build role's `-images-ssm` policy; no refresh. The encrypted AMI arrives with the next build; existing AMIs stay unencrypted until then. Then deploy (`scripts/deploy.sh --root <root> gramps`). A root that set `origin_secret` or `origin_secret_extra` outside 32 to 64 characters must change them.

## [1.8.0] - 2026-11-19

### Added

- The `gramps-web-ami` build runs weekly (Sundays 06:00 UTC) and when the app image for `gramps.version` is pushed to ECR. `ami_auto_build = false` turns both off; a pinned `ami_ids` also does.
- `scripts/adopt-amis.sh` runs after a passing build. It writes a launch template version per architecture with the newest AMI (`ImageId` only), repins the Auto Scaling group to the new version numbers, deletes versions beyond the newest five (keeping the default and the pinned one), and starts an instance refresh only when a running instance's AMI is older than `ami_max_age_days` (new, default 14). It skips while a refresh runs or the refresh alarm is in ALARM, and holds a template the group was pinned behind by hand (logged, `AmiAdoptionHeld`, alarm `gramps-web-ami-held`) while adopting the other.
- `ami_max_age_days` and `ami_auto_build`.
- The build publishes `GrampsWeb` `AmiAgeDays`. Alarms `gramps-web-ami-age` (over twice `ami_max_age_days`) and `gramps-web-ami-failed` (a failed build) notify the alerts topic.
- `build/ami/smoke.sh` runs on the Packer builder before the snapshot and fails the build when docker is not active, a pinned or the `gramps.version` image is missing, a baked script or unit is missing or disabled, or `dnf-automatic` is not set to security updates.
- The image installs `dnf-automatic` with `upgrade_type = security` and `apply_updates = yes`.
- The origin secret: a `random_password` in the SSM parameter `/gramps-web/<env>/origin-secret`, sent by CloudFront as `X-Origin-Verify`. The proxy checks it on 443 and, with `origin_secret_enforce = true`, answers 403 to a missing or wrong value; by default it only logs the result. The proxy also listens on `127.0.0.1:80` for the on-instance health checks.
- `origin_secret_enforce` (default false), `origin_secret` (override, for rotation) and `origin_secret_extra` (further accepted values, for rotation). The README's "Origin secret" gives the rollout and the three-step rotation.
- A CloudFront response headers policy (HSTS for one year, `nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`, `X-Frame-Options: SAMEORIGIN`, a `frame-ancestors 'self'` CSP) on the app, its static assets and the error pages.
- Outputs `launch_template_ids`, `instance_role_arn`, `origin_secret` (compute) and `alert_topic_arn` (monitoring), consumed by the root.
- The instance policy gains `autoscaling:DescribeAutoScalingInstances`.
- Tests: `clean-amis.sh`, `adopt-amis.sh`, `spot-drain.sh`, `health-watchdog.sh`, `smoke.sh`, the origin secret on the instance, and the proxy in Docker (`scripts/tests`), and the new resources in `tests/`.
- The README section "Base AMI", the origin secret and its rotation, and the IMDS hop-limit risk.

### Changed

- Launch templates ignore changes to `image_id` and are replaced only when `ami_ids` changes. `ami_ids` seeds a template when it is created.
- `gramps-spot-drain` also runs as the unit's `ExecStop` (`TimeoutStopSec=60`): an ASG termination (instance refresh, scale-in) now stops the containers, syncs and detaches the data volume, as a Spot notice did. A reboot is left to systemd.
- `clean-amis.sh` keeps every AMI that any launch template version references, not just `$Latest` and `$Default`.
- Packer connects to the builder over SSM Session Manager (`ssh_interface = "session_manager"`) in a security group with no inbound rule. The build role loses `CreateSecurityGroup`, `AuthorizeSecurityGroupIngress` and `DeleteSecurityGroup`, `ModifyImageAttribute` is limited to images in the region, and it gains scoped `ssm:StartSession` (builders only) and the grants `adopt-amis.sh` needs (template versions of the two templates, the group, `iam:PassRole` of the instance role to EC2, `PutMetricData` in the `GrampsWeb` namespace). The builder role gains `AmazonSSMManagedInstanceCore`. The CodeBuild image installs the pinned `session-manager-plugin`.
- `validate_service.sh` reads the app on the loopback listener and requires `:443` to complete a TLS handshake. The baked health watchdog needs no change: its `http://localhost/` fallback reaches the same listener.
- Move `source_branch` along with the tag (`release-1.8`).

### Upgrade

- `terraform init -upgrade`, then apply. The plan adds the origin secret and its parameter, the response headers policy, the builder security group, the build's schedule and push rules, event role and two alarms, `terraform_data.image_pin`, and two build role policies; it updates the CloudFront distribution (the origin header and the policy on the app, static and error behaviors), the error pages bucket policy, the build project (environment) and the pipeline and frontend build (source branch), and the build and instance policies. It changes no launch template or Auto Scaling group, so it starts no instance refresh.
- The proxy only logs the origin secret until you enforce it, so no apply and no pipeline run can lock the site out. After the apply: `scripts/deploy.sh --root <root> gramps`; confirm CloudFront is Deployed (`aws cloudfront get-distribution --id <primary_distribution_id> --query Distribution.Status --output text`); on the instance, `docker compose --env-file /opt/gramps/.env -f /opt/gramps/docker-compose.yml logs --tail 500 proxy | grep -c 'origin_secret=1'` must be positive and the same with `origin_secret=0` zero; then set `origin_secret_enforce = true`, apply, and deploy again.
- A root that pins `ami_ids` keeps its pin and gets no automatic builds. To adopt, remove the pin: the launch templates keep the AMIs they have, and the first build afterwards advances them.
- The drain, `dnf-automatic`, the smoke check and the proxy secret reach an instance with the next AMI and bundle: run `scripts/deploy.sh gramps` for the proxy (it fetches the secret from SSM, so apply first), and the first build adopts the AMI. The refresh the first build starts happens only when the running AMI is older than `ami_max_age_days`; otherwise the AMI arrives at the next replacement, or start a refresh yourself (README, "Base AMI").
- Move `source_branch` along with the tag (`release-1.8`).

## [1.7.0] - 2026-11-12

### Changed

- The rightsize watchdog calls keel v0.3.0's shared `rightsize-check` (vendored in `scripts/keel`, baked into the AMI as `/usr/local/bin/keel-rightsize-check`) for the decision. It replaces only when the cheapest eligible Spot pool costs at most 0.75 of this instance's type and the Spot placement score for that pool is at least 5 out of 10. Any API failure means stay, including an unreadable placement score.
- The watchdog logs any check failure other than an ordinary decline.
- The instance policy's `RightsizePriceReads` statement adds `ec2:GetSpotPlacementScores`.
- `modules/status`, `modules/availability` and `modules/monitoring` use terraform-aws-status-page v0.7.0. The `moved` blocks follow the availability module's renamed schedule rule, target and Lambda permission.

### Fixed

- The rightsize watchdog drains only when `REGION`, `LAST_RIGHTSIZE_PARAM` and `COMPOSE_DIR` are all set. A missing `LAST_RIGHTSIZE_PARAM` used to abort after the containers stopped and the data volume detached.

### Upgrade

- Rebuild the AMI and pin the new ids; the rightsize check ships in the image.
- `terraform init -upgrade`, then apply. The availability schedule rule and Lambda permission are replaced; the instance policy, Lambda code and environment update in place.
- Move `source_branch` along with the tag (`release-1.7`).

## [1.6.3] - 2026-11-11

### Changed

- `gramps.version` defaults to 26.11.2. Gramps Web 26.11.1 and 26.11.2 change only the frontend (drag-and-drop reordering, search as you type, a MapLibre worker fix, the age-at-death column); the API and database schema are unchanged.
- The README's "Upgrading Gramps Web" covers release notes, the pre-upgrade snapshot, the base AMI and rollback.

### Upgrade

- `terraform init -upgrade`, then apply. A root that sets `gramps.version` changes nothing; one that follows the default updates the build projects' and the status Lambda's `GRAMPS_WEB_VERSION`; nothing is replaced. Run the deploy to roll the image out.
- Move `source_branch` along with the tag (`release-1.6`).

## [1.6.2] - 2026-11-11

### Fixed

- The data volume is formatted only when `blkid` exits 2 (no filesystem). Any other `blkid` failure aborts user data instead of running `mkfs.ext4` over a volume that may hold data.
- The AMI-build role's `DeleteSnapshot` and `DeregisterImage` are limited to resources tagged `Name = gramps-web-base`, and `DeleteVolume`, `DeleteSecurityGroup` and `ModifyInstanceAttribute` to `Name = packer-builder-gramps-web`, so a build cannot delete the data volume or its snapshots. The Packer template tags the builder's volumes to match.
- Stale comments and README refs in `modules/ami-build`, `modules/web-build`, `modules/compute` and the examples.

### Changed

- The ECR lifecycle policy keeps 15 tagged manifests (3 pushes) instead of 40, which should save about $1 a month (estimate from 20 GB-months at $2.05).
- The `spot` variable description records the measured reclaim rate and outage length.
- `modules/storage` uses terraform-aws-keel v0.2.1, which guards the data volume's keys and the backup vault with `prevent_destroy`. `modules/status`, `modules/availability` and `modules/monitoring` use terraform-aws-status-page v0.3.2.

### Upgrade

- `terraform init -upgrade`, then apply. The ECR lifecycle policy, the AMI-build role policy, the dashboard and query definitions and the Lambda code change; nothing is replaced.
- Move `source_branch` along with the tag (`release-1.6`).

## [1.6.1] - 2026-11-04

### Fixed

- The status page's Spot recovery split times a reclaim from the interruption warning instead of the outage start, which read 0 s of capacity wait on every reclaim. `modules/status`, `modules/availability` and `modules/monitoring` use terraform-aws-status-page v0.3.1.

### Upgrade

- `terraform init -upgrade`, then apply. The availability and status Lambdas and the status page object change; nothing is replaced.

## [1.6.0] - 2026-11-02

### Added

- The deploy hook prunes unused Docker images after a healthy deploy, so the root volume no longer fills with superseded images.

### Changed

- `modules/storage` delegates the data volume, its key and AWS Backup to `modules/data-volume` of terraform-aws-keel (v0.2.0). `modules/monitoring` delegates the backup-failure alert, the disk alarm and the availability dashboard to `modules/host-alarms` of terraform-aws-status-page (v0.3.0). `moved` blocks map every existing address, so no resource is replaced. The media bucket stays in `modules/storage`.
- The disk alarm gains OK notifications to the alerts topic, and with `status.volume_metrics` off it treats missing data as not breaching instead of ignoring it, so a silent publisher leaves the alarm OK.
- `modules/status` and `modules/availability` use terraform-aws-status-page v0.3.0.
- The `asg.tf` memory comment records the measured peak of about 2.0 GiB with 3 workers.

### Upgrade

1. Run `terraform apply` with the `release-1.6` branch as `source_branch`. The plan is moves only, plus the disk alarm's OK notifications and missing-data handling.
2. Run `scripts/deploy.sh gramps`.
3. No AMI rebuild is needed.

## [1.5.0] - 2026-11-01

### Fixed

- CloudFront returned 504s on `/api` since 1.4.0: gunicorn terminated the origin TLS, so one worker serving a slow request (a cold thumbnail, an export) could not accept new connections, and CloudFront abandons a connect after 2 s.

### Changed

- An nginx proxy (`proxy`, pinned `nginx:1.30-alpine`) terminates the origin TLS and forwards to gunicorn over the compose network. The origin certificate is mounted into it instead of grampsweb, and the renewal timer reloads nginx (`gramps-origin-cert --reload`, was `--restart`) instead of restarting the app.
- gunicorn runs 3 workers (was 1). Gramps Web API 3.25 starts workers with `--preload`, so they share memory; measured use on 26.11.0 with one worker was 1.45 GiB of 4 GiB.
- `gramps.version` defaults to 26.11.0. Gramps Web 26.11.0 removes semantic search; no input in this module referred to it.
- The AMI build pre-pulls the proxy image, and `scripts/check-pins.sh` tracks its stable line.
- README Cost section: the table adds an estimated minimal column and the origin certificate row, and the `active` input's sleeping cost reads 10 to 16 USD. The README no longer lists the archive provider, which no resource uses.

### Upgrade

1. Run `terraform apply` with the `release-1.5` branch as `source_branch`.
2. Run `scripts/deploy.sh gramps`. Docker pulls the nginx image from Docker Hub once.
3. Rebuild the AMI and pin it, which restores the pre-pull.

## [1.4.0] - 2026-10-26

### Changed

- CloudFront reaches the origin over HTTPS (`https-only`) with an ACM exportable public certificate for `origin.<primary_domain>`, issued in the instance's region. The instance exports it at deploy time (`gramps-origin-cert`), gunicorn serves it on port 443, and a daily systemd timer re-exports and restarts the app after ACM renews it. ACM bills 7 USD at issuance and at each renewal; certificates last 198 days.
- The origin security group's ingress rule moves from port 80 to port 443 (`origin_http_from_cloudfront` becomes `origin_https_from_cloudfront`). The instance policy gains `ACMOriginCertificate`, scoped to the one certificate.
- The primary behavior's origin request policy is AllViewerExceptHostHeader (was AllViewer). With Host forwarded, CloudFront would check the origin certificate against the viewer's hostname instead of `origin.<primary_domain>`. The app builds its links from `BASE_URL`, so it sees `origin.<primary_domain>` as its Host.
- The health watchdog accepts either `https://localhost/` or `http://localhost/`, so an older bundle and a newer AMI, or the reverse, do not mark the instance Unhealthy.
- `examples/minimal` and the cross-account backup guide use terraform-aws-keel v0.1.2.

### Upgrade

1. Rebuild the AMI from the `release-1.4` branch, pin the new IDs in `ami_ids`, and let the instance refresh finish. The previous AMI's watchdog probes only `http://localhost/` and would mark the instance Unhealthy every ten minutes once the app serves TLS.
2. Run `terraform apply`. The site shows the maintenance page from this point, because CloudFront now requires HTTPS from an origin still serving HTTP.
3. Run `scripts/deploy.sh gramps` to roll the new bundle. The maintenance page clears when the deploy passes.

## [1.3.0] - 2026-10-26

### Changed

- The derived memory floor is 4 GiB regardless of `llm.enabled`; it was 2 GiB with the assistant off. Measured peak use is about 1.6 GiB, and the app runs the same process count with the assistant off. On-Demand in us-east-1, the cheapest eligible type moves from t4g.small ($0.0168/h) to t4g.medium ($0.0336/h). `instance_requirements` still accepts a 2 GiB floor.

## [1.2.0] - 2026-10-25

### Changed

- The status page and the availability recorder come from [terraform-aws-status-page](https://github.com/kjiwa/terraform-aws-status-page) v0.1.1. This module keeps the Gramps Web plugin (`modules/status/plugin`), the shell's `config.js`, the disk alarm, the dashboard, and the backup alerts.
- `moved` blocks ship for every relocated resource. A consumer's plan shows state moves and no replacements.
- The status shell and `config.js` are Terraform-owned S3 objects, uploaded by `terraform apply`. The shell's source is committed in terraform-aws-status-page. The `web` CodeBuild project no longer publishes the shell or receives a status bucket name, and CloudFront no longer invalidates `/_status`.
- IAM, shipped in this module: the status role and the SNS topic policy come from the core, so their policy text changes. The statement `AllowDiskAlarmPublish` is renamed `AllowAlarmPublish`.
- Breaking: the disabled-panel key `assistant` is now `bedrock`. A consumer's shell configuration that hides panels by key must use the new name.
- Status page: the Deployment panel no longer shows container version rows read from the Gramps API. The Gramps Web version is a Release panel supplied by the plugin.

### Removed

- The status Lambda, the availability Lambda, their tests, JSON schemas, and the status frontend moved to terraform-aws-status-page. `build/web` builds only the CloudFront error pages.
- `STATUS_BUCKET_NAME` from `build/web/publish.sh`.

## [1.1.1] - 2026-10-23

### Changed

- Status page: below three timed Spot outages, the recovery split is replaced by a note giving how many outages carry timing, instead of being hidden.

## [1.1.0] - 2026-10-22

### Added

- Status page: a Retry button on panels that time out.
- Status page: a Changes card under Delivery, with a Deliberate|All toggle.

### Changed

- Status page: the Lambdas read logs with CloudWatch Logs Insights, one query per log group per request, which fixes panels timing out.
- IAM, shipped in this module: the status role gains `logs:StartQuery` and `logs:GetQueryResults` and loses `logs:FilterLogEvents`. Consumers need this module version for the status page to load.
- Status page: Spot is a subsection of the Incidents card, which takes the page's five ranges and pans in the browser. The Absorbed tile and the weekly table are removed.
- Status page: the sections are Service, Delivery, Data, Runtime, and Spend.

### Removed

- Status page: the events lane. A strip cell's readout names its incidents.

## [1.0.0] - 2026-10-22

First stable release. The inputs and outputs below are the supported interface.

### Changed

- Breaking: `repo_url` and `source_branch` have no defaults. Set `repo_url` to your fork and `source_branch` to the `release-<major>.<minor>` branch matching the module ref.

## [0.9.3] - 2026-10-22

### Added

- `docs/teardown.md`, and an `audit_log_retention_days` input in `examples/minimal` so a trial can be torn down.

### Changed

- The `status` variable documents the Lambda concurrency quota the status page needs: at least 110.
- The instance-profile role, its SSM attachment, and its inline policy no longer carry `count`; `moved` blocks carry existing state over, so the plan shows moves and no changes.

### Removed

- The unused `instance_role_arn` input of `modules/compute`.
- The unused `scripts/keel/tf.sh`.
- Unused outputs of the network, app-pipeline, and web-build modules.

### Fixed

- The data volume and the Elastic IP carry `Project = "gramps-web"` explicitly. The instance IAM policy conditions on that tag, so a root without provider `default_tags` no longer hangs at boot.
- `scripts/hygiene.sh` skips binary files instead of printing a `sed` error on them.

## [0.9.2] - 2026-10-21

### Fixed

- The minimal example takes its region from a `region` variable instead of hardcoding one.
- The minimal example names the media bucket at plan time, so audit's `for_each` no longer depends on an unknown value.
- The Quickstart approves the GitHub connection before the full apply, which CodeBuild project creation requires.

## [0.9.1] - 2026-10-21

### Fixed

- `source_branch` documents that it must name a branch, because CodePipeline cannot source a tag. Pin the module to a tag and set `source_branch` to the matching `release-<major>.<minor>` branch.

## [0.9.0] - 2026-10-21

### Added

- Reusable root module for Gramps Web on AWS: one instance on SQLite and EBS behind CloudFront, Spot or On-Demand, with an optional Bedrock chat assistant and an optional status page.
- Backups to a local vault, a second region, or a second AWS account.
- Operator scripts for deploys, backups, restores, volume moves, media cleanup, and AMI cleanup, driven by the module's outputs.
- `examples/minimal`, composing the module with the keel DNS, cost budget, and audit modules.
- Contract tests for the root module, a hygiene check, and pre-commit configuration.

[Unreleased]: https://github.com/kjiwa/terraform-aws-gramps-web/compare/v1.1.1...HEAD
[1.1.1]: https://github.com/kjiwa/terraform-aws-gramps-web/compare/v1.1.0...v1.1.1
[1.1.0]: https://github.com/kjiwa/terraform-aws-gramps-web/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/kjiwa/terraform-aws-gramps-web/compare/v0.9.3...v1.0.0
[0.9.3]: https://github.com/kjiwa/terraform-aws-gramps-web/compare/v0.9.2...v0.9.3
[0.9.2]: https://github.com/kjiwa/terraform-aws-gramps-web/compare/v0.9.1...v0.9.2
[0.9.1]: https://github.com/kjiwa/terraform-aws-gramps-web/compare/v0.9.0...v0.9.1
[0.9.0]: https://github.com/kjiwa/terraform-aws-gramps-web/releases/tag/v0.9.0
