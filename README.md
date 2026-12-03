# django-container

[![Build Status](https://github.com/uw-it-aca/django-container/workflows/Build%2C%20Test/badge.svg)](https://github.com/uw-it-aca/django-container/actions)
[![GitHub release](https://img.shields.io/github/release/uw-it-aca/django-container.svg)](https://github.com/uw-it-aca/django-container/releases)
![Python versions](https://img.shields.io/badge/python-3.12-blue.svg)
A configurable container for deploying Django applications


## Serving HTTP: gunicorn + nginx sidecar

**Breaking change:** the image no longer contains nginx or supervisor and, outside
`ENV=localdev`, no longer serves HTTP on `$PORT`. It runs only gunicorn, bound
to the unix socket `/var/run/gunicorn/gunicorn.sock`. In Kubernetes, an nginx
sidecar added by [django-production-chart](https://github.com/uw-it-aca/django-production-chart)
(`proxyServer.enabled: true`) shares that socket directory and serves the app on
`proxyServer.servicePort` (default 8080). This applies to all releases >= 4.0.0, however
3.0 releases will be maintained and available during the transition period. 

Things that used to rely on the image answering on port 8000 (CI smoke tests,
`docker run -p 8000:8000`, ad-hoc compose files) need either `ENV=localdev`
(Django `runserver`, TCP on `$PORT`) or the compose setup below.

CI that needs to talk to the app (smoke tests, health checks) should do so over
the unix socket, not HTTP on a port. For example, inside the container, connect
to `/var/run/gunicorn/gunicorn.sock` with a plain `GET`. The
`uw-it-aca/actions/django-container-smoke-test` action does this when given
`unix-socket: /var/run/gunicorn/gunicorn.sock` and a path as `health-check-url`.
The image has no curl.

### Migrating an app

- **Static files and extra locations:** the app's `docker/locations.conf` is no
  longer read by the image. Move its contents to `proxyServer.locations` in the
  app's chart values. Paths outside `/static` that come from the app image
  (for example `/app/<app>/templates/...`) go in `proxyServer.appImagePaths`;
  they are mounted into nginx from the app image, not copied.
- **`/media`:** set `proxyServer.media.enabled` (with `storageSize`) for a shared
  volume mounted in both containers.
- **Readiness:** the chart's nginx answers liveness itself and proxies readiness
  to the app (`proxyServer.readinessAppPath`). `/scripts/ready.sh` now only
  reports whether the gunicorn socket exists.
- **Shutdown:** `/scripts/prestop.sh` sends SIGTERM to the gunicorn master.
- **Custom `start.sh` hooks:** `app_start.sh` still runs before gunicorn; it no
  longer needs to (and cannot) configure nginx.

### Testing with docker compose

`docker-compose.yaml` reproduces the pod: gunicorn in the app container and the
same nginx in a second container, sharing the socket volume. The app's
`/static` is mounted into nginx as an image volume, and `compose/nginx.conf`
mirrors the chart's default config.

```
APP_IMAGE=myapp:latest APP_ENV_FILE=./app.env \
APP_LOCATIONS_CONF=./docker/locations.conf docker compose up
```

The app env must not set `ENV=localdev`, which starts `runserver` instead of
gunicorn. The app is then served at http://localhost:8080 (`PROXY_PORT` to change).
Keep `compose/nginx.conf` in sync with the chart's `templates/_proxy_server.tpl`.

### Debugging

Since this image has limited tooling installed (no curl, no package manager, etc),
`kubectl exec` will no longer provide any meaningful ability to inspect or troubleshoot
in a running pod. Instead, attach an ephemeral debug container with `kubectl debug`,
using the `django-debug-container` image built from this repo (Ubuntu 24.04 with
`curl`, `ps`, `dig`, `psql`, `jq`, `lsof`, `strace` and similar). `--target` puts it in
the app container's process namespace, so it can see gunicorn's processes and, through
`/proc/<pid>/root`, the app container's filesystem:

```
# Find the pod and the name of the app container
kubectl get pods -n <namespace>
kubectl get pod <pod> -n <namespace> -o jsonpath='{.spec.containers[*].name}'

# Start a shell alongside it
kubectl debug -it <pod> -n <namespace> \
  --image=<registry>/django-debug-container:<version> \
  --target=<app-container> --profile=general -- bash
```

Inside the debug container:

```
ps aux                                   # gunicorn master and workers
ls /proc/<gunicorn-pid>/root/app/        # the app container's filesystem
tr '\0' '\n' < /proc/<gunicorn-pid>/environ   # its environment
curl --unix-socket /proc/<gunicorn-pid>/root/var/run/gunicorn/gunicorn.sock \
  http://localhost/<path>                # hit the app directly, bypassing nginx
```

Notes:

- The debug image runs as `acait` (uid 1000), the same user as the app. Pods
  run as non-root, so `kubectl debug` warns that some capabilities granted by
  the debug profile may not work; that's expected. Running as the app's
  user is what lets the debug container read `/proc/<pid>/root`, the
  environment and the gunicorn socket. There is no root, so tools can't be
  installed at runtime: add them to the `django-debug-container` stage of the
  `Dockerfile` instead.
- Ephemeral containers can't be removed. After you exit, the debug container
  stays in the pod (stopped) until the pod is replaced, and its logs hold
  everything typed and printed in the session, including any secrets from
  the environment, readable with `kubectl logs <pod> -c <debugger-name>`.
  When you're done, replace the pod:
  `kubectl delete pod <pod> -n <namespace>` (the Deployment recreates it) or
  `kubectl rollout restart deployment/<name> -n <namespace>`.
- A crash-looping app container has no process to attach to, and the
  `/proc/<pid>/root` view disappears each time it restarts. Start with
  `kubectl logs <pod> -c <app-container> --previous`, and reproduce locally
  with the compose setup above if the logs aren't enough.

Locally, the docker equivalent is to join the running container's PID and
network namespaces:

```
docker build --target django-debug-container -t django-debug-container .
docker run --rm -it --pid=container:<container> --network=container:<container> \
  django-debug-container
```
