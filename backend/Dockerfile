FROM python:3.11-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

COPY backend/requirements.txt /app/backend/requirements.txt
RUN pip install --no-cache-dir -r /app/backend/requirements.txt

# Live inference (POST /api/query, POST /api/runs) needs the RAG pipeline deps
# (faiss, sentence-transformers, llama-cpp-python). They are large, so they are
# opt-in: build with INSTALL_PIPELINE_DEPS=1 on the demo machine.
ARG INSTALL_PIPELINE_DEPS=0
COPY requirements.txt /app/requirements.txt
RUN if [ "$INSTALL_PIPELINE_DEPS" = "1" ]; then \
      apt-get update && apt-get install -y --no-install-recommends build-essential cmake && \
      pip install --no-cache-dir -r /app/requirements.txt && \
      apt-get purge -y build-essential cmake && apt-get autoremove -y && rm -rf /var/lib/apt/lists/*; \
    fi

COPY backend /app/backend
COPY src /app/src
COPY scripts /app/scripts

EXPOSE 8000

CMD ["uvicorn", "backend.app.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload"]
