# Kubernetes Delivery Demo

A small Python API that shows how GitHub Actions, Helm, and Kubernetes fit together. On each change, CI runs HTTP tests, builds a container, loads it into an ephemeral kind cluster, installs the Helm chart, and verifies the health endpoint through the Kubernetes Service. No public container registry or cloud credentials required.

| Skill | Where to look |
| --- | --- |
| GitHub Actions | .github/workflows/ci.yml: tests, build, deployment, smoke test, diagnostics, cleanup |
| Helm | chart/health-api: versioned chart with configurable image and replica count |
| Kubernetes | Deployment, ClusterIP Service, readiness/liveness probes, resource limits |

## Run locally

Requires Python 3, Docker with Linux containers, kind, kubectl, and Helm. Use a disposable kind cluster, not a production cluster.

```bash
python3 -m unittest -v
docker build -t health-api:dev .
kind create cluster --name portfolio
kind load docker-image health-api:dev --name portfolio
helm lint chart/health-api
helm --kube-context kind-portfolio upgrade --install health-api chart/health-api --wait
kubectl --context kind-portfolio port-forward service/health-api 18080:80
```

Open http://127.0.0.1:18080/healthz from your browser. Expect `{"status": "ok"}`. Stop port forwarding with Ctrl+C, then run `kind delete cluster --name portfolio`.

## Make it yours

Change `replicaCount` to 2, rerun the deployment, and verify both pods become ready. Add a screenshot or link to a successful Actions run before sharing the project in an application. This is a CI deployment demo, not a production deployment.
