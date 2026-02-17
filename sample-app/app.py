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