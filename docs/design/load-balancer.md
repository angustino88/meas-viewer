# Design: Meadas on several PCs

Status: **step 0 is built**, see [What Meadas needed for this](#what-meadas-needed-for-this). Steps 1 to 4 are a proposal. The parts marked as tested were tried with the real API of Meadas, see [What was tested](#what-was-tested).

It is for people who decide about servers, and for those who build and run them. Today, Meadas runs on one PC with Docker Compose, see `README.md` (**Many people at once**).

Contents: [In short](#the-proposal-in-short) · [What it is based on](#what-it-is-based-on) · [How many people](#how-many-people-work-at-the-same-time) · [Steps](#steps-to-build-it) · [Storage](#the-storage-and-how-it-grows) ·
[Other parts](#the-other-parts) · [Failures](#what-happens-when-something-fails) · [Updates](#updates-while-people-work) · [Security](#security) · [Monitoring](#monitoring) · [PCs](#pcs-and-sizes) ·
[What was tested](#what-was-tested) · [What Meadas needed](#what-meadas-needed-for-this) · [Not chosen](#what-was-not-chosen) · [Configuration](#the-configuration)

## The proposal in short

Four PCs of your own, with local SSDs. No NAS and no service of a cloud or an IT department is needed.

1. **Two app PCs.** People work on both. Each also has a load balancer (HAProxy). Both share one address, and keepalived moves it to the second PC when the first one fails. For more people, add an app PC.
2. **Two data PCs.** The main one has the recordings, PostgreSQL, Redis and the workers. The reserve gets a copy every 5 minutes and can take over.
3. **The storage is a pool of SSD pairs.** Each pair holds everything twice, so an SSD can fail. For more space, add a pair. This works while people work.
4. **The same recording goes to the same app PC**, as long as this one is not much busier than the other. Its samples are then already there.
5. **It is built in steps, and the storage comes first.** The load balancer comes when the number of people needs it.

Meadas is a good fit for this. The API keeps nothing in its memory that it cannot get again: sign-ins, rights, jobs and the state of people who work together are in PostgreSQL. So **nobody has to be tied to one PC**.

![The architecture with load balancers, app PCs, and data PCs with a pool of SSD pairs](pictures/load-balancer.png)

The picture is drawn with [draw.io](https://app.diagrams.net): [load-balancer.drawio](pictures/load-balancer.drawio). To change it, open the file there, save it, and export it with **File > Export as > PNG** (zoom 200%) over the picture.

## What it is based on

| Question | Answer | What follows |
|---|---|---|
| How many people work at the same time? | Not known | Meadas counts them, see [below](#how-many-people-work-at-the-same-time). Each step is useful for any number, and app PCs are added one by one |
| Is there a network storage (NAS)? | No, local SSDs in PCs | [A pool of SSD pairs](#the-storage-and-how-it-grows) that can grow, and a second PC with a copy |
| How long may Meadas be away? | Not known | A proposal, see the next table |
| Does the company offer a load balancer, PostgreSQL or Kubernetes? | No | All parts are free software on your own PCs |

**The proposal for failures.** If it is not enough, say so before step 2, because it decides what is bought:

| What fails | Away for | Work that is lost |
|---|---|---|
| An SSD | Nothing | Nothing |
| An app PC | Some seconds | What was being loaded at that moment |
| The main data PC | About 15 minutes, when somebody is there to switch | The last 5 minutes |
| All PCs, for example in a fire | A day | Since the last [backup](../../README.md#backup), as today |

Today, when the one PC fails, Meadas is away until another PC is set up from the backup, and up to a day of work is lost.

A person switches the data PCs, and not a program. With only two PCs, a program cannot know whether the other PC is off or only the cable between them is broken. Then both could become the main one, and each would save different work. An automatic switch needs a third PC that decides.

## How many people work at the same time

Nobody has to count by hand. **Administration** shows **People at the same time**: the highest number of each day, and above the chart the highest number of all of them. Look at it after a normal week.

It counts from the update on that brought it. To know something about the time before, run this in the folder of Meadas **before** this update. It says how many people have signed in within the last 12 hours:

```bash
docker compose exec postgres psql -U meas -Atc "select count(distinct user_id) from user_sessions where expires_at > now()"
```

This finds the busiest 10 minutes in the log, for example `23 30/Dec/2026:10:20` for 23 people from 10:20 (UTC). It is for the shell of Linux or WSL:

```bash
docker compose logs --no-log-prefix --no-color web | docker compose exec -T web awk '$4 ~ /^\[/ && $1 !~ /^127/ { t = substr($4, 2, 16); if (!((t, $1) in s)) { s[t, $1]; if (++n[t] > m) { m = n[t]; w = t } } } END { print m, w 0 }'
```

- It counts the addresses of the computers that have Meadas open. If the answer is 1 although more people work, Docker hides the addresses, as it can do on Windows. Then use the first command.
- The log begins at the last update, because an update makes a new container.

**How many app PCs:** the people in the busiest 10 minutes, times 2 to have room, divided by the people that one PC can take in the [load test](../../README.md#load-test), rounded up, **and one more** for failures and updates. An example with invented numbers: 40 people are 80 with room. If one PC takes 60, this is 2 and one more, so 3.

## Steps to build it

After each step, Meadas is complete and can stay like this.

| Step | What you get | PCs | Do it when | Done when |
|---|---|---|---|---|
| **0. Prepare** | [10 changes in Meadas](#what-meadas-needed-for-this), which are built, the number of people, the load test | 1 | Now | Both numbers are known |
| **1. Pool of SSDs** | An SSD can fail, and the storage can grow | 1 | Now, or when the disk is 60% full | An SSD was pulled out and replaced while people worked |
| **2. Reserve** | The PC can fail, with 5 minutes of work lost | 2 | Next. It is worth it for any number of people | The reserve was the main one for a day, and then they changed back |
| **3. Load balancer** | An app PC can fail, updates during the day, more people | 4 | See below | Each app PC was switched off once while people worked |
| **4. Grow** | More people: an app PC. More data: a pair of SSDs | 5 and more | The [monitoring](#monitoring) says so | |

**Step 3 is needed** when one of these is true:

- In the load test, **Zoom, 95%** is above 1 s with twice the people of the busiest 10 minutes.
- The CPU is above 70% for most of the working day.
- Meadas must go on during updates and when a PC fails, also with few people.

The limits are a proposal. If the PC of today has fewer than 8 cores or 64 GB, a bigger PC is the cheaper first step.

**The way back** from step 3: start `web` and `backend` on the main data PC, and let the DNS name lead there. This is step 2 again.

## The storage and how it grows

All data is in one pool of [ZFS](https://openzfs.org) on the main data PC. ZFS is part of Ubuntu Server. It does not run in Docker on Windows, so **the data PCs need Ubuntu Server**.

### Four ways to get more space

| | How | Work stops | Good until |
|---|---|---|---|
| **A** | Add a pair of SSDs to the pool | No, if the PC has free places that can be reached while it runs. Otherwise only to put them in | All places are used |
| **B** | Replace the SSDs of a pair with larger ones, one after the other | No, as above | The largest SSD that you can buy |
| **C** | A new PC with more places. It joins as the reserve, gets the copy, and becomes the main one | About a minute | About 30 TB |
| **D** | A second pair of data PCs | No | No limit, but it needs a change in Meadas |

**A** is one command, on both data PCs, first on the reserve. `-n` only shows what would happen:

```bash
zpool add -n meadas mirror /dev/disk/by-id/<SSD 3> /dev/disk/by-id/<SSD 4>
zpool add meadas mirror /dev/disk/by-id/<SSD 3> /dev/disk/by-id/<SSD 4>
```

**Never leave out the word `mirror`.** Without it, each SSD is added alone, and when one of them fails, the whole pool is lost. Meadas sees the new space at once, without a restart.

**D** is for later. In Meadas, all paths come from one class (`storage/local.py`), so each recording could get a number that says on which pair of data PCs it is. The other way is Ceph, see [What was not chosen](#what-was-not-chosen). Decide it when the largest pool that fits into one PC is 60% full.

### How much space

| SSDs | Space | Of it for use, up to 80% |
|---|---|---|
| 2 × 4 TB | 4 TB | 3.2 TB |
| 4 × 4 TB | 8 TB | 6.4 TB |
| 8 × 4 TB | 16 TB | 12.8 TB |
| 8 × 8 TB | 32 TB | 25.6 TB |

- **What you need:** the GB that are uploaded each day × 3 × the days that they stay, and what is pinned. 3, because the converted data of a recording with many signals was twice its size in the test. The days are `EXPIRE_DAYS`, 14 without another setting, and count from the last time that somebody opened it. An example with invented numbers: 50 GB each day are 50 × 3 × 14 = 2.1 TB.
- **Administration** shows the uploads per day and what is stored, so you see months before that it gets full.
- What somebody deletes frees its space only after a day, when the last copy that has it is removed. So Meadas has to warn early: from 80% on, as today.

### Which SSDs

Use SSDs for servers, with **power loss protection**. Meadas confirms each part of an upload only when it is safely on the disk, and PostgreSQL does the same with each change. SSDs for home PCs are often slow at this, and may lose data in a power cut. The two SSDs of a pair should not be from the same delivery, so that they do not fail together. The system has its own small SSD, not in the pool.

### The copy to the reserve

Every 5 minutes, the reserve fetches what is new. Recordings and database are in the same pool, so **the copy has both at exactly the same moment**. A recording that is in the database is then also there as a file. PostgreSQL starts from such a copy as after a power cut.

- The reserve keeps the copies of one day. If somebody deletes something by mistake, or a program destroys data, go back to one of them.
- The reserve is read-only. Its pool has to be as large as that of the main one.
- **It is not a backup.** Both PCs are in the same building. The [backup](../../README.md#backup) of today stays, to a third place.

### The network between the PCs

The app PCs read and write the recordings with NFS 4.2, which is part of Ubuntu too. Measured with a small recording of 2.9 MB: the upload wrote it once over the network, the first view of all signals read 3 times its size, and further views read nothing. For a recording of 500 MB, this first view is at best:

| Network | First view of all signals |
|---|---|
| 1 Gbit/s | 12 s |
| 2.5 Gbit/s | 5 s |
| 10 Gbit/s | 1.2 s |

So the data PCs and app PCs need **10 Gbit/s**, with a small switch of their own. To try it, 2.5 Gbit/s is enough. The network to the people can stay as it is.

## The other parts

### Load balancer

HAProxy runs on both app PCs, next to Meadas. Each has all it needs, and they share no state. keepalived gives one of them the address that the DNS name leads to.

**Which node gets a request:**

| Request | Node | Why |
|---|---|---|
| `/api/v1/measurements/<ID>/…`, uploads, `/api/v1/code/<ID>/…` | Always the same for this ID (consistent hashing), but at most 1.5 times the average load | Samples are unpacked there. 79 of the 82 addresses below `/measurements` have the ID in them |
| All other requests to the API | The one with the fewest open requests | Lists, rights and settings come from PostgreSQL |
| `/assets/…` | In turn. If a node does not have the file, the next one | During an update, nodes have different versions |

When a node is added or fails, only the recordings of this node move. The limit of 1.5 is there for a recording that everybody looks at.

**What is sent again** when a node does not answer: everything that only reads, and everything that has not reached the node yet. Something that writes is never sent twice by the load balancer. The browser repeats the parts of an upload by itself, which is safe because each part has a checksum.

**Times:** a load balancer often gives up after 30 or 60 s, which would break the AI Assistant and the import of source code. HAProxy always waits a little longer than nginx on the app PC:

| | nginx | HAProxy |
|---|---|---|
| Normal requests | 120 s | 130 s |
| AI Assistant, knowledge and skills | 600 s | 610 s |
| Source code | 900 s | 910 s |

### App PCs

The containers `web`, `backend`, `assistant` and `models` as today, and `copilot` if it is used, with the same `.env` on each PC and HTTPS from `docker-compose.prod.yml`. HAProxy has port 443, so `web` gets port 8443. A local SSD holds the folder `LOCAL_PATH` with the unpacked samples. If it is lost, nothing is lost. The containers of the assistant find their work in PostgreSQL, so a question goes on at another PC when one fails. `/srv/meadas/files` of the main data PC is mounted as `DATA_PATH`:

```text
10.0.10.20:/srv/meadas/files  /srv/meadas/files  nfs4  vers=4.2,hard,noatime,lookupcache=positive,_netdev  0 0
```

- `lookupcache=positive`: a PC asks again for a file that was not there a moment ago. One PC creates an upload, and another one can get its first part.
- `hard`: when the storage is away for a moment, requests wait. With `soft`, files could be damaged.
- **The empty folder below the mount belongs to `root`.** Then nothing can be written there when the storage is not mounted. Meadas also does not start when the database has recordings but the folder is empty. Each container checks this, so it does not matter which one is the first.

In `.env` of each app PC, see [More than one PC](../../README.md#more-than-one-pc):

```bash
DATA_PATH=/srv/meadas/files
LOCAL_PATH=/srv/meadas/local
LOAD_BALANCERS=10.0.10.11 10.0.10.12
STOP_WAIT=5m
```

### PostgreSQL, Redis and workers

They run on the main data PC, with the images of today, in a new `docker-compose.data.yml`. It sets `POSTGRES_PATH=/srv/meadas/postgres`, and from step 3 on `POSTGRES_CONNECTIONS=600` with `POSTGRES_MEMORY=4g`. The workers read and write the recordings directly on the SSDs and not over the network. They ask the search models, so `models` is there too. The timer `beat`, which may only run once, and the backup are there too, so they always move together with the data.

In step 2, `web` and `backend` are in the same file. So the reserve takes over everything, and the DNS name leads to `10.0.10.20`.

- **`restart: on-failure`** instead of `unless-stopped`. Otherwise Docker would start the database of an old main PC when this PC is switched on again.
- **Redis** only carries the IDs of jobs, and the table `jobs` is the source of truth. So it needs no copy.
- **When conversions make the data PC slow**, move the workers to a PC of their own. No change is needed: only one worker can take a job, whichever PC it is on.

## What happens when something fails

| What fails | What people notice | Who repairs it | |
|---|---|---|---|
| An SSD | Nothing | A person replaces it, soon | Tested |
| An app PC | Nothing in most cases. If it had the shared address: a pause of about 4 s, and what was being loaded at that moment gets no answer, so load the page again | HAProxy and keepalived | Tested |
| Only HAProxy on one PC | Errors for about 8 s | keepalived | Tested |
| Redis | New files wait. They go on within about 3 minutes after it is back | Docker starts it again | Tested, see also change 6 [below](#what-meadas-needed-for-this) |
| The main data PC | **Nobody can work** until a person switches. Uploads of the last 5 minutes have to be done again | A person, see below | Tested |
| The network between the PCs | **Nobody can work** | A person. A second switch as a spare part is enough | |
| The whole building | **Nobody can work** | A person, from the backup | |

When no app PC is ready, HAProxy shows a page that says so, instead of an error of the browser.

### Switch to the reserve

1. **Switch off the main data PC**, and pull out its network cable. Two main PCs at the same time would be worse than a longer break.
2. On the reserve, run `meadas-takeover`. It takes the newest complete copy, starts PostgreSQL, Redis, the workers and NFS, and takes the address `10.0.10.20`.
3. Wait a minute. The app PCs connect again by themselves. If you do not want to wait, restart their containers `backend`.
4. Later, on the repaired PC: `meadas-rejoin <main PC>`. It becomes the reserve.

**Planned**, for example for a new PC or an update of Ubuntu, nothing is lost: `meadas-main stop` on the main one, then `meadas-copy <main PC>` and `meadas-takeover` on the reserve.

After a power cut, no data PC starts Meadas by itself. A person runs `meadas-main start` on the one that was the main one. A small battery (UPS) for the data PCs and the switch avoids most of these cases.

## Updates while people work

1. **Database first:** `migrate` runs once, before the first app PC. The old version still works on the other one, so a migration may only **add** things. What is not used any more is removed one version later.
2. For each app PC, one after the other:

   ```bash
   echo "set server by_id/node1 state drain" | socat - /run/haproxy/admin.sock   # on both load balancers
   ```

   Wait until it has no open requests, at most 5 minutes. Then update it, wait for `/api/ready`, and set it to `state ready`.
3. **Workers** on the main data PC: stop, update, start. A job that was cut off begins again.

A script does this, for example with Ansible, and stops at the first PC that does not become ready. With two app PCs, one alone has to be enough for the time of the update.

## Security

- **HTTPS on both ways:** from the browser to HAProxy, and from there to the app PCs with a checked certificate. The cookie of the sign-in is never readable in the network.
- **Firewall:** people only reach port 443 of the app PCs. PostgreSQL, Redis and NFS only accept requests from app PCs. Redis has no password today, and NFS trusts the address of a PC and is not encrypted, so these PCs get a network of their own.
- **The address of a person** (`X-Forwarded-For`) is set by HAProxy. What a browser says about itself is thrown away.
- **`/api/docs` and `/api/openapi.json`** need a login. They have no data, only the list of the API. HAProxy hides them too.
- **The key for the copies** lets the reserve run commands as `root` on the main PC. Keep it only on the two data PCs. For more safety, allow a user of its own only `send`, `snapshot` and `destroy` with `zfs allow`.
- The SSDs of all four PCs have recordings on them. Lock the room, and delete SSDs safely before they are given away.

## Monitoring

Meadas has numbers for Prometheus too, and tells its administrators when a part does not work, see [Monitoring](../../README.md#monitoring). HAProxy has its own built in. Send an alarm when:

- an SSD has failed (`zpool status -x` does not say "all pools are healthy"), or the monthly check of all data (`zpool scrub`) found errors,
- **the last copy on the reserve is older than 15 minutes.** Otherwise nobody notices until it is needed,
- the pool is 80% full, the last backup is older than a day, or the certificate ends in 30 days,
- an app PC is not ready for 2 minutes, or the shared address is not on the PC that should have it,
- **Zoom** or other reads take more than 1 s for 5% of the requests, for 10 minutes, or more than 1% of the answers are errors (5xx),
- a job waits longer than 15 minutes, or `beat` has done nothing for 5 minutes,
- PostgreSQL uses 80% of its connections.

Prometheus and Grafana can run on the reserve, which has nothing else to do. The alarm for the reserve itself has to come from another PC, for example an app PC.

HAProxy gives each request an ID (`X-Request-ID`). nginx and the API take it over and write it into their logs, so one request can be followed through all PCs.

## PCs and sizes

| PC | Cores | Memory | SSD | Network |
|---|---|---|---|---|
| **App PC** | 8 or more | 64 GB, with `BACKEND_MEMORY=40g`: 24 GB as today, and more for unpacked samples. The assistant and the search models need 7 GB | 500 GB, one | 10 Gbit/s |
| **Data PC** | 8 or more | 64 GB. ECC memory is better, because it notices errors | One for the system, and **places for 4 to 8 more**, best from the front while the PC runs | 10 Gbit/s |

- **Both data PCs** need the same space. The reserve must be able to do the work of the main one.
- **The PC of today** can be one of them, for example the first app PC. If it runs Windows, set it up again with Ubuntu Server after its recordings have moved to the new PC with the backup and **Restore**.
- **Also:** a switch with 10 Gbit/s, a battery (UPS), and a room that is cool and locked.
- **When you buy a data PC, buy places and not space.** Four free places cost little now, and a new PC costs a lot later.

## What was tested

**The load balancer:** three app nodes with the real API and nginx, one worker, PostgreSQL and Redis ran behind HAProxy 2.8, on one machine with 4 cores. 30 people zoomed, read values and looked at whole recordings. The [configuration below](#load-balancer-on-both-app-pcs) is what came out of it.

| Test | Result |
|---|---|
| A node is killed while 30 people work, in two runs | **0 of 1,043** requests failed. HAProxy sent the open ones to another node |
| A node is updated: drained, stopped, started, used again | **0 of 522** requests failed |
| A node is killed in the middle of a part of an upload (132 MB) | The part was sent again to another node. The file on the server is the same, byte by byte |
| Both load balancers get requests for the same 9 recordings | They choose the same nodes, although they do not know each other |
| 50 people ask for the same new view of a whole recording at once | On one fixed node 389 ms, spread over three nodes about 170 ms. So a node needs a limit |
| A view of 10 minutes with 16 signals of 1,000 Hz | 37 ms on a node that has the samples unpacked, 248 ms on one that has not |
| Page files of a new version that only one of three nodes has | 20 of 30 requests failed. With `retry-on 404`: 0 of 30 |

**The storage, and the switch between PCs:** four small virtual machines with Ubuntu 24.04, ZFS 2.2 and NFS 4.2, two as data PCs and two as app PCs with the real API. 5 to 8 people zoomed, and files were uploaded one after the other.

| Test | Result |
|---|---|
| A pair of SSDs is added while people work | No request failed. Meadas showed the new space at once |
| An SSD is pulled out and replaced while people work | No request failed, and no error in the data |
| The SSDs of a pair are replaced with larger ones | The pool has twice the space, and the data is the same |
| Two app PCs write the parts of the same upload, and the same source code, at the same time | All is there, and both see the same |
| The main data PC is killed while people work, three times | The takeover took 7 to 25 s, and the first answers came 3 to 42 s after it. **Each recording in the database had its complete file**: 21 of 21, 21 of 21 and 42 of 42. What was uploaded after the last copy was gone, as expected |
| A planned switch to the reserve | 21 s, and nothing was lost |
| A copy breaks off between recordings and database | The next copy repairs it |
| The app PC that has the shared address is killed | The address moved after 3 s, and the next answers came after 4 s. 4 requests that were on their way got no answer |
| Only HAProxy is stopped on this PC | The address moved after 6 s. Without any answer for 8 s |

**Not tested**, because it needs real PCs:

- **How fast** it is. The virtual machines were much slower than a PC, so their times only show that something works. All nodes of the first test shared one disk
- Real SSDs, and pulling one out by hand. A virtual disk was taken away instead
- The storage and the full HAProxy configuration with HTTPS together. In the virtual machines, HAProxy ran without HTTPS and nginx
- Several TB of data. The first copy takes hours then: 5 TB need more than an hour with 10 Gbit/s

## What Meadas needed for this

These ten changes are step 0, and **they are built**. Without new settings in `.env`, a server with one PC works as before. The settings are in the README, in [More than one PC](../../README.md#more-than-one-pc).

| | Problem before | Now |
|---|---|---|
| 1 | **The health check said "ok" when the database was off, and when the data folder was missing.** A load balancer would have gone on sending people to a broken PC | `/api/ready` is 200 only if PostgreSQL answers within 1 s and the shared folder is there. When the storage hangs, it says so after 1 s too. `/api/health` stays for Docker |
| 2 | **Unpacked samples were in the data folder.** With NFS, each first read of them would go over the network, and all app PCs would share one limit | `LOCAL_PATH` is for what only one PC needs: unpacked samples, files of DuckDB, exports, Git and the assistant. `tmp` stays next to the recordings, because files are moved from there in one step |
| 3 | After that, a deleted recording leaves unpacked samples on the **other** app PCs | Each PC removes what belongs to no recording any more, at the start and every hour |
| 4 | **Sign-ins:** nginx only saw the address of the load balancer, so everybody shared one limit. Of 30 people who signed in at once, 19 were refused | `LOAD_BALANCERS` has their addresses. Then 0 of 30. Each app PC counts for itself, so the limit is multiplied by their number |
| 5 | **Database connections:** each process of the API opens up to 40, so 160 for each app PC and some for the assistant, and PostgreSQL allowed 200 | `POSTGRES_CONNECTIONS` and `POSTGRES_MEMORY`. 600 are enough for up to 3 app PCs. From 4 on, use PgBouncer 1.22 or newer |
| 6 | **A job waited up to 6 hours when Redis had lost its message**, such as after a crash of Redis or a switch to the reserve | It is sent again after 10 minutes if no worker has started it and the queue is empty. A job that is sent twice only runs once. Redis writes each message to its disk within a second |
| 7 | An update cut off requests after 10 s, such as exports and uploads | `STOP_WAIT=5m`. On one PC it stays 10 s, because nobody can work while the server waits |
| 8 | **The database was in a volume of Docker**, so it could not be in the pool with the recordings | `POSTGRES_PATH`, like `DATA_PATH`. When the database there is new and empty but there are recordings, Meadas does not start. Otherwise the cleanup would delete them |
| 9 | **After a restart of the PC, the page could show an error until `web` was started again**, because nginx kept the old address of the API's container | nginx asks Docker for the address every 5 s, see `infra/nginx/backend.conf` |
| 10 | **Nobody knew how many people work at the same time** | **Administration** shows the highest number of each day. Only the number is kept, not who it was |

Tested with the containers of the setup, on one PC: the database off and frozen, a message lost and Redis killed while two jobs waited, 30 sign-ins at once with and without HTTPS, 40 people in two processes, two servers with one shared folder and a `LOCAL_PATH` each, a stop during a slow upload, and a PC that starts again without the disk of the recordings. No container wrote into the empty folder, and all went on 4 s after the disk was back. **Not tested:** `/api/ready` with an NFS storage that is away.

What is still missing for step 2 is `docker-compose.data.yml`.

Also to know, without a change in the code:

- **AI:** each process sends up to 8 questions at once to the AI endpoint. Two app PCs with 4 processes of the API and 2 containers of the assistant each can send 96. Ask who runs the endpoint. `ASSISTANT_CONTAINERS` and `AI_BACKGROUND` say how many questions to the assistant each PC works on, 2 × 4 if not set.
- **Clocks:** jobs, control in **Collaborate** and sign-ins compare times from different PCs. All of them need the same time server (chrony). The assistant also compares them, to know on which questions nobody works.
- **`TOKEN_KEY`** has to be the same on all app PCs. Otherwise a PC cannot read the tokens that people have saved on another one.

## What was not chosen

| | Why not |
|---|---|
| **Ceph**, a storage over several PCs | It grows with each PC and repairs itself, without a person who switches. But it needs at least 3 PCs for the data, better 4, keeps everything 3 times, and somebody has to learn it well. It is right when one PC cannot hold the data any more, or when 15 minutes are too long |
| **DRBD with Pacemaker**, which copies each change at once | Nothing is lost, and it can switch by itself. But a third PC has to decide which one is the main one, and a mistake there damages the data. It can replace the copy every 5 minutes later, and the rest stays |
| **RAID of the mainboard, or RAID 5** | The mainboard does not notice wrong data and cannot send copies. RAID 5 has more space, but in the ZFS of Ubuntu 24.04 it cannot grow by single SSDs, and it is slower at small writes |
| **Each app PC has its own recordings** | No shared storage, but when a PC fails, nobody can open its recordings |
| **S3 or MinIO for the recordings** | Meadas reads and writes parts of files in many places, so this would be a large change. NFS needs none |
| **A NAS** | There is none today. If one comes later with NFS 4 and 10 Gbit/s, it can replace the pool, and the rest stays |
| **Kubernetes** | It is right when the company already runs it, or from about 10 PCs on. Otherwise a small team has a second system to learn |
| **Load balancers on their own PCs** | Two more PCs, and HAProxy needs very little. Move it there when the app PCs are always busy |
| **nginx as the load balancer** | It can send a recording always to the same PC, but without a limit, so a busy recording stays on one PC. Active health checks were only in the paid version. Look again before step 3, because nginx moves such features into the free one |
| **A cookie that ties each person to a PC** | It does not help Meadas, because the samples depend on the recording and not on the person. And everybody on a PC is affected when it fails |

## The configuration

The names and addresses are examples:

| Address | What |
|---|---|
| `10.0.10.10` | For people. One of the two app PCs has it |
| `10.0.10.11`, `.12`, `.13` | App PCs |
| `10.0.10.20` | For the storage, PostgreSQL and Redis. The main data PC has it |
| `10.0.10.21`, `.22` | Data PCs |

### Pool, on both data PCs

`apt install zfsutils-linux nfs-kernel-server iputils-arping`, then:

```bash
zpool create -o ashift=12 -o autoexpand=on -O compression=lz4 -O atime=off -O xattr=sa -O acltype=posixacl -O mountpoint=none \
  meadas mirror /dev/disk/by-id/<SSD 1> /dev/disk/by-id/<SSD 2>
```

Only on the main one. The reserve gets these with the first copy:

```bash
zfs create -o mountpoint=none meadas/live
zfs create -o mountpoint=/srv/meadas/files meadas/live/files
zfs create -o mountpoint=/srv/meadas/postgres -o recordsize=16K meadas/live/postgres
chown 10001:10001 /srv/meadas/files
```

Do not divide `files` further: Meadas moves files between its folders in one step, and this only works within one part of the pool.

### NFS, on both data PCs

`systemctl disable nfs-server`, because `meadas-main` starts it. `/etc/exports`, with the same `fsid` on both, so that the app PCs can go on after a switch:

```text
/srv/meadas/files  10.0.10.11(rw,sync,no_subtree_check,fsid=1)  10.0.10.12(rw,sync,no_subtree_check,fsid=1)
```

`/etc/nfs.conf.d/meadas.conf`. With a longer `grace-time`, everybody waits longer after a switch:

```ini
[nfsd]
threads=16
vers3=n
lease-time=15
grace-time=15
```

### Scripts, on both data PCs

In `/usr/local/bin`. They were tested as they are here, only with other addresses, and with PostgreSQL 16 and Redis started without Docker. `eth0` is the name of the network card.

`meadas-copy`, started every 5 minutes on the reserve by `meadas-copy.timer`:

```bash
#!/bin/bash
# On the reserve PC, every 5 minutes: fetch what is new. meadas-copy <main PC>
set -euo pipefail
exec 9> /run/meadas-copy.lock; flock -n 9 || exit 0           # the last copy is still running
MAIN=$1; POOL=meadas/live; KEEP=288                            # one day
main() { ssh -o BatchMode=yes -o ServerAliveInterval=5 "root@$MAIN" "$@" < /dev/null; }
copies() { zfs list -H -d 1 -t snapshot -o name -S createtxg $POOL 2> /dev/null | grep "@copy-" | cut -d@ -f2; }

LAST=
for s in $(copies || true); do                                 # the newest one that is complete
  if zfs list $POOL/files@$s $POOL/postgres@$s > /dev/null 2>&1; then LAST=$s; break; fi
done
if [ -n "$LAST" ]; then for part in "" /files /postgres; do zfs rollback -r $POOL$part@$LAST; done; fi

NEW=copy-$(date -u +%Y%m%dT%H%M%SZ)
main zfs snapshot -r $POOL@$NEW                               # files and database at the same moment
main zfs send -R ${LAST:+-I @$LAST} $POOL@$NEW | zfs receive -u -o readonly=on $POOL

for s in $(copies | tail -n +$((KEEP + 1))); do                # remove the oldest ones on both PCs
  zfs destroy -r $POOL@$s; main zfs destroy -r $POOL@$s || true
done
echo "$NEW is complete"
```

`meadas-main`:

```bash
#!/bin/bash
# On the main data PC. It never starts by itself: after a power cut, a person decides which PC is the main one.
set -euo pipefail
ADDRESS=10.0.10.20; MEADAS="docker compose -f /opt/meadas/docker-compose.data.yml"
case $1 in
start) [ "$(zfs get -H -o value readonly meadas/live)" = off ] || { echo "This PC is the reserve, see meadas-takeover."; exit 1; }
       if ping -c 2 -W 1 $ADDRESS > /dev/null; then echo "Another PC, or this one, is the main one already."; exit 1; fi
       ip addr add $ADDRESS/24 dev eth0; arping -q -U -c 3 -I eth0 $ADDRESS
       $MEADAS up -d --wait; systemctl start nfs-server ;;
stop)  systemctl stop nfs-server; $MEADAS down; ip addr del $ADDRESS/24 dev eth0 ;;
esac
```

`meadas-takeover`:

```bash
#!/bin/bash
# On the reserve PC: become the main one. Only when the main PC is off, with its cable pulled out.
set -euo pipefail
POOL=meadas/live; ADDRESS=10.0.10.20
if ping -c 2 -W 1 $ADDRESS > /dev/null; then echo "The main PC still answers. Switch it off first."; exit 1; fi
systemctl stop meadas-copy.timer 2> /dev/null || true
for SNAP in $(zfs list -H -d 1 -t snapshot -o name -S createtxg $POOL | cut -d@ -f2) none; do
  zfs list $POOL/files@$SNAP $POOL/postgres@$SNAP > /dev/null 2>&1 && break      # the newest one that has both
done
[ $SNAP != none ] || { echo "There is no complete copy."; exit 1; }
for part in files postgres; do zfs rollback -r $POOL/$part@$SNAP; done
zfs set readonly=off $POOL
zfs mount $POOL/files; zfs mount $POOL/postgres
rm -f /srv/meadas/postgres/18/docker/postmaster.pid
meadas-main start
# Redis is new and empty, so the waiting jobs have to be sent again
docker compose -f /opt/meadas/docker-compose.data.yml exec -T postgres psql -q -U meas -c "update jobs set dispatched_at = null where state = 'QUEUED'"
echo "This PC is the main one now, with the state of $SNAP."
```

`meadas-rejoin`:

```bash
#!/bin/bash
# On a PC that was the main one before: become the reserve. meadas-rejoin <main PC>
# What was only on this PC, since the last copy, is given up.
set -euo pipefail
POOL=meadas/live; ADDRESS=10.0.10.20
if ip -o addr show | grep -q " $ADDRESS/"; then echo "This PC is the main one."; exit 1; fi
SNAP=$(comm -12 <(zfs list -H -d 1 -t snapshot -o name $POOL | sort) <(ssh "root@$1" zfs list -H -d 1 -t snapshot -o name $POOL | sort) | tail -n 1 | cut -d@ -f2)
[ -n "$SNAP" ] || { echo "Both PCs have no copy in common. Begin with an empty pool."; exit 1; }
for part in "" /files /postgres; do zfs umount $POOL$part 2> /dev/null || true; zfs rollback -r $POOL$part@$SNAP; done
zfs set readonly=on $POOL
meadas-copy "$1"
```

### Load balancer, on both app PCs

Checked with HAProxy 2.8. Use a version with long support, such as 3.2. The test used `/api/health`, because `/api/ready` did not exist then. `meadas.pem` is the certificate and its key in one file, and `maintenance.http` the whole answer, with its headers, for the time when no app PC is ready.

`haproxy.cfg`, the same on both:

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
    http-request set-timeout server 610s if { path_sub /ai/ }
    http-request set-timeout server 910s if { path_beg /api/v1/code/ }
    option httpchk
    http-check send meth GET uri /api/ready ver HTTP/1.1 hdr Host meadas.example.com
    http-check expect status 200
    server node1 10.0.10.11:8443 check inter 2s fall 3 rise 2 observe layer4 error-limit 5 on-error mark-down
    server node2 10.0.10.12:8443 check inter 2s fall 3 rise 2 observe layer4 error-limit 5 on-error mark-down
    server node3 10.0.10.13:8443 check inter 2s fall 3 rise 2 observe layer4 error-limit 5 on-error mark-down

backend others
    balance leastconn
    retry-on conn-failure empty-response 502 503
    http-request disable-l7-retry unless { method GET HEAD }
    http-request set-timeout server 610s if { path_beg /api/v1/knowledge/ /api/v1/ai/ /api/v1/skills/ }
    http-request set-timeout server 910s if { path_beg /api/v1/code/ }
    server node1 10.0.10.11:8443 track by_id/node1
    server node2 10.0.10.12:8443 track by_id/node2
    server node3 10.0.10.13:8443 track by_id/node3

backend assets                    # during an update, only some nodes have the files of the new page
    balance roundrobin
    retries 3
    retry-on conn-failure empty-response 404 502 503
    server node1 10.0.10.11:8443 track by_id/node1
    server node2 10.0.10.12:8443 track by_id/node2
    server node3 10.0.10.13:8443 track by_id/node3

frontend metrics                  # only reachable from the monitoring
    bind :8405
    http-request use-service prometheus-exporter if { path /metrics }
    http-request deny
```

`keepalived.conf` on app PC 1. On app PC 2, `priority` is 100, and the two addresses are the other way round. It has to start after the network, otherwise it never takes the address:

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
    priority 110          # 100 on app PC 2
    advert_int 1
    unicast_src_ip 10.0.10.11
    unicast_peer {
        10.0.10.12
    }
    virtual_ipaddress {
        10.0.10.10/24
    }
    track_script {
        haproxy
    }
}
```

On each app PC, nginx needs the addresses of both load balancers: `LOAD_BALANCERS=10.0.10.11 10.0.10.12` in `.env`.
