# Cloud version of the lab: the same Ansible tiers run on EC2 Ubuntu 24.04 hosts in two regions.
# Region A serves; region B is a warm standby. Route 53 health checks fail the public name over to B.
terraform {
  required_version = ">= 1.9"
  required_providers {
    aws = { source = "hashicorp/aws", version = "~> 6.0" }
  }
}

variable "domain" { description = "Hosted zone name, e.g. example.com" }
variable "app_host" { default = "app" }
variable "admin_cidr" { description = "VPN or bastion CIDR allowed to reach SSH and dashboards" }
variable "ssh_public_key" {}

provider "aws" {
  alias  = "a"
  region = "eu-west-1"
}
provider "aws" {
  alias  = "b"
  region = "eu-central-1"
}

module "region_a" {
  source         = "./region"
  providers      = { aws = aws.a }
  name           = "fleet-a"
  cidr           = "10.10.0.0/16"
  peer_cidr      = "10.20.0.0/16"
  admin_cidr     = var.admin_cidr
  ssh_public_key = var.ssh_public_key
  hosts = {
    gw   = { type = "t3.small", public = true }
    app1 = { type = "t3.medium", public = false }
    app2 = { type = "t3.medium", public = false }
    app3 = { type = "t3.medium", public = false } # autoscaler spare, stopped when idle
    db   = { type = "r6i.large", public = false }
    ops  = { type = "t3.medium", public = false }
  }
}

module "region_b" {
  source         = "./region"
  providers      = { aws = aws.b }
  name           = "fleet-b"
  cidr           = "10.20.0.0/16"
  peer_cidr      = "10.10.0.0/16"
  admin_cidr     = var.admin_cidr
  ssh_public_key = var.ssh_public_key
  hosts = {
    gw   = { type = "t3.small", public = true }
    app1 = { type = "t3.medium", public = false }
    db   = { type = "r6i.large", public = false }
  }
}

# Cross-region link for replication and Ansible (the lab's backbone network).
resource "aws_vpc_peering_connection" "ab" {
  provider    = aws.a
  vpc_id      = module.region_a.vpc_id
  peer_vpc_id = module.region_b.vpc_id
  peer_region = "eu-central-1"
}
resource "aws_vpc_peering_connection_accepter" "ab" {
  provider                  = aws.b
  vpc_peering_connection_id = aws_vpc_peering_connection.ab.id
  auto_accept               = true
}
resource "aws_route" "a_to_b" {
  provider                  = aws.a
  route_table_id            = module.region_a.route_table_id
  destination_cidr_block    = "10.20.0.0/16"
  vpc_peering_connection_id = aws_vpc_peering_connection.ab.id
}
resource "aws_route" "b_to_a" {
  provider                  = aws.b
  route_table_id            = module.region_b.route_table_id
  destination_cidr_block    = "10.10.0.0/16"
  vpc_peering_connection_id = aws_vpc_peering_connection.ab.id
}

# Backups: versioned, encrypted, object-locked bucket in region B (a separate failure domain from the primary).
resource "aws_s3_bucket" "backups" {
  provider            = aws.b
  bucket_prefix       = "fleet-backups-"
  object_lock_enabled = true
}
resource "aws_s3_bucket_versioning" "backups" {
  provider = aws.b
  bucket   = aws_s3_bucket.backups.id
  versioning_configuration { status = "Enabled" }
}
resource "aws_s3_bucket_object_lock_configuration" "backups" {
  provider = aws.b
  bucket   = aws_s3_bucket.backups.id
  rule {
    default_retention {
      mode = "GOVERNANCE"
      days = 30
    }
  }
}
resource "aws_s3_bucket_server_side_encryption_configuration" "backups" {
  provider = aws.b
  bucket   = aws_s3_bucket.backups.id
  rule {
    apply_server_side_encryption_by_default { sse_algorithm = "aws:kms" }
  }
}
resource "aws_s3_bucket_public_access_block" "backups" {
  provider                = aws.b
  bucket                  = aws_s3_bucket.backups.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

# Global entry: health-checked failover records (the lab's edge Traefik).
data "aws_route53_zone" "zone" {
  provider = aws.a
  name     = var.domain
}
resource "aws_route53_health_check" "region" {
  provider          = aws.a
  for_each          = { a = module.region_a.gateway_public_ip, b = module.region_b.gateway_public_ip }
  ip_address        = each.value
  port              = 80
  type              = "HTTP"
  resource_path     = "/healthcheck"
  failure_threshold = 2
  request_interval  = 10
}
resource "aws_route53_record" "app" {
  provider        = aws.a
  for_each        = { PRIMARY = "a", SECONDARY = "b" }
  zone_id         = data.aws_route53_zone.zone.zone_id
  name            = "${var.app_host}.${var.domain}"
  type            = "A"
  ttl             = 30
  set_identifier  = each.value
  health_check_id = aws_route53_health_check.region[each.value].id
  records         = [each.value == "a" ? module.region_a.gateway_public_ip : module.region_b.gateway_public_ip]
  failover_routing_policy { type = each.key }
}

output "inventory_hint" {
  value = { a = module.region_a.private_ips, b = module.region_b.private_ips }
}
