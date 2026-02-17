<!-- PHASE 1: TERRAFORM - CREATE EKS CLUSTER -->

## PHASE 1: TERRAFORM - CREATE EKS CLUSTER

# Navigate to terraform directory
cd terraform/eks

# Initialize Terraform
terraform init

# Preview what will be created
terraform plan

# Create the infrastructure (takes ~15 minutes)
terraform apply -auto-approve

# Configure kubectl to connect to your cluster
aws eks update-kubeconfig --name aegis-aiops-cluster --region us-east-1

# Verify connection
kubectl get nodes
# You should see 2 nodes in "Ready" state

<!-- -------------------------- -->

## PHASE 2: INSTALL MONITORING STACK

# Add Helm Repositories
# Add Prometheus community repo
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts

# Add Grafana repo
helm repo add grafana https://grafana.github.io/helm-charts

# Update repos
helm repo update

# Verify repos
helm repo list

<!--  -->
 Create Helm Values Files
 Create directory:
 mkdir -p helm
cd helm
<!--  -->
 
 
<!-- helm/values-prometheus.yaml -->
# ============================================
# Prometheus + Grafana Stack Configuration
# ============================================

# Prometheus Configuration
prometheus:
  prometheusSpec:
    retention: 7d
    storageSpec:
      volumeClaimTemplate:
        spec:
          accessModes: ["ReadWriteOnce"]
          resources:
            requests:
              storage: 10Gi
    
    # What to monitor
    serviceMonitorSelectorNilUsesHelmValues: false
    podMonitorSelectorNilUsesHelmValues: false

# Grafana Configuration
grafana:
  enabled: true
  adminPassword: "admin123"  # Change this!
  
  service:
    type: LoadBalancer  # Or use NodePort for local testing
  
  # Pre-install dashboards
  dashboardProviders:
    dashboardproviders.yaml:
      apiVersion: 1
      providers:
      - name: 'default'
        orgId: 1
        folder: ''
        type: file
        disableDeletion: false
        editable: true
        options:
          path: /var/lib/grafana/dashboards/default
  
  # Import community dashboards
  dashboards:
    default:
      kubernetes-cluster:
        gnetId: 7249
        revision: 1
        datasource: Prometheus
      kubernetes-pods:
        gnetId: 6417
        revision: 1
        datasource: Prometheus

# AlertManager Configuration
alertmanager:
  enabled: true
  alertmanagerSpec:
    retention: 120h

# Exporters
nodeExporter:
  enabled: true

kubeStateMetrics:
  enabled: true

<!--  -->

<!-- helm/values-loki.yaml -->

# ============================================
# Loki Configuration (Log Aggregation)
# ============================================

loki:
  enabled: true
  persistence:
    enabled: true
    size: 10Gi
  
  config:
    limits_config:
      retention_period: 168h  # 7 days

# Promtail (Log Collector)
promtail:
  enabled: true
  config:
    clients:
      - url: http://{{ .Release.Name }}-loki:3100/loki/api/v1/push

# Grafana integration (if you already have Grafana from previous install)
grafana:
  enabled: false  # We already installed Grafana
  sidecar:
    datasources:
      enabled: true

<!--  -->

<!-- Install Monitoring Stack -->

# Create monitoring namespace
kubectl create namespace monitoring

# Install Prometheus + Grafana (takes 3-5 minutes)
helm install prometheus prometheus-community/kube-prometheus-stack \
  --namespace monitoring \
  --values helm/values-prometheus.yaml \
  --wait

# Install Loki (takes 2-3 minutes)
helm install loki grafana/loki-stack \
  --namespace monitoring \
  --values helm/values-loki.yaml \
  --wait

# Verify everything is running
kubectl get pods -n monitoring

# You should see:
# - prometheus-server
# - grafana
# - alertmanager
# - node-exporter (on each node)
# - kube-state-metrics
# - loki
# - promtail (on each node)

<!--  -->

<!-- Access Grafana -->
Option A: Port Forward (for testing)

kubectl port-forward -n monitoring svc/prometheus-grafana 3000:80

Then open: http://localhost:3000

Username: admin
Password: admin123

Option B: Get LoadBalancer URL (if using type: LoadBalancer)

kubectl get svc -n monitoring prometheus-grafana

# Wait for EXTERNAL-IP to appear (takes 2-3 minutes)
# Then access: http://<EXTERNAL-IP>


Configure Loki in Grafana

# 1. Log into Grafana
# 2. Go to: Configuration > Data Sources > Add data source
# 3. Select "Loki"
# 4. URL: http://loki:3100
# 5. Click "Save & Test"

Or add via kubectl:

cat <<EOF | kubectl apply -f -
apiVersion: v1
kind: ConfigMap
metadata:
  name: grafana-datasource-loki
  namespace: monitoring
  labels:
    grafana_datasource: "1"
data:
  loki-datasource.yaml: |-
    apiVersion: 1
    datasources:
    - name: Loki
      type: loki
      access: proxy
      url: http://loki:3100
      isDefault: false
EOF

# Restart Grafana to pick up new datasource
kubectl rollout restart deployment/prometheus-grafana -n monitoring

<!--  -->

<!-- PHASE 3: BUILD FAULTY MICROSERVICE -->

Create Sample App Directory

mkdir -p sample-app
cd sample-app

<!--  -->

<!--  Write Faulty Flask Application -->

sample-app/app.py

from flask import Flask, jsonify, request
import random
import time
import os
import logging
import sys

app = Flask(__name__)

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[logging.StreamHandler(sys.stdout)]
)
logger = logging.getLogger(__name__)

# Failure simulation parameters (configurable via env vars)
FAILURE_RATE = float(os.getenv('FAILURE_RATE', '0.3'))  # 30% default
MEMORY_LEAK = os.getenv('MEMORY_LEAK', 'false').lower() == 'true'
CRASH_ON_ERROR = os.getenv('CRASH_ON_ERROR', 'false').lower() == 'true'
SLOW_RESPONSE = os.getenv('SLOW_RESPONSE', 'false').lower() == 'true'

# Memory leak simulation
memory_hog = []

@app.route('/')
def home():
    return jsonify({
        "service": "Aegis Faulty Microservice",
        "status": "running",
        "version": "1.0.0"
    })

@app.route('/health')
def health():
    """
    Health check endpoint with random failures
    """
    # Simulate random health check failures
    if random.random() < FAILURE_RATE:
        logger.error("❌ Health check FAILED!")
        return jsonify({"status": "unhealthy", "error": "Random failure"}), 500
    
    logger.info("✅ Health check passed")
    return jsonify({"status": "healthy"}), 200

@app.route('/api/data')
def get_data():
    """
    API endpoint with various failure modes
    """
    # Simulate memory leak
    if MEMORY_LEAK:
        # Add 1MB to memory each request
        memory_hog.append(' ' * 1024 * 1024)
        logger.warning(f"Memory leak: {len(memory_hog)} MB allocated")
    
    # Simulate slow response
    if SLOW_RESPONSE:
        delay = random.uniform(1.0, 5.0)
        logger.warning(f"Slow response: {delay:.2f}s delay")
        time.sleep(delay)
    
    # Random crash (simulates segfault, OOM, etc.)
    if CRASH_ON_ERROR and random.random() < 0.05:  # 5% crash rate
        logger.critical("💥 CRASH TRIGGERED! Exiting...")
        time.sleep(0.5)
        os._exit(137)  # Simulate OOMKilled
    
    # Random API error
    if random.random() < FAILURE_RATE:
        logger.error("API error occurred")
        return jsonify({
            "error": "Internal server error",
            "code": 500
        }), 500
    
    # Successful response
    logger.info("API request successful")
    return jsonify({
        "message": "Success",
        "timestamp": time.time(),
        "data": {
            "value": random.randint(1, 100),
            "status": "ok"
        }
    }), 200

@app.route('/metrics')
def metrics():
    """
    Prometheus-style metrics endpoint
    """
    return f"""# HELP http_requests_total Total HTTP requests
# TYPE http_requests_total counter
http_requests_total 1000

# HELP http_request_duration_seconds HTTP request latency
# TYPE http_request_duration_seconds histogram
http_request_duration_seconds_sum 200.5
http_request_duration_seconds_count 1000

# HELP memory_usage_bytes Current memory usage
# TYPE memory_usage_bytes gauge
memory_usage_bytes {len(memory_hog) * 1024 * 1024}

# HELP failure_rate Current failure rate
# TYPE failure_rate gauge
failure_rate {FAILURE_RATE}
"""

@app.route('/config')
def show_config():
    """
    Show current configuration
    """
    return jsonify({
        "failure_rate": FAILURE_RATE,
        "memory_leak": MEMORY_LEAK,
        "crash_on_error": CRASH_ON_ERROR,
        "slow_response": SLOW_RESPONSE,
        "memory_allocated_mb": len(memory_hog)
    })

if __name__ == '__main__':
    logger.info("Starting Aegis Faulty Microservice...")
    logger.info(f"Configuration:")
    logger.info(f"   - Failure Rate: {FAILURE_RATE}")
    logger.info(f"   - Memory Leak: {MEMORY_LEAK}")
    logger.info(f"   - Crash on Error: {CRASH_ON_ERROR}")
    logger.info(f"   - Slow Response: {SLOW_RESPONSE}")
    
    app.run(host='0.0.0.0', port=5000, debug=False)
```

**File: `sample-app/requirements.txt`**
```
Flask==3.0.0
gunicorn==21.2.0

<!--  -->

<!-- sample-app/Dockerfile -->

FROM python:3.11-slim

WORKDIR /app

# Copy requirements and install dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY app.py .

# Expose port
EXPOSE 5000

# Health check
HEALTHCHECK --interval=10s --timeout=3s --start-period=5s --retries=3 \
  CMD python -c "import requests; requests.get('http://localhost:5000/health')"

# Run with gunicorn
CMD ["gunicorn", "--bind", "0.0.0.0:5000", "--workers", "2", "--timeout", "60", "app:app"]

<!--  -->

<!-- Build and Push Docker Image -->

# Login to Docker Hub (create account if you don't have one at hub.docker.com)
docker login

# Build the image (replace 'yourusername' with your Docker Hub username)
docker build -t yourusername/aegis-faulty-app:v1.0 .

# Test locally (optional)
docker run -p 5000:5000 -e FAILURE_RATE=0.5 yourusername/aegis-faulty-app:v1.0

# Push to Docker Hub
docker push yourusername/aegis-faulty-app:v1.0

<!--  -->

<!-- Deploy to Kubernetes -->

Create directory
mkdir -p ../kubernetes/faulty-app
cd ../kubernetes/faulty-app

<!--  -->

<!-- kubernetes/faulty-app/deployment.yaml -->
apiVersion: apps/v1
kind: Deployment
metadata:
  name: faulty-app
  namespace: default
  labels:
    app: faulty-app
    version: v1.0
spec:
  replicas: 3
  selector:
    matchLabels:
      app: faulty-app
  template:
    metadata:
      labels:
        app: faulty-app
      annotations:
        prometheus.io/scrape: "true"
        prometheus.io/port: "5000"
        prometheus.io/path: "/metrics"
    spec:
      containers:
      - name: faulty-app
        image: yourusername/aegis-faulty-app:v1.0  # Replace with your image
        ports:
        - containerPort: 5000
          name: http
        
        env:
        - name: FAILURE_RATE
          value: "0.4"  # 40% failure rate
        - name: MEMORY_LEAK
          value: "true"
        - name: CRASH_ON_ERROR
          value: "false"  # Start with false, we'll trigger later
        - name: SLOW_RESPONSE
          value: "false"
        
        resources:
          requests:
            memory: "128Mi"
            cpu: "100m"
          limits:
            memory: "256Mi"  # Intentionally low to trigger OOM
            cpu: "500m"
        
        livenessProbe:
          httpGet:
            path: /health
            port: 5000
          initialDelaySeconds: 10
          periodSeconds: 10
          timeoutSeconds: 3
          failureThreshold: 3
        
        readinessProbe:
          httpGet:
            path: /health
            port: 5000
          initialDelaySeconds: 5
          periodSeconds: 5
          timeoutSeconds: 3
          failureThreshold: 3
---
apiVersion: v1
kind: Service
metadata:
  name: faulty-app
  namespace: default
  labels:
    app: faulty-app
spec:
  type: LoadBalancer
  selector:
    app: faulty-app
  ports:
  - protocol: TCP
    port: 80
    targetPort: 5000
    name: http


<!-- deploy -->
kubectl apply -f deployment.yaml

# Watch pods starting
kubectl get pods -w

# Check logs
kubectl logs -f deployment/faulty-app

# Get service URL
kubectl get svc faulty-app
<!--  -->

<!-- PHASE 4: SETUP K8sGPT -->

Install K8sGPT Operator via Helm

# Add K8sGPT Helm repo
helm repo add k8sgpt https://charts.k8sgpt.ai/
helm repo update

# Create namespace
kubectl create namespace aegis-system

# Get OpenAI API key from: https://platform.openai.com/api-keys
# Store it as a secret
kubectl create secret generic k8sgpt-secret \
  --from-literal=openai-api-key='sk-your-openai-key-here' \
  -n aegis-system

# Install K8sGPT operator
helm install k8sgpt k8sgpt/k8sgpt-operator \
  --namespace aegis-system \
  --set ai.enabled=true \
  --set ai.backend=openai \
  --set ai.model=gpt-4o-mini \
  --set ai.secret.name=k8sgpt-secret \
  --set ai.secret.key=openai-api-key \
  --wait

# Verify installation
kubectl get pods -n aegis-system

<!--  -->

<!-- Create K8sGPT Custom Resource -->

kubernetes/k8sgpt/k8sgpt-config.yaml

apiVersion: core.k8sgpt.ai/v1alpha1
kind: K8sGPT
metadata:
  name: k8sgpt-analyzer
  namespace: aegis-system
spec:
  ai:
    enabled: true
    model: gpt-4o-mini
    backend: openai
    secret:
      name: k8sgpt-secret
      key: openai-api-key
  
  noCache: false
  version: v0.3.23
  
  # What to analyze
  filters:
    - Pod
    - Deployment
    - ReplicaSet
    - PersistentVolumeClaim
    - Service
    - Ingress
  
  # Analysis interval
  sink:
    type: slack  # Optional: send to Slack
    webhook: ""  # Add your Slack webhook if you want notifications

<!--  -->

<!-- Apply -->
kubectl apply -f kubernetes/k8sgpt/k8sgpt-config.yaml

# Check K8sGPT is analyzing
kubectl get k8sgpt -n aegis-system

# View analysis results
kubectl get results -n aegis-system
kubectl describe result <result-name> -n aegis-system

<!--  -->

<!-- Test K8sGPT Manually -->

# Install K8sGPT CLI on your local machine
curl -LO https://github.com/k8sgpt-ai/k8sgpt/releases/download/v0.3.23/k8sgpt_amd64.deb
sudo dpkg -i k8sgpt_amd64.deb

# Configure with OpenAI
k8sgpt auth add --backend openai --model gpt-4o-mini
export OPENAI_API_KEY='sk-your-key-here'

# Analyze cluster
k8sgpt analyze --explain --filter=Pod,Deployment

# Example output:
# Pod default/faulty-app-xyz is in CrashLoopBackOff
# AI Analysis: The pod is failing because the container 
# is being OOMKilled (exit code 137). The memory limit 
# of 256Mi is insufficient. Recommendation: Increase 
# memory limit to at least 512Mi.

<!--  -->

<!-- PHASE 5: PYTHON REMEDIATION AGENT -->

Directory Structure

mkdir -p aegis-aiops/remediation-agent
cd aegis-aiops/remediation-agent
```

---

## **Step 5.1: Requirements File**

**File: `remediation-agent/requirements.txt`**
```
kubernetes==28.1.0
openai==1.6.1
pyyaml==6.0.1
requests==2.31.0
python-dotenv==1.0.0
prometheus-client==0.19.0

<!--  -->

<!-- Config File -->
remediation-agent/config.yaml

# ============================================
# Aegis-AIOps Remediation Configuration
# ============================================

monitoring:
  # How often agent checks the cluster (seconds)
  interval_seconds: 30
  namespace: "default"        # Namespace to watch
  agent_namespace: "aegis-system"

remediation:
  enabled: true
  # Max times to attempt fixing same pod
  max_attempts_per_pod: 3
  # Wait between fix attempts (seconds)
  cooldown_seconds: 60

  strategies:
    # ----------------------------------------
    # Strategy 1: Pod CrashLoopBackOff
    # ----------------------------------------
    - name: "fix_crashloop"
      condition: "CrashLoopBackOff"
      description: "Pod is stuck in crash loop"
      actions:
        - type: "restart_pod"
        - type: "notify_slack"

    # ----------------------------------------
    # Strategy 2: OOMKilled (out of memory)
    # ----------------------------------------
    - name: "fix_oom"
      condition: "OOMKilled"
      description: "Pod killed due to memory limits"
      actions:
        - type: "increase_memory"
          new_limit: "512Mi"
          new_request: "256Mi"
        - type: "notify_slack"

    # ----------------------------------------
    # Strategy 3: Image Pull Error
    # ----------------------------------------
    - name: "fix_imagepull"
      condition: "ImagePullBackOff"
      description: "Cannot pull Docker image"
      actions:
        - type: "rollback_deployment"
        - type: "notify_slack"

    # ----------------------------------------
    # Strategy 4: Pod Pending too long
    # ----------------------------------------
    - name: "fix_pending"
      condition: "Pending"
      description: "Pod stuck in pending state"
      actions:
        - type: "scale_deployment"
          replicas: 2
        - type: "notify_slack"

notifications:
  slack_webhook: ""   # Add your Slack webhook URL
  enabled: false      # Set true if you add webhook

  <!--  -->

  <!-- Kubernetes Client -->

   remediation-agent/k8s_client.py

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

<!--  -->

<!-- Remediation Strategies -->

remediation-agent/remediation_strategies.py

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


<!--  -->

<!-- Main Agent -->

remediation-agent/agent.py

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
        logger.info("🛡️  Initializing Aegis-AIOps Agent...")

        # Load configuration
        with open(config_path, "r") as f:
            self.config = yaml.safe_load(f)

        # Initialize components
        self.k8s_client  = K8sClient()
        self.engine      = RemediationEngine(self.config)
        self.interval    = self.config["monitoring"]["interval_seconds"]
        self.namespace   = self.config["monitoring"]["namespace"]
        self.iteration   = 0

        logger.info(f"✅ Agent initialized")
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

        logger.info(f"\n📊 Cluster Status:")
        logger.info(f"   Total pods  : {total}")
        logger.info(f"   ✅ Running  : {running}")
        logger.info(f"   ⏳ Pending  : {pending}")
        logger.info(f"   ❌ Failing  : {failing}")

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
                logger.warning(f"\n⚠️  Found {len(all_issues)} issue(s):")
                for issue in all_issues:
                    logger.warning(f"   - {issue['resource']}: {issue['problem']}")
            else:
                logger.info("✅ All pods healthy!")

            # ---- Step 3: Remediate ----
            self.engine.process_issues(all_issues)

            # ---- Step 4: Print summary every 5 iterations ----
            if self.iteration % 5 == 0:
                self.engine.print_summary()

            # ---- Step 5: Wait before next check ----
            logger.info(f"\n⏳ Next check in {self.interval} seconds...")
            time.sleep(self.interval)


# ============================================
# ENTRY POINT
# ============================================
if __name__ == "__main__":
    agent = AegisAgent(config_path="config.yaml")
    agent.run()

<!--  -->

<!-- Dockerfile for Agent -->
remediation-agent/Dockerfile

FROM python:3.11-slim

# Install kubectl (so agent can run kubectl commands if needed)
RUN apt-get update && \
    apt-get install -y curl && \
    curl -LO "https://dl.k8s.io/release/v1.28.0/bin/linux/amd64/kubectl" && \
    install -o root -g root -m 0755 kubectl /usr/local/bin/kubectl && \
    apt-get clean && \
    rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install Python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy agent code
COPY agent.py .
COPY k8s_client.py .
COPY remediation_strategies.py .
COPY config.yaml .

CMD ["python", "-u", "agent.py"]

<!--  -->

<!-- Build and Push Agent Image -->

cd remediation-agent

# Build
docker build -t yourusername/aegis-agent:v1.0 .

# Test locally first
docker run --rm \
  -e KUBECONFIG=/root/.kube/config \
  -v ~/.kube:/root/.kube \
  yourusername/aegis-agent:v1.0

# Push to Docker Hub
docker push yourusername/aegis-agent:v1.0


<!--  -->

<!-- Kubernetes YAML for Agent -->

mkdir -p kubernetes/remediation-agent

<!--  -->
kubernetes/remediation-agent/rbac.yaml

# ============================================
# RBAC - Permissions for Remediation Agent
# The agent needs permission to:
# - Read pods and deployments (to monitor)
# - Delete pods (to restart them)
# - Update deployments (to scale/fix them)
# ============================================

# ServiceAccount - The agent's identity
apiVersion: v1
kind: ServiceAccount
metadata:
  name: aegis-agent
  namespace: aegis-system
---
# ClusterRole - What the agent is allowed to do
apiVersion: rbac.authorization.k8s.io/v1
kind: ClusterRole
metadata:
  name: aegis-agent-role
rules:
  # Read pods and their status
  - apiGroups: [""]
    resources: ["pods", "pods/status", "pods/log"]
    verbs: ["get", "list", "watch", "delete"]

  # Read and update deployments
  - apiGroups: ["apps"]
    resources: ["deployments", "replicasets"]
    verbs: ["get", "list", "watch", "update", "patch"]

  # Read services
  - apiGroups: [""]
    resources: ["services", "endpoints", "namespaces"]
    verbs: ["get", "list", "watch"]

  # Read K8sGPT results (custom resources)
  - apiGroups: ["core.k8sgpt.ai"]
    resources: ["results", "k8sgpts"]
    verbs: ["get", "list", "watch"]

  # Read events (helpful for debugging)
  - apiGroups: [""]
    resources: ["events"]
    verbs: ["get", "list", "watch"]
---
# ClusterRoleBinding - Attach role to agent's service account
apiVersion: rbac.authorization.k8s.io/v1
kind: ClusterRoleBinding
metadata:
  name: aegis-agent-binding
roleRef:
  apiGroup: rbac.authorization.k8s.io
  kind: ClusterRole
  name: aegis-agent-role
subjects:
  - kind: ServiceAccount
    name: aegis-agent
    namespace: aegis-system

<!--  -->
<!--  -->
kubernetes/remediation-agent/deployment.yaml

apiVersion: apps/v1
kind: Deployment
metadata:
  name: aegis-agent
  namespace: aegis-system
  labels:
    app: aegis-agent
spec:
  replicas: 1  # Only 1 agent needed!
  selector:
    matchLabels:
      app: aegis-agent
  template:
    metadata:
      labels:
        app: aegis-agent
    spec:
      # Use the ServiceAccount we created above
      serviceAccountName: aegis-agent

      containers:
      - name: aegis-agent
        image: yourusername/aegis-agent:v1.0
        imagePullPolicy: Always

        env:
        - name: PYTHONUNBUFFERED
          value: "1"

        resources:
          requests:
            memory: "128Mi"
            cpu: "100m"
          limits:
            memory: "256Mi"
            cpu: "300m"

        # Mount config file
        volumeMounts:
        - name: config-volume
          mountPath: /app/config.yaml
          subPath: config.yaml

      volumes:
      - name: config-volume
        configMap:
          name: aegis-agent-config
---
# Store config.yaml as a ConfigMap
apiVersion: v1
kind: ConfigMap
metadata:
  name: aegis-agent-config
  namespace: aegis-system
data:
  config.yaml: |
    monitoring:
      interval_seconds: 30
      namespace: "default"
      agent_namespace: "aegis-system"

    remediation:
      enabled: true
      max_attempts_per_pod: 3
      cooldown_seconds: 60
      strategies:
        - name: "fix_crashloop"
          condition: "CrashLoopBackOff"
          description: "Pod is stuck in crash loop"
          actions:
            - type: "restart_pod"
            - type: "notify_slack"

        - name: "fix_oom"
          condition: "OOMKilled"
          description: "Pod killed due to memory limits"
          actions:
            - type: "increase_memory"
              new_limit: "512Mi"
              new_request: "256Mi"
            - type: "notify_slack"

        - name: "fix_imagepull"
          condition: "ImagePullBackOff"
          description: "Cannot pull Docker image"
          actions:
            - type: "rollback_deployment"
            - type: "notify_slack"

        - name: "fix_pending"
          condition: "Pending"
          description: "Pod stuck in pending state"
          actions:
            - type: "scale_deployment"
              replicas: 2
            - type: "notify_slack"

    notifications:
      slack_webhook: ""
      enabled: false


<!--  -->

<!-- Deploy the agent: -->

# Apply RBAC first (permissions)
kubectl apply -f kubernetes/remediation-agent/rbac.yaml

# Deploy the agent
kubectl apply -f kubernetes/remediation-agent/deployment.yaml

# Verify it's running
kubectl get pods -n aegis-system

# Watch agent logs live
kubectl logs -f deployment/aegis-agent -n aegis-system

<!--  -->

<!-- PHASE 6: TEST EVERYTHING -->

scripts/test-chaos.sh

#!/bin/bash
# ============================================
# Test Scenarios for Aegis-AIOps
# Run these one at a time and watch agent fix!
# ============================================

echo "🧪 Aegis-AIOps Chaos Testing"
echo "Make sure you're watching agent logs in another terminal:"
echo "  kubectl logs -f deployment/aegis-agent -n aegis-system"
echo ""

# ============================================
# SCENARIO 1: CrashLoopBackOff
# ============================================
run_scenario_1() {
    echo "=========================================="
    echo "SCENARIO 1: CrashLoopBackOff"
    echo "What happens: App crashes 80% of the time"
    echo "Expected fix: Agent restarts crashed pods"
    echo "=========================================="

    kubectl set env deployment/faulty-app \
        FAILURE_RATE=0.9 \
        CRASH_ON_ERROR=true \
        -n default

    echo "✅ Scenario 1 triggered! Watch your agent logs..."
    echo "Wait 60 seconds and run: kubectl get pods -n default"
}

# ============================================
# SCENARIO 2: OOMKilled
# ============================================
run_scenario_2() {
    echo "=========================================="
    echo "SCENARIO 2: Memory Leak (OOMKilled)"
    echo "What happens: App leaks memory until killed"
    echo "Expected fix: Agent increases memory limits"
    echo "=========================================="

    kubectl set env deployment/faulty-app \
        MEMORY_LEAK=true \
        CRASH_ON_ERROR=false \
        FAILURE_RATE=0.1 \
        -n default

    echo "✅ Scenario 2 triggered!"
    echo "Watch memory usage: kubectl top pods -n default"
}

# ============================================
# SCENARIO 3: Bad Image (ImagePullBackOff)
# ============================================
run_scenario_3() {
    echo "=========================================="
    echo "SCENARIO 3: ImagePullBackOff"
    echo "What happens: Deploy a non-existent image"
    echo "Expected fix: Agent rolls back deployment"
    echo "=========================================="

    kubectl set image deployment/faulty-app \
        faulty-app=nonexistent-registry/fake-image:v999 \
        -n default

    echo "✅ Scenario 3 triggered!"
    echo "Watch: kubectl get pods -n default"
}

# ============================================
# RESET: Back to normal
# ============================================
reset_app() {
    echo "=========================================="
    echo "RESET: Returning app to normal state"
    echo "=========================================="

    kubectl set env deployment/faulty-app \
        FAILURE_RATE=0.3 \
        MEMORY_LEAK=false \
        CRASH_ON_ERROR=false \
        -n default

    kubectl set image deployment/faulty-app \
        faulty-app=yourusername/aegis-faulty-app:v1.0 \
        -n default

    echo "✅ App reset to normal!"
}

# ============================================
# MAIN MENU
# ============================================
echo "Choose a scenario:"
echo "1) CrashLoopBackOff"
echo "2) OOMKilled (Memory Leak)"
echo "3) ImagePullBackOff"
echo "r) Reset to normal"
echo ""
read -p "Enter choice: " choice

case $choice in
    1) run_scenario_1 ;;
    2) run_scenario_2 ;;
    3) run_scenario_3 ;;
    r) reset_app ;;
    *) echo "Invalid choice" ;;
esac

<!--  -->

chmod +x scripts/test-chaos.sh

<!--  -->

<!-- Watch Everything Live -->

Open 4 terminals and run these simultaneously:

# Terminal 1: Watch pods
watch kubectl get pods -n default

# Terminal 2: Watch agent logs
kubectl logs -f deployment/aegis-agent -n aegis-system

# Terminal 3: Watch K8sGPT results
watch kubectl get results -n aegis-system

# Terminal 4: Run chaos scenarios
./scripts/test-chaos.sh
```

---

## ❓ **GITHUB ACTIONS - WHY YOU NEED IT**

You asked about this - here's the simple answer:
```
WITHOUT GitHub Actions:              WITH GitHub Actions:
──────────────────────────────       ──────────────────────────────
You push code to GitHub              You push code to GitHub
↓                                    ↓
You manually run:                    GitHub AUTOMATICALLY runs:
  docker build                         docker build
  docker push                          docker push
  kubectl apply                        kubectl apply
  (every single time!)                 (zero effort from you!)


<!--  -->

<!-- .github/workflows/deploy.yaml -->

name: Build and Deploy Aegis-AIOps

on:
  push:
    branches: [main]  # Runs when you push to main branch

jobs:
  build-and-deploy:
    runs-on: ubuntu-latest

    steps:
    # Step 1: Get your code
    - name: Checkout code
      uses: actions/checkout@v4

    # Step 2: Login to Docker Hub
    - name: Login to Docker Hub
      uses: docker/login-action@v3
      with:
        username: ${{ secrets.DOCKER_USERNAME }}   # Set in GitHub secrets
        password: ${{ secrets.DOCKER_PASSWORD }}   # Set in GitHub secrets

    # Step 3: Build and push faulty app
    - name: Build faulty app
      run: |
        docker build -t ${{ secrets.DOCKER_USERNAME }}/aegis-faulty-app:${{ github.sha }} ./sample-app
        docker push ${{ secrets.DOCKER_USERNAME }}/aegis-faulty-app:${{ github.sha }}

    # Step 4: Build and push agent
    - name: Build remediation agent
      run: |
        docker build -t ${{ secrets.DOCKER_USERNAME }}/aegis-agent:${{ github.sha }} ./remediation-agent
        docker push ${{ secrets.DOCKER_USERNAME }}/aegis-agent:${{ github.sha }}

    # Step 5: Connect to EKS and deploy
    - name: Configure AWS credentials
      uses: aws-actions/configure-aws-credentials@v4
      with:
        aws-access-key-id:     ${{ secrets.AWS_ACCESS_KEY_ID }}
        aws-secret-access-key: ${{ secrets.AWS_SECRET_ACCESS_KEY }}
        aws-region:            us-east-1

    - name: Deploy to EKS
      run: |
        aws eks update-kubeconfig --name aegis-aiops-cluster --region us-east-1
        kubectl apply -f kubernetes/
        kubectl rollout restart deployment/faulty-app -n default
        kubectl rollout restart deployment/aegis-agent -n aegis-system
```

**How to set GitHub Secrets:**
```
Go to: Your GitHub Repo → Settings → Secrets → Actions → New Secret

Add these 4 secrets:
- DOCKER_USERNAME   = your Docker Hub username
- DOCKER_PASSWORD   = your Docker Hub password
- AWS_ACCESS_KEY_ID = from AWS IAM
- AWS_SECRET_ACCESS_KEY = from AWS IAM
```

---

## 🎯 **FINAL FOLDER STRUCTURE (Everything Together)**
```
aegis-aiops/
├── terraform/eks/
│   ├── provider.tf
│   ├── vpc.tf
│   ├── security_groups.tf
│   ├── iam.tf
│   ├── eks_cluster.tf
│   ├── variables.tf
│   └── outputs.tf
├── helm/
│   ├── values-prometheus.yaml
│   └── values-loki.yaml
├── sample-app/
│   ├── app.py
│   ├── Dockerfile
│   └── requirements.txt
├── remediation-agent/
│   ├── agent.py
│   ├── k8s_client.py
│   ├── remediation_strategies.py
│   ├── config.yaml
│   ├── Dockerfile
│   └── requirements.txt
├── kubernetes/
│   ├── faulty-app/
│   │   └── deployment.yaml
│   ├── k8sgpt/
│   │   └── k8sgpt-config.yaml
│   └── remediation-agent/
│       ├── rbac.yaml
│       └── deployment.yaml
├── scripts/
│   └── test-chaos.sh
├── .github/workflows/
│   └── deploy.yaml
└── README.md

<!--  -->

