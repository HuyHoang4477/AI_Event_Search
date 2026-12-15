FROM python:3.12-slim

WORKDIR /app

# OpenMP runtime required by XGBoost (T1046 / T1110 UBJSON models) on Debian slim.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

# Install uv
RUN pip install --no-cache-dir uv

# Install backend + ML dependencies (xgboost, scikit-learn, pandas, joblib)
COPY pyproject.toml uv.lock ./

RUN uv sync --frozen --group ml

# Copy the project resources used by the backend and its tooling.
COPY . .

EXPOSE 8000

CMD ["uv", "run", "--no-sync", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload-dir", "/app/app", "--reload-dir", "/app/prompts"]
