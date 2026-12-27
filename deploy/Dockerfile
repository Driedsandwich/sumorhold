FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
WORKDIR /app

COPY requirements.txt ./
RUN python -m pip install --no-cache-dir -r requirements.txt
COPY agent ./agent
COPY api ./api
COPY extract ./extract
COPY rules ./rules
COPY render ./render
COPY runs ./runs
COPY source ./source
COPY structure ./structure
COPY verify ./verify
COPY warden ./warden
COPY eval/run.py ./eval/run.py
COPY web ./web
COPY app_info.py pipeline.py mcp_server.py ./

USER 65532:65532
EXPOSE 8000
CMD ["sh", "-c", "exec uvicorn api.main:app --host 0.0.0.0 --port \"${PORT:-8000}\" --workers 1"]
