FROM python:3.12-slim
WORKDIR /service
COPY pyproject.toml uv.lock ./
COPY app app
COPY scripts scripts
RUN pip install --no-cache-dir uv && uv sync --frozen --no-editable && useradd --create-home intake
ENV PATH="/service/.venv/bin:$PATH"
USER intake
CMD ["uvicorn", "app.agent:app", "--host", "0.0.0.0", "--port", "8000"]
