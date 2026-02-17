#!/usr/bin/env python3
# ============================================
# Aegis-AIOps Remediation Agent
# Main monitoring and healing loop
# ============================================

import time
import yaml
import logging
import sys
import os
import subprocess
import json
from datetime import datetime
from k8s_client import K8sClient
from remediation_strategies import RemediationEngine

# ============================================
# LOGGING SETUP
# ============================================
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[logging.StreamHandler(sys.stdout)]
)
logger = logging.getLogger(__name__)


class AegisAgent:
    def __init__(self, config_path="config.yaml"):
        logger.info("Initializing Aegis-AIOps Agent...")

        # Load configuration
        with open(config_path, "r") as f:
            self.config = yaml.safe_load(f)

        # Initialize components
        self.k8s_client  = K8sClient()
        self.engine      = RemediationEngine(self.config)
        self.interval    = self.config["monitoring"]["interval_seconds"]
        self.namespace   = self.config["monitoring"]["namespace"]
        self.iteration   = 0

        logger.info(f" Agent initialized")
        logger.info(f"   Monitoring namespace : {self.namespace}")
        logger.info(f"   Check interval       : {self.interval}s")

    # ============================================
    # CLUSTER STATE ANALYSIS
    # ============================================

    def detect_issues_from_pods(self):
        """
        Directly scan pod states for known problems.
        This works even without K8sGPT.
        """
        pods   = self.k8s_client.get_all_pods(self.namespace)
        issues = []

        for pod in pods:
            for container in pod["containers"]:

                # ---- CrashLoopBackOff ----
                if container.get("reason") == "CrashLoopBackOff":
                    issues.append({
                        "resource": pod["name"],
                        "problem":  "CrashLoopBackOff",
                        "detail":   f"Container {container['name']} is in CrashLoopBackOff. "
                                    f"Restart count: {container['restart_count']}"
                    })

                # ---- OOMKilled ----
                elif container.get("reason") == "OOMKilled":
                    issues.append({
                        "resource": pod["name"],
                        "problem":  "OOMKilled",
                        "detail":   f"Container {container['name']} was OOMKilled. "
                                    f"Memory limit too low."
                    })

                # ---- ImagePullBackOff ----
                elif container.get("reason") in ["ImagePullBackOff", "ErrImagePull"]:
                    issues.append({
                        "resource": pod["name"],
                        "problem":  "ImagePullBackOff",
                        "detail":   f"Cannot pull image for container {container['name']}"
                    })

                # ---- High Restart Count ----
                elif container.get("restart_count", 0) > 5:
                    issues.append({
                        "resource": pod["name"],
                        "problem":  "CrashLoopBackOff",
                        "detail":   f"High restart count: {container['restart_count']}"
                    })

            # ---- Pod stuck in Pending ----
            if pod["phase"] == "Pending":
                issues.append({
                    "resource": pod["name"],
                    "problem":  "Pending",
                    "detail":   "Pod is stuck in Pending state"
                })

        return issues

    def get_k8sgpt_issues(self):
        """
        Get AI-analyzed issues from K8sGPT custom resources.
        K8sGPT runs in the cluster and stores results as CRDs.
        """
        issues = []

        try:
            results = self.k8s_client.get_k8sgpt_results(
                namespace=self.config["monitoring"]["agent_namespace"]
            )

            for result in results:
                spec = result.get("spec", {})
                issues.append({
                    "resource": result.get("metadata", {}).get("name", "Unknown"),
                    "problem":  spec.get("error", "Unknown"),
                    "detail":   spec.get("details", ""),
                    "solution": spec.get("solution", ""),
                    "source":   "k8sgpt"
                })

        except Exception as e:
            logger.debug(f"K8sGPT results not available: {e}")

        return issues

    # ============================================
    # MONITORING LOOP
    # ============================================

    def print_cluster_status(self, pods):
        """Print current cluster status"""
        total     = len(pods)
        running   = sum(1 for p in pods if p["phase"] == "Running")
        pending   = sum(1 for p in pods if p["phase"] == "Pending")
        failing   = total - running - pending

        logger.info(f"\n Cluster Status:")
        logger.info(f"   Total pods  : {total}")
        logger.info(f"   Running  : {running}")
        logger.info(f"   Pending  : {pending}")
        logger.info(f"   Failing  : {failing}")

    def run(self):
        """Main monitoring loop - runs forever"""
        logger.info("\n" + "🛡️ " * 20)
        logger.info("   AEGIS-AIOPS AGENT STARTED")
        logger.info("🛡️ " * 20 + "\n")

        while True:
            self.iteration += 1
            timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

            logger.info(f"\n{'='*60}")
            logger.info(f"  Iteration #{self.iteration} | {timestamp}")
            logger.info(f"{'='*60}")

            # ---- Step 1: Get cluster status ----
            pods = self.k8s_client.get_all_pods(self.namespace)
            self.print_cluster_status(pods)

            # ---- Step 2: Detect issues ----
            # Combine direct pod scanning + K8sGPT AI analysis
            direct_issues  = self.detect_issues_from_pods()
            k8sgpt_issues  = self.get_k8sgpt_issues()

            # Merge and deduplicate issues
            all_issues = direct_issues + [
                i for i in k8sgpt_issues
                if i["resource"] not in [d["resource"] for d in direct_issues]
            ]

            if all_issues:
                logger.warning(f"\nFound {len(all_issues)} issue(s):")
                for issue in all_issues:
                    logger.warning(f"   - {issue['resource']}: {issue['problem']}")
            else:
                logger.info("All pods healthy!")

            # ---- Step 3: Remediate ----
            self.engine.process_issues(all_issues)

            # ---- Step 4: Print summary every 5 iterations ----
            if self.iteration % 5 == 0:
                self.engine.print_summary()

            # ---- Step 5: Wait before next check ----
            logger.info(f"\nNext check in {self.interval} seconds...")
            time.sleep(self.interval)


# ============================================
# ENTRY POINT
# ============================================
if __name__ == "__main__":
    agent = AegisAgent(config_path="config.yaml")
    agent.run()