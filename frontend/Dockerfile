FROM node:22-alpine AS dependencies
WORKDIR /app
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund

FROM node:22-alpine AS build
WORKDIR /app
ENV NEXT_TELEMETRY_DISABLED=1
COPY --from=dependencies /app/node_modules ./node_modules
COPY frontend/ ./
RUN npm run build

FROM node:22-alpine AS runtime
WORKDIR /app
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 HOSTNAME=0.0.0.0 PORT=3000
RUN addgroup -S choridngo && adduser -S choridngo -G choridngo
COPY --from=build --chown=choridngo:choridngo /app/.next/standalone ./
COPY --from=build --chown=choridngo:choridngo /app/.next/static ./.next/static
COPY --from=build --chown=choridngo:choridngo /app/public ./public
USER choridngo
EXPOSE 3000
CMD ["node", "server.js"]
