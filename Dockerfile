# Diep Arena 실시간 서버
#   docker build -t diep-arena .
#   docker run -p 8080:8080 -e BOTS=8 diep-arena
# Cloud Run 에도 그대로 올라간다 (WebSocket 기본 지원, 주소가 *.run.app).
FROM node:20-alpine

WORKDIR /app

# 의존성 먼저 (레이어 캐시)
COPY server/package.json server/package-lock.json* ./server/
RUN cd server && npm install --omit=dev --no-audit --no-fund

# 서버 + 클라이언트/공유 시뮬레이션
COPY server ./server
COPY src ./src

ENV PORT=8080 NODE_ENV=production
EXPOSE 8080

# 컨테이너 헬스체크
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s \
  CMD wget -qO- http://127.0.0.1:8080/health || exit 1

CMD ["node", "server/index.js"]
