# Use the supported Python runtime and a pinned uv binary.
FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.13.13 /uv /usr/local/bin/uv
# Run installation, build, and serving commands from the project directory.
WORKDIR /app
# Build/runtime defaults contain only synthetic public evidence.
ENV PORTFOLIO_KNOWLEDGE_DIR=/app/examples/knowledge
# Cache dependency installation separately from changes to project source.
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-install-project --no-dev
# Copy the filtered checkout and build the static website without NVIDIA calls.
COPY . .
RUN uv sync --locked --no-dev && uv run mkdocs build --strict
# Serve the generated site on the container port mapped by docker run.
EXPOSE 8000
CMD ["uv", "run", "--no-sync", "python", "-m", "http.server", "8000", "--bind", "0.0.0.0", "--directory", "site"]
