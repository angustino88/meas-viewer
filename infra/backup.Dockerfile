# pg_dump must not be older than the server, so this is the same image as "postgres" in docker-compose.dev.yml.
FROM postgres:18-alpine
RUN apk add --no-cache ca-certificates rclone tzdata \
 && adduser -D -u 10001 app && mkdir /data && chown app:app /data
COPY infra/backup.sh /usr/local/bin/backup
# A checkout on Windows can have other line ends.
RUN sed -i 's/\r$//' /usr/local/bin/backup && chmod 755 /usr/local/bin/backup
# The files of the recordings belong to this user, see backend.Dockerfile.
USER app
ENTRYPOINT ["backup"]
CMD ["schedule"]
