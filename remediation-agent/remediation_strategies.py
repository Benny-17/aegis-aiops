# ============================================
# Remediation Strategies
# Decides WHAT to do when a problem is found
# ============================================

import logging
import requests
from datetime import datetime
from k8s_client import K8sClient

logger = logging.getLogger(__name__)


class RemediationEngine:
    def __init__(self, config):
        self.config        = config
        self.k8s           = K8sClient()

        # Track fix attempts per pod to avoid infinite loops
        # Format: { "pod-name": { "count": 2, "last_attempt": "2026-02-17..." } }
        self.attempt_tracker = {}

        # History of all fixes performed
        self.history = []

        self.max_attempts = config["remediation"]["max_attempts_per_pod"]
        self.cooldown      = config["remediation"]["cooldown_seconds"]

    # ============================================
    # MAIN ENTRY POINT
    # ============================================

    def process_issues(self, issues):
        """
        Takes a list of detected issues and
        runs the appropriate fix for each one.
        """
        if not issues:
            logger.info("No issues to remediate")
            return

        for issue in issues:
            logger.info(f"\n{'='*50}")
            logger.info(f"Processing issue: {issue['problem']}")
            logger.info(f"   Resource: {issue['resource']}")
            logger.info(f"{'='*50}")

            # Check if we've already tried fixing this too many times
            if self._is_cooldown_active(issue["resource"]):
                logger.warning(
                    f"Cooldown active for {issue['resource']}. "
                    f"Skipping to avoid fix loop."
                )
                continue

            # Find the right strategy for this problem
            strategy = self._find_strategy(issue["problem"])

            if strategy:
                logger.info(f"Using strategy: {strategy['name']}")
                self._execute_strategy(strategy, issue)
            else:
                logger.warning(
                    f"No strategy found for: {issue['problem']}"
                )

    # ============================================
    # STRATEGY MATCHING
    # ============================================

    def _find_strategy(self, problem_description):
        """
        Matches a problem to a strategy from config.yaml.
        Example: "CrashLoopBackOff" → fix_crashloop strategy
        """
        strategies = self.config["remediation"]["strategies"]

        for strategy in strategies:
            if strategy["condition"].lower() in problem_description.lower():
                return strategy

        return None

    # ============================================
    # STRATEGY EXECUTION
    # ============================================

    def _execute_strategy(self, strategy, issue):
        """Run all actions defined in the strategy"""
        namespace = self.config["monitoring"]["namespace"]
        resource  = issue["resource"]

        # Find the deployment that owns this pod
        deployment_name = self.k8s.get_deployment_for_pod(resource, namespace)

        for action in strategy["actions"]:
            action_type = action["type"]
            success     = False

            logger.info(f"Executing action: {action_type}")

            try:
                # ----------------------------------------
                # ACTION: Restart Pod
                # ----------------------------------------
                if action_type == "restart_pod":
                    success = self.k8s.restart_pod(resource, namespace)

                # ----------------------------------------
                # ACTION: Increase Memory
                # ----------------------------------------
                elif action_type == "increase_memory":
                    if deployment_name:
                        success = self.k8s.increase_memory_limit(
                            deployment_name=deployment_name,
                            new_limit=action.get("new_limit", "512Mi"),
                            new_request=action.get("new_request", "256Mi"),
                            namespace=namespace
                        )
                    else:
                        logger.error(
                            f"Cannot find deployment for pod {resource}"
                        )

                # ----------------------------------------
                # ACTION: Scale Deployment
                # ----------------------------------------
                elif action_type == "scale_deployment":
                    if deployment_name:
                        success = self.k8s.scale_deployment(
                            deployment_name=deployment_name,
                            replicas=action.get("replicas", 3),
                            namespace=namespace
                        )

                # ----------------------------------------
                # ACTION: Rollback Deployment
                # ----------------------------------------
                elif action_type == "rollback_deployment":
                    if deployment_name:
                        success = self.k8s.rollback_deployment(
                            deployment_name,
                            namespace
                        )

                # ----------------------------------------
                # ACTION: Notify Slack
                # ----------------------------------------
                elif action_type == "notify_slack":
                    success = self._send_slack_notification(issue, strategy)

            except Exception as e:
                logger.error(f"Action {action_type} failed with error: {e}")
                success = False

            # Record what happened
            self._record_history(issue, strategy, action_type, success)

            # Update attempt counter
            self._update_attempt_tracker(resource)

            status = "Success" if success else "Failed"
            logger.info(f"   Result: {status}")

    # ============================================
    # COOLDOWN SYSTEM
    # ============================================

    def _is_cooldown_active(self, resource_name):
        """
        Check if we recently tried to fix this resource.
        Prevents infinite fix loops.
        """
        if resource_name not in self.attempt_tracker:
            return False

        tracker = self.attempt_tracker[resource_name]

        # Too many attempts?
        if tracker["count"] >= self.max_attempts:
            logger.error(
                f"Max attempts ({self.max_attempts}) reached "
                f"for {resource_name}! Manual intervention needed."
            )
            return True

        # Still in cooldown period?
        last_attempt = datetime.fromisoformat(tracker["last_attempt"])
        seconds_since = (datetime.now() - last_attempt).total_seconds()

        return seconds_since < self.cooldown

    def _update_attempt_tracker(self, resource_name):
        """Track how many times we've tried to fix a resource"""
        if resource_name not in self.attempt_tracker:
            self.attempt_tracker[resource_name] = {
                "count":        0,
                "last_attempt": datetime.now().isoformat()
            }

        self.attempt_tracker[resource_name]["count"]        += 1
        self.attempt_tracker[resource_name]["last_attempt"]  = (
            datetime.now().isoformat()
        )

    # ============================================
    # SLACK NOTIFICATIONS
    # ============================================

    def _send_slack_notification(self, issue, strategy):
        """Send alert to Slack webhook"""
        webhook = self.config["notifications"].get("slack_webhook", "")

        if not webhook or not self.config["notifications"].get("enabled"):
            logger.debug("Slack notifications disabled")
            return True

        message = {
            "text": "*Aegis-AIOps Remediation Alert*",
            "blocks": [
                {
                    "type": "header",
                    "text": {
                        "type": "plain_text",
                        "text": " Aegis-AIOps Auto-Remediation"
                    }
                },
                {
                    "type": "section",
                    "fields": [
                        {
                            "type": "mrkdwn",
                            "text": f"*Problem:*\n{issue['problem']}"
                        },
                        {
                            "type": "mrkdwn",
                            "text": f"*Resource:*\n{issue['resource']}"
                        },
                        {
                            "type": "mrkdwn",
                            "text": f"*Strategy Used:*\n{strategy['name']}"
                        },
                        {
                            "type": "mrkdwn",
                            "text": f"*Time:*\n{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
                        }
                    ]
                }
            ]
        }

        try:
            resp = requests.post(webhook, json=message, timeout=5)
            return resp.status_code == 200
        except Exception as e:
            logger.error(f"Slack notification failed: {e}")
            return False

    # ============================================
    # HISTORY TRACKING
    # ============================================

    def _record_history(self, issue, strategy, action_type, success):
        """Record every remediation action for reporting"""
        self.history.append({
            "timestamp":   datetime.now().isoformat(),
            "resource":    issue["resource"],
            "problem":     issue["problem"],
            "strategy":    strategy["name"],
            "action":      action_type,
            "success":     success
        })

    def print_summary(self):
        """Print a summary of all remediation actions taken"""
        if not self.history:
            return

        logger.info("\nREMEDIATION SUMMARY:")
        logger.info(f"{'='*60}")
        logger.info(f"Total actions taken: {len(self.history)}")

        success_count = sum(1 for h in self.history if h["success"])
        logger.info(f"Successful: {success_count}")
        logger.info(f"Failed: {len(self.history) - success_count}")

        logger.info("\nRecent actions (last 5):")
        for entry in self.history[-5:]:
            status = "✅" if entry["success"] else "❌"
            logger.info(
                f"  {status} [{entry['timestamp'][:19]}] "
                f"{entry['action']} on {entry['resource']}"
            )
        logger.info(f"{'='*60}")