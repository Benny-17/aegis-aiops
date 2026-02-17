# ============================================
# VPC Configuration
# ============================================
resource "aws_vpc" "aegis_vpc" {
  cidr_block           = "10.0.0.0/16"
  enable_dns_hostnames = true
  enable_dns_support   = true

  tags = {
    Name                                        = "aegis-aiops-vpc"
    "kubernetes.io/cluster/${var.cluster_name}" = "shared"
  }
}

# ============================================
# Internet Gateway
# ============================================
resource "aws_internet_gateway" "aegis_igw" {
  vpc_id = aws_vpc.aegis_vpc.id

  tags = {
    Name = "aegis-aiops-igw"
  }
}

# ============================================
# Public Subnets (2)
# ============================================
resource "aws_subnet" "public_subnet_1" {
  vpc_id                  = aws_vpc.aegis_vpc.id
  cidr_block              = "10.0.1.0/24"
  availability_zone       = data.aws_availability_zones.available.names[0]
  map_public_ip_on_launch = true

  tags = {
    Name                                        = "aegis-public-subnet-1"
    "kubernetes.io/cluster/${var.cluster_name}" = "shared"
    "kubernetes.io/role/elb"                    = "1"  # For Load Balancers
  }
}

resource "aws_subnet" "public_subnet_2" {
  vpc_id                  = aws_vpc.aegis_vpc.id
  cidr_block              = "10.0.2.0/24"
  availability_zone       = data.aws_availability_zones.available.names[1]
  map_public_ip_on_launch = true

  tags = {
    Name                                        = "aegis-public-subnet-2"
    "kubernetes.io/cluster/${var.cluster_name}" = "shared"
    "kubernetes.io/role/elb"                    = "1"
  }
}

# ============================================
# Private Subnets (2)
# ============================================
resource "aws_subnet" "private_subnet_1" {
  vpc_id            = aws_vpc.aegis_vpc.id
  cidr_block        = "10.0.10.0/24"
  availability_zone = data.aws_availability_zones.available.names[0]

  tags = {
    Name                                        = "aegis-private-subnet-1"
    "kubernetes.io/cluster/${var.cluster_name}" = "shared"
    "kubernetes.io/role/internal-elb"           = "1"  # For internal LBs
  }
}

resource "aws_subnet" "private_subnet_2" {
  vpc_id            = aws_vpc.aegis_vpc.id
  cidr_block        = "10.0.11.0/24"
  availability_zone = data.aws_availability_zones.available.names[1]

  tags = {
    Name                                        = "aegis-private-subnet-2"
    "kubernetes.io/cluster/${var.cluster_name}" = "shared"
    "kubernetes.io/role/internal-elb"           = "1"
  }
}

# ============================================
# Elastic IP for NAT Gateway
# ============================================
resource "aws_eip" "nat_eip" {
  domain = "vpc"

  tags = {
    Name = "aegis-nat-eip"
  }

  depends_on = [aws_internet_gateway.aegis_igw]
}

# ============================================
# NAT Gateway (in Public Subnet 1)
# ============================================
resource "aws_nat_gateway" "aegis_nat" {
  allocation_id = aws_eip.nat_eip.id
  subnet_id     = aws_subnet.public_subnet_1.id

  tags = {
    Name = "aegis-nat-gateway"
  }

  depends_on = [aws_internet_gateway.aegis_igw]
}

# ============================================
# Public Route Table
# ============================================
resource "aws_route_table" "public_rt" {
  vpc_id = aws_vpc.aegis_vpc.id

  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.aegis_igw.id
  }

  tags = {
    Name = "aegis-public-rt"
  }
}

# Associate Public Subnets with Public Route Table
resource "aws_route_table_association" "public_subnet_1_association" {
  subnet_id      = aws_subnet.public_subnet_1.id
  route_table_id = aws_route_table.public_rt.id
}

resource "aws_route_table_association" "public_subnet_2_association" {
  subnet_id      = aws_subnet.public_subnet_2.id
  route_table_id = aws_route_table.public_rt.id
}

# ============================================
# Private Route Table
# ============================================
resource "aws_route_table" "private_rt" {
  vpc_id = aws_vpc.aegis_vpc.id

  route {
    cidr_block     = "0.0.0.0/0"
    nat_gateway_id = aws_nat_gateway.aegis_nat.id
  }

  tags = {
    Name = "aegis-private-rt"
  }
}

# Associate Private Subnets with Private Route Table
resource "aws_route_table_association" "private_subnet_1_association" {
  subnet_id      = aws_subnet.private_subnet_1.id
  route_table_id = aws_route_table.private_rt.id
}

resource "aws_route_table_association" "private_subnet_2_association" {
  subnet_id      = aws_subnet.private_subnet_2.id
  route_table_id = aws_route_table.private_rt.id
}

# ============================================
# Data Source for Availability Zones
# ============================================
data "aws_availability_zones" "available" {
  state = "available"
}

