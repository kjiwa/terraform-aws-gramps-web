variable "env" {
  description = "Environment name. Disambiguates the password's SSM parameter path."
  type        = string
}

variable "site_url" {
  description = "The app's URL, https://<primary_domain>, where the function signs in and which the post links."
  type        = string
}

variable "site_title" {
  description = "Site name: the post email's sender name."
  type        = string
}

variable "from_address" {
  description = "Address the post email is sent from, at the SES identity."
  type        = string
}

variable "ses_identity_arn" {
  description = "ARN of the SES identity the post email is sent from."
  type        = string
}

variable "alert_topic_arn" {
  description = "SNS topic told of a failed run and of a schedule that cannot invoke the function."
  type        = string
}

variable "active" {
  description = "Whether the site is awake; a sleeping site cannot be read, so its schedule is paused."
  type        = bool
}

variable "timezone" {
  description = "IANA timezone the hour and the post's dates are read in."
  type        = string
}

variable "hour" {
  description = "Hour of the day, 0 to 23, the post is sent."
  type        = number
}

variable "include_deceased" {
  description = "Whether the post lists the dead beside the living."
  type        = bool
}

variable "event_types" {
  description = "Events the post lists: Birth, Marriage, Death."
  type        = list(string)
}

variable "share_post" {
  description = "The weekly share post: who is sent it, the Gramps IDs whose families it covers, its days, and the requests it rotates through; null schedules nothing."
  type = object({
    recipients = list(string)
    roots      = list(string)
    days       = list(string)
    asks       = list(string)
  })
  default = null
}
