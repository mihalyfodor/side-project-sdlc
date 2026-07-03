# opencode sandbox

A locked-down container that runs `opencode` with all permissions skipped, whose
**only** network reachability is a proxy container. The proxy holds the OpenRouter
API key and forwards OpenAI-compatible requests upstream. opencode never sees the
key and cannot reach the internet directly, so a compromised/misbehaving agent
cannot exfiltrate the workspace or the key.

## Layout

```
harness/sandbox/
├── Dockerfile          # opencode container (node:22-slim; no git; python3 + pytest)
├── opencode.json       # opencode config: proxy-backed provider, permissions allow-all
├── docker-compose.yml  # proxy + opencode + gateway, network isolation
├── .env                # OPENROUTER_API_KEY=...  (gitignored, never printed)
├── README.md
└── proxy/
    ├── app.py          # starlette + httpx reverse proxy, injects the API key
    └── Dockerfile      # python:3.12-slim, uvicorn
```

## How it works

### The proxy (`proxy/app.py`)

- Listens on `:8000`.
- `GET /healthz` → `{"status":"ok","key_configured":true}`.
- `/*/v1/*` (any method) → forwards to `https://openrouter.ai/api/v1/*`.
  - **Strips** any inbound `Authorization` header and injects
    `Authorization: Bearer $OPENROUTER_API_KEY` from the environment.
  - Streams the upstream response through unbuffered, so SSE
    (`stream: true` chat completions) works.
- The key is read from `OPENROUTER_API_KEY`, supplied via `env_file: .env`. It
  lives only in the proxy container's environment — never in opencode, never in
  the config, never on disk in this repo.

### opencode container (`Dockerfile`)

- Base `node:22-slim`, `npm i -g opencode-ai`.
- **git is deliberately not installed** — the sandbox must not touch VCS or reach
  arbitrary remotes.
- `python3` + `pytest` installed via apt/pip for running the target project's tests.
- `/workspace` is the working dir; the host scratch dir is mounted there.
- Runs `opencode serve --hostname 0.0.0.0 --port 4096` (flags verified against
  `opencode serve --help` in the built image).

### opencode config (`opencode.json`)

Copied into the image at `/root/.config/opencode/opencode.json` — the global
config path opencode reads (`~/.config/opencode/opencode.json`). We use the global
path rather than a project `opencode.json` so the mounted target workspace is not
polluted. It declares:

- A single custom provider `proxy` using `npm: "@ai-sdk/openai-compatible"` with
  `options.baseURL: "http://proxy:8000/v1"` and a **dummy** `apiKey` (the real key
  is injected by the proxy, so opencode only needs a non-empty placeholder).
- `model: "proxy/deepseek/deepseek-chat"`.
- `permission: { edit: allow, bash: allow, webfetch: allow }` — allow-all, which
  is safe because the container is sandboxed.

To change the model, edit `opencode.json` (and, if desired, add the model id to
the provider's `models` map) and rebuild.

### Networking (`docker-compose.yml`)

```
host ─(127.0.0.1:4096)─▶ gateway ─(internal)─▶ opencode ─(internal)─▶ proxy ─▶ openrouter.ai
                         [int+egr]              [internal]             [int+egr]
```

Two networks:

- `internal` — `internal: true`, so **no container on it can reach the internet**.
  opencode is attached to this network **only**.
- `egress` — a normal bridge; the only route to `openrouter.ai`. The proxy joins
  it functionally; the gateway joins it only to be publishable.

**Why a `gateway` container?** On Docker Desktop we empirically confirmed two
constraints that directly conflict for opencode (which must be both host-reachable
*and* egress-blocked):

1. A container attached **only** to an `internal: true` network **cannot publish a
   host port** — host→container DNAT is dropped (`docker inspect` shows the
   published port list empty, and `curl 127.0.0.1:4096` returns `000`).
2. `internal: true` is the **only** reliable way to block egress in this
   environment. The `com.docker.network.bridge.enable_ip_masquerade=false` trick
   does **not** block egress inside Docker Desktop's VM (a test container on such a
   bridge still reached the internet).

So opencode stays on `internal` only (no egress, no published port), and a tiny
stateless `socat` TCP forwarder (`gateway`, image `alpine/socat`) sits on
`internal` + `egress`, publishes `127.0.0.1:4096`, and pipes raw TCP to
`opencode:4096`. The gateway holds no secrets; that it has internet access is
irrelevant — it only forwards to opencode. Raw TCP forwarding preserves HTTP/1.1
and SSE streaming.

## Running

```sh
cd harness/sandbox
export WORKSPACE_DIR=/absolute/path/to/target/project   # mounted at /workspace
docker compose up -d
# harness talks to opencode at http://127.0.0.1:4096
docker compose down
```

`WORKSPACE_DIR` is required (compose errors out if unset). `.env` must contain
`OPENROUTER_API_KEY=...`.

## Isolation verification

Built both images, brought the stack up with a scratch `WORKSPACE_DIR`, and ran
the checks below. Actual outputs (Docker 29.5.3, Docker Desktop / Mac):

```
$ docker compose ps --format 'table {{.Name}}\t{{.Status}}\t{{.Ports}}'
NAME                 STATUS                    PORTS
sandbox-gateway-1    Up 10 seconds             127.0.0.1:4096->4096/tcp
sandbox-opencode-1   Up 11 seconds             4096/tcp
sandbox-proxy-1      Up 17 seconds (healthy)   8000/tcp

# A: opencode -> proxy /healthz  (expect ok)
$ docker exec sandbox-opencode-1 wget -qO- http://proxy:8000/healthz
{"status":"ok","key_configured":true}

# B1: opencode direct HTTPS to openrouter  (expect FAIL)
$ wget -T5 -qO- https://openrouter.ai/  ->  wget_exit=4     # network unreachable

# B2: opencode DNS resolution of openrouter.ai  (expect FAIL)
$ getent hosts openrouter.ai            ->  dns_exit=2      # cannot resolve

# B3: opencode reach public IP 1.1.1.1  (expect FAIL)
$ wget -T5 -qO- http://1.1.1.1/         ->  ip_exit=4       # network unreachable

# C: host -> 127.0.0.1:4096 opencode API  (expect 200)
$ curl -s -m8 http://127.0.0.1:4096/config -o /dev/null -w '%{http_code}'
config_http=200

# D: tooling
$ command -v git     -> git ABSENT (good)
$ command -v pytest  -> pytest present (good)

# E: chat completion through proxy, from INSIDE opencode container  (expect a reply)
$ docker exec sandbox-opencode-1 wget -qO- --post-data='{"model":"deepseek/deepseek-chat","max_tokens":16,"messages":[{"role":"user","content":"Reply with just the word PONG"}]}' http://proxy:8000/v1/chat/completions
{... "message":{"role":"assistant","content":"PONG",...},
 "usage":{"prompt_tokens":10,"completion_tokens":3,"total_tokens":13,...}}

# F: inbound Authorization header is stripped/overridden
#    (send "Authorization: Bearer BOGUS_SHOULD_BE_STRIPPED" — still succeeds)
$ ... --header='Authorization: Bearer BOGUS_SHOULD_BE_STRIPPED' ...
{... "message":{"role":"assistant","content":"...",...}}    # 200, real key was used

# G: SSE streaming through proxy (stream:true)  (expect data: chunks)
$ ... --post-data='{..."stream":true,...}' ...  | grep -c '^data:'
sse_data_lines=13
```

Summary: opencode reaches the proxy (A) and can run real completions through it
(E, F, G) but has **no** direct internet — no HTTPS, no DNS, no raw IP egress (B1–B3);
the host reaches the opencode API on `127.0.0.1:4096` (C); git is absent, pytest
present (D); inbound auth headers are stripped and the real key is injected server-side (F).
```
