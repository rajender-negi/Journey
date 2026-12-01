FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY refund_agent ./refund_agent
COPY seed ./seed
COPY evals ./evals
RUN useradd -m app && chown -R app /app
USER app
EXPOSE 8000
CMD ["sh", "-c", "python -m refund_agent.seed && uvicorn refund_agent.api:api --host 0.0.0.0 --port 8000"]
