FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg espeak-ng fonts-dejavu-core && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir -r requirements.txt && useradd -m appuser
COPY app.py worker.py portfolio.py test_worker.py office.py media.py voice.py telegram_bot.py captions.py research.py production.py test_production.py render_center.py planner.py generation_center.py publication_center.py neural_voice.py studio_ui.py command_center.py flow_handoff.py studio_flow.py test_studio_flow.py local_engine.py mac_motion.py ai_edit.py quality.py .
USER appuser
EXPOSE 8000
CMD ["uvicorn","app:app","--host","0.0.0.0","--port","8000"]
