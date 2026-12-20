FROM node:24-alpine AS build

WORKDIR /app

RUN corepack enable
COPY web/package.json web/pnpm-lock.yaml web/pnpm-workspace.yaml ./
RUN pnpm install --frozen-lockfile

COPY web/ ./
RUN pnpm build

FROM nginx:alpine

ENV API_UPSTREAM=api:8000
ENV API_SCHEME=http
ENV API_RESOLVER=127.0.0.11
ENV PORT=8080
COPY web/nginx.conf /etc/nginx/templates/default.conf.template
COPY --from=build /app/dist /usr/share/nginx/html

RUN nginx -t

EXPOSE 8080
