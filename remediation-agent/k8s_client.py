# ============================================
# Kubernetes API Client
# Handles all interactions with the cluster
# ============================================

from kubernetes import client, config
from kubernetes.client.rest import ApiException
import logging
import os

logger = logging.getLogger(__name__)


class K8sClient:
    def __init__(self):
        """
        Initialize Kubernetes client.
        Tries in-cluster config first (when running inside K8s),
        falls back to local kubeconfig (when running locally).
        """
        try:
            # Running inside Kubernetes cluster
            config.load_incluster_config()
            logger.info("✅ Loaded in-cluster Kubernetes config")
        except config.ConfigException:
            # Running locally
            config.load_kube_config()
            logger.info("✅ Loaded local kubeconfig")

        # API clients for different resource types
        self.core_v1    = client.CoreV1Api()      # Pods, Services, Namespaces
        self.apps_v1    = client.AppsV1Api()       # Deployments, ReplicaSets
        self.custom_api = client.CustomObjectsApi() # K8sGPT results

    # ============================================
    # POD OPERATIONS
    # ============================================

    def get_all_pods(self, namespace="default"):
        """Get all pods and their status in a namespace"""
        try:
            pods = self.core_v1.list_namespaced_pod(namespace)
            result = []

            for pod in pods.items:
                pod_info = {
                    "name":      pod.metadata.name,
                    "namespace": pod.metadata.namespace,
                    "phase":     pod.status.phase,
                    "containers": []
                }

                # Get container statuses
                if pod.status.container_statuses:
                    for cs in pod.status.container_statuses:
                        container = {
                            "name":          cs.name,
                            "ready":         cs.ready,
                            "restart_count": cs.restart_count,
                            "state":         "running"
                        }

                        # Check waiting state (CrashLoopBackOff, ImagePullBackOff etc)
                        if cs.state.waiting:
                            container["state"]  = "waiting"
                            container["reason"] = cs.state.waiting.reason or "Unknown"

                        # Check terminated state (OOMKilled etc)
                        elif cs.state.terminated:
                            container["state"]  = "terminated"
                            container["reason"] = cs.state.terminated.reason or "Unknown"

                        pod_info["containers"].append(container)

                result.append(pod_info)

            return result

        except ApiException as e:
            logger.error(f"Error getting pods: {e}")
            return []

    def restart_pod(self, pod_name, namespace="default"):
        """
        Restart a pod by deleting it.
        Kubernetes will automatically create a new one.
        """
        try:
            self.core_v1.delete_namespaced_pod(
                name=pod_name,
                namespace=namespace,
                body=client.V1DeleteOptions(grace_period_seconds=0)
            )
            logger.info(f"🔄 Restarted pod: {pod_name}")
            return True

        except ApiException as e:
            logger.error(f"Failed to restart pod {pod_name}: {e}")
            return False

    # ============================================
    # DEPLOYMENT OPERATIONS
    # ============================================

    def get_deployment_for_pod(self, pod_name, namespace="default"):
        """
        Find which deployment owns a pod.
        Pod name format: deployment-name-randomhash-randomhash
        """
        try:
            deployments = self.apps_v1.list_namespaced_deployment(namespace)

            for deployment in deployments.items:
                # Check if pod name starts with deployment name
                if pod_name.startswith(deployment.metadata.name):
                    return deployment.metadata.name

            return None

        except ApiException as e:
            logger.error(f"Error finding deployment for pod {pod_name}: {e}")
            return None

    def scale_deployment(self, deployment_name, replicas, namespace="default"):
        """Scale a deployment to specified number of replicas"""
        try:
            # Get current deployment
            deployment = self.apps_v1.read_namespaced_deployment(
                deployment_name,
                namespace
            )

            # Update replica count
            deployment.spec.replicas = replicas

            # Apply the change
            self.apps_v1.patch_namespaced_deployment(
                name=deployment_name,
                namespace=namespace,
                body=deployment
            )
            logger.info(f"📈 Scaled {deployment_name} to {replicas} replicas")
            return True

        except ApiException as e:
            logger.error(f"Failed to scale deployment {deployment_name}: {e}")
            return False

    def increase_memory_limit(self, deployment_name,
                               new_limit, new_request, namespace="default"):
        """Increase memory limits on a deployment"""
        try:
            deployment = self.apps_v1.read_namespaced_deployment(
                deployment_name,
                namespace
            )

            # Update memory for all containers
            for container in deployment.spec.template.spec.containers:
                if container.resources is None:
                    container.resources = client.V1ResourceRequirements()

                container.resources.limits   = container.resources.limits or {}
                container.resources.requests = container.resources.requests or {}

                container.resources.limits["memory"]   = new_limit
                container.resources.requests["memory"] = new_request

                logger.info(
                    f"💾 Updated {container.name}: "
                    f"limit={new_limit}, request={new_request}"
                )

            self.apps_v1.patch_namespaced_deployment(
                name=deployment_name,
                namespace=namespace,
                body=deployment
            )
            logger.info(f"✅ Memory updated for {deployment_name}")
            return True

        except ApiException as e:
            logger.error(f"Failed to update memory for {deployment_name}: {e}")
            return False

    def rollback_deployment(self, deployment_name, namespace="default"):
        """
        Rollback deployment to previous image version.
        This sets image to 'previous' stable tag.
        """
        try:
            deployment = self.apps_v1.read_namespaced_deployment(
                deployment_name,
                namespace
            )

            # Add annotation to trigger rollback
            if not deployment.metadata.annotations:
                deployment.metadata.annotations = {}

            deployment.metadata.annotations[
                "kubectl.kubernetes.io/last-applied-configuration"
            ] = ""

            # Reset image to stable version
            for container in deployment.spec.template.spec.containers:
                if ":" in container.image:
                    image_base = container.image.rsplit(":", 1)[0]
                    container.image = f"{image_base}:stable"
                    logger.info(f"🔙 Rolling back {container.name} to :stable tag")

            self.apps_v1.patch_namespaced_deployment(
                name=deployment_name,
                namespace=namespace,
                body=deployment
            )
            return True

        except ApiException as e:
            logger.error(f"Failed to rollback deployment {deployment_name}: {e}")
            return False

    def get_k8sgpt_results(self, namespace="aegis-system"):
        """
        Fetch K8sGPT analysis results from the cluster.
        K8sGPT stores results as Kubernetes custom resources.
        """
        try:
            results = self.custom_api.list_namespaced_custom_object(
                group="core.k8sgpt.ai",
                version="v1alpha1",
                namespace=namespace,
                plural="results"
            )
            return results.get("items", [])

        except ApiException as e:
            # K8sGPT might not have results yet
            if e.status == 404:
                logger.debug("No K8sGPT results found yet")
                return []
            logger.error(f"Error fetching K8sGPT results: {e}")
            return []