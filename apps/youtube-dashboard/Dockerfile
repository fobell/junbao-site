FROM python:3.13-slim
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends tzdata ca-certificates && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY server.py public_pages.py index.html ui.js style.css ./
USER 10001:10001
CMD ["python","-B","server.py"]
