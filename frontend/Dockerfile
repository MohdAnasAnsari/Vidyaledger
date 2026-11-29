# syntax=docker/dockerfile:1
# Dev image for docker compose only. Production is built and served by Vercel.
FROM node:24.22.3-trixie-slim AS dev
WORKDIR /app
COPY package.json package-lock.json .npmrc ./
RUN --mount=type=cache,target=/root/.npm npm ci
COPY . .
EXPOSE 5173
CMD ["npm", "run", "dev", "--", "--host", "0.0.0.0"]
