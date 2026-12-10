# Kubernetes Delivery Dashboard

A small Python API with a visual traffic lab that shows how GitHub Actions, Helm, and Kubernetes fit together. The original API contract stays intact while the dashboard measures response time, success/failure, and which replica answered each request.

Open `/dashboard` and choose a burst of 4–24 requests. The request trace shows each response time and the pod that answered. GitHub Actions also checks distribution through the real Service across replicas.

| Skill | Where to look |
| --- | --- |
| Interactive UI | `dashboard.html`: dependency-free dashboard and request trace |
| Python API | `app.py`: stable health contract plus pod identity endpoint |
| GitHub Actions | `.github/workflows/ci.yml`: tests, build, kind deployment, Service routing and automatic rollback |
| Helm | `chart/health-api`: three replicas and Downward API pod metadata |
| Kubernetes | Deployment, ClusterIP Service, probes, restricted container security |

## Open the safe local preview

The preview needs only Python 3. It listens on loopback and simulates three replica identities; it does **not** start Docker, WSL, a VM, or Kubernetes.

```powershell
python preview.py
```

Open <http://127.0.0.1:4173/dashboard>. The blue notice in the dashboard identifies this mode as a local simulation.

Select **Replay failed release** to play a recorded Kubernetes run. Its timeline, request results and per-request timings come from a GitHub Actions capture. The 4× default speeds up playback while preserving the original offsets. The panel links to the source run and sanitized JSON. Replace the bundled evidence only with a verified capture from the `rollback-replay` Actions artifact.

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

Service port forwarding selects one pod for the session. For evidence of multi-pod routing and rollback, see the in-cluster measurements in GitHub Actions.

Stop port forwarding with Ctrl+C, then run `kind delete cluster --name portfolio`.

## See a bad release roll back

Open the **Summary** tab of a completed **Test and deploy to kind** Actions run. A separate probe pod sends HTTP requests through the ClusterIP Service on a 250 ms target cadence while Helm attempts a release with a deliberately failing readiness check. The rolling-update strategy keeps the previous replicas available while the new pod tries to become ready.

The workflow confirms that the new pod serves directly but receives no sampled Service traffic. When the upgrade times out, Helm's automatic rollback restores the previous pod template and values. The Actions summary reports the observed requests, timing, versions and Helm revisions. The probe samples one client's requests during a bounded window, so the results describe that run.

## API contract

- `GET /` → `{"service": "health-api"}` (unchanged)
- `GET /healthz` → `{"status": "ok"}` (unchanged)
- `GET /api/identity` → runtime identity used by the dashboard
- `GET /dashboard` → interactive traffic lab

This remains a CI delivery demo, not a production deployment or load-testing tool. Bursts are intentionally capped at 24 requests.
