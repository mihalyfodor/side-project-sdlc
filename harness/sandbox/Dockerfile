# opencode sandbox container.
#
# Deliberately does NOT install git: the sandbox must not be able to reach
# arbitrary remotes or mutate VCS state. Python3 + pytest are installed so the
# agent can run tests for the target project mounted at /workspace.
FROM node:22-slim

# python3 + pytest for target-project test tooling. curl/wget kept for the
# isolation verification steps and healthchecks. git intentionally omitted.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        python3 \
        python3-pip \
        curl \
        wget \
        ca-certificates \
    && pip3 install --no-cache-dir --break-system-packages pytest \
    && rm -rf /var/lib/apt/lists/*

RUN npm install -g opencode-ai

# Global opencode config: proxy-backed provider, permissions allow-all.
# opencode reads global config from ~/.config/opencode/opencode.json.
COPY opencode.json /root/.config/opencode/opencode.json

RUN mkdir -p /workspace
WORKDIR /workspace

EXPOSE 4096

CMD ["opencode", "serve", "--hostname", "0.0.0.0", "--port", "4096"]
