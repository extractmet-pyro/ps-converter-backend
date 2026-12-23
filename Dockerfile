FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /srv
COPY requirements.txt constraints.txt ./
RUN pip install --no-cache-dir -r requirements.txt -c constraints.txt
COPY . .
RUN useradd -r -u 10001 twin && mkdir -p /data && chown twin /data
USER twin
ENV DATABASE_URL=sqlite:////data/ps_twin.db PORT=8000
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request,os;urllib.request.urlopen(f'http://127.0.0.1:{os.environ[\"PORT\"]}/health/ready',timeout=4)"
CMD ["sh","-c","uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --workers 1"]
