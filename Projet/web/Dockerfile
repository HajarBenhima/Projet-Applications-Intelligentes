# Interface Safety : construite avec Vite, servie par nginx.
# nginx transmet /api (dont le WebSocket de la webcam) et /health au conteneur de l'API :
# la page et l'API gardent la même adresse, le cookie de connexion fonctionne sans CORS.

FROM node:20-alpine AS build
WORKDIR /web
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN npm run build

FROM nginx:1.27-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /web/dist /usr/share/nginx/html
EXPOSE 80
HEALTHCHECK --interval=15s --timeout=3s --retries=3 CMD wget -qO- http://127.0.0.1/ >/dev/null || exit 1
