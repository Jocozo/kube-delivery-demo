import os

os.environ.setdefault("KUBE_DEMO_SIMULATE", "true")
os.environ.setdefault("SIMULATED_REPLICAS", "3")
os.environ.setdefault("APP_VERSION", "preview")
os.environ.setdefault("QUIET_HTTP_LOGS", "true")

from app import serve


if __name__ == "__main__":
    serve(host="127.0.0.1", port=int(os.getenv("PORT", "4173")))
