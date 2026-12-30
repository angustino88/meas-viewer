# Design: Meadas on several servers

Status: **a proposal. Nothing of it is built.** The parts marked as tested were tried with the real API of Meadas, see [What was tested](#what-was-tested).

It is for people who decide about servers, and for those who build and run them. Today, Meadas runs on one PC with Docker Compose, see `README.md` (**Many people at once**).

Contents: [In short](#the-proposal-in-short) · [When](#when-it-is-needed) · [What was tested](#what-was-tested) · [What stands in the way](#what-stands-in-the-way-today) · [Parts](#the-parts) ·
[Failures](#what-happens-when-something-fails) · [Updates](#updates-while-people-work) · [Security](#security) · [Monitoring](#monitoring) · [Servers](#servers-and-sizes) · [Steps](#steps-to-build-it) ·
[Not chosen](#what-was-not-chosen) · [Decisions](#decisions-that-are-needed) · [Configuration](#the-configuration)

## The proposal in short

1. **Two small load balancers with one address.** HAProxy chooses a server, and keepalived moves the address to the second one when the first one fails.
2. **Two or more equal app nodes behind them.** Each has the containers `web` and `backend` of today. For more people, add one.
3. **The same recording goes to the same node**, as long as this node is not much busier than the others. Its samples are then already unpacked there.
4. **The data moves out of the app nodes:** PostgreSQL and Redis to a server of their own, the recordings to a shared storage (NFS). Workers get their own servers.
5. **Before that, Meadas needs seven small changes.** The most important ones are a health check that notices a broken node, and a local folder for the unpacked samples. They do no harm on one PC.

Meadas is a good fit for this. The API keeps nothing in its memory that it cannot get again: sign-ins, rights, jobs and the state of people who work together are in PostgreSQL. So **nobody has to be tied to one server**.

![The architecture with load balancer, app nodes, data and workers](pictures/load-balancer.png)

The picture is drawn with [draw.io](https://app.diagrams.net): [load-balancer.drawio](pictures/load-balancer.drawio). To change it, open the file there, save it, and export it with **File > Export as > PNG** (zoom 200%) over the picture.

## When it is needed

More servers also mean more work: updates, certificates, monitoring and a storage that must not fail. So do the cheaper things first.

| Sign | What helps |
|---|---|
| Views are slow, and the PC has fewer than 8 cores or 64 GB | A bigger PC |
| New files wait long until they are ready | Workers on their own server. This needs the shared storage, but no load balancer |
| In the [load test](../../README.md#load-test), **Zoom, 95%** is above 1 s with the number of people that you expect | This design |
| The CPU is above 70% for most of the working day | This design |
| Nobody can work during an update or when the PC fails, and this is not acceptable | This design, also with few people |

The limits of 1 s and 70% are a proposal. Nobody has measured yet how many people one server of yours can take, and this number decides everything else: run the load test on it first.

## What was tested

Three app nodes with the real API and nginx, one worker, PostgreSQL and Redis ran behind HAProxy 2.8, on one machine with 4 cores. 30 people zoomed, read values and looked at whole recordings. The [configuration below](#the-configuration) is what came out of it: it was tried with HTTPS, a node that was killed, the sign-ins and the routing. The other tests ran with earlier versions of it.

| Test | Result |
|---|---|
| A node is killed while 30 people work, in two runs | **0 of 1,043** requests failed. HAProxy sent the open ones to another node |
| A node is updated: drained, stopped, started, used again | **0 of 522** requests failed |
| A node is killed in the middle of a part of an upload (132 MB) | The part was sent again to another node. The file on the server is the same, byte by byte |
| Both load balancers get requests for the same 9 recordings | They choose the same nodes, although they do not know each other |
| 50 people ask for the same new view of a whole recording at once | On one fixed node 389 ms, spread over three nodes about 170 ms. So a node needs a limit |
| A view of 10 minutes with 16 signals of 1,000 Hz | 37 ms on a node that has the samples unpacked, 248 ms on one that has not |
| Redis is off | People can work, and uploads finish. New files wait for their conversion |
| Page files of a new version that only one of three nodes has | 20 of 30 requests failed. With `retry-on 404`: 0 of 30 |

**Not tested**, because it needs real servers:

- **How much faster** several servers are. All nodes shared one PC and one disk here, so routing by recording made no difference to the speed in this test. The 37 and 248 ms show why it should with own disks
- **The shared storage (NFS).** This is the largest open risk, see [step 1](#steps-to-build-it)
- Moving the address between two load balancers. Only the configuration was checked
- That jobs from the time without Redis go on when it is back. The code does this, see `reconcile` in `services/jobs.py`

## What stands in the way today

| | Problem | Found in | Change |
|---|---|---|---|
| 1 | **The health check says "ok" when the database is off, and when the data folder is missing.** A load balancer would go on sending people to a broken node. Tested | `/api/health` in `main.py` | A new `/api/ready`: 200 only if PostgreSQL answers within 1 s and the shared folder is there. `/api/health` stays for Docker |
| 2 | **Unpacked samples are in the data folder.** On NFS, each first read of them would go over the network, and all nodes would share one limit | `storage/local.py`, `query/unpacked.py` | A new setting `LOCAL_DIR` for what only one node needs: unpacked samples, files of DuckDB, exports, and Git. Without it, all stays as today. `tmp` stays next to the recordings, because files are moved from there in one step |
| 3 | After that, a deleted recording leaves unpacked samples on the **other** nodes | `delete_measurement` | Each node removes what belongs to no recording any more, every hour |
| 4 | **Sign-ins:** nginx only sees the address of the load balancer, so everybody shares one limit. Of 30 people who signed in at once, 19 were refused. Tested | `limit_req_zone` in `infra/nginx` | `set_real_ip_from` with the addresses of the load balancers. Then 0 of 30. Each node counts for itself, so the limit is multiplied by the nodes |
| 5 | **Database connections:** each process of the API opens up to 40, so 160 for each node, and PostgreSQL allows 200 | `core/db.py` | `max_connections=600` for up to 3 nodes, with more memory for PostgreSQL. From 4 nodes on, PgBouncer 1.22 or newer |
| 6 | **A job waits up to 6 hours when Redis has lost its message.** This can also happen today, after a crash of Redis. Tested | `reconcile` in `services/jobs.py` | Send it again after 10 minutes if no worker has started it and the queue is empty. A job that is sent twice only runs once. Also `--appendonly yes` for Redis |
| 7 | An update cuts off requests after 10 s, such as exports and uploads | `docker-compose.dev.yml` | `stop_grace_period: 5m` for `backend` |

Also to know, without a change in the code:

- **AI:** each process sends up to 8 questions at once to the AI endpoint and works on `AI_BACKGROUND` questions. Three nodes with 4 processes can send 96. Ask who runs the endpoint, or lower `AI_BACKGROUND`.
- **Clocks:** jobs, control in **Collaborate** and sign-ins compare times from different servers. All of them need the same time server (chrony).
- **`beat` must only run once.** It starts the cleanup and the e-mails. It runs on worker node 1, and the monitoring has to notice when it stops.

## The parts

### Load balancer

HAProxy on two small servers. Each has all it needs, and they share no state. keepalived gives one of them the address that the DNS name leads to.

**Which node gets a request:**

| Request | Node | Why |
|---|---|---|
| `/api/v1/measurements/<ID>/…`, uploads, `/api/v1/code/<ID>/…` | Always the same for this ID (consistent hashing), but at most 1.5 times the average load | Samples are unpacked there. 80 of the 83 addresses below `/measurements` have the ID in them |
| All other requests to the API | The one with the fewest open requests | Lists, rights and settings come from PostgreSQL |
| `/assets/…` | In turn. If a node does not have the file, the next one | During an update, nodes have different versions |

When a node is added or fails, only the recordings of this node move. The limit of 1.5 is there for a recording that everybody looks at.

**What is sent again** when a node does not answer: everything that only reads, and everything that has not reached the node yet. Something that writes is never sent twice by the load balancer. The browser repeats the parts of an upload by itself, which is safe because each part has a checksum.

**Times:** a load balancer often gives up after 30 or 60 s, which would break the AI Assistant and the import of source code. HAProxy always waits a little longer than nginx on the node:

| | nginx | HAProxy |
|---|---|---|
| Normal requests | 120 s | 130 s |
| AI Assistant and knowledge | 240 s | 250 s |
| Source code | 900 s | 910 s |

### App nodes

The containers `web` and `backend` as today, with the same `.env` on each node and HTTPS from `docker-compose.prod.yml`. They differ only in their address. A fast SSD holds `LOCAL_DIR`. If it is lost, nothing is lost.

### Shared storage

Recordings and converted data are on NFS 4.2, mounted as `DATA_PATH` on all app and worker nodes. Meadas writes parts of a file at any position, renames files in one step, and keeps source code in small SQLite files. NFS 4 is made for this, so the code that reads and writes recordings can stay as it is. The SQLite files are the most sensitive part, because they need the locks of NFS. That is why one version of source code always goes to the same node.

```text
storage.example.com:/meadas  /srv/meadas  nfs4  vers=4.2,hard,noatime,lookupcache=positive  0 0
```

- `lookupcache=positive`: a node asks again for a file that was not there a moment ago. One node creates an upload, and another one can get its first part.
- `hard`: when the storage is away for a moment, requests wait. With `soft`, files could be damaged.
- The folder belongs to user ID 10001, as today.
- **The storage itself has to survive the failure of a disk and of a controller.** The load balancer cannot help here. A NAS of the company is better than a server that somebody builds for this.
- 10 Gbit/s between the nodes and the storage. With 1 Gbit/s, reading a 10 GB file takes at least 80 s, and all nodes share the line.

### PostgreSQL

One server first, then a second one in reserve with Patroni, which makes it the main one when the first one fails. If your company offers PostgreSQL as a service, use that. In addition to the dumps of today, archive the log of all changes (WAL), for example with pgBackRest. After a disaster, minutes of work are then missing and not a day.

### Redis

One is enough. It only carries the IDs of jobs, and the table `jobs` is the source of truth. When it is off, only new conversions wait.

### Workers

`worker-heavy` and `worker-light` as today, on their own servers. No change is needed for a second one: only one worker can take a job, whichever server it is on.

## What happens when something fails

| What fails | What people notice | Who repairs it | |
|---|---|---|---|
| An app node | Nothing in most cases. A download or an export has to be started again. The first view of its recordings is slower | HAProxy, within seconds | Tested |
| A load balancer | A pause of some seconds. Uploads go on | keepalived | Not tested |
| A worker | A conversion begins again after about 6 minutes, at most 3 times | The next worker | From the code |
| Redis | New files wait | Docker starts it again | Partly tested |
| PostgreSQL, one server | **Nobody can work** | A person | |
| PostgreSQL, with a second one | A pause of about a minute | Patroni | Not tested |
| The shared storage | **Nobody can open recordings** | The storage itself | |
| The whole building | **Nobody can work** | A person, from the backup | |

When no node is ready, HAProxy shows a page that says so, instead of an error of the browser.

## Updates while people work

1. **Database first:** `migrate` runs once, before the first node. The old version still works on the other nodes, so a migration may only **add** things. What is not used any more is removed one version later.
2. For each app node, one after the other:

   ```bash
   echo "set server by_id/node1 state drain" | socat - /run/haproxy/admin.sock   # on both load balancers
   ```

   Wait until it has no open requests, at most 5 minutes. Then update it, wait for `/api/ready`, and set it to `state ready`.
3. **Workers:** stop, update, start. A job that was cut off begins again.

A script does this, for example with Ansible, and stops at the first node that does not become ready. With two nodes, one alone has to be enough for the time of the update.

## Security

- **HTTPS on both ways:** from the browser to HAProxy, and from there to the nodes with a checked certificate. The cookie of the sign-in is never readable in the network.
- **Firewall:** people only reach the load balancers. The nodes only accept requests from these, and PostgreSQL, Redis and NFS only from app and worker nodes. Redis has no password today, and NFS trusts the address of a server.
- **The address of a person** (`X-Forwarded-For`) is set by HAProxy. What a browser says about itself is thrown away.
- **`/api/docs` and `/api/openapi.json` can be read without a login today.** They have no data, only the list of the API. HAProxy hides them.
- Unpacked samples on the app nodes are recordings too, so their disks need the same protection as the storage.

## Monitoring

HAProxy has numbers for Prometheus built in. Send an alarm when:

- a node is not ready for 2 minutes, or only one is left,
- **Zoom** or other reads take more than 1 s for 5% of the requests, for 10 minutes,
- more than 1% of the answers are errors (5xx),
- a job waits longer than 15 minutes, or `beat` has done nothing for 5 minutes,
- PostgreSQL uses 80% of its connections, or the second one is behind,
- the storage is 80% full, the last backup is older than a day, or the certificate ends in 30 days.

HAProxy gives each request an ID (`X-Request-ID`). With it in the logs of nginx and the API, one request can be followed through all servers.

## Servers and sizes

| Server | Cores | Memory | Disk |
|---|---|---|---|
| Load balancer | 2 | 4 GB | small |
| App node | 8 or more | 48 GB, with `BACKEND_MEMORY=40g`: 28 GB as today, and more for unpacked samples | SSD, 200 GB |
| Worker node | 8 | 32 GB | small |
| PostgreSQL and Redis | 4 | 16 GB | SSD, 200 GB |
| Shared storage | | | As much as today's data folder, and room to grow |

| Size | Load balancers | App nodes | Workers | Data | Servers |
|---|---|---|---|---|---|
| **Start** | 2 | 2 | 1 | 1 | **6** and the storage |
| **No single server may fail** | 2 | 3 | 2 | 2 PostgreSQL | **9** and the storage |

They can be virtual machines, but the two of each kind must not be on the same host.

**How many app nodes:** the people who work at the same time, divided by the people that one node can take in the load test, rounded up, **and one more**. An example with an invented number: 150 people, and 60 for each node, are 3 nodes and one more, so 4.

## Steps to build it

| Step | What | Done when |
|---|---|---|
| **0. Prepare** | The 7 changes, on the one PC of today. The load test on a real server | The tests pass, and the number of people for one node is known |
| **1. Storage** | NFS for one server. The load test again, an upload of 10 GB, and an import of source code | It is not more than 20% slower than the local disk. **If it is, stop here and choose another storage** |
| **2. Take apart** | PostgreSQL and Redis, and the workers, on their own servers | A backup was restored on them once |
| **3. Load balancer** | Two load balancers, two app nodes, monitoring, the script for updates | Each load balancer and app node was switched off once while people worked, and an update was done during the day |
| **4. No single point** | A second PostgreSQL with Patroni, a second worker, a third app node | The main PostgreSQL was switched off once, and everything went on |

After each step, Meadas is complete and can stay like this. Step 0 is worth it without the others.

**The way back** from step 3: let the DNS name lead to one app node. It has everything that is needed, as today.

## What was not chosen

| | Why not |
|---|---|
| **Kubernetes** | It is right when the company already runs it, or from about 10 servers on. Otherwise a small team has a second system to learn. This design can move there later: the containers, `/api/ready` and the routing stay the same |
| **nginx as the load balancer** | It can send a recording always to the same node, but without a limit, so a busy recording stays on one node. Active health checks were only in the paid version. Look again before step 3, because nginx moves such features into the free one |
| **A cookie that ties each person to a node** | It does not help Meadas, because the samples depend on the recording and not on the person. And everybody on a node is affected when it fails |
| **Each request to the next node in turn** | Each node would unpack the samples of all recordings |
| **S3 or MinIO for the recordings** | Meadas reads and writes parts of files in many places, so this would be a large change. NFS needs none |
| **Each node has its own recordings** | No shared storage, but when a node fails, nobody can open its recordings |
| **Load balancer of a cloud** | The recordings are inside the company today. In a cloud, its simple load balancer (TCP) replaces keepalived, and HAProxy stays |

## Decisions that are needed

1. **How many people** work at the same time, now and in two years?
2. **Is there a NAS** with NFS 4 and 10 Gbit/s that the IT department runs? Without it, the storage is the most expensive part.
3. **How long may Meadas be away** when a server fails, and how much work may be lost? This decides whether step 4 is needed.
4. **Does the company offer** a load balancer, PostgreSQL or Kubernetes as a service? Then use it instead of the own ones here.

## The configuration

Checked with HAProxy 2.8. Use a version with long support, such as 3.2. The names and addresses are examples, and `/api/ready` does not exist yet: the test used `/api/health` instead. `meadas.pem` is the certificate and its key in one file, and `maintenance.http` the whole answer, with its headers, for the time when no node is ready.

`haproxy.cfg`, the same on both load balancers:

```haproxy
global
    log stdout format raw local0
    maxconn 10000                 # needs 20,100 open files: "ulimits: nofile" in Compose
    stats socket /run/haproxy/admin.sock mode 600 level admin
    hard-stop-after 16m           # after a reload, long requests may end
    ssl-default-bind-options ssl-min-ver TLSv1.2

defaults
    mode http
    log global
    option httplog
    option redispatch 1           # the first retry already goes to another node
    retries 2
    timeout connect 3s
    timeout http-request 15s      # only the headers
    timeout http-keep-alive 60s
    timeout client 75s            # without a single byte: a slow upload may take longer
    timeout queue 30s
    timeout server 130s           # nginx on the node gives up after 120 s and can say why
    errorfile 503 /etc/haproxy/maintenance.http
    default-server slowstart 20s ssl verify required ca-file /etc/haproxy/ca.crt sni str(meadas.example.com) verifyhost meadas.example.com

frontend web
    bind :80
    bind :443 ssl crt /etc/haproxy/meadas.pem alpn h2,http/1.1
    http-request redirect prefix https://meadas.example.com code 301 unless { ssl_fc } { hdr(host) -i meadas.example.com }
    http-response set-header Strict-Transport-Security max-age=31536000
    unique-id-format %[uuid()]
    http-request set-header X-Request-ID %[unique-id]
    http-request set-header X-Forwarded-For %[src]        # replaces what a browser claims
    http-request deny deny_status 404 if { path_beg /api/docs /api/openapi.json }

    # The ID of a recording, of the upload that becomes one, or of a version of source code
    http-request set-var(txn.id) path,field(5,/) if { path_beg /api/v1/measurements/ }
    http-request set-var(txn.id) path,field(6,/) if { path_beg /api/v1/measurements/uploads/ }
    http-request set-var(txn.id) path,field(5,/) if { path_beg /api/v1/code/ }
    use_backend by_id if { var(txn.id) -m reg ^[0-9a-f]{32}$ }
    use_backend assets if { path_beg /assets/ }
    default_backend others

backend by_id
    balance hash var(txn.id)
    hash-type consistent sdbm avalanche
    hash-balance-factor 150       # no node gets more than 1.5 times its share
    # These read only, so another node can answer them. All else that writes is never sent twice.
    acl reads method GET HEAD
    acl reads path_reg ^/api/v1/measurements/[0-9a-f]{32}/(signals/(query|xy|[0-9a-f]{32}/(histogram|spectrum))|probes|statistics|samples/step)$
    retry-on conn-failure empty-response 502 503
    http-request disable-l7-retry unless reads
    # Longer than nginx on the node, see infra/nginx/app.inc
    http-request set-timeout server 250s if { path_sub /ai/ }
    http-request set-timeout server 910s if { path_beg /api/v1/code/ }
    option httpchk
    http-check send meth GET uri /api/ready ver HTTP/1.1 hdr Host meadas.example.com
    http-check expect status 200
    server node1 10.0.10.11:443 check inter 2s fall 3 rise 2 observe layer4 error-limit 5 on-error mark-down
    server node2 10.0.10.12:443 check inter 2s fall 3 rise 2 observe layer4 error-limit 5 on-error mark-down
    server node3 10.0.10.13:443 check inter 2s fall 3 rise 2 observe layer4 error-limit 5 on-error mark-down

backend others
    balance leastconn
    retry-on conn-failure empty-response 502 503
    http-request disable-l7-retry unless { method GET HEAD }
    http-request set-timeout server 250s if { path_beg /api/v1/knowledge/ }
    http-request set-timeout server 910s if { path_beg /api/v1/code/ }
    server node1 10.0.10.11:443 track by_id/node1
    server node2 10.0.10.12:443 track by_id/node2
    server node3 10.0.10.13:443 track by_id/node3

backend assets                    # during an update, only some nodes have the files of the new page
    balance roundrobin
    retries 3
    retry-on conn-failure empty-response 404 502 503
    server node1 10.0.10.11:443 track by_id/node1
    server node2 10.0.10.12:443 track by_id/node2
    server node3 10.0.10.13:443 track by_id/node3

frontend metrics                  # only reachable from the monitoring
    bind :8405
    http-request use-service prometheus-exporter if { path /metrics }
    http-request deny
```

`keepalived.conf` on load balancer 1. On the second one, `priority` is 100, and the two addresses are the other way round:

```text
global_defs {
    enable_script_security
    script_user nobody
}
vrrp_script haproxy {
    script "/usr/bin/curl --fail --silent --max-time 2 --output /dev/null http://127.0.0.1:8405/metrics"
    interval 2
    fall 2
    rise 2
    weight -20            # lower than the other one, so the address moves
}
vrrp_instance meadas {
    state BACKUP          # on both
    interface eth0
    virtual_router_id 51
    priority 110          # 100 on the second load balancer
    advert_int 1
    unicast_src_ip 10.0.10.2
    unicast_peer {
        10.0.10.3
    }
    virtual_ipaddress {
        10.0.10.10/24
    }
    track_script {
        haproxy
    }
}
```

On each app node, in `infra/nginx/https.conf.template` before `server`:

```nginx
set_real_ip_from 10.0.10.2;
set_real_ip_from 10.0.10.3;
real_ip_header X-Forwarded-For;
```
