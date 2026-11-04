
FROM python:3.12-slim

WORKDIR /app

# Install uv
RUN pip install --no-cache-dir uv

# Install dependencies
COPY pyproject.toml uv.lock ./

RUN uv sync --frozen

# Copy the project resources used by the backend and its tooling.
COPY . .

EXPOSE 8000

CMD ["uv", "run", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload-dir", "/app/app", "--reload-dir", "/app/prompts"]
