# Deployment

The standalone Compose deployments and operator instructions are in
[deploy/livepeer](livepeer/README.md). Use the gateway stack for API serving and payment
accounting, and the orchestrator stack for local vLLM inference.

`railway/gateway/Dockerfile` builds the gateway alone for Railway, on port 8080; see
[running on Railway](../docs/OPERATIONS.md#running-on-railway).
