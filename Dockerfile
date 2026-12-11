FROM python:3.12-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg ca-certificates \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
RUN pip install --no-cache-dir "yt-dlp>=2026.10.21"
COPY vidgrab.py ./

ENV PORT=8000
EXPOSE 8000
CMD ["python", "vidgrab.py"]
