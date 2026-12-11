FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /opt/infrawatch

COPY pyproject.toml README.md ./
COPY app ./app
COPY agent ./agent

RUN python -m pip install --no-cache-dir . \
    && groupadd --system infrawatch \
    && useradd --system --gid infrawatch --home-dir /nonexistent \
        --shell /usr/sbin/nologin infrawatch \
    && chmod -R a+rX /opt/infrawatch

USER 10001:10001

CMD ["python", "-m", "agent.main"]
