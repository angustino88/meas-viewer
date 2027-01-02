# pg_dump uses the same PostgreSQL major version as the pgvector server.
FROM postgres:19-alpine
RUN apk add --no-cache ca-certificates rclone tzdata \
 && adduser -D -u 10001 app && mkdir /data && chown app:app /data
COPY infra/backup.sh /usr/local/bin/backup
# A checkout on Windows can have other line ends.
RUN sed -i 's/\r$//' /usr/local/bin/backup && chmod 755 /usr/local/bin/backup
# The files of the recordings belong to this user, see backend.Dockerfile.
USER app
ENTRYPOINT ["backup"]
CMD ["schedule"]
