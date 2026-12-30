# The privacy page (build/web/src/privacy), served from the error-pages bucket
# by the /_privacy* behavior in cloudfront_primary.tf. OAC fronts the S3 REST
# endpoint, which does not resolve a directory URL to its index.html.
resource "aws_cloudfront_function" "privacy_index" {
  count = var.privacy_page ? 1 : 0

  name    = "gramps-web-privacy-index-rewrite"
  runtime = "cloudfront-js-2.0"
  comment = "Serve _privacy/index.html for /_privacy and /_privacy/"
  publish = true
  code    = file("${path.module}/functions/index_rewrite.js")
}

# The weekly post's share page (build/web/src/share), served the same way by the
# /_share* behavior.
resource "aws_cloudfront_function" "share_index" {
  count = var.share_page ? 1 : 0

  name    = "gramps-web-share-index-rewrite"
  runtime = "cloudfront-js-2.0"
  comment = "Serve _share/index.html for /_share and /_share/"
  publish = true
  code    = file("${path.module}/functions/index_rewrite.js")
}
