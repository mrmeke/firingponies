# The full image has the compiler libraries LightGBM needs; only the results are copied to the small one.
FROM python:3.13 AS build
WORKDIR /app
RUN pip install --no-cache-dir "uv>=0.9,<1"
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src ./src
RUN uv sync --frozen --no-dev --no-editable && mkdir /libs && cp /usr/lib/*-linux-gnu/libgomp.so.1 /libs/

FROM python:3.13-slim
WORKDIR /app
RUN useradd --uid 1000 --create-home app && mkdir data && chown app data
COPY --from=build /libs/libgomp.so.1 /usr/local/lib/
RUN ldconfig
COPY --from=build /app/.venv ./.venv
COPY alembic ./alembic
COPY alembic.ini ./
ENV PATH=/app/.venv/bin:$PATH PYTHONUNBUFFERED=1 FP_DATA_DIR=/app/data
USER app
EXPOSE 8000
CMD ["uvicorn", "firingponies.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
