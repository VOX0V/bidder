FROM node:20-alpine AS ui
WORKDIR /ui
RUN npm install tabulator-tables@6.3.0 --no-audit --no-fund \
 && mkdir /vendor \
 && cp node_modules/tabulator-tables/dist/js/tabulator.min.js node_modules/tabulator-tables/dist/css/tabulator.min.css /vendor/

FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app/ /app/
COPY --from=ui /vendor /app/vendor
ENV BIDDER_DB=/data/bidder.db BIDDER_CONFIG=/data/fields.yml
VOLUME /data
EXPOSE 8000
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
