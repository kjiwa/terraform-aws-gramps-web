# Gramps Web on AWS

A Terraform module that runs [Gramps Web](https://www.grampsweb.org/), the web app for the Gramps genealogy program, on AWS for a few tens of dollars a month. It is an independent project, unofficial and not affiliated with or endorsed by the Gramps project.

The module serves one shape: a single instance with the database on SQLite on an EBS volume and media in S3. The instance is Spot or On-Demand, behind CloudFront, and backs up locally, to a second region, or to a second AWS account. Optional parts are an AI chat assistant on Amazon Bedrock, a [weekly share post](#weekly-share-post) sent by email, and an operational [status page](docs/status-page.md), served by [terraform-aws-status-page](https://github.com/kjiwa/terraform-aws-status-page). Gramps Web supports a single API replica, so there is no multi-instance mode.

Required inputs are `primary_domain`, `alert_email`, `repo_url`, and `source_branch`. Everything else has a default; the [module reference](#module-reference) lists them with their costs.

![Public status page](docs/images/status-light.png)

## Architecture

```mermaid
flowchart LR
  user([Browser]) --> cf[CloudFront]
  r53[Route 53] -.-> cf
  acm[ACM certificates] -.-> cf
  cf -->|app and API, HTTPS| asg
  cf -->|error, privacy and share pages, status shell| s3web[(S3 static site)]
  cf -->|/_status| statuslambda[Status Lambda]
  subgraph asg[Auto Scaling group, one instance]
    ec2[EC2 Spot or On-Demand]
    ebs[(EBS data volume)]
    ec2 --- ebs
  end
  ec2 --> media[(S3 media)]
  acm -.->|origin certificate, exported at deploy| ec2
  ec2 -.->|optional chat| bedrock[Bedrock]
  gh[GitHub release branch] --> pipe[CodePipeline and CodeBuild]
  pipe --> ecr[ECR image]
  ecr --> deploy[CodeDeploy]
  deploy --> ec2
  backup[AWS Backup] -.-> ebs
  backup -.-> media
  backup --> vault[(Vault: local, second region, or second account)]
  avail[Availability Lambda] -.-> cf
  avail --> logs[(CloudWatch logs)]
  statuslambda --> logs
  schedule[EventBridge Scheduler] -.->|optional weekly post| notifier[Notifier Lambda]
  notifier -.->|reads the tree| cf
  notifier -.-> ses[SES email]
```

The status page and the availability recorder come from [terraform-aws-status-page](https://github.com/kjiwa/terraform-aws-status-page). The availability Lambda probes the site every minute and records outages and their causes. The status Lambda reads that history, so the page can show uptime and Spot reclaims.

## Cost

Unblended cost by service from AWS Cost Explorer, in USD, for the workload account in us-east-1.

| Service | Sep 2026, measured | Minimal, estimated |
|---|---:|---:|
| EC2 compute (Spot) | 11.94 | 12 |
| Key Management Service | 4.96 | 0 |
| EC2 other (EBS and related) | 3.97 | 3 |
| VPC (public IPv4 address) | 3.61 | 4 |
| Container Registry (ECR) | 1.34 | 1 |
| CloudWatch | 1.30 | 1 |
| Route 53 | 1.04 | 1 |
| Certificate Manager (origin certificate) | 0.00 | 1 |
| S3, Cost Explorer, CodeBuild, Backup | 0.51 | 0 |
| Tax | 2.83 | not included |
| **Total** | **31.50** | **about 23** |

The measured column is one small production deployment for one full month, offered as an example and not a promise: a single Spot instance of about 4 GiB, chat enabled, the status page on, cross-account AWS Backup, two domains, and keel's audit module. The separate backup account is not included; it billed 2.34 that month, mostly KMS. The certificate row reads zero because that deployment had no origin certificate yet. ACM bills 7 USD for an exportable public certificate at issuance and at each renewal, and certificates last 198 days, so it adds about one dollar a month.

The estimated column is computed from the measured one, not measured: the same deployment on Spot with `backup.mode = "disabled"`, no chat, no status page, one domain, and no keel audit or DNSSEC, rounded to whole dollars and before tax. Without backups there is no recovery from data loss, and each Spot reclaim costs a few minutes of outage. On-Demand, the module default, adds about 13 USD a month; the cheapest eligible type, t4g.medium, costs 24.53 USD a month at 0.0336 USD per hour in us-east-1.

`status.user_activity` adds CloudWatch log charges, estimated here from us-east-1 list prices for 1 MB of log lines a month (about 8,000 lines): 0.0005 USD to ingest at 0.50 USD per GB, under 0.0004 USD to store a year of lines at 0.03 USD per GB-month, and under 0.007 USD for 100 uncached page loads that each scan 13 MB at 0.005 USD per GB.

No Bedrock line item appeared; chat is billed per token. Spot prices, instance size, volume size, and chat usage move the total. Each cost-bearing input states its price in the [module reference](#module-reference).

The Route 53 line is the two hosted zones from keel's `dns` module, and keel's audit module adds KMS keys, S3 storage, and CloudTrail to the KMS and S3 lines. This module's own keys are one for backups, plus one for the data volume under `cross_account` or a replica key under `cross_region`.

## Backups

AWS Backup snapshots the data volume and the media bucket daily (`backup.schedule`). `backup.mode` picks where the recovery points go.

| Mode | Copy | Protects against |
|---|---|---|
| `local` | None. Recovery points stay in a vault in the same account and region. | Corruption, a bad upgrade, or accidental deletion of data. |
| `cross_region` | A second vault and key in `backup.region`. | Loss of the primary region. |
| `cross_account` | A vault owned by a separate AWS account (`backup.account_id`). | Loss or compromise of the workload account, including deletion of its backups. The destination vault can be locked so that nobody can delete recovery points. |
| `disabled` | No backups. | Nothing. |

Procedures: [cross-account backup](docs/cross-account-backup.md), [restore](docs/restore.md).

## Upgrading Gramps Web

Read the [upstream release notes](https://github.com/gramps-project/gramps-web/releases) for every version you skip. If a release changes the Gramps Web API or database schema, take an app-consistent `scripts/backup.sh --root <root> snapshot` first and delete it once the new version has settled. Then set `gramps.version` to the upstream image tag, apply, and deploy:

```hcl
gramps = {
  version = "26.12.2"
}
```

```sh
terraform apply
scripts/deploy.sh --root <root> gramps
```

The deploy builds the image from the upstream release plus your addons, pushes it to ECR, and rolls it out with CodeDeploy. Expect a brief interruption while the container swaps. Instances pull the image from ECR by digest, so the base AMI needs no rebuild; its pre-pulled image only shortens a cold boot, and the build that follows a push of the new tag refreshes it ([Base AMI](#base-ami)).

To roll back, set the previous version, apply, and deploy. Restore the snapshot ([restore](docs/restore.md)) only if the new version migrated the database.

## Base AMI

The launch templates boot a Packer-built image, `gramps-web-base`: Amazon Linux 2023, Docker, the agents, the watchdogs, log rotation for the proxy's activity log, and the images valkey, nginx and Gramps Web pre-pulled. The image is the patch path (AL2023 locks an instance to its image's repository version): builds start from the newest AL2023 image, and a build refreshes an instance whose image is older than `ami_max_age_days`.

**Build.** The `gramps-web-ami` CodeBuild project builds both architectures weekly (Sundays 06:00 UTC) and when the app image for `gramps.version` is pushed to ECR, that is, on a deploy. `ami_auto_build = false` leaves builds to `aws codebuild start-build --project-name gramps-web-ami`. Before the snapshot, Packer runs `build/ami/smoke.sh` on the builder: docker is active, the compose file's pinned images and the `gramps.version` image are present, and the baked scripts, units and log rotation are installed and enabled. It does not boot the finished AMI, so cloud-init, the volume attach and the app starting are first tested by the first launch. A failed check leaves no AMI, and the `gramps-web-ami-failed` alarm notifies. A build runs about ten minutes; a bump of `gramps.version` is baked once the deploy has pushed the image, and a build before then fails the check. Packer reaches the builder over SSM Session Manager, so no security group admits SSH.

**Adoption.** With `ami_ids` null, a build that passed ends with `scripts/adopt-amis.sh`. It writes a new launch template version per architecture that differs from the latest only in `ImageId`, repins the Auto Scaling group to those version numbers (never `$Latest`, so a Terraform template change still starts a refresh), and keeps the newest two versions plus the default, the pinned one and any on a running instance's AMI. It starts an instance refresh only when a running instance's AMI is older than `ami_max_age_days` (14); a younger instance picks the new AMI up at its next replacement, which on Spot is usually within days. The refresh uses the group's preferences and its alarm, and replaces the only instance, with an outage of minutes ([module reference](#module-reference)). Nothing is touched while a refresh runs or the refresh alarm is in ALARM. The build publishes `GrampsWeb` `AmiAgeDays`, the age of the oldest running AMI; the `gramps-web-ami-age` alarm fires at twice `ami_max_age_days`.

Terraform seeds `image_id` when it creates a launch template and ignores it afterwards, so a plan never reverts an adopted AMI. After the upgrade to 1.8 the templates keep the AMIs they already have until the first build adopts a newer one.

**Pin.** `ami_ids` holds the AMIs: changing it replaces the launch templates and starts a refresh, and while it is set the automatic builds and the adoption stop. Candidates, newest first:

```sh
aws ec2 describe-images --owners self \
  --filters Name=tag:Name,Values=gramps-web-base Name=state,Values=available \
  --query 'reverse(sort_by(Images,&CreationDate))[].[Architecture,ImageId,CreationDate]' \
  --output text
```

**Roll back.** Repin the group to an older template version, then refresh. Take the version numbers from `aws ec2 describe-launch-template-versions` for each template (`launch_template_ids` output, one per architecture) and keep the group's other settings:

```sh
aws autoscaling describe-auto-scaling-groups --auto-scaling-group-names gramps-web \
  --query 'AutoScalingGroups[0].MixedInstancesPolicy' > policy.json
# edit policy.json: set each LaunchTemplateSpecification's Version, drop LaunchTemplateName
aws autoscaling update-auto-scaling-group --auto-scaling-group-name gramps-web \
  --mixed-instances-policy file://policy.json
aws autoscaling start-instance-refresh --auto-scaling-group-name gramps-web \
  --preferences '{"MinHealthyPercentage":0}'
```

A template the group is pinned behind is held: later builds still write its versions but leave its pin alone, log `HELD`, publish `AmiAdoptionHeld` and raise the `gramps-web-ami-held` alarm, while the other architecture is adopted normally. Repin to the latest version, or apply Terraform after a template change, to resume. `clean-amis.sh` keeps every AMI a template version references, so versions kept by `adopt-amis.sh` stay available.

## Origin secret

CloudFront sends `X-Origin-Verify` on every request to the instance. The secret is a generated value in the SSM parameter `/gramps-web/<env>/origin-secret`; the deploy writes it, with any `origin_secret_extra` values, into nginx's map files and reloads nginx. With `origin_secret_enforce = false` (the default) the proxy only logs the result for each public request; with `true` it answers 403 to a missing or wrong header. Nothing locks the site out unless you enforce, so neither an upgrade nor a pipeline run that lands before CloudFront finishes deploying can produce 403s.

**Turn enforcement on.** Apply with the default, then check, then enforce:

1. Apply, and wait until CloudFront reports the change deployed (`<id>` is the `primary_distribution_id` output):

   ```sh
   aws cloudfront get-distribution --id <id> --query Distribution.Status --output text   # Deployed
   ```

2. Deploy (`scripts/deploy.sh --root <root> gramps`) so nginx logs the result, then on the instance (Session Manager) count public requests that carried the secret and ones that did not:

   ```sh
   docker compose --env-file /opt/gramps/.env -f /opt/gramps/docker-compose.yml logs --tail 500 proxy | grep -c 'origin_secret=1'
   docker compose --env-file /opt/gramps/.env -f /opt/gramps/docker-compose.yml logs --tail 500 proxy | grep -c 'origin_secret=0'
   ```

   Enforce only when the first count is positive and the second is zero apart from your own direct probes.

3. Set `origin_secret_enforce = true`, apply, and deploy. The deploy fails if the proxy's behavior does not match: without the header it must answer exactly 403, with the secret not 403 (`validate_service.sh`). To go back, set it to `false`, apply and deploy.

**Rotate.** The proxy accepts `origin_secret` and every `origin_secret_extra` value, so a new value is introduced before CloudFront sends it. Generate it first (`openssl rand -hex 24`; letters and digits, 32 to 64), and read the current one from SSM (no output carries it: a sensitive output would make a root that exports the module object sensitive):

```sh
aws ssm get-parameter --name /gramps-web/<env>/origin-secret --with-decryption --query Parameter.Value --output text
```

1. Set `origin_secret_extra = ["<new>"]`, apply, and deploy: nginx accepts the current and the new value; CloudFront still sends the current one.
2. Set `origin_secret = "<new>"` and `origin_secret_extra = ["<old>"]`, apply, and wait for CloudFront to report Deployed: it now sends the new value, which nginx already accepts. Deploy to have the instance read the new current value.
3. Set `origin_secret_extra = []`, apply, and deploy: the old value stops working.

Setting `origin_secret` back to null generates a new value and rotates once more, so keep the override until the next rotation.

## Sign-in providers

`oidc` adds Google, Microsoft or both beside password sign-in. Each is on when its `client_id` is set, at no AWS cost:

```hcl
oidc = {
  google    = { client_id = "<client-id>" }
  microsoft = { client_id = "<client-id>" }
}
```

**Make the client.** Register the provider's redirect URI from the `oidc_callback_urls` output (`https://<primary_domain>/api/oidc/callback/<provider>`). A Microsoft app registration must admit both work or school and personal accounts, because upstream signs Microsoft users in through `login.microsoftonline.com/common/v2.0`.

**Turn it on.**

1. Set `oidc` and apply. This creates `/gramps-web/<env>/oidc-<provider>-client-secret` for each set provider, holding a placeholder.
2. Put the client secret there:

   ```sh
   aws ssm put-parameter --overwrite --type SecureString \
     --name /gramps-web/<env>/oidc-<provider>-client-secret --value '<secret>'
   ```

3. Deploy (`scripts/deploy.sh --root <root> gramps`).

A deploy fails while an enabled provider's parameter holds the placeholder, so an instance launched between steps 1 and 2 fails its deploy. A secret holding a single quote or a newline is refused.

**Accounts.** A provider identity matches only an account it has been linked to, never by email. An existing user links a provider from their account settings. An identity linked to no account creates a disabled account named `<provider>_<email or username>`, which an owner must approve; the owners are emailed.

**Rotate.** Overwrite the parameter with the new secret, then deploy. Terraform never reverts it.

**Privacy page.** Google will not publish a sign-in client without a privacy policy link. `privacy_contact_email` serves one at the `privacy_url` output (`https://<primary_domain>/_privacy/`), readable signed out and holding nothing from the tree:

```hcl
privacy_contact_email = "privacy@example.org"
```

Apply, then `scripts/deploy.sh --root <root> web`. The page states what a sign-in shares with the site, what the site keeps, who it is shared with, and how to ask for removal at that address. It names the providers set in `oidc`, mentions the activity log when `status.user_activity` is on and describes plugins unless `frontend.plugins_enabled` is false, and describes the AI assistant when `llm.enabled` is on, so run `web` again after changing any of these. The text is in `build/web/src/privacy/copy.ts`.

**Contact address.** An address at `primary_domain` needs no mailbox: SES receives its mail and a function forwards it to `alert_email`. The forward's sender reads as the writer's name and the address a reply will reach. Press Reply in the `alert_email` mailbox and leave the recipient as it is: the function sends the reply on to that address as the privacy address, under the site title and without `alert_email` in its headers. A signature or quoted text goes out as written, so remove what should not be seen. The description of `privacy_contact_forward` in `variables.tf` gives the limits; the variable also turns all of this off for a domain that has a mail service.

A reply that comes back to `alert_email` as forwarded mail was not sent on: it was written from another address, the mail provider did not pass DMARC for `alert_email`'s domain, or the forward it answers had no reply address because the writer's is one the function cannot send to (non-ASCII, or the privacy address itself). In the last case, write to the address the forward's sender shows. A forward or reply that fails arrives on the alert topic as the function's failure record, which holds the sender, the subject and the message ID; the message is the object of that name in the `gramps-web-mail-<account id>` bucket. A reply fails this way once the mail it answers is more than 30 days old. SES sends at most 10 MB this way, so a larger message is held and not passed on.

**Turn a provider off.** Remove it from `oidc` and apply, which deletes its secret parameter, then deploy.

## Weekly share post

`notifications` emails the people who post for the family a post ready to share. The email holds the post and "Open to share", which opens it on a page that shares or copies it with its photo. Headings are marked for WhatsApp bold. The post has an archive photo of someone who has died, the dates falling before the next share day, and what was added since the last one; it can also [ask the family for help](#asking-for-help). A post with nothing in it is not sent.

```hcl
notifications = {
  enabled  = true
  timezone = "America/Toronto"
  share_post = {
    recipients = ["poster@example.org"]
    roots      = ["I0000", "I0001"]
  }
}
```

`recipients` should be relatives with accounts: the [privacy page](#sign-in-providers) says the tree is shown to no one else. `roots` are Gramps IDs. The post covers everyone who shares an ancestor with one of them, and their partners; private records are always left out, as is anyone whose death is recorded privately. `event_types` picks the dates listed: `Birth` (the default), `Marriage` for wedding anniversaries, and `Death`. Birthdays and anniversaries are those of the living unless `include_deceased`, which `Death` requires. The [module reference](#module-reference) covers the share days, hour and time zone.

**Turn it on.**

1. Set `notifications` and apply.
2. Deploy `web`, which publishes the share page, and `gramps`, after which the proxy marks the notifier's sign-ins and the [Activity card](docs/status-page.md#activity-card) leaves the accepted ones out of its sign-in count:

   ```sh
   scripts/deploy.sh --root <root> web
   scripts/deploy.sh --root <root> gramps
   ```

3. In Gramps Web, create the user `notifier` with the Member role and the password held in the parameter that the `notifier_password_ssm_path` output names. A full name such as "Weekly post" says on the Activity card what the account is.

   ```sh
   aws ssm get-parameter --with-decryption --query Parameter.Value --output text \
     --name /gramps-web/<env>/notifier-password
   ```

Until that user exists, each run fails and the alert topic is told.

**Preview.** This sends the post for a date to `recipients`; a failure shows in the output. The read timeout outlasts the function's two minutes, so the CLI never retries a slow run into a second email:

```sh
aws lambda invoke --function-name gramps-web-notifier \
  --cli-read-timeout 150 --cli-binary-format raw-in-base64-out \
  --payload '{"mode":"share","date":"YYYY-MM-DD"}' /dev/stdout
```

**Sharing.** "Open to share" opens the page at the `share_url` output.

| Browser | What to do |
|---|---|
| Android, and others that share files | Share sends the photo and the text together. |
| iPhone and iPad | Share sends the photo and copies the caption, to paste under it. |
| One that cannot share files | Copy photo, paste it into the chat, then Copy text and paste that. |
| One that can neither share files nor copy images | Save the photo and send it, then Copy text. |
| Signed out | The page shows nothing of the post. Sign in, then open the emailed link again. |

**Privacy.** Only the page's shell is public, and it shows the post and photo only to a signed-in reader. The text is still inside the link, in the fragment the browser never sends to the server, so do not post the link itself. The page sends nothing to WhatsApp; the post goes where you share or paste it.

**Failures.** A failed run, and a schedule that cannot invoke the function, both reach the alert topic. Nothing is retried, so a post is never sent twice.

**Billed.** One Lambda run and one email per share day, one CloudWatch alarm per month and one standard SSM parameter.

### Asking for help

`share_post.asks` ends each post under "Can you help?" with one request. Each kind listed has a turn, and one with nothing to ask gives its turn to the next. No kind is listed by default.

| Kind | The post asks |
|---|---|
| `birthday` | For the birthday of a living person who has no day and month recorded. |
| `story` | For a story about the person in the archive photo, or another photo of them. |
| `photo` | For a photo of someone who has died and has none. |
| `wedding_date` | For the wedding date of a living married couple. |
| `invitation` | For photos, stories and corrections in general. |

A birth or marriage recorded privately is not asked about, someone with a private photo is not asked for one, and nobody without a name is asked about.

## Sleeping the site

`active = false` stops the instance and the canary alarms and keeps all data. Public IPv4, KMS keys, the Route 53 zone, ECR, EBS, and the origin certificate keep billing; the `active` input in the [module reference](#module-reference) gives the amount. Setting it back to `true` and applying wakes the site in about five minutes. The weekly share post is paused while the site is asleep.

## Release branches

CodePipeline and CodeBuild pull `build/` and `scripts/` from `repo_url` on `source_branch`, and CodePipeline can source a branch but not a tag. Pin the module to a tag and set `source_branch` to the matching `release-<major>.<minor>` branch, which moves with patch releases:

```hcl
module "gramps_web" {
  source        = "git::https://github.com/kjiwa/terraform-aws-gramps-web.git?ref=v1.25.0"
  repo_url      = "https://github.com/<you>/terraform-aws-gramps-web"
  source_branch = "release-1.25"
  # ...
}
```

A Dependabot minor or major bump of the module ref also needs `source_branch` moved to the matching release branch.

The builds run that branch's code with deploy permissions, so point `repo_url` at a repository you trust.

## Requirements

- Terraform 1.15 or later, the AWS provider 6.45 or later, and the random provider 3.9 or later. The module needs an `aws.us_east_1` provider alias for the CloudFront certificate.
- A public Route 53 hosted zone for each served domain. [terraform-aws-keel](https://github.com/kjiwa/terraform-aws-keel)'s `dns` module creates one.
- For the first deployment: Packer, to build the base AMIs, a default VPC in the region (Packer sets no subnet), and `aws`, `jq`, `curl`, `unzip`, and `sha256sum` for `build/ami/build.sh`.
- For the operator scripts under `scripts/`: the AWS CLI, `terraform`, and `jq`.
- For the AI assistant (`llm.enabled`): Anthropic model access enabled in the Bedrock console.

## Quickstart

[examples/minimal](examples/minimal) composes the module with keel's DNS, cost budget, and audit modules.

1. Fork this repository: GitHub's CodeConnections app installs only on accounts you control. In the module call, set `repo_url` to your fork and `source_branch` to the release branch matching the module ref (`release-<major>.<minor>`, see [Release branches](#release-branches)). The example takes both as variables, passed below with `-var`.

2. Build the base AMIs from a checkout of this repository. The module looks up the newest AMI tagged `Name=gramps-web-base`, so a plan fails until one exists; `ami_ids` stays unset. The build takes about ten minutes.

   ```sh
   REGION=us-east-1 build/ami/build.sh
   ```

   Use the region the site will run in; the example's `region` variable must match.

3. Create the GitHub connection.

   ```sh
   cd examples/minimal
   terraform init
   terraform apply -target=module.gramps_web.aws_codeconnections_connection.github \
     -var primary_domain=example.org -var alert_email=you@example.org \
     -var repo_url=https://github.com/<you>/terraform-aws-gramps-web -var source_branch=release-1.25
   ```

4. Approve it: in the console, open Developer Tools, Settings, Connections, update the pending `gramps-web` connection, and install the GitHub app on your fork.

5. Apply the rest.

   ```sh
   terraform apply -var primary_domain=example.org -var alert_email=you@example.org \
     -var repo_url=https://github.com/<you>/terraform-aws-gramps-web -var source_branch=release-1.25
   ```

   The first apply in a new account can fail while the Auto Scaling group launches its first instance ("Authentication Failure"); re-running the apply succeeded in testing. The status page at `/_status` is off by default: set `status = { enabled = true }` on the module (`min_role` picks who may view it) after raising the account's Lambda concurrency quota (see the `status` input).

   The apply creates the hosted zone, then waits on certificate validation. Read the name servers with `terraform output -json name_servers` and set them at your registrar while it waits; re-running an apply that timed out is safe. Confirm the SNS subscription emails.

6. Build and ship the app and the static pages. `--root` is the directory that instantiates the module.

   ```sh
   scripts/deploy.sh --root examples/minimal gramps
   scripts/deploy.sh --root examples/minimal web
   ```

## Security and limits

- CloudFront reaches the origin over HTTPS with an ACM exportable certificate for `origin.<primary_domain>`, which the instance exports at deploy time. The origin security group admits only the CloudFront origin-facing prefix list on port 443, which every CloudFront distribution shares, so CloudFront also sends a secret in `X-Origin-Verify`; see [Origin secret](#origin-secret). The app never receives it, and on-instance health checks use a loopback-only listener.
- CloudFront adds HSTS (one year, no subdomains or preload), `nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`, `X-Frame-Options: SAMEORIGIN`, a `frame-ancestors 'self'` CSP and `X-Robots-Tag: noindex` to the app, its static assets, the error pages, the privacy page and the share page. The status page and `additional_cache_behaviors` set their own. `noindex` keeps the site out of search results; there is no `robots.txt` disallow, because a crawler that may not fetch a page never sees its `noindex`.
- Instance metadata allows a hop limit of 2, so the app containers can read the instance role's credentials (S3 media, Bedrock, SSM parameters, the data volume, the EIP). This is an accepted risk of running the containers on the host's bridge network: any code that runs in the app container is trusted with the role. Narrowing it means giving the containers a role of their own (or a credential proxy) in place of the host role, and is not done here.
- SES starts in the sandbox in a new account. Invite and reset emails, the weekly share post, and mail forwarded from the privacy contact address reach only verified recipients until you request production access.
- One deployment per account: resource names are fixed, and `env` namespaces only SSM parameters and CodeDeploy.
- `prevent_destroy` on the data volume and media bucket makes `terraform destroy` stop by design; [docs/teardown.md](docs/teardown.md) lists the steps. The audit trail bucket is Object-Locked for a year by default, which blocks teardown of a trial.

## Operating

The operator scripts take the Terraform root that instantiates the module, as `--root DIR` before the subcommand or `GRAMPS_WEB_ROOT`. They read region, account, and resource names from `terraform output -json`, so the root must export the module as one object:

```hcl
output "gramps_web" {
  value = module.gramps_web
}
```

| Script | Purpose |
|---|---|
| `scripts/deploy.sh` | Build and roll out the app (`gramps`) or the error, privacy and share pages (`web`). |
| `scripts/backup.sh` | On-demand snapshot or AWS Backup recovery point, and backup status. |
| `scripts/restore.sh` | Every restore path, and the pre-lock restore drill. |
| `scripts/azmove.sh` | Move or re-key the data volume. |
| `scripts/media.sh` | Reclaim orphaned media objects and normalize media paths. |
| `scripts/clean-amis.sh` | Remove superseded base AMIs. |
| `scripts/adopt-amis.sh` | Point the launch templates at the newest base AMIs; the build runs it. |

Procedures: [cross-account backup](docs/cross-account-backup.md), [restore](docs/restore.md), [AZ move](docs/az-move.md).

## Contributing and security

See [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md). Licensed under the Apache License 2.0.

## Module reference

<!-- BEGIN_TF_DOCS -->
## Requirements

| Name | Version |
| ---- | ------- |
| terraform | >= 1.15 |
| aws | >= 6.45 |

## Resources

| Name | Type |
| ---- | ---- |
| [aws_cloudwatch_metric_alarm.bedrock_tokens](https://registry.terraform.io/providers/hashicorp/aws/latest/docs/resources/cloudwatch_metric_alarm) | resource |
| [aws_cloudwatch_metric_alarm.instance_refresh_pathological](https://registry.terraform.io/providers/hashicorp/aws/latest/docs/resources/cloudwatch_metric_alarm) | resource |
| [aws_codeconnections_connection.github](https://registry.terraform.io/providers/hashicorp/aws/latest/docs/resources/codeconnections_connection) | resource |
| [aws_s3_account_public_access_block.this](https://registry.terraform.io/providers/hashicorp/aws/latest/docs/resources/s3_account_public_access_block) | resource |
| [aws_sns_topic.bedrock_alerts](https://registry.terraform.io/providers/hashicorp/aws/latest/docs/resources/sns_topic) | resource |
| [aws_sns_topic_subscription.bedrock_alerts_email](https://registry.terraform.io/providers/hashicorp/aws/latest/docs/resources/sns_topic_subscription) | resource |
| [aws_ami.base](https://registry.terraform.io/providers/hashicorp/aws/latest/docs/data-sources/ami) | data source |
| [aws_availability_zones.available](https://registry.terraform.io/providers/hashicorp/aws/latest/docs/data-sources/availability_zones) | data source |
| [aws_caller_identity.current](https://registry.terraform.io/providers/hashicorp/aws/latest/docs/data-sources/caller_identity) | data source |
| [aws_region.current](https://registry.terraform.io/providers/hashicorp/aws/latest/docs/data-sources/region) | data source |
| [aws_route53_zone.this](https://registry.terraform.io/providers/hashicorp/aws/latest/docs/data-sources/route53_zone) | data source |

## Inputs

| Name | Description | Type | Default | Required |
| ---- | ----------- | ---- | ------- | :------: |
| alert\_email | Address that receives site DOWN/RECOVERED notices and Spot interruption alerts (string). Confirm the SNS subscription email after the first apply. | `string` | n/a | yes |
| primary\_domain | Canonical apex domain (string). Every other entry in domains, and every www. host, 301s to it. Its Route 53 hosted zone must already exist. | `string` | n/a | yes |
| repo\_url | HTTPS GitHub clone URL of the repo the builds pull build/ and scripts/ from (string). Required: your fork, since the CodeConnections app installs only on accounts you control. | `string` | n/a | yes |
| source\_branch | Branch of repo\_url the builds pull (string). CodePipeline sources a branch, never a tag, so use the release-<major>.<minor> branch matching the module ref. Builds run its build/ and scripts/ with deploy permissions. | `string` | n/a | yes |
| active | Whether the site runs (bool). False sleeps it: zero instances and no canary alarms, all data kept; public IPv4, KMS keys, the hosted zone, ECR, EBS, and the origin certificate still bill (about 10 to 16 USD per month, between the README's estimated and measured Cost columns); waking takes about five minutes. | `bool` | `true` | no |
| additional\_cache\_behaviors | Extra ordered cache behaviors on the primary distribution (list of objects) that route paths to additional\_origins. See modules/edge/variables.tf for the shape and the paths that must not be overlapped. | ```list(object({ path_pattern = string target_origin_id = string allowed_methods = optional(list(string), ["GET", "HEAD"]) cache_policy_id = optional(string, "658327ea-f89d-4fab-a63d-7e88639e58f6") origin_request_policy_id = optional(string) function_associations = optional(list(object({ event_type = string function_arn = string })), []) }))``` | `[]` | no |
| additional\_origins | Extra CloudFront origins on the primary distribution (map of origin ID to object), for serving content beside the app. See modules/edge/variables.tf for the shape. | ```map(object({ domain_name = string origin_access_control_id = optional(string) }))``` | `{}` | no |
| ami\_auto\_build | Build the base AMI weekly and when the app image for gramps.version is pushed (bool). Each build runs CodeBuild for about ten minutes plus two short builder instances and stores one AMI per architecture until superseded (cost unverified: not measured). false leaves builds to aws codebuild start-build. Ignored (no automatic builds) while ami\_ids is set. | `bool` | `true` | no |
| ami\_ids | Base AMI ID per architecture (map with keys arm64 and x86\_64), or null (the default) to seed the launch templates with the newest self-owned AMI tagged Name=gramps-web-base and let each build advance them (README, "Base AMI"). A pin is read when a launch template is created: changing it replaces the templates and starts an instance refresh, and while it is set the builds do not run on their own and nothing is adopted. Rolling back is repinning the Auto Scaling group to an older template version. The AMIs come from the build project this module creates. | `map(string)` | `null` | no |
| ami\_max\_age\_days | Age in days (number, at least 1) beyond which a running instance's AMI makes the build that adopts a newer one start an instance refresh. The refresh replaces the only instance: expect an outage of several minutes (a Spot reclaim measured a median of 180 s; a refresh also waits for the replacement's CodeDeploy hook, unmeasured). Younger instances pick the new AMI up at their next replacement. Builds run weekly, so values under 7 act at the first build past the limit. Ignored while ami\_ids is set. | `number` | `14` | no |
| api | Non-secret Gramps Web API settings (object). registration is open, unlisted (open endpoint, no sign-up link) or closed. tree\_id is required when tree is not main. Unset (null) fields keep upstream defaults. extra passes other upstream keys without the GRAMPSWEB\_ prefix and is stored in a plain SSM parameter, so never put secrets in it. | ```object({ tree = optional(string, "main") tree_id = optional(string) registration = optional(string, "open") disable_telemetry = optional(bool, false) pillow_max_image_pixels = optional(number) max_thumbnail_file_bytes = optional(number) log_level = optional(string) rate_limit_media_archive = optional(string) cors_origins = optional(string) extra = optional(map(string), {}) })``` | `{}` | no |
| az | Availability zone of the instance and data volume (string), or null for the region's first available zone. Changing it on a live deployment replaces the volume (docs/az-move.md). | `string` | `null` | no |
| backup | AWS Backup of the data volume and media bucket (object), billed per GiB-month of recovery points. mode is local, cross\_region (adds a copy in region, default us-east-2, with a second vault and key), cross\_account (copies into a vault account\_id owns under dest\_vault\_name; docs/cross-account-backup.md), or disabled. retention\_days is in days (0 for remote\_retention\_days means the same as local); schedule is a cron or rate expression in UTC. | ```object({ mode = optional(string, "local") region = optional(string, "") account_id = optional(string) retention_days = optional(number, 7) remote_retention_days = optional(number, 0) dest_vault_name = optional(string, "gramps-web-backup-replica") schedule = optional(string, "cron(0 3 * * ? *)") })``` | `{}` | no |
| cpu\_credits | T-instance CPU credit mode (string): standard caps CPU at baseline, unlimited bursts at extra cost. | `string` | `"standard"` | no |
| data\_volume\_gib | Size of the gp3 data volume in GiB (number), billed per GiB-month. Raising it is in place; lowering it is not (scripts/azmove.sh shrink). | `number` | `5` | no |
| data\_volume\_snapshot\_id | EC2 snapshot ID to create the data volume from (string), or null for an empty volume. First apply only: on a live deployment it plans a refused replace (docs/restore.md). | `string` | `null` | no |
| dmarc\_rua | mailto: URI for DMARC aggregate reports (string), or empty to omit the rua tag. | `string` | `""` | no |
| domains | Apex domains served (list of strings), or null to serve only primary\_domain. Each needs an existing public Route 53 hosted zone, such as keel's dns module creates. | `list(string)` | `null` | no |
| env | Environment name (string) that namespaces SSM parameter paths and the CodeDeploy deployment group. Fixed resource names mean one deployment per AWS account. | `string` | `"prod"` | no |
| frontend | Gramps Web browser config, window.grampsjsConfig (object). Empty strings keep the upstream default and omit the key. The map style fields are MapLibre style URLs for the light map, dark map and OpenHistoricalMap overlay. plugins\_enabled lets a tree owner install plugins, which each user then agrees to run in their browser with their own access (Gramps Web 26.12.2 and later); false turns them off and drops them from the privacy page, so set it too for an older gramps.version or a fork without plugins. A change takes effect at the next scripts/deploy.sh gramps, and on the privacy page at the next web. | ```object({ hide_dna_link = optional(bool, false) login_redirect = optional(string, "") map_base_style_light = optional(string, "") map_base_style_dark = optional(string, "") map_ohm_style = optional(string, "") plugins_enabled = optional(bool, true) })``` | `{}` | no |
| gramps | Gramps Web build (object). version is the upstream grampsweb image tag; base\_image its repository without a tag; addons are addons-source directory names baked in; web\_repo and web\_ref optionally replace the frontend with a fork build (web\_ref pins a commit); addons\_source\_repo is the addons Git URL. | ```object({ version = optional(string, "26.12.2") base_image = optional(string, "ghcr.io/gramps-project/grampsweb") addons = optional(list(string), []) addons_source_repo = optional(string, "https://github.com/gramps-project/addons-source.git") web_repo = optional(string, "") web_ref = optional(string, "") })``` | `{}` | no |
| instance\_requirements | Override of the ASG instance spec (object), or null to derive the spec (2 vCPU, 4 GiB memory floor). See modules/compute/variables.tf for the shape. | ```object({ vcpu_min = number vcpu_max = optional(number, 2) memory_mib_min = number allowed_types_arm64 = optional(list(string), []) allowed_types_x86_64 = optional(list(string), []) })``` | `null` | no |
| llm | AI chat assistant on Bedrock (object); off unless enabled, and billed per token when on. model\_id is the Bedrock model or inference-profile ID without the bedrock: prefix; region is the invocation region (empty for the module's region). max\_requests, max\_tokens and max\_context\_length bound each chat run; system\_prompt replaces the built-in agent prompt; it shares one 4,096-byte SSM parameter with the other Gramps Web settings. hourly\_token\_alarm is the token count per hour that alarms to alert\_email, 0 to disable. The privacy page describes the assistant from the next scripts/deploy.sh web after enabled changes. | ```object({ enabled = optional(bool, false) model_id = optional(string, "us.anthropic.claude-haiku-4-5-20251001-v1:0") region = optional(string, "") max_requests = optional(number, 15) max_tokens = optional(number, 200000) max_context_length = optional(number, 50000) system_prompt = optional(string, "") hourly_token_alarm = optional(number, 3000000) })``` | `{}` | no |
| media\_bucket\_name | S3 bucket name for media (string, globally unique), or empty to derive gramps-web-media-<account-id>. | `string` | `""` | no |
| monthly\_budget\_usd | Monthly budget in USD (number) that the status page cost panel compares spend against. Set the alerting budget itself in keel's finops module. | `number` | `50` | no |
| notifications | Email notices about the family tree (object); off unless enabled. share\_post sends recipients, on each of its days at hour, one email holding a post to share with the family: an archive photo, the event\_types (Birth, Marriage, Death) falling before the next share day for the families of roots (Gramps IDs, their relatives and partners), and what was added since the last one; enabled requires it. share\_post.asks (birthday, story, photo, wedding\_date, invitation) adds one request of the family to each post, rotating over the listed kinds; an ask alone sends no post. include\_deceased lists the dead too, and Death requires it. Private records are left out, and so is anyone whose death event, or reference to it, is private. timezone is an IANA name that EventBridge Scheduler checks at apply; hour and the post's dates are read in it. Create the Gramps Web user notifier with the Member role and the password held in the SSM parameter that the notifier\_password\_ssm\_path output names. Billed: one Lambda run and one email per share day, one CloudWatch alarm per month and one standard SSM parameter. The share page at /\_share/ is public and holds no data; it appears at the next scripts/deploy.sh web, and from the next scripts/deploy.sh gramps the proxy marks the notifier's requests, so the status page's activity card leaves its accepted sign-ins out of the sign-in count. | ```object({ enabled = optional(bool, false) timezone = optional(string, "UTC") hour = optional(number, 8) include_deceased = optional(bool, false) event_types = optional(list(string), ["Birth"]) share_post = optional(object({ recipients = list(string) roots = list(string) days = optional(list(string), ["SUN"]) asks = optional(list(string), []) })) })``` | `{}` | no |
| oidc | Sign-in with Google and Microsoft (object); each provider is off unless its client\_id is set. No AWS cost, and password sign-in stays on. Each set provider's client secret must be put into its SSM parameter (/gramps-web/<env>/oidc-<provider>-client-secret) before the next deploy, which fails while it holds the placeholder. An identity not linked to an existing account creates a disabled account that an owner approves. | ```object({ google = optional(object({ client_id = string })) microsoft = optional(object({ client_id = string })) })``` | `{}` | no |
| origin\_secret | Value CloudFront sends to the origin in X-Origin-Verify (string of 32 to 64 letters and digits), or null (the default) to generate one that never changes. Set it only to rotate (README, "Origin secret"). | `string` | `null` | no |
| origin\_secret\_enforce | Whether the origin proxy answers 403 to a request without a valid X-Origin-Verify (bool). false, the default, only logs the mismatch so that an upgrade can never lock the site out; set true after confirming CloudFront's header arrives (README, "Origin secret"). Takes effect at the next deploy. | `bool` | `false` | no |
| origin\_secret\_extra | Further X-Origin-Verify values the proxy accepts (list of strings), for rotation (README, "Origin secret"). Empty accepts only origin\_secret. | `list(string)` | `[]` | no |
| privacy\_contact\_email | Address printed on the public privacy page at /\_privacy/ (string), or empty to serve no page. The page states what sign-in shares and how to ask for removal, and is the privacy link a Google sign-in client needs before it can be published. It is readable signed out, so use an address meant to be public. Takes effect at the next scripts/deploy.sh web. | `string` | `""` | no |
| privacy\_contact\_forward | Whether SES receives mail for privacy\_contact\_email, forwards it to alert\_email, and sends a reply from alert\_email on to the writer as privacy\_contact\_email (bool). Applies only when that address is at primary\_domain. The forward's sender shows the one address a reply will reach. A reply is sent on for 30 days, while the received mail is kept in S3; it reaches that address alone (Cc is dropped) under the site title, without the headers that name alert\_email, and with its text unchanged. It is sent on only when SES finds that it passes DMARC for alert\_email's domain, and otherwise comes back to alert\_email as forwarded mail. Mail SES marks as spam or virus is not forwarded, an automatic reply from alert\_email is dropped, and a forward or reply that fails is reported to the alert topic. Set false when the domain already has a mail service: forwarding adds an MX record at primary\_domain and makes its receipt rule set the Region's active one. Needs a Region with SES email receiving; about 0.10 USD per 1,000 messages. | `bool` | `true` | no |
| rightsize | Scale-back to the cheapest Spot pool (object); off unless schedule is set. schedule is a systemd OnCalendar expression, optionally with a timezone suffix, and applies on the next instance replacement. min\_uptime\_hours is the churn bound between forced replacements. | ```object({ schedule = optional(string) min_uptime_hours = optional(number, 3) })``` | `{}` | no |
| site\_title | Site name shown on error pages (string), or empty to use primary\_domain. | `string` | `""` | no |
| spot | Spot capacity (object). enabled runs Spot only at a fraction of the On-Demand price, and each reclaim costs an outage plus an alert email. Measured on a prod deployment, 2026-10-21 to 2026-11-11: 10 reclaims (about 3 a week), a median outage of 4 minutes, p90 6 minutes, range 2 to 7. allocation\_strategy is price-capacity-optimized, capacity-optimized or lowest-price; rightsize needs lowest-price. | ```object({ enabled = optional(bool, false) allocation_strategy = optional(string, "price-capacity-optimized") })``` | `{}` | no |
| status | Operational status page at /\_status (object); off unless enabled. min\_role is the lowest Gramps Web role that may view it (nobody locks it). host\_metrics adds disk and memory panels and a disk alarm, billed per custom metric and alarm per month. volume\_metrics adds exact byte metrics, needs host\_metrics and a base-AMI rebuild. cost adds a Cost Explorer panel at 0.01 USD per call on a Lambda cold start. public\_reliability serves redacted uptime history at /\_status/public and cannot combine with min\_role nobody. user\_activity adds a card of each user's last activity and sign-in counts, from proxy token requests, app loads and provider sign-ins kept 365 days in CloudWatch and billed per GB stored and scanned; it needs min\_role owner or admin, takes effect at the next deploy and needs an AMI built at or after this release. The status Lambda reserves 10 concurrent executions and Lambda keeps 100 unreserved, so the account's Lambda concurrency quota must be at least 110; new accounts often start at 10, so request an increase first. | ```object({ enabled = optional(bool, false) min_role = optional(string, "owner") host_metrics = optional(bool, false) volume_metrics = optional(bool, false) cost = optional(bool, false) public_reliability = optional(bool, false) user_activity = optional(bool, false) })``` | `{}` | no |

## Outputs

| Name | Description |
| ---- | ----------- |
| account\_id | AWS account ID the module deploys into. Read by the operator scripts to refuse credentials for another account. |
| ami\_build\_project | AMI CodeBuild project name. Trigger with: aws codebuild start-build --project-name <this>. |
| asg\_name | Auto Scaling Group name. Read by scripts/azmove.sh. |
| backup\_copy\_vault\_arn | Vault each recovery point is copied to (cross\_region: this account, backup region; cross\_account: the backup account). Null when backups stay local or are disabled. Read by scripts/backup.sh and scripts/restore.sh, which also take the destination account and vault name from its ARN. |
| backup\_mode | Backup mode (var.backup.mode: local, cross\_region, cross\_account, or disabled). Read by scripts/restore.sh to refuse restore paths the mode does not support. |
| backup\_region | Region of the off-site backup copy destination; the module's own region when backups stay local or are disabled. Read by scripts/restore.sh. |
| backup\_vault\_name | Local AWS Backup vault the daily plan writes to; null when backup.mode = disabled. Read by scripts/backup.sh and scripts/restore.sh. |
| codeconnections\_arn | Shared GitHub CodeConnections ARN. Approve once (PENDING -> AVAILABLE) before the first build or pipeline run. |
| ebs\_kms\_key\_arn | CMK ARN encrypting the data volume; null unless backup.mode = cross\_account (the only mode that needs one). Read by scripts/azmove.sh rekey. |
| ebs\_volume\_arn | EBS data volume ARN. Read by scripts/backup.sh run and scripts/restore.sh drill, which pass it to `aws backup start-backup-job --resource-arn`. |
| ebs\_volume\_id | EBS data volume ID. Read by scripts/azmove.sh, scripts/backup.sh snapshot, and scripts/restore.sh. |
| ecr\_repository\_url | ECR repository the app image is pushed to and pulled from. |
| eip\_public\_ip | EIP public IP. The CloudFront origin address. |
| env | Environment name (var.env). Read by the operator scripts, which namespace SSM parameter paths with it. |
| gramps\_pipeline\_name | App CodePipeline name. Run by scripts/deploy.sh gramps, which names it as a constant. |
| media\_bucket\_arn | S3 media bucket ARN. Read by scripts/backup.sh run and scripts/restore.sh drill, which pass it to `aws backup start-backup-job --resource-arn`. |
| media\_bucket\_name | S3 media bucket name. Read by scripts/media.sh and scripts/restore.sh drill. |
| notifier\_password\_ssm\_path | SSM SecureString parameter holding the password to give the Gramps Web user notifier (var.notifications), or null when notifications are off. |
| oidc\_callback\_urls | Redirect URI to register with each sign-in provider (var.oidc), listed for every provider because a client is made before its ID exists. |
| primary\_distribution\_arn | CloudFront distribution ARN for the primary site. Scope an additional\_origins S3 bucket policy to it. |
| primary\_distribution\_id | CloudFront distribution ID for the primary site (manual invalidations). |
| primary\_domain | Primary domain the site is served from (var.primary\_domain). Read by scripts/media.sh to reach the app API. |
| privacy\_url | URL of the public privacy page (var.privacy\_contact\_email), or null when it is off. The privacy policy link to enter for a sign-in provider's client. |
| region | Region the module deploys into. Read by the operator scripts for every AWS call. |
| share\_url | URL of the weekly post's share page (var.notifications.share\_post), or null when it is off. |
| status\_url | Authenticated operational status page URL (https://<primary\_domain>/\_status). Requires signing in to Gramps Web at a role >= status.min\_role. Null when status.enabled is false. |
<!-- END_TF_DOCS -->
