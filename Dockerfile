FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
    texlive-xetex texlive-latex-extra texlive-lang-chinese texlive-lang-japanese \
    texlive-lang-korean texlive-lang-arabic texlive-lang-other \
    fonts-noto-core fonts-noto-cjk fontconfig && rm -rf /var/lib/apt/lists/*
WORKDIR /workspace
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
COPY static ./static
COPY .env.example .env.example
RUN useradd -m paper && mkdir -p /workspace/data && chown -R paper:paper /workspace
USER paper
EXPOSE 8765
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8765"]
