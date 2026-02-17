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