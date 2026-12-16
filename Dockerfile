FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY scripts/ scripts/
RUN ./scripts/get_data.sh
COPY src/ src/
COPY knowledge/ knowledge/
ENV PYTHONPATH=/app/src
EXPOSE 8000
# Pass the key at run time: docker run -e ANTHROPIC_API_KEY=... -p 8000:8000 genai-ops-analyst
CMD ["uvicorn", "opsanalyst.api:app", "--host", "0.0.0.0", "--port", "8000"]
