# One region: VPC, public subnet for the gateway, private subnet for the rest, Ubuntu 24.04 hosts.
terraform {
  required_providers {
    aws = { source = "hashicorp/aws" }
  }
}

variable "name" {}
variable "cidr" {}
variable "peer_cidr" {}
variable "admin_cidr" {}
variable "ssh_public_key" {}
variable "hosts" { type = map(object({ type = string, public = bool })) }

data "aws_availability_zones" "az" { state = "available" }
data "aws_ami" "ubuntu" {
  most_recent = true
  owners      = ["099720109477"] # Canonical
  filter {
    name   = "name"
    values = ["ubuntu/images/hvm-ssd-gp3/ubuntu-noble-24.04-amd64-server-*"]
  }
}

resource "aws_vpc" "v" {
  cidr_block           = var.cidr
  enable_dns_hostnames = true
  tags                 = { Name = var.name }
}
resource "aws_internet_gateway" "igw" { vpc_id = aws_vpc.v.id }
resource "aws_subnet" "public" {
  vpc_id            = aws_vpc.v.id
  cidr_block        = cidrsubnet(var.cidr, 8, 0)
  availability_zone = data.aws_availability_zones.az.names[0]
}
resource "aws_subnet" "private" {
  vpc_id            = aws_vpc.v.id
  cidr_block        = cidrsubnet(var.cidr, 8, 1)
  availability_zone = data.aws_availability_zones.az.names[0]
}
resource "aws_eip" "nat" { domain = "vpc" }
resource "aws_nat_gateway" "nat" {
  allocation_id = aws_eip.nat.id
  subnet_id     = aws_subnet.public.id
}
resource "aws_route_table" "public" {
  vpc_id = aws_vpc.v.id
  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.igw.id
  }
}
resource "aws_route_table" "private" {
  vpc_id = aws_vpc.v.id
  route {
    cidr_block     = "0.0.0.0/0"
    nat_gateway_id = aws_nat_gateway.nat.id
  }
}
resource "aws_route_table_association" "public" {
  subnet_id      = aws_subnet.public.id
  route_table_id = aws_route_table.public.id
}
resource "aws_route_table_association" "private" {
  subnet_id      = aws_subnet.private.id
  route_table_id = aws_route_table.private.id
}

resource "aws_security_group" "fleet" {
  name   = "${var.name}-fleet"
  vpc_id = aws_vpc.v.id
  ingress {
    description = "inside the fleet (both regions)"
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = [var.cidr, var.peer_cidr]
  }
  ingress {
    description = "SSH only from the VPN or bastion"
    from_port   = 22
    to_port     = 22
    protocol    = "tcp"
    cidr_blocks = [var.admin_cidr]
  }
  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}
resource "aws_security_group" "web" {
  name   = "${var.name}-web"
  vpc_id = aws_vpc.v.id
  ingress {
    description = "public HTTP to the gateway (TLS terminates here in production)"
    from_port   = 80
    to_port     = 80
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

resource "aws_key_pair" "ops" {
  key_name   = "${var.name}-ops"
  public_key = var.ssh_public_key
}

resource "aws_instance" "host" {
  for_each                    = var.hosts
  ami                         = data.aws_ami.ubuntu.id
  instance_type               = each.value.type
  subnet_id                   = each.value.public ? aws_subnet.public.id : aws_subnet.private.id
  associate_public_ip_address = each.value.public
  vpc_security_group_ids      = each.value.public ? [aws_security_group.fleet.id, aws_security_group.web.id] : [aws_security_group.fleet.id]
  key_name                    = aws_key_pair.ops.key_name
  metadata_options { http_tokens = "required" }
  root_block_device {
    volume_size = each.key == "db" ? 100 : 20
    volume_type = "gp3"
    encrypted   = true
  }
  tags = { Name = "${var.name}-${each.key}", role = each.key }
}

output "vpc_id" { value = aws_vpc.v.id }
output "route_table_id" { value = aws_route_table.private.id }
output "gateway_public_ip" { value = aws_instance.host["gw"].public_ip }
output "private_ips" { value = { for k, h in aws_instance.host : k => h.private_ip } }
