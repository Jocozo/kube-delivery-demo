"""Exercise automatic Helm rollback in the disposable kind-portfolio cluster."""

import json
import os
import statistics
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import urlopen


KUBECTL = ("kubectl", "--context", "kind-portfolio")
HELM = ("helm", "--kube-context", "kind-portfolio")
RELEASE = "health-api"
PROBE = "rollback-traffic-probe"
BAD_VERSION = "rollback-demo-unready"
BAD_PATH = "/rollback-demo-unready"
INTERVAL = 0.25
REQUEST_TIMEOUT = 1


def sample_service():
    next_sample = time.monotonic()
    while True:
        time.sleep(max(0, next_sample - time.monotonic()))
        started = time.monotonic()
        sample = {"started": time.time()}
        try:
            with urlopen(f"http://health-api/api/identity?sample={time.time_ns()}",
                         timeout=REQUEST_TIMEOUT) as response:
                sample["http"] = response.status
                identity = json.load(response)
                sample.update(version=identity["version"], pod=identity["pod"])
                sample["healthy"] = (
                    response.status == 200 and identity["status"] == "ok"
                    and identity["simulated"] is False
                )
        except HTTPError as error:
            sample.update(http=error.code, error=str(error))
            error.close()
        except (URLError, OSError, ValueError, KeyError, TypeError) as error:
            sample["error"] = str(error)
        sample["ms"] = round((time.monotonic() - started) * 1000, 1)
        print(json.dumps(sample, separators=(",", ":")), flush=True)
        next_sample += INTERVAL
        if next_sample < time.monotonic():
            next_sample = time.monotonic() + INTERVAL


def run(*args, timeout=15):
    result = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    if result.returncode:
        raise RuntimeError(f"{' '.join(args)} exited {result.returncode}: {result.stderr.strip()}")
    return result.stdout


def kubectl_json(*args):
    return json.loads(run(*KUBECTL, *args, "-o", "json"))


def deployment():
    return kubectl_json("get", "deployment", RELEASE)


def helm_history():
    return json.loads(run(*HELM, "history", RELEASE, "-o", "json"))


def helm_values():
    return json.loads(run(*HELM, "get", "values", RELEASE, "--all", "-o", "json"))


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def container_version(pod_spec):
    api = next(container for container in pod_spec["containers"] if container["name"] == "api")
    return next(env["value"] for env in api["env"] if env["name"] == "APP_VERSION")


def observe_candidate(upgrade):
    deadline = time.monotonic() + 25
    while time.monotonic() < deadline and upgrade.poll() is None:
        for pod in kubectl_json("get", "pods", "-l", f"app.kubernetes.io/instance={RELEASE}")["items"]:
            status = pod["status"]
            if status.get("phase") != "Running" or container_version(pod["spec"]) != BAD_VERSION:
                continue
            ready = next((entry["status"] for entry in status.get("conditions", [])
                          if entry["type"] == "Ready"), None)
            require(ready == "False", "The deliberately unready pod reported Ready")
            return pod
        time.sleep(0.5)
    raise RuntimeError("The failed upgrade did not produce an observable running candidate")


def candidate_responses(pod_ip):
    code = """
import json, sys, time
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

base = f"http://{sys.argv[1]}:8080"
for attempt in range(5):
    try:
        with urlopen(base + "/api/identity", timeout=1) as response:
            identity = json.load(response)
        break
    except URLError:
        if attempt == 4:
            raise
        time.sleep(0.25)
try:
    with urlopen(base + sys.argv[2], timeout=2) as response:
        readiness = response.status
except HTTPError as error:
    readiness = error.code
    error.close()
print(json.dumps({"identity": identity, "readiness": readiness}))
"""
    return json.loads(run(*KUBECTL, "exec", PROBE, "--", "python", "-c", code, pod_ip, BAD_PATH))


def read_samples(path):
    content = path.read_bytes()
    # The sampler may be appending the last line when the baseline is read.
    return [json.loads(line) for line in content.split(b"\n")[:-1]]


def collect_baseline(sampler, path, version):
    deadline = time.monotonic() + 12
    while time.monotonic() < deadline and sampler.poll() is None:
        samples = read_samples(path)
        if len(samples) >= 5:
            require(all(sample.get("healthy") and sample.get("version") == version
                        for sample in samples), "The baseline was not healthy")
            return
        time.sleep(0.1)
    raise RuntimeError("The probe did not collect five baseline samples")


def stop(process):
    if process is not None and process.poll() is None:
        process.terminate()
        process.wait(timeout=5)


def phase(sample, markers):
    if sample["started"] >= markers.get("recovery", float("inf")):
        return "After automatic rollback"
    if sample["started"] >= markers.get("upgrade", float("inf")):
        return "Upgrade and rollback"
    return "Baseline"


def utc(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).isoformat(timespec="milliseconds")


def summarize(samples, markers, evidence, problem):
    descriptions = ["Baseline", "Upgrade and rollback", "After automatic rollback"]
    lines = [
        "## Helm automatic rollback",
        "",
        f"**Result:** {'FAIL' if problem else 'PASS'}",
        "",
        f"Probe: one pod calling the ClusterIP Service. Target interval: {INTERVAL * 1000:.0f} ms. "
        f"Per-request socket timeout: {REQUEST_TIMEOUT} s. No application-level retries.",
        "",
        "| Sample window | Requests | Successful | Failed | Candidates observed |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for label in [*descriptions, "Total"]:
        group = [sample for sample in samples if label == "Total" or phase(sample, markers) == label]
        successes = sum(bool(sample.get("healthy")) for sample in group)
        candidates = sum(sample.get("version") == BAD_VERSION for sample in group)
        lines.append(f"| {label} | {len(group)} | {successes} | {len(group) - successes} | {candidates} |")
    if len(samples) > 1:
        gaps = [(right["started"] - left["started"]) * 1000 for left, right in zip(samples, samples[1:])]
        lines.extend(["", f"Observed spacing between request starts: median {statistics.median(gaps):.0f} ms, "
                          f"maximum {max(gaps):.0f} ms. Sampling covers "
                          f"{samples[-1]['started'] - samples[0]['started']:.1f} s from first to last request start."])
    versions = sorted({sample["version"] for sample in samples if sample.get("version")})
    if versions:
        lines.extend(["", "Application versions observed through the Service: "
                          + ", ".join(f"`{version}`" for version in versions) + "."])
    lines.extend(["", "Each request is assigned to the window in which it started. "
                      "These counts cover one client and this sampling window.", ""])
    lines.extend(f"- {entry}" for entry in evidence)
    if problem:
        lines.extend(["", f"Verification stopped: {problem}"])
    print("\n".join(lines), flush=True)
    if samples:
        lines.extend(["", "<details><summary>Individual HTTP samples (UTC, JSON lines)</summary>", "", "```jsonl"])
        lines.extend(json.dumps({**sample, "started": utc(sample["started"]), "phase": phase(sample, markers)})
                     for sample in samples)
        lines.extend(["```", "", "</details>"])
    if summary_path := os.getenv("GITHUB_STEP_SUMMARY"):
        with Path(summary_path).open("a", encoding="utf-8") as summary:
            summary.write("\n".join(lines) + "\n")


def exercise(path, markers, evidence, events):
    base = deployment()
    template = base["spec"]["template"]
    replicas = base["spec"]["replicas"]
    version = container_version(template["spec"])
    original_revision = helm_history()[-1]
    original_values = helm_values()
    require(original_revision["status"] == "deployed" and base["status"]["readyReplicas"] == replicas,
            "The original Helm revision was not fully ready")
    evidence.append(f"Original release: Helm revision {original_revision['revision']}, "
                    f"application version `{version}`, {replicas} ready replicas.")

    run(*KUBECTL, "run", PROBE, "--restart=Never", "--image=health-api:dev",
        "--image-pull-policy=Never", "--command", "--", "python", "-c", "import time; time.sleep(240)")
    run(*KUBECTL, "wait", "--for=condition=Ready", f"pod/{PROBE}", "--timeout=45s", timeout=50)

    upgrade = None
    sampler = None
    try:
        with Path(__file__).open("rb") as source, path.open("wb") as samples_out:
            sampler = subprocess.Popen(
                [*KUBECTL, "exec", "-i", PROBE, "--", "python", "-u", "-", "--sample"],
                stdin=source, stdout=samples_out,
            )
            collect_baseline(sampler, path, version)
            markers["upgrade"] = time.time()
            events.append((markers["upgrade"], "upgrade", "Upgrade started",
                           f"Helm attempted the candidate release with {replicas} healthy replicas in place."))
            upgrade = subprocess.Popen(
                [*HELM, "upgrade", RELEASE, "chart/health-api", "--atomic", "--timeout", "40s",
                 "--set-string", f"releaseVersion={BAD_VERSION}", "--set-string", f"readinessPath={BAD_PATH}"],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
            )
            candidate = observe_candidate(upgrade)
            responses = candidate_responses(candidate["status"]["podIP"])
            pod_name = candidate["metadata"]["name"]
            identity = responses["identity"]
            require(identity["version"] == BAD_VERSION and identity["pod"] == pod_name
                    and identity["status"] == "ok" and identity["simulated"] is False,
                    "The running candidate did not return its expected direct pod identity")
            require(responses["readiness"] == 404, "The candidate readiness check did not return HTTP 404")
            evidence.append(f"Candidate `{pod_name}` returned `{BAD_VERSION}` when called directly, "
                            "and Kubernetes reported it unready. Its readiness request returned HTTP 404.")
            slices = kubectl_json("get", "endpointslices", "-l", f"kubernetes.io/service-name={RELEASE}")
            ready_pods = {endpoint["targetRef"]["name"] for item in slices["items"]
                          for endpoint in item["endpoints"] if endpoint["conditions"].get("ready") is not False}
            require(pod_name not in ready_pods and len(ready_pods) == replicas,
                    f"Unexpected ready Service endpoints during upgrade: {sorted(ready_pods)}")
            evidence.append(f"The Service had {len(ready_pods)} ready endpoints during the upgrade. "
                            "The candidate was absent from that set.")
            events.append((time.time(), "readiness", "Readiness failure observed",
                           f"The candidate was unready and returned HTTP {responses['readiness']} on its readiness path. "
                           f"The Service still had {len(ready_pods)} ready endpoints."))

            output, _ = upgrade.communicate(timeout=90)
            markers["recovery"] = time.time()
            print(output.rstrip(), flush=True)
            require(upgrade.returncode != 0 and ("deadline exceeded" in output or "timed out" in output),
                    f"Expected Helm upgrade to fail on readiness timeout. Helm said: {output.strip()}")
            evidence.append(f"Helm upgrade and automatic rollback took "
                            f"{markers['recovery'] - markers['upgrade']:.1f} s.")

            run(*KUBECTL, "rollout", "status", f"deployment/{RELEASE}", "--timeout=35s", timeout=40)
            restored = deployment()
            history = helm_history()
            revisions = history[-3:]
            statuses = [revision["status"] for revision in revisions]
            require(statuses == ["superseded", "failed", "deployed"]
                    and revisions[0]["revision"] == original_revision["revision"]
                    and revisions[-1]["description"] == f"Rollback to {original_revision['revision']}",
                    f"Unexpected Helm history: {revisions}")
            require(restored["spec"]["template"] == template and helm_values() == original_values
                    and restored["status"].get("readyReplicas") == replicas
                    and restored["status"].get("updatedReplicas") == replicas,
                    "Automatic rollback did not restore the original template, values and ready replicas")
            events.append((markers["recovery"], "rollback", "Helm rollback completed",
                           f"Revision {revisions[1]['revision']} timed out. Helm deployed revision "
                           f"{revisions[-1]['revision']} by rolling back to revision {original_revision['revision']}."))
            events.append((time.time(), "restored", "Healthy replicas verified",
                           f"The original template and Helm values were restored. "
                           f"All {replicas} replicas were updated and ready."))
            for entry in revisions:
                evidence.append(f"Helm revision {entry['revision']} · {entry['status']} · {entry['description']}")
            evidence.append(f"Automatic rollback restored the saved pod template and Helm values, "
                            f"with {replicas} updated and ready replicas.")
            time.sleep(1.5)
            require(sampler.poll() is None, "The Service sampler exited early")
    finally:
        stop(upgrade)
        stop(sampler)

    samples = read_samples(path)
    for label, minimum in [("Baseline", 5), ("Upgrade and rollback", 20), ("After automatic rollback", 5)]:
        require(sum(phase(sample, markers) == label for sample in samples) >= minimum,
                f"Insufficient HTTP samples in {label}")
    require(all(sample.get("version") != BAD_VERSION for sample in samples),
            "The candidate answered sampled Service traffic")
    require(all(sample.get("healthy") and sample.get("version") == version for sample in samples),
            "Some Service samples failed or returned an unexpected release version")


def export_replay(path, samples, events):
    start = samples[0]["started"]
    aliases = {}
    requests = []
    for sample in samples:
        pod = sample.get("pod")
        requests.append({
            "atMs": round((sample["started"] - start) * 1000, 1),
            "durationMs": sample["ms"],
            "ok": bool(sample.get("healthy")),
            "httpStatus": sample.get("http"),
            "version": sample.get("version"),
            "replica": aliases.setdefault(pod, f"Replica {len(aliases) + 1}") if pod else None,
        })
    data = {
        "schemaVersion": 1,
        "source": {
            "runId": os.environ["GITHUB_RUN_ID"],
            "attempt": int(os.environ["GITHUB_RUN_ATTEMPT"]),
            "commit": os.environ["GITHUB_SHA"],
        },
        "startedAt": utc(start),
        "targetIntervalMs": round(INTERVAL * 1000),
        "events": [
            {"atMs": round((when - start) * 1000, 1), "kind": kind, "title": title, "detail": detail}
            for when, kind, title, detail in events
        ],
        "requests": requests,
    }
    Path(path).write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    print("ROLLBACK_REPLAY_JSON " + json.dumps(data, separators=(",", ":")), flush=True)


def main():
    markers = {}
    evidence = []
    events = []
    problem = None
    with tempfile.TemporaryDirectory() as temporary:
        log = Path(temporary) / "samples.jsonl"
        try:
            exercise(log, markers, evidence, events)
            if replay_path := os.getenv("ROLLBACK_REPLAY_EXPORT"):
                export_replay(replay_path, read_samples(log), events)
        except Exception as error:
            problem = str(error)
            raise
        finally:
            summarize(read_samples(log) if log.exists() else [], markers, evidence, problem)


if __name__ == "__main__":
    if sys.argv[1:] == ["--sample"]:
        sample_service()
    else:
        main()
