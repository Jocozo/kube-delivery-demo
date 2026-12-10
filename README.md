# Kubernetes Delivery Dashboard

A small Python API with a visual traffic lab that shows how GitHub Actions, Helm, and Kubernetes fit together. The original API contract stays intact while the dashboard measures response time, success/failure, and which replica answered each request.

Open `/dashboard`, choose a bounded burst of 4–24 requests, and watch one Kubernetes Service distribute the traffic across three pods.

| Skill | Where to look |
| --- | --- |
| Interactive UI | `dashboard.html`: dependency-free dashboard and request trace |
| Python API | `app.py`: stable health contract plus pod identity endpoint |
| GitHub Actions | `.github/workflows/ci.yml`: tests, build, kind deployment, real routing check |
| Helm | `chart/health-api`: three replicas and Downward API pod metadata |
| Kubernetes | Deployment, ClusterIP Service, probes, restricted container security |

## Open the safe local preview

The preview needs only Python 3. It listens on loopback and simulates three replica identities; it does **not** start Docker, WSL, a VM, or Kubernetes.

```powershell
python preview.py
```

Open <http://127.0.0.1:4173/dashboard>. The blue notice in the dashboard identifies this mode as a local simulation.

## Run the real Kubernetes demo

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

Open <http://127.0.0.1:18080/dashboard>. In Kubernetes, the notice switches to **LIVE KUBERNETES** and the request trace uses real pod and node names supplied by the Downward API.

Stop port forwarding with Ctrl+C, then run `kind delete cluster --name portfolio`.

## API contract

- `GET /` → `{"service": "health-api"}` (unchanged)
- `GET /healthz` → `{"status": "ok"}` (unchanged)
- `GET /api/identity` → runtime identity used by the dashboard
- `GET /dashboard` → interactive traffic lab

This remains a CI delivery demo, not a production deployment or load-testing tool. Bursts are intentionally capped at 24 requests.
