output "cluster_id" {
  description = "EKS cluster ID"
  value       = aws_eks_cluster.aegis_cluster.id
}

output "cluster_endpoint" {
  description = "Endpoint for EKS cluster"
  value       = aws_eks_cluster.aegis_cluster.endpoint
}

output "cluster_name" {
  description = "EKS cluster name"
  value       = aws_eks_cluster.aegis_cluster.name
}

output "cluster_security_group_id" {
  description = "Security group ID attached to the EKS cluster"
  value       = aws_eks_cluster.aegis_cluster.vpc_config[0].cluster_security_group_id
}

output "region" {
  description = "AWS region"
  value       = var.region
}

output "node_group_id" {
  description = "EKS node group ID"
  value       = aws_eks_node_group.aegis_nodes.id
}