FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app

RUN addgroup --system hpnet && adduser --system --ingroup hpnet hpnet
COPY server/requirements.txt /app/server/requirements.txt
RUN python -m pip install --disable-pip-version-check -r /app/server/requirements.txt
COPY server /app/server
COPY src/tools/vbdlis_excel_builder/docs/assets /app/src/tools/vbdlis_excel_builder/docs/assets
RUN chmod +x /app/server/entrypoint.sh && chown -R hpnet:hpnet /app

USER hpnet
EXPOSE 8000
ENTRYPOINT ["/app/server/entrypoint.sh"]
