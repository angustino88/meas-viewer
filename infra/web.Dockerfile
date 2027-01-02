FROM node:22-alpine AS build
WORKDIR /src
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ .
# The user manual and the page for developers are pages of the tool. The address is the same as in the project, seen from here.
COPY docs/manual/manual.md /docs/manual/
COPY docs/manual/pictures /docs/manual/pictures
COPY docs/developer/README.md /docs/developer/
COPY docs/developer/pictures/recording.png /docs/developer/pictures/
COPY docs/design/pictures/technology.png docs/design/pictures/load-balancer.png /docs/design/pictures/
RUN npm run build

FROM nginx:1.31-alpine
COPY infra/nginx/app.inc /etc/nginx/app.inc
COPY infra/nginx/backend.conf /etc/nginx/conf.d/
COPY infra/nginx/http.conf /etc/nginx/conf.d/default.conf
COPY --chmod=755 infra/nginx/load-balancers.sh /docker-entrypoint.d/
COPY --from=build /src/dist /usr/share/nginx/html
