FROM node:18-slim AS frontend-build

WORKDIR /app
COPY package.json package-lock.json ./
RUN npm install
COPY frontend/ ./frontend/
COPY vite.config.js ./
RUN npm run build

FROM python:3.11-slim

WORKDIR /app

# Install Python deps
COPY backend/requirements.txt ./backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt

# Copy built frontend from first stage
COPY --from=frontend-build /app/dist ./dist

# Copy backend and supporting files
COPY backend/ ./backend/
COPY sample_scenes/ ./sample_scenes/

EXPOSE 8000

CMD ["/bin/sh", "-c", "cd backend && python3 -m uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000}"]
