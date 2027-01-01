#!/bin/sh
# Runs when the container starts. Behind a load balancer, all requests come from its address, so all people would
# share the limits for signing in, see app.inc. LOAD_BALANCERS are the addresses whose X-Forwarded-For is believed,
# with spaces between them. Anybody else could write a wrong address there.
set -euf

file=/etc/nginx/conf.d/load-balancers.conf
rm -f "$file"
[ -n "${LOAD_BALANCERS:-}" ] || exit 0

for address in $LOAD_BALANCERS; do
    case $address in
    *[!0-9a-fA-F.:/]*)
        echo "LOAD_BALANCERS: $address is not an IP address. Example: 10.0.10.11 10.0.10.12" >&2
        exit 1
        ;;
    esac
    echo "set_real_ip_from $address;" >> "$file"
done
echo "real_ip_header X-Forwarded-For;" >> "$file"
