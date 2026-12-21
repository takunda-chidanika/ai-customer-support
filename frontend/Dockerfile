# Builds the Angular dashboard. In docker compose this container copies the build into the
# shared `dashboard` volume and exits; nginx then serves the files.
FROM node:24-alpine
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
RUN npm run build
CMD ["sh", "-c", "rm -rf /dist/* && cp -r /app/dist/dashboard/browser/. /dist/"]
