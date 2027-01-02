# Meadas

**Meadas** is the **Mea**surement **D**ata **A**nalysis **S**ystem: a browser-based viewer for automotive measurement files and logs of CAN, LIN, FlexRay and Ethernet. Recordings are never changed: a CAN log with your changes is always a new recording.

**For developers:** [how Meadas is built, where things are, and how to add something](docs/developer/README.md).

![CAN log with DBC decoding, charts and trace](docs/manual/pictures/trace.webp)

- **Files:** MF4, MDF, BLF, ASC and [ByteSoup](#bytesoup-files) (`.bs`, `.bytesoup`), up to 10 GB, also several of them in a ZIP
- **Uploads:** in the background while you work, with pause, speed and time left. They continue after a lost connection, a reload or a restart, and every part is verified
- **Graph window:** lanes on one time axis, a legend with live values, a colored Y axis per signal, and an overview of the whole recording
- **Sample details:** every recorded sample as a point, with its exact value, time and index
- **One or two probes (P1, P2):** values from the original samples, difference, and min/max/mean/RMS/standard deviation between them, to sort, copy or save as CSV. Hold a probe and point at a curve to see its value there
- **Event search:** find every time range in which conditions on signals are true, also across different sample rates, or check all signals with a name such as `*_Status` at once
- **Search in many recordings:** the same search in any number of recordings, also of cars whose signals have other names, units or texts. One table shows all hits, and a click opens the recording there
- **Bus health:** lost frames, live counters, checksums (CRC), invalid values, error frames, cycle times and bus load
- **Diagnostics:** UDS (ISO 14229-1) on CAN, CAN FD and Ethernet (DoIP): DTCs with their status, identifiers, sessions, routines and downloads, each request with its response and response time, without any file. Names and units of your ECUs come from a PDX, ODX-D, CDD or CSV file. Every DTC with its history: status changes, when it was cleared, and whether it came back. Values that a tester reads again and again are curves
- **AI Assistant:** ask why something happened. With an own AI, it searches the recording and the knowledge of the team step by step, and proposes causes, next steps, fixes and tests, each with its evidence, see [The assistant](#the-assistant)
- **Jira tickets:** the assistant can begin with up to 3 tickets: it reads the description, history and comments, and checks with the recording what people have written, see [Jira tickets](#jira-tickets)
- **Skills:** 16 methods that come with Meadas say how to analyse problems in measurements and how to debug source code, and the assistant follows them. A team adds its own, as drafts that somebody tries first, and moves them between workspaces as files, see [Skills](#skills)
- **Source code:** import the C and C++ project of a control unit, also some folders of a repository on GitHub or Bitbucket. The assistant looks for the reason in the code, and the server checks the conditions of the code with the recording, see [Source code](#source-code)
- **Knowledge:** specifications, solved cases, rules and terms of a workspace, to search and for the assistant, with an overview for new colleagues. Answers of the assistant stay in an archive when their recording is deleted. A solved case keeps the steps and signals that have proved it. When the pattern of a case is in a new recording, its cause and fix are suggested, also without an AI
- **Computed signals:** ready formulas for faults and common values, or your own ones over any signals, with derivative, integral, moving mean and conditions
- **Table:** the recorded samples as rows, one for each sample or each change of a signal, with the values of the others at this time
- **Histogram:** how long a signal had which values or was in which state, and a click lists every such time range
- **Spectrum:** the frequencies in a signal, with the strongest ones, for vibrations and oscillations
- **Limits:** two lines for a signal, its curve in red beyond them, and one click to find every such time
- **XY plot:** one signal over another, linked to the probes
- **Vehicle from above:** the car on the path it drives, with steering, brake lights, turn signals, headlights and gear, from the signals on the CAN bus, with everything that its radars and cameras see: other road users, lanes, traffic signs and lights. It can be played like a film, and a mapping file connects it to the signals of your cars
- **Comparison:** up to four recordings in one graph, moved in time until they match
- **Bus log and measurement file in one window:** a BLF and the MF4 from inside a control unit of the same drive, on one time axis, with one graph and one assistant that reads both, see [Bus log and measurement file together](#bus-log-and-measurement-file-together). Their times are matched automatically or by hand, whatever their clocks say, see [Matching the time](#matching-the-time)
- **Video of the recording:** a camera video next to the graph, always at the time of the probe. AVI, MP4, MOV, MKV, WMV and others are [converted](#videos)
- **Bookmarks:** comments on a point in time or a time range, visible to everyone who can open the recording
- **Collaborate:** work on a recording, or on the comparison of two databases, together, each on an own PC. Everyone sees the same, and where the others are. One person has control, and the others ask for it
- **Pictures:** the graph as a PNG file or in the clipboard, with legend, values and probes
- **Videos:** P1 moves through the signals, with the vehicle or the XY plot below, as an MP4 file
- **Several files in one window:** every open file is a tab. On request, all of them have the same signals, time range, probes and panels
- **Displays:** save lanes, colors, scaling, filters and searches under a name and open them with any other recording. Every recording opens as you left it, on every PC
- **Automatic checks:** every new recording is checked for bus faults and for your own searches, and the list of files shows how much was found
- **Export:** the original samples of signals as CSV or MF4, for the visible time, P1 to P2 or everything
- **Change a CAN log:** a new BLF or ASC file with other values, ramps, frozen signals, missing, late or added messages, and right or wrong checksums, for tests, see [Changing a CAN log](#changing-a-can-log)
- **Download:** the original file, as it was uploaded
- **Signal lists:** export which signals are selected as a small file, and import it with any other recording
- **Guide:** the most common tasks step by step, with pictures, in the viewer itself
- **User manual:** a page in the tool with search, a PDF, a Word file for Confluence, and a presentation, with pictures that a script takes, see [The user manual](#the-user-manual)
- **Command search:** `Ctrl` `K` finds every command and every signal
- **Buses:** CAN, CAN FD, LIN, FlexRay and Ethernet from BLF and ASC, and CAN, CAN FD and LIN from [MF4 files of data loggers](#frames-in-mf4-files), in one trace, with the PDUs and SOME/IP messages in Ethernet frames, see [LIN, FlexRay and Ethernet](#lin-flexray-and-ethernet)
- **Trace:** every frame with ID, flags and all of its data, and error frames with their type, with or without a DBC or ARXML file. **Fixed position** shows one row per ID as at the probe, with its changed bytes
- **DBC and ARXML decoding:** attach files per channel, also with [container PDUs](#container-pdus), later recordings with the same messages get them automatically, expand a frame to see its signals, draw any signal
- **Databases:** look into DBC, ARXML, KCD and SYM files without a recording, and [compare two of them](#reading-and-comparing-them): new, removed, renamed and changed messages and signals, what that does to the values, and which displays and checks need the new names. Reviewed messages and comments are kept for the team
- **J1939:** messages are matched by PGN, and each source address has its own signals
- **Time:** whole nanoseconds everywhere
- **Login and roles:** everyone signs in with Microsoft Entra ID (Azure AD), and works alone for free, or in a [team](#teams) with its own workspaces, storage and cost center. The managers of a team answer who joins, and administrators confirm new teams. Files are private until somebody shares them; administrators can open everything
- **Administration:** a report with charts about the disk, uploads, workspaces and people. Administrators manage workspaces, their owners and the roles there
- **Workspaces:** several for each user, for example one per project, with their own recordings, DBC and ARXML files and displays. Share one with chosen people or with a link, to view or to edit. Who has no access can ask for it
- **Examples:** a folder with sample recordings and videos, always at the top for everyone. Nobody can change or delete them
- **Folders:** in a workspace, with a color and tags to filter by
- **Cleanup:** files are deleted 14 days after they were last opened, unless you pin them; 5 GB for each person, 200 GB for a team. What you delete yourself can be restored for 7 days

## Start with Docker

```bash
cp .env.example .env      # set POSTGRES_PASSWORD, AAD_TENANT_ID and AAD_CLIENT_ID
docker compose up --build -d
```

Open http://localhost:8080 and sign in with Microsoft. The two IDs come from an app registration, see below. The login
is required: without them, the server does not start. This setup has no HTTPS, so it only listens on `127.0.0.1`.

**All settings of `.env`, and how to choose each value,** are in [Settings](docs/developer/README.md#settings) on the page for developers.

`COMPOSE_FILE` in `.env` chooses the setup: `docker-compose.dev.yml` without HTTPS, or `docker-compose.prod.yml` with it.

The containers are called `meadas-frontend`, `meadas-backend`, `meadas-postgres` and so on, for example in `docker ps` and
`docker logs meadas-backend`. `docker compose` takes the names of the services: `docker compose logs backend`, and `web` for the frontend.
The images are called `meadas-frontend`, `meadas-backend` and `meadas-backup`.

### Many people at once

Any number of people can open the same recording. Each signal is converted once, for all of them. When many ask for the same view at the
same moment, as in a [session](#working-together), it is read once in each process, and everybody gets this answer. Who may open the recording is still
checked for every request.

Reading a long time range with many samples needs memory. Only so many are read at once that it is enough. The others wait for
their turn, and meanwhile everything else goes on. A view that nobody waits for any more, because everybody has zoomed on, is left out.

Free memory makes it faster: the samples of signals that somebody looks at are also kept unpacked, in `unpacked` in the data folder or in [`LOCAL_PATH`](#more-than-one-pc). Linux holds these files
in memory, once for all processes, and takes it back when something else needs it. The first view of a signal unpacks it, and the next ones are fast.
`SAMPLE_CACHE_BYTES` in `.env` is the most that they use on the disk: 8 GB, which is about 30 hours of 16 signals with 1,000 Hz. `0` switches them off.
The ones not used for the longest time go first, and all of them go when the disk is full. They do not count for the storage of anybody.

The settings are for a PC with 64 GB and 8 CPU cores or more. For another one, change them in `.env`, then run `docker compose up -d`:

| Memory of the PC | `API_PROCESSES` | `BACKEND_MEMORY` |
|---|---|---|
| 64 GB | 4 | 24g |
| 48 GB | 2 | 12g |

- Allow 6 GB for each process: 3 GB for long time ranges, 2.5 GB for DuckDB, and half a GB for all else. More processes than half
  of the CPU cores do not help.
- The limits of all containers together are 57 GB, or 45 GB with two processes. They are not taken before they are needed.
- The unpacked samples need nothing on top: they only use what is free within `BACKEND_MEMORY`.
- The questions to [the assistant](#the-assistant) have containers of their own, so that they do not make the recordings slow: `ASSISTANT_CONTAINERS`, 2 if not set, each
  with up to `ASSISTANT_MEMORY`, 2500m if not set. A PC with more CPU cores can have more of them.
- The two models of the [search](#knowledge) are only loaded once, in the container `models`. When it is away, everything else goes on, and the search uses words only.
- **Many searches in the knowledge at once:** the second model is the slowest part. `MODELS_AT_ONCE` in `.env` is how many searches it works on at the same time,
  with 2 CPU cores for each. Empty, it is a quarter of the cores, so 2 for 10 cores. For many people who search, use up to `4`. More do
  not fit: while documents were added, 4 needed 1.9 GB of the 2 GB that the container may take, and 5 all of it. So write `4` for 20 cores or more. `docker compose logs models` shows the number.
- **On Windows**, Docker with WSL2 only gets half of the memory. Write `[wsl2]` and `memory=58GB` into `%UserProfile%\.wslconfig`, then run
  `wsl --shutdown` and start Docker Desktop again. `docker info` shows what it has as **Total Memory**.

#### Load test

How many people a PC can serve is measured with one command, in about 6 minutes. It makes recordings and up to 200 people of its own, in a separate
database, and never touches those of the tool:

```bash
docker compose stop        # nobody can work meanwhile, and nothing disturbs the test
docker compose -f docker-compose.loadtest.yml build
docker compose -f docker-compose.loadtest.yml run --rm loadtest > load-test.md
docker compose -f docker-compose.loadtest.yml down
docker compose up -d
```

`load-test.md` is the report: the PC, the time of each kind of request, and the CPU cores and memory that the server needed for 10 to 200 people.
Put `--processes 2` after `loadtest` for another number of `API_PROCESSES`. Allow 6 GB for each, and not more than 4 without a higher `mem_limit` in
`docker-compose.loadtest.yml`. The browser, Nginx and the network are not part of it. **Memory** is without the files that Linux keeps in it, such as the unpacked samples.
The test itself is in `backend/tests/load.py`.

With `--questions 8`, it measures something else in about 4 minutes: whether 8 questions to the assistant at once make the work of 10 people slow, without questions, with the
questions in the processes of the API, and with two containers for them. The AI is replaced by one that answers at once, so this is much more than 8 real questions need.

#### Big files

How fast large recordings are read is measured with files of any size. One command writes an MF4 and a BLF file of 5 GB each, with invented signals
and frames, in the folder `backend` and with the packages of [Develop](#develop):

```bash
python -m tests.big_files /data/big --read
```

| Option | What it does |
|---|---|
| `--size 2` | GB of each file. Above 10 GB, the tool does not accept them without a higher `MAX_UPLOAD_BYTES` |
| `--only mf4`, `--only blf` | Only one of the two |
| `--compress` | A compressed MF4 file. It holds more samples in the same size. BLF files are always compressed |
| `--read` | Reads each file as an upload does, and prints how long that took. Storing and converting are not part of it |
| `--processes 4` | For writing the BLF file, all CPU cores without it |

- `big.mf4` has 40 signals with 1,000 Hz, 100 with 100 Hz and 200 with 10 Hz. 5 GB are about 8 hours without `--compress`.
- `big.blf` has 20,000 frames per second on 3 channels of classic CAN and 1 of CAN FD, and several hundred million in 5 GB. `big.dbc` next to it
  has the signals of the classic channels.
- Writing the MF4 file needs more free space than its size while it runs.

### More than one PC

Meadas can be prepared for several PCs. The [design](docs/design/load-balancer.md) says which PCs, storage and load balancer it needs, and how to build it in steps. Without
these settings in `.env`, all stays on one PC as before:

| Setting | What it does | Without it |
|---|---|---|
| `LOCAL_PATH` | A folder on this PC for what only this PC needs: the unpacked samples, and temporary files of long questions, exports, Git and the assistant. For PCs that share `DATA_PATH` over the network. Never share this folder | All is in `DATA_PATH` |
| `POSTGRES_PATH` | A folder for the database, such as on another disk. Useful on one PC too | A volume of Docker |
| `POSTGRES_CONNECTIONS` | Connections to the database. Each process of the API opens up to 40 | 200, for one PC |
| `POSTGRES_MEMORY` | Memory for the database: `4g` for 600 connections | `2g` |
| `LOAD_BALANCERS` | The IP addresses of the load balancers, with spaces between them. Nginx then sees the address of each person in `X-Forwarded-For`, so not all of them share one limit for signing in | Nginx only looks at the address that connects to it |
| `STOP_WAIT` | How long `backend` and `web` wait for open requests when they stop, such as `5m`. New requests are not taken meanwhile, so only use it when another PC does the work | `10s` |

- `LOCAL_PATH` and a new `DATA_PATH` must belong to user ID 10001: `sudo chown 10001 /srv/meadas/local`. PostgreSQL gets the right for its folder by itself. `POSTGRES_PATH` is for Linux: folders
  of Windows do not have the rights that PostgreSQL needs.
- **`/api/ready`** says whether this PC can answer requests: `200`, or `503` with what is missing, when the database does not answer within a second or the data folder is not there. It is for the load
  balancer, and everybody can read it. `/api/health` only says that the process runs. Docker uses it.
- Each PC removes the unpacked samples of deleted recordings from its `LOCAL_PATH`, once an hour.
- The assistant containers and `models` run on each PC that answers requests. They need no setting of their own, but all PCs need the same `TOKEN_KEY`, and the same time: a service such as
  chrony sets the clock.

**Move the database of today to a folder.** Make a [backup](#backup) first. Leave `POSTGRES_PATH` empty until the copy is done:

1. Stop Meadas and copy the database into an empty folder. Go on only when the last line is `Copied`:

   ```bash
   docker compose stop
   docker run --rm -v meas-viewer_postgres:/from:ro -v /srv/meadas/postgres:/to pgvector/pgvector:pg18-trixie sh -c 'ls /from/18 && test -z "$(ls -A /to)" && cp -a /from/. /to/ && echo Copied'
   ```

2. Write the folder into `POSTGRES_PATH` in `.env`, then run `docker compose up -d`.

The volume keeps the old database. When all is well, delete it with `docker volume rm meas-viewer_postgres`.

**The database and the recordings belong together.** When only one of them is there, Meadas does not start, and changes nothing. `docker compose up` says that `migrate` has failed, and
`docker compose logs migrate` says why and what to do:

- **A new, empty database, but there are recordings,** such as with a new `POSTGRES_PATH` and without the copy. The cleanup would delete all recordings, because this database does not know them. Take the folder
  out of `POSTGRES_PATH` and run `docker compose up -d`, then all is as before. The new folder now has the empty database in it. Delete this, or choose another folder, before you copy.
- **Recordings in the database, but `DATA_PATH` is empty.** Then its disk is most likely not mounted, and uploads would go to a place where nobody finds them later. Each container that uses the files checks this again when it
  starts, because after a restart of the PC, Docker does not run `migrate`. They go on by themselves when the disk is there.

### The authors

`TOOL_AUTHOR` in `.env` is who made the tool. It is empty at first, and then nothing is shown. Write several people with `;` between them, up to 1000 characters
on one line. A comma belongs to the person, for example for a department: `TOOL_AUTHOR=Alex Example, Vehicle Measurement; Sam Example`. Users see them in this order after "Developed by":

- at the bottom of the start page, which everybody who can open the address can read, also without a login. From five people on, the first three are there, and how many more there are,
- in **About Meadas**, behind the own name at the top right, together with the version, which is the day and time of the build. All people are there, each on an own line,
- below the title of the **Manual** in the tool, also when it is printed.

Run `docker compose up -d` after a change. The manual as a PDF or Word file gets the people on its first page when `TOOL_AUTHOR` is set where it
is built, see [docs/manual/README.md](docs/manual/README.md).

## Login and HTTPS

1. **App registration** in the Microsoft Entra admin center:
   - Account type: this organization only
   - Platform: **Single-page application**, redirect URI `https://<your-server>/` (with the slash at the end), and
     `http://localhost:8080/` to try it on your own PC
   - No client secret and no API permissions beyond `openid` and `profile`
2. **Certificate**, for a team: put `server.crt` (with its chain) and `server.key` into one folder. For other names, set
   `CERT_FILE` and `CERT_KEY_FILE`. After a renewal, run `docker compose restart web`.
3. **`.env`:**

   ```bash
   AAD_TENANT_ID=<directory (tenant) ID>
   AAD_CLIENT_ID=<application (client) ID>
   BIND_ADDRESS=0.0.0.0
   CERTS_PATH=/srv/meas-viewer-certs
   SERVER_NAME=meadas.example.com # the domain name, only the name
   COMPOSE_FILE=docker-compose.prod.yml
   ```

4. `docker compose up --build -d`

The browser and the backend both need to reach `login.microsoftonline.com`.

### New domain name or certificate

The certificate has to be for the domain name. Its file begins with the certificate of the server, and the certificates of the authorities in between follow. The key has no password.

1. **DNS:** the name has to lead to the server.
2. **Check the files.** The first command has to show the name, and the other two have to show the same text:

   ```bash
   openssl x509 -in server.crt -noout -ext subjectAltName -enddate
   ```

   ```bash
   openssl x509 -in server.crt -noout -pubkey | openssl sha256
   ```

   ```bash
   openssl pkey -in server.key -pubout | openssl sha256
   ```

3. **Copy both files** into the folder of `CERTS_PATH`.
4. **Entra ID:** add the redirect URI `https://<new name>/` to the app registration. Without it, nobody can sign in. Remove the old one later.
5. **`.env`:** set `SERVER_NAME` to the new name, and `PUBLIC_URL` to `https://<new name>` for the links in e-mails.
6. Run `docker compose up --build -d`. When only the certificate is new, `docker compose restart web` is enough.

With `SERVER_NAME`, the old name and the IP address lead to the new one, so old links still work. With HTTPS, a browser warns before that if the new certificate is not for the old name too. Everybody signs in again at the new address, and what a browser itself keeps, such as an upload that is not finished, stays at the old one.

### Proxy

If signing in ends with "The server cannot reach Microsoft to check the login", the reason is in `docker compose logs backend`.
The backend does not use the proxy settings of your PC or your terminal, nor those of Docker in `~/.docker/config.json`, so set them in `.env`, then run `docker compose up --build -d`:

- **`BACKEND_HTTPS_PROXY`**: the address of the proxy, for example `http://proxy.example.com:8080`.
  `localhost` is the container itself there. For a proxy on the server, use the address that containers reach it at, often `http://172.17.0.1:3128`.
- **`BACKEND_NO_PROXY`**: hosts that are reached without it, with commas between them. `example.com` includes `ai.example.com`, and `*.example.com` does not work.
  Leave it empty if there are none.
- **`ROOT_CA_FILE`**: only if the log says `CERTIFICATE_VERIFY_FAILED`. The proxy then inspects HTTPS and replaces the certificate
  of Microsoft with its own. Put its **root certificate** into the folder `certs`, which Git ignores, and set
  `ROOT_CA_FILE=./certs/root-ca.crt`. Get the file from your IT department, because the server trusts everything it signs.

Who can do what:

- Every member of the organization can sign in; guests cannot. `AAD_ALLOWED_DOMAINS` limits it further.
- What somebody can do then depends on the [role](#roles).
- Recordings, DBC and ARXML files are private, except for administrators. The owner can share a workspace with chosen people or with a link, see [Workspaces](#workspaces), or a single
  recording with everyone who can sign in, view only.
- A session lasts 12 hours. An account that is disabled in Entra ID loses access when its session ends.

### Backup

Every night, or as often as you want, the recordings and the PostgreSQL database are copied to a bucket of [MinIO](https://github.com/minio/minio), or of another S3 storage. People can
work meanwhile. MinIO has to run on **another machine**: on the same disk, both are lost together.

1. **Bucket and key:** create a bucket in MinIO, for example `meadas`, and a user or an access key with this policy. It needs no other rights:

   ```json
   {
     "Version": "2012-10-17",
     "Statement": [
       {"Effect": "Allow", "Action": ["s3:ListBucket", "s3:GetBucketLocation"], "Resource": ["arn:aws:s3:::meadas"]},
       {"Effect": "Allow",
        "Action": ["s3:GetObject", "s3:PutObject", "s3:DeleteObject", "s3:AbortMultipartUpload", "s3:ListMultipartUploadParts"],
        "Resource": ["arn:aws:s3:::meadas/*"]}
     ]
   }
   ```

2. **`.env`:** the address is that of the API of MinIO, normally with port 9000, and not that of its web page. `localhost` does not work, because it is the container
   itself. Put a key with a `$` or a `#` into single quotes, and also the schedule.

   ```bash
   COMPOSE_PROFILES=backup
   BACKUP_S3_ENDPOINT=https://minio.example.com:9000
   BACKUP_S3_BUCKET=meadas
   BACKUP_S3_ACCESS_KEY=<access key>
   BACKUP_S3_SECRET_KEY=<secret key>
   BACKUP_SCHEDULE='30 2 * * *'
   BACKUP_TIMEZONE=Europe/Berlin
   BACKUP_KEEP_DAYS=14
   ```

3. `docker compose up --build -d`, then look at the first backup with `docker compose logs -f backup`. It ends with `Backup … is complete`.

- **When:** `BACKUP_SCHEDULE` is a cron expression, see below. The first backup starts at once, and so does one that was missed, for example because the PC was off.
  After an error, it tries again every 15 minutes, and `docker ps` shows `meadas-backup` as **unhealthy**. The administrators [are told](#monitoring), also when a backup does not come in time.
- **One more**, for example before an update: `docker compose exec backup backup now`. The schedule goes on as before.
- **In the bucket:** `database/` has a dump for each backup, `files/` the present files, and `deleted/` what was deleted or replaced since then. Only new and changed files are sent.
  After `BACKUP_KEEP_DAYS`, old dumps and deleted files are removed. A recording that somebody deletes for good is therefore still in the backup for this time.
- **Not in the backup:** unfinished uploads and `.env`. Keep a copy of `.env` in a safe place, because without it a new server has no settings.
- **HTTPS:** if an own certificate authority has signed the certificate of MinIO, set [`ROOT_CA_FILE`](#proxy) to its root certificate.
  With `http://`, recordings and the key go through the network unencrypted. The proxy is not used.

The schedule has five fields: minute, hour, day of the month, month, and day of the week (0 or 7 is Sunday). `*` is each one, `*/2` every second one, `1-5` from
1 to 5, and `8,12` both. The time zone is `BACKUP_TIMEZONE`. The log shows the time of the next backup.

| `BACKUP_SCHEDULE` | Backup |
|---|---|
| `'30 2 * * *'` | every night at 02:30 |
| `'0 */2 * * *'` | every 2 hours, at 00:00, 02:00, 04:00 and so on |
| `'0 */6 * * *'` | every 6 hours |
| `'0 8-18/2 * * 1-5'` | every 2 hours from 08:00 to 18:00, from Monday to Friday |
| `'0 1 * * 0'` | every Sunday at 01:00 |

- `*/2` in the **first** field is every 2 **minutes**, which is too often. For hours, it belongs into the second field.
- Each backup has a whole dump of the database, but only the new and changed files. Two backups never run at the same time: what the schedule wants during a long one is left out.
- With a day of the month and also a day of the week, one of them is enough, as always in cron.

**Restore**, on the same or on a new server with the same `.env`. This replaces the present database, and files that differ. On a new server, do it **before** the first `docker compose up`,
otherwise it makes a backup of an empty Meadas, and this is then the latest one:

```bash
docker compose stop
docker compose run --rm restore                      # lists the backups, with the time in UTC
docker compose run --rm restore 2026-01-31T013000Z   # one of them, or: latest
docker compose up -d
```

If `DATA_PATH` is a new folder, first give it to user ID 10001, as `.env.example` says. Try a restore once on another PC before you need it.

### Monitoring

**In the tool:** **State of the server** in **Administration** says whether each part works. When one does not work for 3 minutes, all administrators get a notification, and an e-mail if the
server [sends some](#notifications-and-e-mail). After a day there is another one, until it works again.

| Part | Does not work when |
|---|---|
| Reading recordings, Preparing signals | A job has been waiting for more than 15 minutes, and nobody works on it. While the worker is busy, it is only **Needs attention** |
| Clock | `beat` or `worker-light` has given no sign for 5 minutes, or for 30 while `worker-light` has long jobs |
| Queue, Search in the knowledge | `redis` or `models` does not answer |
| Database | 95% of its connections are used. From 80% on, it is **Needs attention** |
| Disk | It is more than 90% full, so new uploads are refused. From 80% on, it is **Needs attention** |
| Backup | The last one has failed, or the next one is 6 hours late. Before the first one, it is **Not set up** |
| AI Assistant | The containers `assistant` have given no sign for 5 minutes |

- The API looks once a minute, also when all workers are gone, and then sends the e-mails itself. **When the API, its database or the whole PC is away, nobody is told.** Let something on another PC ask
  `/api/ready`: it answers 200 when this PC can work, and else 503.
- When you have switched the backup off for good, Meadas still expects it. This makes it forget: `docker compose exec postgres psql -U meas -c "delete from server_signs where part = 'backup'"`

**With Prometheus:** set `METRICS_TOKEN` in `.env` to a secret of at least 32 characters, for example from `openssl rand -hex 32`, and run `docker compose up -d`. Without it, `/api/metrics` is not there.

```yaml
scrape_configs:
  - job_name: meadas
    scrape_interval: 30s
    scheme: https
    metrics_path: /api/metrics
    authorization:
      credentials: <METRICS_TOKEN>
    static_configs:
      - targets: [meadas.example.com]
```

| Number | What it is |
|---|---|
| `meadas_part_state{part}` | The table above: 0 works, 1 to look at, 2 does not work. An alarm for `== 2` covers all of them |
| `meadas_http_request_seconds{method,route,status}` | Time until an answer begins, and how many there were. `status` is `2xx` to `5xx` |
| `meadas_jobs{queue,state}`, `meadas_oldest_job_seconds{queue}` | Jobs that wait and run, and how long the oldest has been waiting |
| `meadas_disk_total_bytes`, `meadas_disk_free_bytes` | The disk with the recordings |
| `meadas_database_connections`, `meadas_database_connections_max` | Connections to PostgreSQL |
| `meadas_last_backup_timestamp_seconds` | When the last backup was complete. It is not there while the backup fails |

The numbers have no names of people, files or workspaces. They begin again from 0 when the container `backend` is made again.

**Follow a request:** each one has a number. It is in the logs of `web` and `backend`, and in the answer as `X-Request-ID`. When something goes wrong on the server, people see its first 8 letters:
`docker compose logs web backend | grep <number>` shows what has happened. An answer that takes more than 10 seconds to begin is in the log of `backend` too. A load balancer can give the number itself.

## Roles

There are three roles in the whole system:

| Role | Can do |
|---|---|
| **Visitor** | Everyone who is in no team. Uploads, analyzes, compares and exports recordings in **My workspace**, and works in those that others share. Sees 10 signals at once in the graph |
| **Member** | Everyone in a [team](#teams). Also sees 500 signals at once, has the workspaces of the team, shares them and single recordings, keeps recordings with a pin, makes [access keys](#access-keys) for programs, and asks the [AI](#ai-suggestions) and the [assistant](#the-assistant) |
| **Administrator** | Also confirms new teams and chooses their storage, sets the [prices](#prices-and-bills) and charges the bills, sees the [report](#administration), answers the [feedback](#feedback) of everyone, makes others administrators, gives workspaces to another team, and can do everything in every team and workspace: open, change, delete and restore |

In each workspace, a person is **Owner**, **Can edit** or **Can view**, see [Workspaces](#workspaces). Both roles have to allow something: a member who can only view a
workspace cannot share it.

- **The first administrator** is set on the server: `ADMINS=["ann@example.com"]` in `.env`, then `docker compose up -d`. Several are
  possible. The name is the one below your name when you click it at the top right. The object ID of the account in Entra ID
  works too, and stays the same when a user name changes.
- **All others** begin as visitors, and are members as long as they are in a team. It works at once, without signing in again.
- **More administrators:** tick **Administrator** next to a name under **Administration**, **People**. An administrator can be in a team or not. New workspaces belong to a team, so an
  administrator without one cannot create any.
- Nobody can use the tool without signing in: recordings are private, and a limit needs somebody whom it is for.
- Who is in `ADMINS` stays an administrator until the name is removed there. The last administrator cannot give up the role.
- Administrators can open the recordings of everyone, so give this role to few people. New administrators, managers and teams of a workspace are written to the log of the server. The last 200 changes
  are also under **People**, **Changes of administrators**. The table `role_changes` has all of them.

### Teams

![The page of a team, as a manager sees it](docs/manual/pictures/team-page.webp)

A team has a name, a cost center, people, workspaces and storage. A person is in one team at a time.

| Who | Can |
|---|---|
| Member | Work in the workspaces of the team, and create new ones |
| Proxy | Also answer who wants to join, who needs more AI budget, and services, for a manager, from one day until another |
| Manager | Also add and remove people, give their roles, choose a proxy, open and change all workspaces of the team, change its name, its cost center, its AI token and its limits, and see its costs and [bills](#prices-and-bills) |
| Administrator | What a manager can, in every team. Also set the prices, offer services, answer objections and charge the bills |

- **Create a team:** name and cost center are needed. An administrator confirms it at the top of **Administration**, or declines and can say why. Who has asked is the first manager. The team of an administrator is there at once.
  Two teams cannot have the same name. The server does not check if the cost center exists.
- **Join a team:** everybody in the company sees the names of all teams, what they do, their managers and how many people they have. The managers and their proxies get a
  [notification](#notifications-and-e-mail), and the first answer counts. When no manager can sign in, the administrators get it.
- There can be one open request for each person, and it can be withdrawn. After it was declined, one can ask again.
- **Another team:** who joins it leaves the first one with the yes of the new one. A manager can only add people who are in no team.
- **The last manager** cannot leave, be removed or become a member. Somebody else has to be a manager first. For a team whose managers are all away, an administrator does this on the page of the team.
- **A proxy** is a member of the team. Each manager can have one, and other managers can choose it too. The days are those of UTC. The list of answers says for whom a proxy has answered. It ends when one of the two leaves the team, or is not
  a manager or a member any more.
- **Who leaves** loses the workspaces of the team at once, also those for chosen people, and the access keys there stop. Nothing is deleted: recordings, pins, shares and links stay in the team, and **My workspace** stays with the person.
- **Changes** of the name and the cost center take effect immediately. The table `team_changes` has all of them, and the administrators get a notification about another cost center.
- **Close a team** is only possible without workspaces. Delete them first, or an administrator gives them to another team. The rows of closed teams and of who was in them stay in the database.

| Setting | What it is | Standard |
|---|---|---|
| `PERSON_QUOTA_BYTES` | Bytes in **My workspace** of each person | `5000000000` |
| `TEAM_QUOTA_BYTES` | Bytes for all workspaces of a new team together. **Administration**, **Teams**, **Storage** changes it for one team | `200000000000` |

#### Prices and bills

![The costs of a month, and the bills](docs/manual/pictures/team-costs.webp)

Without prices, nothing is billed, and nobody sees a price. Administrators set them under **Administration**, **Prices**, when each team shall pay its part with its cost center. Meadas moves no money: it makes a bill for each team and month, and one CSV
file for the finance department.

| Part of a bill | How it is calculated |
|---|---|
| **Subscriptions** | The price, for each person who was in the team in this month, also for a part of it. Who changes the team is on the bill of the first team of the month |
| **AI** | Only questions with the **Meadas token**: the tokens, at the price of the model at the time of the question. One line for each model |
| **Storage** | The day with the most storage, above what the subscriptions include |
| **Services** | Amounts that a manager or a proxy has approved, in the month of the approval. A credit is a negative one, and needs no approval |

- **New prices** always begin with the next month, and can be changed or withdrawn until then. The managers of all teams get a notification. Prices of AI models count at once, for new questions. When there are prices, a model without one cannot be used with the Meadas token.
- **Limits:** managers can set the most that a month may cost, and the most that each person may use the Meadas token for. They get a notification at 80% and 100%. Then the server refuses what costs more until the next month: questions with the Meadas token (`429`),
  uploads above the included storage (`413`), new people and services (`409`). What is there stays usable. A question that has begun is finished, so a limit can be passed a little. A member at the personal limit can request more for this month.
- **Bills** are made by the hourly cleanup on the first day of a month (UTC), also later when the server was off, up to 3 months back. Managers can object until the end of the 5th working day after that. Administrators answer, and can add a line that corrects the
  bill. They charge a month when the time is over, and bills with an open objection wait. A bill that is not charged follows the name and the cost center of the team, and a charged one never changes.
- **The file for finance** has one line for each part of each charged bill: month, team, cost center, item, text, amount, currency and the day when it was charged.
- **Who sees what:** managers see what each person has used the Meadas token for in this month as an amount, and never what was asked. `COST_OF_PEOPLE=false` hides the amounts of single people, for example until the works council has agreed. The limits still count.
- Money is stored as whole millionths, and each line of a bill is rounded to cents. `app/services/costs.py` calculates a month, and `bills.py` makes the bills.
- The bill of the AI provider can be different, for example with a discount for repeated text, or because of questions of administrators without a team. Compare both now and then.

| Setting | What it is | Standard |
|---|---|---|
| `CURRENCY` | The currency of all prices, three letters as in ISO 4217. Nothing is converted, so do not change it after the first bill | `EUR` |
| `COST_OF_PEOPLE` | Whether managers see the AI costs of each person in the team | `true` |

#### Storage and signals

The managers of a team get a notification when more than 80% of its storage is used. When more is stored than the limit, all of it can still be opened and downloaded, but nothing can be added.

Without a team, people see 10 signals at once in the graph. `VISITOR_SIGNALS` changes this number.

- Who adds more gets the window about the teams, and nothing is added.
- A display, a link or a session of somebody else can have more. The first ones are shown, in the order of the lanes, and the others stay in the legend with a lock. Nothing of the
  display is lost, and when one signal is removed, the next one is shown.
- The curves, the statistics, the table and the export follow the limit. The trace, the search, the events and the vehicle view do not, because they need many signals to work at all.
- The server refuses each request for curves, statistics, tables and exports with more signals than that. It does not add up requests, so this limit makes the difference
  between the roles clear, but does not protect data: a visitor can look at all signals, one after the other.

The limit of the storage counts recordings and their converted data. A recording is accepted when its file still fits, and its converted data can then go a little above the limit. DBC, ARXML and
diagnostic files, each up to 50 MB, and pictures in the feedback do not count.

What a role can do is only in `backend/app/services/roles.py`. All other code asks for a feature, such as `roles.need(user, Feature.SHARE)`, and never for the role. The
browser gets the list of features to show what is possible, but the server decides for each request.

## Try it without real data

Open **Examples**, the first folder above the recordings in every workspace. It has all recordings of [`docs/example`](docs/example) with their videos, DBC
file and names, and the source code of a control unit, see [Examples](#examples). Nothing has to be uploaded or attached.

The sample generator writes an MF4, a BLF, an ASC and DBC files, and other ones for the buses besides CAN. `sample_logger.mf4` has the signals of the MF4 and the frames of the BLF in one file. Attach `sample.dbc` to CAN 1 and
`sample_j1939.dbc` to CAN 2. The CAN logs contain faults for the bus health: lost frames of `VehicleMotion` at
63.2 s, a burst of error frames on CAN 2 at 80 s, and in `SteeringAngle` a counter that stands still at 70 s, wrong
checksums at 75 s and an invalid state at 90 s. The CAN FD message `BatteryStatus` has wrong checksums at 100 s.
For the vehicle view, attach `vehicle.dbc` to CAN 1 of `vehicle.blf`. Both are also in [`docs/example`](docs/example), so you can try it
without the generator. They have curves, other cars, a truck, a pedestrian who makes the
car stop hard with a wheel that locks, and parking backwards. The front radar has a list of 32 objects with one CAN FD message for
each (`Object_01` to `Object_32`): also parked cars, a queue, people on the pavement, cyclists and posts. It says their acceleration ahead and to the side, and how exact it is.
A camera (`Cam_…`) and a corner radar that looks 50° to the left (`CrFL_…`) see the four most important of them. The camera loses the car ahead between 20 and 23 s, and is too hot from 50 to 54 s. The radar only
predicts the car ahead at 30 s, and is blind from 86 to 92 s. There are also traffic signs, traffic lights at 65 s, the edges of the
road and the free space. The lines of the lanes beside the own one, the width of the road, and in which lane and direction the others
drive are there too. The signs are speed limits, a warning with a flashing light above it, no overtaking, no entry, priority road and
a pedestrian crossing. At the crossing there is one traffic light for the own car, one with an arrow to the left and one for the
pedestrians. The message `VehicleLights` has the turn signals, the hazard lights, the low and high beam and the fog lights of the car.
Load `docs/vehicle_mapping_example.csv` in **Vehicle** to see all of it.

The sensors only see what a real one could see from its place. Everything is invented, but the limits have the size that data sheets name:

- **How far.** The front radar sees cars up to 120 m straight ahead, up to 70 m at 45° and up to 20 m at 60°. People reflect less, so they must
  be closer: about 75 m straight ahead and 35 m beside that. The camera finds cars up to 80 m and people up to 55 m.
- **What is hidden.** Cars and trucks hide what is behind them, such as people behind a parked car, or the end of a row of parked cars. A new
  thing must be in sight with at least a third of it. The camera looks over a car, but a truck also hides signs and traffic lights.
- **Below the car ahead.** A radar also sees the car ahead of the car ahead, because its waves go through below the first one. It then says
  "Mostly hidden". The camera does not see it.
- **When something appears or gets lost.** It takes three cycles until it is in the list. When it is lost, the sensor predicts for half a second where it is.
- Buildings, guard rails and hills hide nothing in these recordings.

There are five more drives in the same folder, also 120 s long each. The same `vehicle.dbc` and mapping fit to them, so they are also good to try the
comparison and the search in many recordings:

| Recording | What happens, and at which second |
|---|---|
| `motorway.blf` | A car in the blind spot (11), changes the lane (14) to overtake a truck, and goes back (28). Another car cuts in (37). Leaves the lane without a reason (50). Gantries with 100 and 80 (50, 59), a traffic jam (60) with a motorcycle between the lanes (70), which ends (80). Changes the lane again (94), and brakes for a truck that drives around a car that has broken down (101 to 112). It signals each change of the lane, but not at 50. Hazard lights at the traffic jam (60 to 68) |
| `city.blf` | A stop sign with crossing traffic (0), children on a pedestrian crossing (13), a red light and then a green arrow to the left (28 to 35), a bicycle that is passed over the line (46), a child that runs onto the road (60), and give way (77). Drives around a truck that stands in the lane (95), then a parked car leaves its place just ahead (103). Both wait at a red light (113). Turn signals for the turn and for each time it drives around something |
| `country_road.blf` | Wants to overtake a tractor, but goes back because a car comes (19 to 23), then overtakes it (28). Two deer (56). The sensors have faults: both start late (0), the camera is blocked (40 to 45), the radar is turned to the side (47 to 53), and has failed (60 to 66). In a sharp curve, a car comes over the line in the middle (79). The sun blinds the camera a bit (86 to 93). Overtakes three bicycles (99), and waits for a train (114). High beam while nobody is ahead (31 and 54), and fog lights (38 to 48) |
| `roadworks.blf` | On a motorway: another car passes on the right (1 to 7), wants to go left but somebody is there (14 to 18), overtakes a truck (21 to 35). Yellow lines, posts and 80 (from 38). Drifts out of the lane (46), and steers around a lost box (57 to 60). The camera fails (70 to 80). The end of a traffic jam (80 to 91) with hazard lights, where a car behind brakes late (94 to 97) |
| `parking.blf` | Drives backwards out of a parking place (4 to 22), stops for a car (8) and a bicycle, and waits for a barrier in gear N (35 to 40). The passenger gets out at the street (55 to 68). Parks backwards between two cars (68 to 93). The driver gets out (100) and opens the hood (107) |

Two corner radars look back, to the left (`CrRL_…`) and to the right (`CrRR_…`). They say what is in the blind spot, and how long it takes
until something is there. In `vehicle.blf`, a car crosses behind while the car parks backwards (77 to 87).

For the [dashboard](#dashboard), the cars in `city.blf` and `parking.blf` are **electric cars** (`ElectricDrive`). In `city.blf` the battery is
nearly empty. In `parking.blf` it is cold, so the power is limited, and the lamp of the electric system comes on (40). The others have
an engine (`EngineData`). `vehicle.blf` begins before the engine starts, so all warning lamps are lit for a moment. In `country_road.blf` the
fuel is low, and the engine lamp comes on (88). In `motorway.blf` it is the one for the tyre pressure (70). Doors are open in `vehicle.blf` (0 to 1, and with the trunk from 90 to 102), and in
`city.blf` one is not closed while the car drives (5 to 9). `parking.blf` has the trunk (0), the front doors (61 and 100) and the hood (107).

The messages `ACC_Info`, `BrakeAssist`, `LaneAssist`, `RearAssist` and `MoreAssist` have the [functions of the car](#functions-of-the-car). They fit to
what happens: the warnings come from what the invented radars see. Good places to look at:

| Function | Recording, and second |
|---|---|
| ACC, with other set speeds and time gaps | `motorway.blf` (from 2), `roadworks.blf` (from 10) |
| ACC, set aside by the driver | `country_road.blf` (18 and 27), `motorway.blf` (13) |
| FCW, then AEB, because the driver does not brake | `city.blf`: a child runs onto the road (59.1, and 59.9 to 61.8) |
| FCW, then EBA, because the driver brakes | `vehicle.blf` (65 and 66), `country_road.blf` (53.7 and 54.3) |
| FCW, then AES, because the driver steers. AEB does not brake then | `roadworks.blf`: a lost box (57.4, and 58.1 to 60.3) |
| LDW and LKA | `motorway.blf` (50), `roadworks.blf` (46.7, and the driver steers against it from 47.1) |
| BSW and LCA | `motorway.blf`, before and while it changes the lane. They flash in `roadworks.blf`, because the driver signals (1.5 to 4, 14 to 18) |
| RCTA | `parking.blf`: a car from the right (5.5), a bicycle from the left (9 to 16). `vehicle.blf` (83) |
| Rear AEB | `parking.blf`, for the car from the right (7.9 to 9.4) |
| RCW | `roadworks.blf`: a car brakes late behind the end of the traffic jam (94.5 to 97.4) |
| DOW | `parking.blf`: a bicycle, while the passenger opens the door (59 to 62), and a car, before the driver gets out (95 to 98) |
| PDC | `parking.blf`, while it parks between two cars (86 to 93) |
| Switched off, and on by the driver | `roadworks.blf` (0 to 7), PDC in `parking.blf` (35 to 44) |
| Fault of the front radar: ACC, FCW, AEB, EBA and AES | `country_road.blf` (60 to 66) |
| Fault of the camera: LDW, LKA and AES | `roadworks.blf` (70 to 80) |
| Fault of a rear radar: BSW, RCTA, RCW, rear AEB and DOW | `country_road.blf` (68 to 74) |

How the drives are made, so that the values fit together:

- **Speed and steering.** The acceleration needs a moment to change, as in a real car, and nobody holds the speed or the lane exactly. The
  wheel speeds, yaw rate, both accelerations, GPS and the steering wheel all come from the same movement, each with its own noise and offset.
- **ACC** keeps about the time gap that is set. It is shorter for a while after another car cuts in or the lane changes.
- **Pedal and light.** `BrakePressed` is the foot of the driver. `BrakeLight` is also on when ACC, AEB or the rear AEB brakes.
- **Pressure.** `BrakePedalPressure` comes from the foot, `BrakePressure` is in the brakes: about 10 bar for each m/s². They differ when
  the car brakes by itself (`city.blf` at 60: 88 and 0 bar), when the EBA helps (`country_road.blf` at 55: 61 and 36 bar), and in the
  electric cars, whose motor slows them down first (`city.blf` at 104). In `vehicle.blf`, the ABS lets pressure out when the wheel
  locks (67.1).
- **Steering.** `SteeringWheelSpeed` is how fast `SteeringWheelAngle` changes: up to about 550 °/s by hand, while it parks or turns.
- **Slippery road.** In `vehicle.blf`, it is 3.5 °C. That is why a wheel already locks at 4 m/s².

Some values are in the DBC file, but in none of the recordings: signs in mph, a traffic light with an arrow to the right, a full list of
objects, and for some functions the states "Off" or "Driver override".

`sample_network.blf` and `.asc` hold LIN, FlexRay and Ethernet, with a wrong checksum and a missing response on LIN every five seconds.
Attach `sample_network.arxml` to LIN 1, FlexRay 1 and Ethernet PDU 1.
`sample_container.blf` and `.asc` hold CAN FD frames with several PDUs in each. Attach the same ARXML file to CAN 1, see [Container PDUs](#container-pdus).
In it, `MotorPdu` has wrong checksums at 3.0 s and is missing once at 7.0 s.
`diagnostics.blf` holds a tester that talks to four ECUs, see [Diagnostics](#diagnostics-uds). Its names are in `diagnostics_names.csv`,
two of the ECUs are described in `diagnostics_vehicle.pdx`, and the gateway in `diagnostics_gateway.cdd`. All four are also in [`docs/example`](docs/example).
`city.mf4` is the same drive as `city.blf`, recorded inside the control unit of the driver assistance: distances and states of its software, with the names of the
[sample software](docs/example/software). It starts 3.25 s before the log. The software asks the car to brake with -9 m/s², but the bus says -8.5 (59.9 to 61.8). Open both [in one window](#bus-log-and-measurement-file-together).
The drives have [videos](#videos) too: `vehicle.avi` for `vehicle.blf`, and `city.mp4`, `motorway.mp4`, `country_road.mp4`, `roadworks.mp4` and
`parking.mp4` for the recording with the same name. A camera behind the windscreen would have seen this at the same time: other cars,
people, signs, traffic lights, brake lamps, fog and the low sun are where the signals say. The time and the speed are in each picture.
Upload a recording and its video, and open **Side by side**.

- **In [`docs/example`](docs/example)** the videos look like those of a real camera, but nothing in them was filmed. They are calculated
  with Blender, which takes some hours. [`docs/example/film`](docs/example/film/README.md) says how, and names the sources.
- **The generator** draws the same drives in simple shapes, so that it is done in about a minute.

`diagnostics_ethernet.blf` holds the same over Ethernet with two ECUs, and `diagnostics_ethernet_names.csv` its names, see [DoIP](#diagnostics-over-ethernet-doip).

```bash
cd backend && python -m app.samples ../samples
```

## Develop

[docs/developer](docs/developer/README.md) is the place to start: the system in pictures, where things are in the code, and how to add an endpoint, a table, a file format or a panel.
Administrators also find it in the tool, with **For developers** in [Administration](#administration).

Python 3.14 or newer and Node 22. No Docker, PostgreSQL or Redis needed: by default the API uses SQLite and
runs jobs in its own process.

```bash
cd backend
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.lock -e '.[dev]'
python install_models.py        # local multilingual search, also run by the Docker build
pip install ./native            # optional, needs Rust 1.88 or newer: BLF and ASC files are read and written, and invalid values are found, much faster
mkdir -p data && alembic upgrade head
python -m tests.fake_entra &    # stands in for Microsoft, so no app registration is needed
export AAD_AUTHORITY=http://localhost:8765 AAD_CLIENT_ID=dev-client COOKIE_SECURE=false
export ADMINS='["ann@example.com"]'
export AAD_TENANT_ID=00000000-0000-0000-0000-000000000001
uvicorn app.main:app --reload --reload-dir app    # http://localhost:8000/api/docs, after the sign-in
pytest
```

```bash
cd frontend
npm install
npm run dev                                        # http://localhost:5173
npm test
```

The login is required here too. Ann is an administrator, and Bob and Carla begin without a team. Anyone can sign in as anybody with `tests.fake_entra`, so never point a real server at it.

### The user manual

`docs/manual` has the text of the manual and of a presentation, and a script that takes all of their pictures from the tool as it is
now. GitHub builds them for every pull request and for `main`: **Actions**, **Manual**, choose a run, **Artifacts**. To build them
yourself, or to import the manual into Confluence, see [docs/manual/README.md](docs/manual/README.md).

Whoever changes what users see or can do changes the manual too. The check **Manual is up to date** fails otherwise, see
[CLAUDE.md](CLAUDE.md).

## Workspaces

![The workspaces of a user](docs/manual/pictures/workspaces.webp)

A workspace holds recordings with their DBC and ARXML files, displays, and names of counters and checksum algorithms. Everyone starts with
one. Click its name above the list of files to go to another one or to create one, for example for each project or vehicle.

| Action | How |
|---|---|
| Share it | **Share**, then a part of the name of the person. They must have signed in here once |
| Let a program upload into it | **Share**, **Access keys**, see [Access keys](#access-keys) |
| Share it with a link | **Share**, **Link**. Choose if the link only leads there, or also lets everybody in who signs in, to view or to edit |
| Find a recording among many | The line above the list: **Type**, the date of the upload or the recording, what the **Checks** have found, and **Sort by**. Filters go through all folders, or stay in the open one. The dates are those that the list shows: the days of bus logs are as in the file. The browser remembers the order, and the filters stay until the page is loaded again or another workspace is chosen |
| Put recordings into a folder | **New folder**, then drag them there, or tick them and use **Move to** |
| Download a recording | The arrow in its row. You get the file exactly as it was uploaded, with its new name if it was renamed, also when it could not be read. For single signals, open it and use **Export** |
| Rename a recording | The pencil in its row. The extension stays, and `/ \ : * ? " < > \|` are not possible. Two recordings can have the same name. A video that waits for a recording with the new name goes to it. The tool does not keep the name before, except in **Undo** |
| Move a recording to another workspace | The folder in its row. Bookmarks, computed signals, DBC and ARXML files go with it |
| Change several recordings | Tick them, with `Shift` all up to the last one. Then open, move, keep, check or delete them together. With **Can view**, they can be opened |
| Go back to the start of the workspace | **Meadas** at the top left of a page. **All files** goes back to the folder that was open |
| See the databases of another workspace | **Databases** above the list, then **Library of “…”** |
| Rename or delete it | **Share**. Deleting takes all of its recordings with it. **My workspace** stays |
| Restore what was deleted | **Undo**, or later **Recently deleted** in the menu with the workspaces |

| Who | Can |
|---|---|
| **Can view** | Open and download recordings, open displays, see the results of the checks, search the [knowledge](#knowledge), and ask the [assistant](#the-assistant) as a member |
| **Can edit** | Also upload, change, rename, move, delete and restore recordings, folders, DBC and ARXML files, displays and checks, teach the [learned signals](#learned-signals), and change the [knowledge](#knowledge) |
| **Owner**: who has created it, the managers of the team, and administrators | Also share (only in a [team](#teams)), rename, delete and restore the workspace, choose its standard display, and share a single recording with everyone |

- **My workspace** is only for one person. Everybody has one, and it cannot be shared or deleted. To share a recording, move it to a workspace of the team, or share the single recording with everyone.
- All others belong to a [team](#teams), up to 200 for each. **Whole team can edit**, **Whole team can view** or **Selected people** says what everybody in the team can do there. Single people, also of other teams, can be added, and the higher right counts.
- Files count for the [limit](#teams) of the team, whoever has uploaded them, and those in **My workspace** for the person. The menu shows the size of each workspace.
- **Finding people:** in a team, from two letters on, up to 8 people are suggested whose name or user name has them. Only the owners of a workspace share it.
- **Link:** `#/w/<workspace>`, and `/f/<folder>` behind it for a folder. A link that lets people in also has a random key. Whoever opens it is added to the
  people of the workspace. It never takes away a right that somebody has already. When it is switched off, the key is deleted, and a new link gets another one.
- **Asking for access:** who opens a workspace, recording or comparison that is not shared can ask. The answer to the person does not say if it exists. The owners
  see the question on the page with all files, and one of them answers with **Can view**, **Can edit** or **No**. It is forgotten after 30 days.
- **New** marks a workspace of somebody else until it is opened once.
- **Folders** belong to the workspace, so everybody there sees the same. There is one level of them. A workspace has up to 500, and each has a name of up to 80 characters, one of 8 colors, and up to
  10 tags of up to 30 characters. Deleting a folder keeps its recordings. A recording that goes to another workspace leaves its folder. The search goes through all folders, also by their names and tags.
- A new workspace starts with a copy of the counter names and checksum algorithms of your **My workspace**.
- Recordings that others share with everyone are in the menu under **Shared with everyone**.
- In a shared workspace, the name below the upload date says who has uploaded a recording.
- What is deleted stays under **Recently deleted** for 7 days (`TRASH_DAYS`) and does not count for the limit. When the disk is
  almost full, it is removed earlier. Recordings that nobody has opened for 14 days are deleted at once. Answers of the assistant stay in the [archive](#knowledge).
- How you left the graph of a recording, the colors of signals, the columns of the tables with their widths, the grid and the way you search are kept on the server
  for you alone, so they are the same on every PC. Save a display to share them.

### Examples

![The examples, which everyone can open](docs/manual/pictures/examples.webp)

The workspace **Examples** has the sample recordings, and software that fits to them, for everyone who signs in, also without a team. It is the first card above the recordings of every workspace, and the
first line in the menu. Its address is the same on every server: `#/w/eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee`.

- **View only for everybody.** The server refuses each change, also from administrators: upload, move, rename, share, change the owner and delete. The report of the
  administrators does not list it. People can download a recording and upload it to their own workspace.
- **It fills itself.** The image of the backend has the files of `docs/example`. At each start and once an hour, the server adds what is missing. When an update brings
  other files, the old ones are replaced. Otherwise nothing happens, so links to the examples go on working. The first time takes about a minute.
- **Storage:** some 100 MB on the disk. They do not expire and count for nobody.
- **Files:** a video belongs to the recording with the same name, a file with names to the recording whose name it begins with, such as `diagnostics_names.csv`
  to `diagnostics.blf`, and the DBC file to CAN 1 of all of them.
- **Source code:** each folder in `docs/example/software` is a project that the [assistant](#source-code) can read there. Everybody can read it, because it is invented, and only the server can add to it. Asking about it
  needs `AI_SOURCE_CODE`, as everywhere. An older version has its number at the end of the name of the folder, such as `driver-assistance-2.3`. It is imported again when its files have changed.
- **Without them:** `EXAMPLES=false` in `.env`, before the first start. Those that are there already stay.

### Administration

![The report for administrators](docs/manual/pictures/report.webp)

Administrators have **Administration** at the top of the list of files. It shows for the last 7, 30, 90 or 365 days:

- **State of the server:** whether each part works, and the jobs that have failed, see [Monitoring](#monitoring)
- **Numbers:** disk, recordings, workspaces and people
- **Requests for new teams:** see [Teams](#teams)
- **Costs** and **Prices:** two more pages, with what each team costs in this month, the bills, objections, services and credits, and the price list, see [Prices and bills](#prices-and-bills)
- **Needs attention:** a disk, a team or a person near the limit, teams whose managers have not signed in for 90 days, and workspaces that nobody has used for 60 days
- **People at the same time:** the most people who used the tool in the same 10 minutes of each day, and when that was
- **Charts:** what is stored, uploads per day, the largest workspaces, and the workspaces with most uploads. Point at a day to read its value
- **Upload and reading times:** the upload speed and the reading speed of bus logs per day, the average times of each format, and the 20 latest and 20 slowest files
- **AI usage**, if the server has an [AI](#ai-suggestions): questions and tokens per day, the people with most tokens, what the AI was used for with which model, and how many
  suggestions people kept or changed
- **Workspaces:** **Open** shows the recordings, and the number under **Databases** the DBC and ARXML files. **Manage** renames, shares or deletes a workspace, or gives it to another team. Deleted ones can be restored
- **Teams:** cost center, managers, people, workspaces, and the storage with its limit, which can be changed there
- **People:** the team, who is an administrator, what each person stores in **My workspace**, and the last sign-in. The list has pages, and can be searched, filtered by team and by what needs a look, and
  sorted. **Changes of administrators** says who has made whom an administrator

The lists, the times of files and the AI usage can be saved as CSV, and the report can be printed or saved as PDF. Long lists are printed with the rows of the page that is open.

**For developers** at the top opens [docs/developer](docs/developer/README.md) as a page of the tool, `#/developer`. Only administrators see the button and can open the address.
Still, nothing in it may be secret: like the manual, it is a part of the web pages, and the files with its text and pictures are not behind the login.

- Recordings expire, so the past cannot be counted later. The charts over time begin on the day when the server is started for the first time.
- **Workspaces of others:** an administrator can open all workspaces, but the lists only have those of the own team and those that are shared with this person. The menu with the workspaces, and the one on the page **Databases**, search
  in all others by name, team and person: 30 at once, the last used ones first, without a search only those with recordings or databases. A line above the list says that the workspace belongs to somebody else.
- This is about the databases in Meadas, such as DBC files. No role gives access to PostgreSQL: it has no port outside of Docker, and only who controls the server can read it.
- **People at the same time** counts who was signed in and whose browser has asked the server for something. A page that is open does this by itself, also when nobody touches it, but mostly
  not when it is behind another tab. The 10 minutes begin at 10:00, 10:10 and so on. Days begin at midnight UTC. Only the number of each day is kept, for 400 days. Who it was is deleted
  when the next 10 minutes begin, or within an hour. The number helps to decide when [another PC](#more-than-one-pc) is needed.
- After **Transfer to another team**, the workspace counts for the storage of that team. Chosen people keep their rights.
- **My workspace** of a person always stays. When it is given to a team, its content goes to a new workspace there, which this person can still edit.
- **AI usage** is kept for 400 days. For each day and person it has the number of questions, tokens and seconds, the use and the model, but not
  what was asked or for which recording. All administrators see it, so tell the people who use the AI. Questions without a useful answer count too,
  because they can cost tokens. When there was no answer at all, the tokens are not known and count as 0.
- **Upload and reading times** are in the table `file_times`, one row for each file and each group of signals, for 400 days. They stay when the recording is deleted, without its name, and begin
  with the update to this version. The upload is measured on the server until the last part has arrived, without breaks of more than 10 minutes. Waiting begins when the
  file is complete and ends when a worker takes it. When the worker was lost, waiting includes the first attempt. MF4, MDF and ByteSoup files have no reading speed, because
  only their list of signals is read at first, and the frames in an MF4 file. Videos, changed recordings, the examples and files that could not be read are not counted.
- **Last used** is when somebody of the workspace uploaded or opened a recording. Administrators who only look do not count.

### Feedback

![The board with the requests of everyone](docs/manual/pictures/feedback-board.webp)

**Feedback**, at the top of every page and with `F2` in a recording, is for everyone: report a **Bug**, ask for a **New feature** or an
**Improvement**, or get **Support**. **Your requests** has the answers and the state of each one.

Administrators work on them on the board, under **Administration**, **Feedback board**. It has the columns **New**, **Planned**, **In progress**,
**Done** and **Declined**. Drag a card to another column, or click it to answer and to choose the state, the priority, the kind, and who it is assigned to.
Each state and each kind has its own color, here and in **Your requests**: states are filled, kinds are light and have an icon.

- Only the person who has sent a request and the administrators can read it, because it can be about a private recording. The person does not see
  the priority or who works on it.
- Each request has a number, such as `#12`, which is also in its address: `#/feedback/12`. It is never given to another one, also when the request
  is deleted. Numbers can be missing in between.
- A request and each comment can have 5 pictures, 50 in all: PNG, JPEG or WebP, up to 5 MB each. The server looks into the file, not at its name.
  Pictures are in the folder `feedback` of the data directory, and are deleted together with the request.
- With the text, the browser sends the address of the page, the version of the tool and the name of the browser. The person can switch this off.
- The number on the button says that there is something new. The bell and the [e-mails](#notifications-and-e-mail) say it too.
- A person can have 100 open requests, with up to 500 comments each. The board shows all that are open or wait for an answer, and the last 200 of the others.
- Who has sent a request can delete it as long as it is new and nobody has answered. Administrators can delete all of them.
- Everything stays in the database of the server, and nothing is sent to anybody else, also not to GitHub.

### Notifications and e-mail

The **bell** at the top of every page has a number when there is something new. A click on a line opens what it is about.

| About | Who hears of it | What |
|---|---|---|
| Teams | Administrators | Somebody wants to create a team, or a team has another cost center |
| | The managers and their proxies | Somebody wants to join the team |
| | The managers | Somebody has left the team, a proxy has answered for them, or another manager has chosen a proxy |
| | The person | The answer, and every other change: another role, a proxy for somebody, removed, or the team was closed |
| Workspaces and sharing | The person | A workspace was shared with them |
| | The owners | Somebody asks for access |
| | Who made an [access key](#access-keys) | It ends in 14 days, or somebody else has deleted it |
| Feedback | Administrators | A new request, or an answer of the person. When it is assigned to somebody, only this administrator |
| | The person | An answer, or another state |
| Problems of the server | Administrators | A [part of the server](#monitoring) does not work |

- When one person has answered a request, the notification is read for the others too. Nobody is told what they did themselves.
- The list shows the last 50. They are deleted after 90 days.

**E-mails** are optional and go through the mail server. The settings have the names that Lab Mango uses, so its values can be copied. Set them
in `.env`, then run `docker compose up -d`:

| Setting | Meaning | Standard |
|---|---|---|
| `EMAIL_HOST` | The mail server (SMTP). Empty: no e-mails | empty |
| `EMAIL_PORT` | Its port | `25` |
| `EMAIL_USE_TLS` | Encrypts with STARTTLS, usually on port 587 or 25. The certificate of the server is checked, also against `ROOT_CA_FILE` | `true` |
| `EMAIL_USE_SSL` | Encrypts from the start, usually on port 465, with the same check. Then set `EMAIL_USE_TLS=false`, because only one of the two can be `true` | `false` |
| `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD` | Only if the mail server wants a login. This needs encryption | empty |
| `DEFAULT_FROM_EMAIL` | The sender, for example `Meadas <meadas@example.com>` | needed with a host |
| `PUBLIC_URL` | The address of this tool for the links, for example `https://meadas.example.com` | needed with a host |

Then click **Send me a test** at the end of **Administration**. When the mail server does not take it, the reason is there. The backend does not start with settings that cannot work,
and says which one is wrong.

- An e-mail goes out one minute after the notification, and only when it was not read in the tool until then. There is at most one in an hour about the same thing.
  When something new happens later, there is another one, also when the notification before is still unread.
- **Send me a test** sends from `backend`. All other e-mails are sent by `worker-light`, and `beat` starts it every minute. When only the test arrives, these two may still
  run with old settings: `docker compose up -d` without the name of a service gives the settings to all. Then `docker compose logs worker-light` says what was refused.
- The subject of each e-mail starts with `[MEADAS]`, for example `[MEADAS] Test of Meadas`.
- What happened before the mail server was set up is not sent later. It is only behind the bell.
- Everyone chooses in the menu behind the own name about what to get e-mails.
- The address is the user name of the login. When these are no mailboxes, add the optional claim `email` for ID tokens to the app registration in Entra ID
  (**Token configuration**). It is then used first, from the next sign-in on.
- When the mail server is down, the e-mail is tried again after 2 and 10 minutes, and after 1, 4 and 12 hours. An address that does not exist is not tried again. **Administration**
  shows how many have not arrived in the last 7 days. The log of the server has the reason, but no addresses.
- An e-mail can come twice when the server is stopped at the wrong moment. Both have the same `Message-ID`.
- E-mails have names of people, workspaces and recordings, what somebody needs a team for, cost centers, and the titles of feedback. The text of feedback stays in the tool, because it can be
  about a private recording.
- Exchange Online: Microsoft plans to switch off passwords for sending by SMTP, for existing organizations at the end of December 2026
  ([plan of Microsoft](https://techcommunity.microsoft.com/blog/exchange/updated-exchange-online-smtp-auth-basic-authentication-deprecation-timeline/4489835)). Use a mail server
  inside your network that takes e-mails from this server without a login, as Lab Mango can.

### Automatic checks

![The result of the checks in the list of files](docs/manual/pictures/checks.webp)

Every new recording is checked after the upload, and again when its DBC or ARXML files change or when it is moved to another workspace.
The list of files shows how much was found, for example **13 findings, 2 events**. It is bold when
there is something to look at. Click it to see what; **Show** opens the recording with the findings or the events.

This is information, not a verdict: nearly every recording has findings, for example from messages and signals that nobody uses.

**Checks** above the list says what is checked in this workspace:

| Check | What it counts |
|---|---|
| Bus health of logs (BLF, ASC) | Findings of the kinds that you ticked. Values that are not available, and differences from the DBC or ARXML file, are very common, so they do not count at first |
| Search for events | How often the conditions are true. Make one in the panel **Events** with **Save as check** |
| Known problems | Which solved cases of the [knowledge](#knowledge) have their pattern in the recording |

- Searches find signals by name, like displays. Computed signals that they need are created in the recording.
- A search with a pattern such as `*_Status` looks at all signals with such a name in each recording, and the result names those that were found.
- When a signal of a search is missing, for example because no DBC or ARXML file is attached yet, the result says so.
- After a change of the checks, older results are marked as outdated until you click **Check all recordings again**.
- A search looks at each signal that it needs, so an MF4 file takes a little longer until its result is there. Uploads go first.

## Uploading files

Choose files, or drop files and whole folders on the page. Two files are sent at the same time, the others wait. You can
open other recordings meanwhile; the button at the top shows the progress on every page.

| What happens | What the viewer does |
|---|---|
| The connection is lost | It waits and continues by itself |
| The page was closed, or the PC restarted | Press **Continue** in the list and choose the same file again: only the missing parts are sent. Unfinished uploads are kept for 24 hours |
| You have the same file already | It says so before anything is sent. **Open it**, or **Upload anyway** |
| The file has a wrong format | It is refused after the first 32 MB, not at the end |
| A part arrives damaged | The checksum does not fit, and the part is sent again |

Checksums need HTTPS or `localhost`, because browsers only offer them there. Without them,
uploads work and survive a lost connection, but parts are not verified, duplicates are not noticed, and an upload cannot
be continued after the page was closed.

### Access keys

With an access key, a program uploads without a sign-in, for example on a test bench. Who is in a team and can edit a workspace makes one there under **Share**, **Access keys**.

```bash
curl -O https://meadas.example.com/meadas_upload.py   # needs Python 3.9 or newer, and no packages
export MEADAS_KEY="meadas_..."                        # PowerShell: $env:MEADAS_KEY = "meadas_..."
python meadas_upload.py https://meadas.example.com drive.mf4 city.blf --wait
```

- **The program** sends the parts of a file with their checksums, tries again when the connection breaks, goes on with an upload that was interrupted, and does not
  upload a file that is there already. `--wait` waits until the files are ready, at most `--minutes` (60) for each. `--ca` names the root certificate of your company.
  The exit code is 0, or 1 when a file has failed, or 2 when it was started in a wrong way.
- **What a key can do:** upload to its one workspace, and read the state of a recording there. It cannot list, download, change or delete anything, and does not open what is
  shared with everyone. That also holds when an administrator has made it.
- **When it stops:** after 30, 90 or 365 days, when it is deleted, when the person who made it is not in a team any more or cannot edit the workspace, and while the workspace is deleted. Each
  request is checked, so it stops at once, also in the middle of an upload. Meadas does not notice when somebody leaves the company: a manager of the team or an administrator has to delete the keys of this person, or remove the person from the team.
- **Who sees it:** everybody their own keys, and the owners of the workspace all of them, with the time of the last use. A workspace can have 50. Keys that have ended stay in the list for 30 days.
- **The key itself** is only shown once. The database has its SHA-256 hash, so a copy of it opens nothing. Who makes, uses and deletes a key is in the log of the server, with the ID of the key.
- **Use HTTPS.** Without it, others in the network can read the key. The program warns about it.

Other programs use the API in the same way, with the header `Authorization: Bearer <key>`. All addresses begin with `/api/v1/measurements`:

| Request | What it does |
|---|---|
| `POST /uploads` with `filename`, `size_bytes` and, if you want, `fingerprint` | Answers with `id`, `chunk_bytes`, `total_chunks`, and the parts in `received`. Or with `"status": "duplicate"` and the recording that is there |
| `PUT /uploads/{id}/chunks/{index}` | One part, counted from 0. With `Content-Digest: sha-256=:<Base64>:`, the server checks it |
| `POST /uploads/{id}/complete` | When all parts are there |
| `GET /uploads/{id}` | Which parts are there |
| `GET /{id}` | The recording. Its `status` goes from `QUEUED` and `INDEXING` to `READY` or `FAILED`, with the reason in `error` |

A new endpoint refuses keys until it is marked with `with_key`, see `backend/app/api/deps.py`. The rules are in `backend/app/services/access_keys.py`.

### ZIP files

Recordings often become much smaller in a ZIP, and then upload faster. Choose one or more ZIP files, together with other files if
you like. The server unpacks them, and every MF4, MDF, BLF, ASC and ByteSoup file in them becomes a recording of its own.

- Folders in the ZIP are fine. The list shows where a recording came from, for example `drives.zip/monday`, and the search finds it.
- DBC, ARXML, KCD and SYM files in the ZIP go to the library of the workspace, and [videos](#videos) to their recordings. Other files are ignored.
- The ZIP is deleted when everything is unpacked. If a file in it is damaged, protected with a password or not a real recording,
  the others are used anyway, and the ZIP stays in the list with the reason.
- The ZIP and every file in it can have up to 10 GB, and a ZIP can hold up to 500 files. The unpacked size counts for your
  limit and the free disk space, so this is checked before unpacking.
- A ZIP inside of a ZIP, 7z, RAR and GZ files are not unpacked.

### Videos

A recording can have one video (MP4, M4V, MOV, AVI, MKV, WEBM, WMV, MPG, MPEG). It is uploaded like a recording, with the same limits.

- **Which recording:** the one with the same name without the extension, in the same workspace. Upper and lower case make no difference. If several
  have the name, one without a video comes first, then one in the same folder, then a bus log, then the newest. If all have a video, the upload fails and says so.
- **In a ZIP:** the recording with this name in the same folder, or, if a folder holds just one recording and one video, that one.
- **Without a match** the video waits, also for a recording that comes later. **Video**, **Add a video** or **Use it** in an open recording
  chooses by hand, or drop the file into the panel. **Replace** exchanges it.
- **Conversion:** ffmpeg makes an MP4 file with H.264, because no browser plays AVI or WMV. H.264 is only copied, which takes seconds and
  loses nothing. Anything else is encoded, which takes a part of the length of the video, and at most 2 hours. The time of each picture stays the same. Sound
  is left out, and the uploaded file is deleted. The MP4 file counts for the storage and lives as long as the recording.
- **Time:** second 0 of the video is second 0 of the recording. **Video starts at** moves it, also below 0, for everyone.
- **While dragging,** a copied H.264 video with few key frames is slower than an encoded one, which has one every 15 pictures.
- Compared recordings and saved videos of the graph (`Shift` `R`) do not show it.

### ByteSoup files

`.bs` and `.bytesoup` files are read with `bytesoup_reader`, an internal package that is not in this repository. Put its wheel into
[`infra/wheels`](infra/wheels/README.md), then run `docker compose up --build -d`. Without it, the server refuses these files before
they are uploaded, and everything else works. To develop without Docker, install the wheel into `backend/.venv` with pip, on Linux or in WSL2.

- Each interface with samples becomes a group, and each number in its structure a signal, such as `position.lat` or `sensors[0]`. Pointers
  are left out, and so are the interfaces of the recorder itself, such as its log.
- Arrays with more than 64 values are not shown, because they are pictures or other raw data. The recording has a note with their names.
- Names of nested C++ types can be very long. A part that repeats three times or more is shortened: `m_rest×12.m_value`. A name that is
  still longer than 512 characters keeps its start and end. The comment of the signal has the whole name.
- Enums are numbers without texts, and there are no units: the reader does not give them.
- The recording starts with its first sample. If the clock of the recorder did not know the date (before 1980), no start time is shown.
- A few samples can have a time far away from all others, for example settings that were sent long before, or 0 from a clock that was not set.
  The recording begins and ends without them, and they are shown at its start or end, with a note that names their interfaces. This is so
  when at most 10 % of the samples come before or after a gap of more than 10 times the length of the others, and at least a minute.
- If more samples than that are on both sides of such a gap, for example because interfaces use different clocks, no time is changed and a
  note says where nothing was recorded.
- A file that is cut off shows what comes before that place, with a note. A file without ClassInfo cannot be read.
- The signals of an interface are read from the file when somebody draws the first one of them. This reads the whole file, so it takes longer
  than with MF4.
- `.bytesoup_lz4` files are not supported. Unpack them first: `unlz4 drive.bytesoup_lz4 drive.bytesoup`.

### Notes about a recording

What could not be read or is not shown, for example the end of a file that is cut off, is a note: the list says **Ready, 1 note**, and the open
recording shows it at the top. The cross hides it for this recording, in this browser only. A sign next to the file name brings it back.

## Working with the graph

| Action | How |
|---|---|
| Add signals | Double-click one in the list, or select several with Ctrl or Shift and drag them into the graph |
| Find signals | Type words in any order; they can also be in the name of the group. `*Dem*` works in every mode. The button next to the search, also in `Ctrl` `K`, switches to wildcards (`Eng*`, `*Speed`, `c?c`; when no name fits exactly, they are found anywhere in the name) or regular expressions (`^Engine.*(Speed\|Torque)$`) on the signal name, and can match case and search the comments |
| Make room for the graph | Collapse the signal list with the arrow in its heading, `Ctrl` `Enter`, or by dragging its edge to the left. Click the strip that remains to open it; the search is kept |
| Show or hide a signal | Tick box in the legend; the one in the heading is for all signals |
| Focus on a few of many signals | Untick the others: their lanes fold into one line below, and the ticked ones share the window. Click this line to list them and tick them again. Or select some and press `−` to show only these |
| Read long names of signals | Drag the right edge of the signal list, up to 80 % of the window. When a name is still longer, the list scrolls to the side: with the bar below it, or `Shift` and the wheel. Units and buttons stay in sight |
| Read long names of states | The legend and the Y axis make room for them. Drag the right edge of the legend for more, or point at the value to see all of it |
| Change how a signal looks | Double-click or right-click it in the legend, or `Alt` `Enter`: color, line, thickness, connection, sample points, decimals. With several selected, it changes all of them |
| Show hexadecimal or binary numbers | **123** in the toolbar, or `Shift` `X`, for the selected signals or for all. The legend, the Y axis, the values at the curves, the table, and the minimum and maximum in the statistics use them. Only whole numbers can be written so: an axis with other values stays decimal, and states keep their names. A binary number that is too long for the Y axis is hexadecimal there. Kept by the name of the signal, and in displays |
| Set limits for a signal | Double-click it in the legend and enter them under **Limits**, see [Values of a signal](#values-of-a-signal) |
| Bring back removed signals | `Ctrl` `Z`, or **Undo** in the message, up to 20 steps |
| Zoom | Draw a rectangle over the curves; over several lanes it is a time range for all of them. `Esc` while drawing gives it up. Or turn the wheel for the time only |
| Fit, stack | `F` fits the signals, `B` stacks them so that none covers another one |
| Find the data | When all drawn signals have data only in a short part of the recording (less than 2 % of it), the graph goes there by itself, until you change the time range. `Backspace` or `F` shows the whole recording. A lane whose data cannot be seen, because it is elsewhere or too narrow, has a button **Go to the data**. `Shift` `G` or the target in the toolbar goes to the data of the selected signals, or of all when none is selected |
| Fit to the probes | `Shift` `F` fits the signals to the time between P1 and P2; `I` changes only the time |
| Choose what zoom and fit change | `X` time, `Y` Y axes, `Z` both; `O` only the selected signals, `A` all |
| Select signals | Click a curve or a legend row; Ctrl adds one, Shift selects a range. `Ctrl` `A` selects all, `Shift` `T` inverts the selection (`Ctrl` `T` in CANape, but browsers open a tab with it) |
| Move the view | Hold the right button over the curves and drag: sideways, up and down, or both |
| Move in time | Shift+drag, Shift+wheel, or drag the window in the overview |
| Scale one Y axis | Wheel over the axis; drag the axis to move it; double-click to fit |
| Combine signals | Drag a signal from the list or legend onto a lane; drop it on the time axis for a new lane |
| Use one or two probes | **1 probe** and **2 probes** in the toolbar, or `.` and `,`. The same one again switches the probes off. A new recording has one, and one that was opened before has those that were left |
| Play the recording | The round button in the player below the graph, or `Shift` `Space`, moves P1 at 0.1 to 10 times the recorded speed. The graph turns the page when P1 comes to its end |
| Move a probe | Drag it, use the arrow keys, or type the time in the player below the graph |
| Read a signal at a probe | Hold the probe and move up or down: the signal closest to the pointer shows its value, and the difference with two probes. With **Selected** (`O`), it is always the selected signal |
| Move both probes | Hold one with the left button, and press the middle button too; or `Ctrl` `Shift` with the arrow keys |
| See the exact samples | Select the signal and zoom in until its points appear (`M` switches them off), then point at one: value, time, index and distance to the previous sample |
| Go from sample to sample | Select a signal, then `<` and `>` or the buttons on both sides of the play button |
| Change the grid | The grid button in the toolbar: **Lines**, **Dashes**, **Dots** or **No grid**. `G` hides it and shows it again. It is for all recordings, and also in saved images and videos |
| Read one of many curves | Point at it: only this signal is highlighted, and only its value is shown |
| Find a curve | Point at its row in the legend, or click the curve to jump to its row |
| Find anything | `Ctrl` `K`, then type a command or the name of a signal |
| Calculate a signal | `U` or the **fx** button next to the search. Pick a quick formula, or type one with signal names |
| Change a formula | The pencil next to the signal in the list. Or double-click the signal in the legend, then **Change formula** |
| Plot one signal over another | Select both and press `J`. Click a point to put P1 on it |
| See how long a signal had which values | Select it and press `Shift` `H` |
| Find the frequency of a vibration | Select the signal and press `Shift` `Q` |
| Read the samples as a table | `Shift` `L`. Click a row to put the probe on it |
| See the car drive | `Shift` `V` opens **Vehicle**, `Shift` `Space` plays and pauses. Click the path to put P1 there |
| Open several files at once, each with its own signals | Tick the files in the list and **Open in tabs** |
| Look at the same signals in several files, one at a time | Tick the files in the list and **Open with same signals**, or `Shift` `O`, see [Several files in one window](#several-files-in-one-window) |
| Change to the next or previous open file | `Alt` `PageDown` and `Alt` `PageUp`, or click its tab |
| Compare recordings | `Shift` `A` or **Compare** |
| Change a CAN log | `Shift` `E` or the pencil, see [Changing a CAN log](#changing-a-can-log) |
| Watch the video of the recording | `Shift` `M` opens **Video**. It follows the probe that was moved last, and plays along with P1 |
| See the car and the video together | `Shift` `P`, or **Side by side** next to the tabs of **Vehicle** and **Video**. Both follow P1 then. Displays and sessions remember it |
| Write a comment | `Shift` `B` for P1 or P1 to P2. The **Bookmarks** tab lists all of them; click one to go there |
| Work on the recording together with others | `Shift` `J` or **Collaborate**, see [Working together](#working-together) |
| Take a picture of the graph | `Shift` `S` saves it, `Shift` `C` copies it |
| Save a video | `Shift` `R`, or the video button in the toolbar or in **Vehicle** |
| Save the arrangement | `S` or **Displays**, then enter a name |
| Write signals to a file | `W` or **Export** |
| Send your selection of signals to somebody | Select them, **Export**, then **Signal list**. The other person opens the file with `Shift` `W` or **Import** |
| Learn the viewer | **Guide** at the top right, or `Shift` `F1` |
| Say which signals are counters or checksums | **Bus health**, then **Counter and CRC names** |
| Find the same in other recordings | **Events**, **Search in other recordings**, tick the files, **Search**. Click a hit to open its recording there |
| Find events | **Events** tab: choose signals and limits, then click a result to put P1 on its start, and P2 on its end when two probes are on; `N` and `Shift` `N` go to the next and previous one |
| Check many signals for a fault | **Events**: type `*_Status` as the signal and `Failed` as the value, see [Many signals at once](#many-signals-at-once) |
| Draw many signals | Search, then **Add all matches**, or **Add all** on a group (up to 500 signals) |
| See only some of them | Select them and press `-`; press `-` again to see all. `Shift` `-` shows the others in gray |

![Properties of a signal](docs/manual/pictures/signal-properties.webp)
![100 signals in one lane, only the one at the pointer is highlighted](docs/many-signals.png)
![Sample points on the two selected signals](docs/samples.png)

![Signals stacked with B](docs/stacked.png)

The keys are those of the Graphic Window in
[CANape 24](https://help.vector.com/CANape/24/en/Help/html/index.html#1733576843), as far as this viewer has the
function. P1 is the [measurement cursor](https://help.vector.com/CANape/24/en/Help/html/index.html#1277086731) (`.`, and
`Ctrl` with arrows), P2 the [difference cursor](https://help.vector.com/CANape/24/en/Help/html/index.html#1277092235) (`,`, and `Shift` with arrows).
Press `F1` or the keyboard button at the top right for the complete list.

### Values of a signal

![Histogram of a signal](docs/manual/pictures/histogram.webp)

Three panels below the graph show the original samples of a signal in other ways. **Histogram** and **Spectrum** show the signal that is
selected in the graph, or one that you choose there, for the visible time or from P1 to P2.

| Panel | What it shows |
|---|---|
| **Table** | One row for each sample of one signal, or for each of its changes, with the values of all signals in the graph at this time. Gray values are from an earlier sample. It follows the active probe |
| **Histogram** | For how much of the time the signal had which values. States have a table with their share, how many times each one came, and the longest time in one piece. Click a bar or a state to list the times in **Events**. The gray area has 5 to 95 % of the time, and lines show the mean, the median and the values at the probes |
| **Spectrum** | The amplitude of each frequency, in the unit of the signal: a sine of 3 V is a peak of 3 V. Zoom with the wheel or by dragging. **Averaged** shows less noise, but less exact frequencies |

- A value counts from its sample until the next one, as in **Events**. So a signal that is sent more often while it changes still has the right share of the time.
- The spectrum goes up to half of the sample rate. Faster vibrations appear at wrong frequencies in every recording, so check the sample time first.
- Samples on a bus do not come at exactly equal distances, so the spectrum puts straight lines between them. A warning appears when more than 5% of the
  time has no samples. States have no spectrum.
- **Strongest** lists up to five frequencies that stand out of the noise, with a line for their amplitude and their names in the plot. When it is empty, none does.

![Spectrum of a vibration](docs/manual/pictures/spectrum.webp)

**Limits** belong to the properties of a signal, so they are kept by its name for every recording, and in displays and signal lists. Leave one empty when there is
only the other. The curve, the values at the probes, the table, and the minimum and maximum in the statistics are red beyond them. A line can only be seen when the Y axis reaches it.

### Columns of the tables

The trace, **Statistics**, **Events**, **Table**, the states in **Histogram**, **Bookmarks**, the three lists of **Bus health** and both lists of **Diagnostics** work in the same way:

- **Show and hide:** **Columns** above the table, or a right-click on its header. The columns that are gray in the menu are always there. A hidden column does not sort.
- **Widths:** drag the right border of a column in the header. The borders appear when the mouse is there. A double-click fits the rows that are visible. With the keyboard: `Tab` to the border, `←` and `→`,
  and `Enter` to fit. The columns after it share the room that is left, and the table can be scrolled to the side when they do not fit.
- **Usual columns and widths** in the menu resets this table.
- Each table has its own columns and widths. They hold for all recordings and on every PC. **Table** has a column for each signal: it keeps the width by the name of the signal, for the last 400 columns that were dragged,
  but a hidden signal is there again in another recording. The signal that gives the rows cannot be hidden.
- CSV files and the copied statistics always have all columns. Rows that are copied from the trace have those that are shown.

## Several files in one window

The tab of the browser says what is open after the name of the tool: `Meadas: Brake_Test_03.mf4`, or the folder and the workspace, two databases that
are compared, or the number of a request. At the start of your own **My workspace** it is `Meadas: Measurement Data Analysis System`, and a folder there stands
without the workspace: `Meadas: Winter tests`. As soon as you rename that workspace, the tab says its name too.

![Three test drives in tabs, with the same signals and time range](docs/manual/pictures/file-tabs.webp)

Every recording that you open gets a tab, and only one is shown at a time. **All files** is the first tab: it goes back to the list, and the others stay.
Click a tab, or press `Alt` `PageDown` and `Alt` `PageUp`, to change to another one. The **+** next to the tabs (`Shift` `O`) opens more files.
Up to 20 files can be open. One more closes the oldest tab. Closing a tab does not delete the file.
`Ctrl` and a click on a name in the list opens the file in a new tab of the browser, which has its own files.

Long names that are nearly the same are shortened in the tabs: what at least three quarters of the files share at the start is left out, and what all of these share at the end, so
`2026-03-12_ProjectX_BrakeTest_Run_03.blf` is **…Run_03**. When all files have the same format, it is not repeated in each of these tabs. The button with the numbers, such as
**3 / 10**, opens a list of all open files with their whole names and a search. The arrow keys and `Enter` work there too.

Without the tick at **Same signals and view**, every file opens as you left it. With it, all files have one view. These things then go along to the next file: the signals with their lanes, colors, limits and Y axes that were scaled by hand, the time
range, the probes, the selected signals, and the panel below with its choices. Whatever is changed in one file is changed in all of them.

For files that are ticked in the list, **Open in tabs** switches it off and keeps the tabs that are open, and **Open with same signals** switches it on and
replaces them. The window of the **+** has the tick too.

- Signals are found by their names, also between MF4 files and CAN logs. A CAN log needs its DBC or ARXML file for that.
- The tabs say which signals the shown file does not have. They come back with the next file that has them.
- Times count from the start of each recording. When a file is too short for the time range, the closest part is shown, and the
  next file that is long enough has the old range again.
- Y axes fit the signals of each file. For the same scale everywhere, scale them by hand, or with `R`.
- Computed signals are created in files that do not have them, if you may change the file.
- Identifiers that were entered by hand in **Diagnostics** stay with their file, because another file can have other ECUs.
- Recordings to compare with stay in the graph. When you change to one of them, the two change places.

Every file is remembered as it was shown last, so with the same view its earlier arrangement is replaced. Save that as a display first if you still need it.
The tabs belong to this browser window, and stay when the
page is loaded again.

To see several files in one graph, use **Compare**:

## Bus log and measurement file together

![A bus log and the file from inside the control unit](docs/manual/pictures/two-files.webp)

Tick a bus log and a measurement file in the list and click **Open in one window**, or click **Open with …** next to a file whose partner has the same name (same workspace, one bus log and one
measurement file). Up to four files can be opened like this. It is the same window as with [Compare](#comparing-recordings): the bus log is A, because the trace, the bus health, the diagnostics, the
events and the other panels are always about A, and the other files are B, C and D. No file is changed or merged, and nothing is stored but the view of A, which remembers B with its offset.

- **Time:** files that were recorded at the same time are placed by their start times. A bus log has local time without a zone, an MF4 file has UTC. The browser takes the
  time zone of the PC if both files overlap then, else the only zone in which they do. If several fit or none, the signals that are in both files give the place, as with **Automatic**. If they do not fit
  either, both files start together. Then check it, because the clocks of two devices differ: [Matching the time](#matching-the-time).
- **The assistant** gets the signals of all files that are in the workspace of A. Those of the others are marked `[B]`, and have the times of A. What B has recorded before the start of A is left out.
  With more than one file, it has one more step, **Compare the files**, see [The assistant](#the-assistant).
- **Automatic checks** look at each file by itself.

## Comparing recordings

![The same signals of two test drives](docs/comparison.png)

**Compare** draws the signals of up to three other recordings next to those of the open one, MF4 files and CAN logs mixed.
**Open as tabs** in its window leads to [the tabs](#several-files-in-one-window) instead, to see one file at a time. The
open recording is A, the others are B, C and D. Signals with the same name are added to the same lanes, and every other signal
can be added from the list. Click a recording above the list to see its signals and to move it in time:

| Move B | How |
|---|---|
| Until the signals fit | **Automatic**, see below |
| With the mouse | **By hand**, then drag the curves sideways with the left button. `Esc` gives a drag up, and the next one ends it |
| By a number of seconds | Type it, or press the up and down arrows in the field |
| To the same start | **Same start**: the first samples are at the same time |
| To where it was in reality | **Real time**, from the start times in the files. Between a CAN log and an MF4 file only if one time zone fits, because CAN logs hold local time |
| Until an event matches | Put P1 on the event in A and P2 on the same event in B, then **P2 to P1** |

Probes, statistics, steps from sample to sample and sample details work with all signals. All times are those of A, so they are
negative before its start. An export writes one of the recordings, with its own times. Event search, the table, histogram, spectrum, XY plots, computed signals,
bookmarks and the trace use only the open recording. A log needs its DBC or ARXML file before: open it once to attach one.

### Matching the time

![Automatic has found the place of the second file](docs/manual/pictures/move-recording.webp)

Not every file counts its time from 0. The time axis of an MF4 file can begin at the time since the control unit was switched on, or have the date in it (seconds since 1970). Meadas shows the times as they
are in the file, and only moves the recording in the window. If the date is in the time axis, **Real time** takes it from there and not from the header of the file. A first sample within the first
second counts as 0 s, and a bus log always begins at its start of the measurement, also when the first frame comes later.

- **What Automatic compares:** up to 8 pairs of signals. First come those of A and B that are drawn in one lane with the same unit or name, or if there is only one of each. Then those with the same name,
  written as for [Compare the files](#the-assistant), and speeds, accelerations, yaw rates and the like before the others. Counters and checksums do not count, and states only if there is nothing else.
- **How:** the shapes are compared at every place where at least a fifth of the shorter recording overlaps, 3 s or more. Units, factors and offsets of the values do not matter. The result is rounded to 1 ms.
  A bus is a bit later than the control unit, and this delay is part of the result.
- **When it says no:** if fewer than half of the signals fit (a correlation of 0.8 or more), if nothing changes in them, or if another place fits nearly as well, as in a signal that repeats itself.
- **One clock runs faster:** the offset is the same for the whole recording, so a long one can fit in the middle and be apart at its ends.

## Working together

![What one person sees while another one shows something](docs/manual/pictures/live.webp)

**Collaborate** (`Shift` `J`) starts a session on the open recording. Everyone who can open the recording can join it: with the link from
**Copy link**, with the **Collaborating** tag next to the file in the list, or with **Collaborate** in the open recording. One person has control, and
the others see the same. The [comparison of two databases](#reading-and-comparing-them) has the same button.

| Seen by all | Own for each person |
|---|---|
| Signals, lanes, colors, limits and Y axes | Dark mode, the grid, and the size of the window and its panels |
| Time range, probes and selected signals | How far the lists, and the trace in fixed position, are scrolled |
| The open panel and the choices in it | Dialogs, exports and videos |
| Recordings to compare with | Columns of the trace |
| Rows of the trace: where it is scrolled, the selected frame, and the frames that show their signals | |
| Where the one with control, and those who follow, point in the graph and its legend, with the name of the signal | If these pointers are shown: the eye in the bar |

- Each person has a color, for the initials in the bar, the pointer and the ring. It comes from the name, so it is the same in every window and
  in the next session. There are 6: when two people would get the same, the one who joined later gets the next free one.
- **Control** goes from one to the other in order. **Request control** asks the one who has it, who answers with **Give control** or **Not now**. Without an answer
  within 15 seconds, the one who asks can take it. When nobody has control, it comes at once. **Give control** in the bar hands it to anybody without a question.
- **Call everyone** asks those who work alone to look. They choose **Follow** or **Continue independently**.
- A short message says who has joined or left, and who has control now.
- **Collaborate** is red in the bar, in the open recording and in the list of files while somebody is in the session. When the connection is lost, the
  whole bar is amber.
- `Alt` and a click in the graph or its legend shows a place to all for 6 seconds, also to those who have hidden the pointers. It selects and moves nothing. Who works alone gets a
  message with the signal and the time instead.
- A pointer is a dot at the same height of the lane, because windows have different sizes. The pointers of people who work alone are only shown when they have control. When one of the two works alone, their
  scales can be different, so only the time, the lane and the name of the signal are shown.
- The trace shows the row in the middle that was clicked last, or that is in the middle for the one with control. **Link to probe** does
  not move the trace of the others by itself.
- Everyone can ask for control, also with the role **Can view**. The rights to change something stay as they are.
- Who changes something without control works alone, until they click **Follow**. Nothing of that reaches the others.
- When the person with control leaves, nobody has it, and the view stays until somebody takes it.
- Bookmarks, computed signals, DBC and ARXML files that somebody adds appear for all.
- Your own view of the recording is not replaced. It comes back with **Leave**, unless you choose **Leave with this view**.
- A recording to compare with is only shown to those who can open it too. The others get a message.
- There is one session for each recording, with up to 50 browser windows. It belongs to its address, `#/m/<recording>/live`, so loading
  the page again joins again. Opening another file leaves it.
- Changes arrive after about half a second. When the connection is lost, the bar at the top says so, and it goes on by itself. A window that
  has crashed is gone from the list after 90 seconds.

## DBC and ARXML files

A DBC file describes one CAN bus. An ARXML file (AUTOSAR system description, version 4, or 3 for CAN) can describe many buses: when you
attach it to a channel that you choose, the viewer takes the bus of this kind that knows most of the recorded IDs. Under **or use one from the server** you
can choose another bus of the file. KCD files (Kayak) and SYM files (PCAN, version 6) describe CAN and are used like a DBC file.

Attach a file once. Later recordings get the same files on the same channels automatically, right after the upload. Recordings
that you uploaded before get them when you open them. The list of files says from which recording the choice is.

- **It must fit:** the file has to know at least half as many messages as in the earlier recording, or half of all IDs on the channel.
  With several cars, each one gets its own file: for each channel, the last recording counts whose file fits.
- **Not the right one?** Detach it. It does not come back in this recording, and new recordings do not get it on this channel
  either, until you attach it by hand again. Recordings that have it already keep it.
- **Suggestions:** for channels where nothing was attached by itself, the files of the library that fit are shown above the signals, each file once with all of its channels, and one click attaches it to all of them. A file fits when
  it knows at least 3 IDs of the channel, or one with 29 bits, and half of its IDs or half of the messages in the file. A second file is only suggested when most of what it knows is new. Lengths and cycle times (10%
  apart, as in the bus health) decide between files that know the same IDs, then what this recording already has on another channel, then what was used before, and then the newer file. When only the last two decide, the other files are there to choose from. Nothing is attached without a click. A file that you
  close or detach is not suggested again for this recording in this browser.
- **Automatic, where it fits:** a file that you choose goes to the channel where it knows most IDs, and each bus of an ARXML or KCD file to its own channel. One common ID is enough for that, because you
  have chosen the file. If there is none, nothing is attached, and the file stays in the library.
- **A new version of a file:** when the library has another version of an attached file that fits better, it is shown below the attached one with the reason, once for all channels that have the old one. **Replace** changes the file on these channels in one step, and new recordings get
  the new one. Another version is a file that knows at least 80% of the IDs that the attached one finds on this channel. It fits better when it knows more of the other IDs, or when lengths and cycle times are right for more messages, and
  this is more than twice of what it does worse. A file that does neither better nor worse is only shown when it was uploaded later and has the same name except for numbers and words such as "v" or "final", because frames cannot
  show changed factors or names. **Compare** shows them.
  - Signals with the same name in the same message (the same ID, or else the same name of the message) stay the same signals, so the graph, computed signals and events keep them. Others go from the graph, and computed signals that use
    them say what is missing. Values are read again.
  - This is not possible while signals are being read.
- Only your own recordings and files are used. The files of your last 30 recordings are remembered, also after a recording has
  expired.

From an ARXML file the viewer reads frames, PDUs, signals with their scaling, units and names of values, cycle times, senders and
multiplexers, [container PDUs](#container-pdus), and the end-to-end protection that [Bus health](#end-to-end-protection-in-an-arxml-file) uses.
It does not read signals longer than 64 bits.
Attaching says when a frame of the file could not be read.

### Reading and comparing them

**Databases** above the list of files has the files of the workspace, or new ones from the PC, which go to its library. It needs no
recording. A file has up to 50 MB (`MAX_DATABASE_BYTES`). What is open is in the address, so a link, a reload and the back button work.

![Two versions of a DBC file](docs/manual/pictures/database-compare.webp)

- **What belongs together:** messages with the same name, then those with the same ID and a similar name or the same signals. What is left is compared by its
  content: signals with the same names, places and scaling. Names that many messages have, such as `Counter`, count little, and `Object_1` never belongs to
  `Object_2`. Signals belong together by name, then by place when the name or the scaling fits. An ID or a place that was given to something else is no new name.
  The page says **Probably renamed** when the name and also the ID or place are new. A signal that has moved to another message is found when each file
  has its name only once.
- **How important it is:** **Breaks decoding** is the ID, a FlexRay repetition, the place, byte order, type, factor, offset and multiplexer of a signal, and what is gone.
  An added message is that too when the old file has another one with its ID. **Check it** is a name, unit, text, length, cycle time, container or protection, and what is new. The
  rest is **Harmless**. A factor and a unit that change together, such as 0.036 km/h and 0.01 m/s, are the same value. So is a J1939 ID with the same PGN.
- **Repeated changes:** from 5 messages on, the same change is one row, for names also the same part of them, such as `ESP_` and `ESP2_`. IDs and places are never
  put together, nor what is only probable. The CSV has every message. The report, which the browser prints or saves as a PDF, is as the list.
- **The numbers at the top** count a message once for each kind of change that it has, so they can be more than all messages together.
- **Node** shows only what one ECU sends, receives, or both. A message belongs to a node when one of the two files says so. Of a message that it only receives, the changes
  of the message and of its own signals count. The names are the senders and receivers of a DBC or KCD file, and in an ARXML file those of the ECU instances, by their
  PDU groups. A node that is only in the old file and one that is only in the new file are the same node when at least half of what they send and receive is the same: three
  messages or signals in common, or fewer when the names are alike too. Below 80 % the list says **probably was**. Two nodes that cannot be told apart, because they
  receive the same, stay separate. A SYM file only knows the direction, which is read as the senders `ECU` and `Peripherals`. **All buses** and **Used in this workspace** are about all nodes.
- **Similar messages** lists up to 8 messages of the other file that are at least 30 % alike, or 10 % when their names are nearly the same, and always the one with the same
  ID. Half of a signal counts for its name, a quarter for its place, and a quarter for length, type, factor, offset and unit. Names that many messages have, such as
  `Counter`, count less. The name of the message does not count. **Compare** and **Separate** choose the pairs by hand. They are in the address of the page as numbers of
  messages, and the browser remembers them for the last 40 comparisons. A message that was separated is not matched with another one by itself. **All buses** does not use them.
- **Reviewed** and comments are on the server, for the two files (and buses) in this order, with the name of the person and the time. Whoever can open both files sees them, and whoever
  can edit the workspace of the first file can add some. Each node has its own marks, but the comments are the same for all. The first one who ticks a message stays. Comments are
  deleted by their author or an owner of the workspace. Marks and comments mean exactly these two messages, so another pair chosen by hand starts without them. The page asks for news
  every 15 seconds, and in a session at once. Two buses can have 1,000 comments of up to 2,000 characters. They go when one of the two files is deleted.
- **Comparisons** on the page **Databases** lists what somebody has reviewed, commented or worked on together, for everyone in the workspace of the first file, with the numbers of reviewed messages and
  comments, and the last change. It keeps the pairs that were chosen by hand by those who can edit the workspace. Whoever can edit the workspace can delete it, with the review. When others have written comments, only the owner of the workspace can.
- **Copy link** gives a link to the same comparison, node and pairs. **Collaborate** starts a [session](#working-together) on it: all see the same message, tab, search, filters, node, pairs and page
  **All buses**. The initials in the list show on which row the one with control is, and who works alone. After **Leave**, the page stays as it is.
- **Bit layout** has bit 7 on the left. Three and more bytes without a signal are one row. Multiplexed signals are drawn for one number of the multiplexer.
- **Values** reads the same frames with both files, also when only one of them knows their ID. It has minimum, maximum and mean, and up to 160 points of a curve
  for up to 40 signals. Of more than 100,000 frames, only each second, third, … is read. Values in another unit are converted into that of the old file, and count
  as the same when they are. Limits of 0 to 0 are no limits. PDUs in containers have no values here.
- **Used in this workspace:** displays, checks, patterns of solved cases and your own vehicle view, by the rule with which they find signals. **Use the new names** changes displays, checks and cases for everyone in the
  workspace, so it needs the right to edit. Checks have to run again after that. Searches in many recordings are not looked at, because they ask which
  signal is meant, and neither are patterns such as `Wheel*` nor what somebody has open in a recording.
- **Check with a recording:** by the IDs that only one file knows, and by lengths and cycle times (10% apart, as in the bus health) where the files differ. A file fits better when
  more than twice as many messages speak for it. The channel is the one where the files know most IDs, and can be chosen.
- **All buses:** those with the same name, then those of the same kind that have most messages in common, at least a fifth.
- **What is compared:** of messages the name, ID, length, CAN FD, cycle time, send type, sender, comment, the repetition of a FlexRay slot, the containers of a
  PDU, and the end-to-end protection in an ARXML file. Of signals the name, place, byte order, type, factor, offset, unit, limits, initial value, names
  of values, multiplexer, receivers and comment.
- **What makes no difference:** the byte order of a signal inside of one byte, and numbers that are only written in another way, such as 0.1 and 1/10.
- **Not compared:** other attributes of a DBC file, the list of nodes, signals of an ARXML file longer than 64 bits, and frames that could not be read. The
  page says how many frames these are.
- **Other formats:** KCD and SYM files do not have everything that a DBC has. A SYM file does not say who sends a message, for example. So a comparison with one can show many small
  differences. **Breaks decoding** and **Check it** together leave out the small ones.
- One bus is compared with one bus of the same kind. When you choose another bus of one file, the other file follows to the bus with the same name.
- Deleting a file from the library also ends that new recordings get it by themselves. A file that is attached to a recording cannot be deleted.

### Container PDUs

A long frame, most often CAN FD, can carry several PDUs, and other ones each time. The ARXML file calls that a container PDU. The viewer
splits it, on CAN, FlexRay and in the PDUs of Ethernet, so that each PDU can be used like a message:

![A container and its PDUs in fixed position](docs/containers.png)

| Where | What you see |
|---|---|
| **Signals** | One entry for each PDU, for example `MotorPdu` of `CAN 1 container`, with its signals to draw, measure and export. A PDU that several containers carry is one entry |
| Trace, **Chronological** | One row per frame, with the names of the PDUs that are in it. Expand it for the ID, bytes and signals of each PDU |
| Trace, **Fixed position** | Below the container, one row per PDU with its own last value, bytes and **Δt ID**. It can be from an earlier frame than the container's. With a filter for bytes, only the containers are shown |
| **Next frame**, **Previous frame** | On the row of a PDU in fixed position: the next frame that carries this PDU |
| **IDs or names**, **Messages** | The name of a PDU finds the containers that can carry it |

- **PDUs with a header:** 4 bytes (24-bit ID and 8-bit length) or 8 bytes (32 bits each), in the byte order that the file gives. The length
  in the header counts. An ID of 0 or a length that goes past the end is padding: nothing after it is read.
- **PDUs at fixed places:** a PDU with an update bit only counts when the bit is set.
- **An ID that the file does not know** is shown as `0xA07` with its bytes, and a warning appears when you attach the file.
- **Secured PDUs** are read without checking the authenticator. A container inside another container is not split.
- **Bus health** checks the containers like other messages, but not their length. The counters, checksums and invalid values of each PDU
  are checked over all containers that carry it. It does not look for PDUs that are sent too rarely or never; a live counter shows lost ones.

## Frames in MF4 files

Data loggers often write the frames of their buses into an MF4 file, as ASAM describes it for bus logging. When it is uploaded, these frames go into the same file on the server as those of a BLF. So the trace,
DBC and ARXML files, the bus health, diagnostics, the checks and the assistant work with them, next to the signals that are in the MF4 file.

| Group in the file | In the trace |
|---|---|
| `CAN_DataFrame` | Frames of CAN and CAN FD |
| `CAN_RemoteFrame` | Remote frames |
| `CAN_ErrorFrame` | Error frames, with their kind (`ErrorType`) |
| `LIN_Frame` | Frames of LIN |

- **Order:** a file can have a group for each bus, or for each message. The frames of all groups are put in the order of their times. At the same time, the group that is first in the file comes first.
- **Channel:** `BusChannel`. Without it, the number in the name of the source, such as `CAN2`, and else 1.
- **Extended identifiers:** by `IDE`, by bit 31 of the identifier, or because the number is larger than `0x7FF`.
- **Signals in such a group**, which the logger has already decoded, are in the list like all others.
- **Not there:** the length of a frame on the bus, the bit timing and the states of the controllers, because they are not read from MF4. For the [bus load](#events-and-bus-health), choose the bit rate.
- **A damaged group** is read up to its fault, with a note. The other groups and the signals stay usable.
- **Uploaded before:** frames are read at the upload, so upload a file again that is older than this feature.
- Frames of FlexRay and Ethernet, and the error events of LIN, are not put into the trace.

## LIN, FlexRay and Ethernet

![LIN, FlexRay and Ethernet in one trace](docs/buses.png)

These frames are read from BLF and ASC files, together with those of CAN, and LIN also from [MF4 files](#frames-in-mf4-files). **Ch** shows a letter in front of the number of the channel:

| Channel | ID | Note |
|---|---|---|
| **CAN 1** (`1`) | `0x100` | |
| **LIN 1** (`L1`) | `0x2D`, without the parity bits | Checksum error, No response, Receive error and Sync error are error frames |
| **FlexRay 1** (`F1`) | `23 A+B [5]`: slot, channels A and B, cycle | A null frame has no data. Messages that share a slot in different cycles are told apart with the ARXML file |
| **Ethernet 1** (`E1`) | `UDP 30490`, `TCP 13400`, `ARP`, `0x88F7` | The lower one of both ports, and as the message from where to where the frame goes, with its VLAN |
| **Ethernet PDU 1** (`P1`) | `0x12348001`: header ID, or service and method | What is inside the UDP and TCP frames of Ethernet 1 |

- **Signals of Ethernet** belong to PDUs, so attach the ARXML file to **Ethernet PDU 1**. A frame is split when all of its payload is made of
  parts with a 32-bit ID and a 32-bit length, as the AUTOSAR socket adaptor and SOME/IP send them. The data of a SOME/IP message
  begins with the second half of its header (client, session, versions, type and return code), as in the PDU of the ARXML file.
- **Not put together again:** fragments of IP packets, PDUs that are spread over several TCP segments, and SOME/IP-TP.
  The frames are in the trace, but such PDUs are not.
- **Bus health** checks missing frames, counters and checksums on all buses, with these limits: messages longer than 254 bytes have no
  counters and checksums, FlexRay slots are not compared with the cycle time and length of the ARXML file, and only CAN has a bus load.
- **Search** takes a slot (`23`), a protocol (`UDP`) or a port (`30490`) too.
- **Long frames** show their first 64 bytes in the row, and all of them when you open it.

## Trace

![The trace in fixed position, with CAN FD data](docs/manual/pictures/trace-fixed.webp)

| View | Rows |
|---|---|
| **Chronological** | Every frame in the order of the recording |
| **Fixed position** | One row per channel, ID and direction, with its last frame at the time of the active probe. A multiplexed message has a row for each value of its multiplexer |

| Time | Meaning |
|---|---|
| **Δt** | Since the frame before, of any ID that passes the filter. Only in chronological order |
| **Δt ID** | Since the frame before with the same ID, whatever is between them: its cycle time. In fixed position, since the one with the same multiplexer value |
| Between any two frames | Click one row and Shift+click another: the time is shown above the trace, and P1 and P2 go there. All rows between them are selected |

Click the name of a column to **sort** by it, again for the other way, and a third time to go back to the usual order. All frames are
sorted, not only the visible ones, for recordings of up to 20 million frames. Both times stay those in the recording. A
click on **Δt ID** lists the longest gaps first: with one message chosen, these are its timeouts.

**Right-click a row** for what can be done with it:

| Entry | What it does |
|---|---|
| **Show only this message**, **Hide this message** | Changes the filter, as **Messages** does |
| **Next frame**, **Previous frame** | Goes to the same message again, without a filter. Also `Alt` `↓` and `Alt` `↑`. In fixed position, the probe goes there |
| **Draw its signals** | Adds all signals of the message to the graph, in one lane |
| **Compare with the selected frame** | Shows both frames next to each other: bytes, signals and their difference. Also **Compare** after Shift+click |
| **Write a comment here** | A bookmark at the time of the frame, see below |
| **Pin this row at the top** | Only in fixed position, see below |
| **Copy row** | The columns that are shown, for a table in another program. On selected rows, **Copy 12 rows** and **Export 12 rows** are there instead |

**Select, copy and export frames:** in chronological order, Shift+click or `Shift` `↓` and `↑` select all rows between two, and `Ctrl`+click (`Cmd` on a Mac) one more or one less. `Esc` goes back to one row. Another filter or order ends the selection.

- `Ctrl` `C` or **Copy** copies up to 10,000 rows with the columns that are shown, in the order of the trace. Several rows have the names of the columns above them.
- **Export** above the trace saves the selected rows, those between P1 and P2, or all that the filter leaves, up to 5 million frames, always in the order of the recording. With more, choose a shorter time or a filter.
- **CSV** always has the same columns: time, channel, ID, message, send node, direction, type, DLC, length and data.
- **BLF** and **ASC** have the frames of CAN and CAN FD with error frames, their times since the start of the recording, and its date. From an MF4 file, which has UTC, it is the local time of the browser, as in every bus log. Frames of LIN, FlexRay and Ethernet and the states of the CAN controllers are left out. Times in ASC have microseconds.
- In fixed position, **Export** also saves frames in the order of the recording, not only the rows that are visible.

**Place of a signal:** open a frame with the small arrow and click a signal. A box marks its hex digits in the data, in every frame of
this message, and the list says which bytes and bits they are. Bytes count from 0, and bit 0 is the lowest of a byte. One digit is four
bits, so a signal of one bit marks a whole digit. A second click takes the box away.

**Its own window:** the symbol at the right end of the tabs opens the trace in a second window, for example on another screen. The symbol next to **Trace** in the details of
**Diagnostics**, or `Ctrl`+click (`Cmd` on a Mac) on **Trace** there and in **Bus health**, does the same and shows these frames.

- Both windows are one page: probes, filters, columns and bookmarks are the same. A click on a row in **Bus health** or in the **Messages** of **Diagnostics** moves the trace to its time. It shows the frames of this row too, as long as
  the filter is still the one that such a row has set, and only with **Link to probe** in chronological order.
- The trace goes back to its tab, at the same rows, when the window is closed. The window closes with the recording: also when another file is opened in the main window, or the page is loaded again.
- There is one such window for each browser tab. If the browser blocks it, a note says so, and **Trace** opens in its tab.
- The keys of the graph only work in the main window.

**Coming back:** **Diagnostics** and **Bus health** keep the chosen row, its details, the order and the place in the list while another tab is open. They forget them when the panel is closed.

**Pinned rows:** in fixed position, the pin in front of a row keeps it at the top. It stays there with every filter and sort order, and while the
others are scrolled, as long as the pinned rows need less than half of the panel. They are in the order in which you pinned them,
and are kept for each recording.

**Columns:** as in [all tables](#columns-of-the-tables). Those up to **Message** stay in place when the trace is scrolled to the side.
Besides the usual ones there are:

| Column | Shows |
|---|---|
| **Date and time** | Start of the recording plus the time of the frame |
| **Send node** | The ECU that sends the message, from the DBC or ARXML file |
| **Data as text** | The bytes as ASCII, for example a VIN. A dot is a byte that is no character |
| **Comment of the database** | Description of the message in the DBC or ARXML file |

**Comments** are the bookmarks of the recording. The column on the left has a symbol at each row with one: point at it to read the text,
double-click to change it. A double click in the empty column writes a new one. A bookmark between two frames is at the next frame
that the trace shows, and a line marks the rows of a time range. In fixed position, only a frame with exactly the same time has the symbol.

**Filter** has what is not needed all the time: **Errors only**, the direction, and frames that change. The number in the button says how many of them are on.

**Only what changes:** this makes a long trace shorter. Only in chronological order, for recordings of up to
20 million frames.

| Choice | Shows |
|---|---|
| **Changed only** | Frames whose data is not the same as in the frame before of this message |
| **Changed, except counters and CRCs** | The same, but a new counter or CRC alone is no change |

Which signals are counters and CRCs is known from their names in the DBC or ARXML file. In **Bus health**, **Names** adds others, for example a
counter that is only called `Count`. The first frame of a message, error frames and remote frames are always shown.

**Several messages:** **Messages** lists every message of the recording to tick. Untick some to hide them, or use **Untick all** and tick
those that you want to see. The search field takes several IDs or names too: `0x100, Vehicle*`. A `*` stands for any text, a `?` for one
character. Error frames without an ID stay when messages are hidden, and are not shown when only some are chosen.

**Find bytes** in the data of all frames that pass the filter. Enter goes to the next frame, Shift+Enter to the one before, and the bytes are
marked. In fixed position, the probe goes to the time of the next one. **Only these** hides all other frames: **Δt ID** stays the time
since the frame before with the same ID, also when that one is hidden.

| Enter | Finds |
|---|---|
| `8B 30`, `8b30` or `0x8B, 0x30` | These bytes after each other, at any place |
| `8B ?? 3?` | `??` is any byte, `?` any digit |
| `2: 8B` | Only at byte 2. The first byte is 0 |

To find a value of a signal instead, use **Events**.

Bytes that differ from the frame before with the same ID are bold, and the others are gray. In a multiplexed message, that is the
frame before with the same multiplexer value, because another one has other signals in the same bytes. In fixed position, expanded rows stay open while the
probe moves, so you can watch the signals of a message. Without **Link to probe**, the view stays at its time until you enter another one.

The data of CAN is never cut off: scroll sideways to see all 64 bytes of a CAN FD frame, while time, ID and message stay in place. There is a
gap after every 8 bytes. Expand a frame with more than 8 bytes to see them numbered, also without a DBC or ARXML file. **DLC** is the code in the frame, **Len** the
number of bytes: DLC 15 stands for 64 bytes.

## Changing a CAN log

The pencil in the header of a recording with frames, `Shift` `E`, or **Change this message** in the menu of the trace, makes a **new**
recording from a list of changes. The original is never changed. The new recording is an ordinary one: it is checked, compared, exported and
downloaded like all others, and counts for the storage of the workspace.

| Change | Details |
|---|---|
| Set, ramp, offset, factor | Any signal of a DBC or ARXML file, also in one page of a multiplexer. The limits are those of its bits, not the minimum and maximum in the file. With an offset or factor, values beyond them get the nearest possible one, and a note says how many |
| Hold the last value | The value before the start of the time range, or the first one in it |
| Remove, delay | All frames of a message in the time range. A delay is up to 60 s. Frames after the range wait until the delayed ones are sent, with 0.25 ms between them, so the order stays |
| Add a message | Once, or with a cycle of at least 0.1 ms. More than 8 bytes are sent as CAN FD. When a file describes the message, its live counter counts |
| Make the checksum wrong | All bits of the checksum are inverted |

- The changes are made in the order of the list. All times are those of the original, both ends included.
- **Checksums** are calculated again in frames whose data has changed, with the algorithm that the bus health knows: from the ARXML file, chosen by hand, or
  found with the frames of the recording, see [Algorithms for checksums](#algorithms-for-checksums). When it is not known, the form warns, and a note in the new
  recording says how many frames can be wrong. Without the tick, the frames keep their old checksum.
- Live counters stay as they were recorded. After **Remove**, they jump, as after a real loss.
- **SecOC** cannot be signed again, because the keys are not in the log. Signals in container PDUs cannot be changed.
- Only frames of CAN and CAN FD are written, with error frames, remote frames and the states of the controller. A note says how many frames of other buses are missing. From an MF4 file
  with frames, a new BLF or ASC file is made, without the other signals. Other MF4 files and ByteSoup files cannot be changed.
- **BLF** keeps whole nanoseconds, **ASC** microseconds. A state such as bus off, for which the BLF format has no public code, is only in ASC.
- Up to 200 changes, which can add 1,000,000 frames together.
- The new recording is in the workspace and folder of the original, or in your own workspace when you can only view that one. It gets the same DBC and
  ARXML files.
- **Changed** marks it in the list of files and in its header, also when somebody renames it. Its changes, the frames that each has reached and the name of the
  original are saved in the database, but not in the BLF or ASC file: give a downloaded file a name that says it. The assistant is told that the recording is not
  real, and does not compare other recordings with it.
- **Save list** writes the changes as JSON. In another recording, a message on another channel is found when only one channel has its identifier.

Sending a log to a real bus from a PC is not part of Meadas.

## Computed signals, displays and export

![A new computed signal](docs/computed-signal.png)

**Computed signals** belong to a recording and behave like all others: probes, statistics, events, XY plots and export work
with them, and they can be used in other formulas. Who can edit the recording can create or change them.

**Quick formulas** write the formula for you. Select a signal in the graph, press `U`, pick one and fill in the limits:

| Find: 1 where something is wrong | Calculate |
|---|---|
| **Counter wrong:** does not go up by one. The range comes from the DBC | **Change per second**, **Smooth**, **Difference** |
| **Timeout:** too long since the previous sample | **How often:** how many times a signal changed to a value |
| **Value stands still**, **Too long at a value** | **Acceleration** and **Distance** from a speed in km/h, m/s or mph |
| **Outside limits**, **Jump**, **Two signals differ** | **Engine power** from rpm and Nm, **Electrical power** from V and A |

**Add and find** adds the signal and lists every time at which it is 1 in the **Events** tab. The formula can be changed before
and after adding it. A timeout is found at the first sample after the gap, so one that lasts until the end of the recording is
not: **Bus health** lists those too. **Value stands still** counts from the first repeated sample.

| Part of a formula | Meaning |
|---|---|
| `+ - * / % **`, `< <= == != >= >`, `and or not` | Comparisons give 1 or 0 |
| `derivative(x)`, `integral(x)`, `delta(x)` | Change per second, area in seconds, difference to the previous sample |
| `mean(x, 0.5)` | Moving mean over 0.5 s, without delay |
| `cycle_time(x)` | Time since the previous sample, in seconds |
| `true_for(condition)` | How long the condition has been true, in seconds. 0 while it is not |
| `count_true(condition)` | How many times the condition has become true |
| `where(condition, a, b)` | `a` where the condition is true, otherwise `b` |
| `min max abs sqrt exp log log10 floor ceil round sign`, `sin cos tan asin acos atan atan2`, `pi e` | As usual, angles in radians |

Signals with different sample times are combined at every time at which one of them has a sample. The others hold their last
value until then. Characters that a formula cannot contain become `_`, so `n[rpm]` is `n_rpm`.

![XY plot](docs/manual/pictures/xy-plot.webp)

**Displays** belong to a workspace. They find signals by name, so they fit every recording with the same signals, also an MF4 file
and a CAN log. Computed signals are saved with them and created where they are missing. The viewer names the signals that a
recording does not have. Signals of a compared recording come back when a recording with the same letter is there.

The star next to a display makes it the **standard display** of the workspace. It opens by itself with every recording that a person
has not used yet, so everyone starts with the same view. In a bus log this happens when its DBC or ARXML file is attached. What you have changed in
a recording stays. Only the owner of the workspace chooses it.

A display also has the choices in the panels below the graph, so a check is made once and opened with one click:

| Panel | Saved |
|---|---|
| Trace | Chronological or fixed position, all filters, the bytes to find, sorting, **Link to probe** and pinned rows |
| Events | The conditions. If they were searched, the search starts by itself |
| Bus health | The open view, search, kind, result, which messages, channel, **Report from** and the bit rates that you chose |
| Diagnostics | The open view, the search, the chosen ECU, service, result and kind of DTC, **Tester present** and your own identifiers. The identifiers are left out when the standard display opens by itself |
| Table | The signal that gives the rows, samples or changes, and **Link to probe** |
| Histogram, Spectrum | The signal if you chose one there, the time range and the other choices |
| XY plot | Both signals, the time range and **Color by time** |

The panel that was open is opened too. Some things stay as they are: the graph when the display has no signals, **Events** and **XY plot**
when they were not used. The columns of the tables are the same everywhere, so they are not in a display. Every recording also opens
with these choices as you left it.

**XY plot:** points that would cover each other are drawn once. With **Color by time**, such a point has the color of the first time at which the signals had these values.

**Bookmarks** belong to a recording. Who can edit it writes them, and everyone it is shared with sees them.

**Pictures** show the graph as it stands on the screen, in light or dark colors and with the resolution of the screen. Copying
needs a page with HTTPS, or `localhost`.

**Videos** (`Shift` `R`) show the graph while P1 moves through the visible time, from P1 to P2, or through the whole recording.
When **Vehicle** or **XY plot** is open, it can be below the graph. The speed goes from slow motion, for ranges of milliseconds,
to a fast run through a long recording, and the window says how long the video gets. The browser makes it while it plays, so it
takes a bit longer than the video itself. It waits while signals are read or another tab is in front, and the video does not
show that. **Stop and save** keeps what there is so far, **Cancel** or `Esc` keeps nothing. Afterwards P1 and the view are where they were. The
file is an MP4, or WebM in browsers that cannot write MP4. How smooth it is depends on the computer, mostly with **3D**. It has no
sound, and works without HTTPS.

**Export** always writes the original samples. A CSV file has one row for every recorded time, or with a raster one row for
every step with the last value. An MF4 file keeps the sample times, units and state names. One export can hold up to 10
million values.

**Signal list**, also in **Export**, writes only which signals they are, with their lanes, colors, scaling and formulas, and no
samples. **Import** finds them by name in the open recording and adds them to the graph; what is there already stays. It says
which signals the recording does not have. Import also reads a text or CSV file with one signal name in every line, where the
first column counts. Write `Message.Signal` when several messages have a signal of this name. A display stays in its
workspace and replaces the graph, a signal list is a file and adds to it. Computed signals that are missing are only created in
your own recordings.

## Events and bus health

![Events found in a CAN log](docs/manual/pictures/events.webp)

**Events** lists every time range in which the conditions are true, for example `VehicleSpeed > 40` and
`BrakeActive = Pressed` for at least 0.5 s. The events are marked in the graph. A value counts from its sample until the
next one, like the probes with "Last sample". An event therefore ends at the first sample that no longer matches, or at
the last sample of a signal.

### Many signals at once

To see which of many status signals has failed, type a name with `*` or `?` instead of choosing a signal, for example `*_Status`, and
pick **Any of the … signals that match**. Then type a state such as `Failed`, or a number, and click **Search**.

- **Signals** lists every signal that matches: how often the condition was true, when for the first time and how long in total, or **Never**.
  A click puts P1, and P2 when two probes are on, on the first time, the plus draws the signal, and the magnifier lists every time of this signal alone.
- **Events** lists the time ranges in which at least one of them was true, with the names. Faults that overlap are one event.
  **For at least** is about this event, not about each signal.
- **Not checked** says why a signal could not be answered, for example because it has no state `Failed` or no samples. It does not mean that it was fine.
  Messages of the DBC file that were never sent are not in the list, see **Bus health** for them.
- The state is searched by its text, so it can have another number in every signal. Upper and lower case are the same, and `*fail*` finds
  `Test failed` too. With `≠` and `OK` you find everything that is not OK.
- `*_Status` ends the name, `Fault*` starts it, and `*Fault*` is anywhere in it, as in the signal list. Up to 5,000 signals can match.
- Other conditions, displays, **Save as check** and **Search in other recordings** work with patterns too. In other recordings, the pattern is used as it
  is, without asking for other names.

### The vehicle from above

![The car with other road users and lane lines](docs/manual/pictures/vehicle-around.webp)

**Vehicle** shows the car at P1 on the path it drives. When P1 moves, the car moves, and the play button below the graph moves P1 by itself at
0.1 to 10 times the recorded speed. In full screen it is below the picture. The two buttons there move P1 one step back or on. **Step** says how far: by default
about a 50th of the time that the graph shows, so zooming in gives finer steps, or a fixed time from 0.1 to 60 s. The front wheels turn with the steering, the brake lights are red while the brake is pressed, or as the signal **Brake light** says, because the car can also brake by itself,
and white lights show the reverse gear. Turn the mouse wheel to zoom, drag to move the picture, and click the path to put P1 there.

**Signals.** The viewer suggests which signal is the speed, the brake and so on, from names and units. Check them once and click
**Keep these signals**: they are used for every later recording that has all of these names. Units are converted. The texts of states
are read, so `Pressed` and `Betaetigt` both switch the brake lights on.

- **Specification.** Click the name of an input: definition, unit, usual range, positive direction, zero, values of a state, what it is used for, and its name in a mapping. It says only what the signal has to be, and names no other signals.
  The texts are in `frontend/src/features/analysis/inputSpec.ts`. The usual ranges are typical ones for a car and no limits: nothing is checked against them. Tests compare the units and the states with those of the backend.
- **Units.** Behind the name of a measured input is the unit that a signal without one is taken for. Mind the directions that sensors send: without a unit they are rad, but the steering wheel is °. A signal with a unit
  that cannot be converted, such as Nm for an angle, gets a red text in the list. `mph` where it should be `km/h` can be converted, so nothing is said. States, switches and IDs need no unit.
- **Large window** shows the same list above everything, with as many columns as fit. **Check the picture**, `Esc` or the cross goes back, and changes that are not kept yet stay.
- **Find an input or a signal** shows only the inputs that have all words in their name, their group, their description, their usual names, their name in the mapping file or
  their chosen signal: `lamps beam` finds both beams, and `aeb state` the state of the AEB. Closed groups are searched too. Of numbered things, such as `Obj07_DistX`, only the first signal counts.

**What is suggested around the car.** Everything that the view can show, when the names are usual ones: other road users (`Obj01_DistX`),
lane lines and road edges (`LaneLeft_C0`, `RoadEdgeRight_C0`), traffic signs (`Sign1_Type`), traffic lights (`TrafficLight1_Color`,
`Ampel1_Farbe`), free space (`FreeSpace1_X`), the speed limit, the road, the state of the sensor, and the
[functions of the car](#functions-of-the-car) (`AEB_Status`, `FcwWarning`).

- Of several radars and cameras, only the one with the most signals is taken for the objects and for the state of the sensor. No name says
  where the others are on the car. Add them with [**New sensor**](#several-sensors) or a mapping file. When there are sensors with a name,
  **Suggest** only adds what none of them tells.
- All suggested distances start at the front bumper. A camera is often behind the windscreen: then its signs and lights are drawn about
  2 m too far ahead, until it is a sensor with a place of its own.
- For signals with other names there is [**Ask the AI**](#ai-suggestions).

| Path from | Needs | What to expect |
|---|---|---|
| GPS and car together | GPS, a speed or wheels, and best a yaw rate | The best one. GPS knows the place, and the car knows the exact movement. In a tunnel the path goes on without GPS |
| GPS | Latitude and longitude | No growing error, but only as exact as the receiver. While the car stands or parks, its direction is rough |
| Speed and yaw rate | Both signals | Smooth and good for single manoeuvres. The start is always upwards, because the direction to the north is not known |
| Wheels only | Both rear wheels and the track width | Rough: the curves come from the small difference between left and right |
| Speed and lateral acceleration | Both. Best with a steering signal too, for parking | Rough, but it needs no steering ratio. A road that is lower on one side looks like a curve |
| Speed and steering | Both, the steering ratio and the wheelbase | Rough. Use it when there is no yaw rate |

**Speed from the wheels.** With both wheels of an axle, best all four, the speed is calculated from them and not taken from the speed
signal. **Speed from** under **Signals** changes that.

- The path belongs to the middle of the rear axle, so the average of the two rear wheels is used. In a curve the front wheels drive
  a longer way. They are calculated back with the yaw rate and the wheelbase, and compared with the rear ones.
- Differences between the tyres are measured while the car drives steadily, and removed.
- When the wheels do not agree, one of them slips. While braking, the fastest wheel is right, and while speeding up the slowest one.
  Wheels that slip are red. If all four slip in the same way, only the [acceleration](#the-acceleration-of-the-car) can tell.
- With GPS, the size of the tyres is measured too: the view says how much the speed is too high or too low, and corrects it.
- Many sensors send 0 below about 3 km/h, so very slow parking is rough without an acceleration or GPS.
- Wheels in rpm or rad/s work too. They need the **Wheel radius**.

##### The acceleration of the car

Both signals are optional, and are suggested by their names, such as `LongAccel`, `ax` or `Querbeschleunigung`.

- **Ahead** (longitudinal) gives the speed while the wheels or the speed signal cannot: when all four wheels slip or lock, and when they send 0
  although the car still rolls. The line below the picture says for how long. While the wheels grip, they are more exact, so nothing changes.
- **To the side** (lateral) gives the curves when there is no yaw rate. It does not make the speed better, so it is not used for it. With a yaw
  rate, it only checks that both have the same positive side.
- Hills and the error of the sensor are measured before and after such a moment, and removed. A moment of more than 12 s is not corrected.
- A sensor that does not fit to the changes of the speed is not used, for example with a wrong unit. A note says so. One that is positive
  while the car brakes is turned round by itself.

Measured in an invented drive, with a hill, a car that dives while it brakes, and usual noise. Real cars differ.

| Largest error of the speed in a hard stop | Wheels | Wheels and acceleration |
|---|---|---|
| The wheels grip | 0.05 m/s | 0.05 m/s |
| All four slip by 15 % | 0.98 m/s | 0.09 m/s |
| All four slip by 40 % | 2.6 m/s | 0.12 m/s |
| All four lock | 6.4 m/s | 0.11 m/s |

**How exact the path is** was measured in 40 invented drives with usual errors: tyres 1 % too large or small, slip while braking, a speed signal
that reads 0.5 to 4 % too high, a yaw rate that is wrong by 0.25 °/s, and GPS once a second with an error of about 2 m. Real cars differ.

| Path from | Farthest away in 1 min | In 10 min | Error of 5 s of way | Error of the direction in 10 min |
|---|---|---|---|---|
| Speed signal and yaw rate | 8 m | 130 m | 2.5 m | 2.5° |
| Wheels and yaw rate | 5 m | 106 m | 2.0 m | 2.5° |
| Wheels only | 59 m | 1,330 m | 18 m | 30° |
| GPS | 3 m | 4.5 m | 0.7 m | 23° |
| GPS, speed signal and yaw rate | 2.5 m | 4 m | 0.5 m | 0.3° |
| **GPS, wheels and yaw rate** | 2 m | 3.5 m | **0.2 m** | 0.3° |

**Do not trust a whole drive without GPS.** Small errors of the sensors add up. A sensor often shows a small yaw rate while the car
stands. The viewer measures that at every stop of at least 1 s and removes it. Without any stop the error is much larger.

- Many cars send the speed without a sign. Then the viewer only knows that the car drives backwards from the text of the gear, such as
  `R`, `Gear_Rear` or `Rueckwaertsgang`, or from -1 when the gear has no texts. Otherwise choose the number: see
  [What the numbers mean](#what-the-numbers-mean).
- Where samples are missing for more than 1 s (GPS: 5 s) the path has a gap. It is not guessed.
- On a long way the car is drawn larger than it is.
- If the path is mirrored, change **Positive yaw rate**, **Positive steering** or **Positive to the side** under **Signals**.

#### Lamps of the car

Under **Signals**, **Lamps of the car** has the turn signals, the hazard lights, the low and high beam and the fog lights. All of them are optional.

- **Turn signals.** There is one signal for the lever, which says left or right, and one for each lamp. The lamp signal usually goes on and off
  with the lamp, so the picture flashes as the car did. With the lever alone, the lamp is lit all the time: no flashing is invented.
- **One signal for all beams.** When one signal says `Off`, `Parking light`, `Low beam` or `High beam`, choose it for both beams. Each one takes its own
  texts from it. `Auto` does not say whether the light is on, so it counts as off, until you choose something else with the pencil.
- **Not measured:** how far and how wide the light falls on the road. That is only a picture.

#### Other road users and lane lines

**Around the car** shows the car from close by, with the road ahead to the right: the objects of the radar or camera in their size,
with type, distance and speed, and the lane lines. It shows what the sensors of the car saw, not what was really there. It plays back
the recording and does not calculate what would happen with other inputs.

- **Objects.** Choose the signals of one object under **Signals**, for example `Obj01_DistX`. Those of `Obj02`, `Obj03` and so on are
  found by themselves. Both distances are needed, everything else is optional. Without a size, a usual one for the type is drawn.
- **One message for all objects.** Some radars send the same message again for each object, with its ID inside. Choose the ID too.
- **Speed.** Radars usually send it relative to the car. The own speed is added, so a parked car **stands**. Without a signal for
  the speed to the side, the viewer cannot tell standing from crossing, and says so. In curves the speed is rough.
- **Lane lines** are drawn from the distance, angle, curvature and its change: `y = c0 + tan(angle) x + curvature/2 x² + change/6 x³`. The noise of the camera is
  smoothed over 0.2 s to both sides, so nothing is late, and never from one line to the next. In 3D, the lines fade out at their ends. The exact values
  are in the graph and the table.
- An object is gone when its signal says so, when its existence probability is 0, when its ID means "invalid", when both distances are
  0 and there is no such signal, or when no new sample comes.
- **Measured or predicted.** When a sensor only guesses where an object is, it is dashed, and pale in 3D. An object that a function of
  the car has selected has a bold frame.
- **Which signals.** Point at an object in the picture, from above or in 3D: a small window names the sensor, the message and the most important signals, for up to 4 objects at the same place. A click
  opens their rows in the list, where **Signals** has all of them. Click one, or **Show these in the graph**, to see the curves. A row that the mouse is on is marked in the picture with a second frame.
  The list shows how the signals of the object are called: `Obj03_…`, `…_Obj03`, or the message when the names have no number. The ID that the sensor gives to the object is another number, and is with the other values.
  An object that was clicked keeps the frame, and its signals, place, speed and TTC are written at it. They follow P1, also while it plays. Values between two calculated moments, 50 ms apart, are interpolated.
  The window appears as soon as the picture is close enough to show the others. An object is a place in the signals: when the sensor sends another thing there, this one stays marked.
- Click an object in the list for everything else that the sensor says: existence, acceleration, TTC, RCS, how exact it is, and so on.

#### Signs, lights, road and free space

| What | How it is shown |
|---|---|
| Traffic signs | At their place, with their value. Known are speed limit, end of it, stop, give way, no overtaking, no entry, warning, pedestrian crossing and priority road. Others are gray, with their text in the list. In 3D, a sign that is far away is drawn up to four times larger, so that it can be read |
| Speed limit | In the list. This is what the car takes as valid now, from the camera or the map. It is not the same as a sign that is seen |
| Traffic lights | At their place, with the lamp that is on |
| Lane lines | Dashed or solid, from the type. Without a type, or when its numbers have no text and nobody said what they mean, a line is drawn solid, and the list says so. Where a dash begins is not measured. The color of the line is in the list, because the picture has the color of the sensor |
| Edges of the road | As a strip: low for a curb, high for a guard rail. The height is only a picture for the type |
| Free space | A light area from the sensor to its points |
| State of the sensor | A note in the list when it is blind, too hot, has failed, is turned too far or is starting. Its mark on the car is then hollow |

A sensor can be blind and still send old objects. So the state is shown next to them, and hides nothing. The list also compares the
number of objects that the radar says with those that arrive.

#### Functions of the car

![The car brakes by itself for a child](docs/vehicle-functions.png)

What the car does by itself, and of what it warns. The signals come from the control unit of the function, not from a sensor.
Choose them under **Signals**, **Functions of the car**. Those with usual names are suggested.

| Short | Function | Where the picture shows it |
|---|---|---|
| ACC | Adaptive cruise control: state, set speed, set time gap, distance to the car ahead, wanted acceleration | Only as text |
| FCW | Forward collision warning | In front |
| AEB | Automatic emergency braking: it brakes by itself | In front, red |
| EBA | Emergency brake assist: it helps a driver who already brakes. Signals with `EAB` in the name are taken for it too | In front, red |
| AES | Automatic emergency steering | In front |
| LDW, LKA | Lane departure warning, lane keeping assist | Beside the front wheels |
| BSW, LCA | Blind spot warning, and lane change assist for cars that come closer from behind | Beside the rear of the car |
| RCTA | Rear cross traffic alert, while driving backwards | At the rear corners |
| RCW, Rear AEB | Rear collision warning, and automatic emergency braking backwards | Behind |
| DOW | Door open warning | Beside the rear of the car |
| PDC | Parking collision warning | Only as text, because no signal says where |

- **In the picture** only what happens at P1 is written: orange for a warning, red for a strong one and for braking. In **3D** it is
  only written, without the marks around the car. The list
  **Functions of the car** has all of them. Click one for its values, such as the TTC and the wanted braking.
- **State and warning.** Many cars send both. If there is a signal for the warning, only this one lights up the picture, because "active"
  can also mean that the function is only ready.
- **Not clear.** Makers mean different things with `Enabled` and `On`. So such a state is shown as it is written, until you choose its
  meaning with the pencil.
- `ACC` in a name is often an acceleration. It is only taken for the cruise control when the rest of the name fits to it.
- It shows what the car has sent. It does not check whether a function should have braked or warned.

#### Dashboard

![The slim dashboard below the car in 3D](docs/vehicle-dashboard.png)

The dashboard shows the instruments of the car at P1, below the picture. Its layout follows the ones of real cars. It works in each view,
while playing, and in a saved video (`Shift` `R`). It uses the signals that are chosen already, and what no signal tells is left out.

It is on at first. **Switch it on and off** with the button **Dashboard** above the picture, or off with the cross in its corner. It is
**slim**, so that the picture has the space. The arrow in its corner, which appears with the mouse over it, makes it **larger or smaller**.
This browser remembers both.

The slim one has the same instruments and the same ACC, but only the lamps and symbols that are lit. The large one also has the road as the
sensors see it, the numbers on the dials, the angle of the steering wheel, the acceleration, and the lamps that are off:

![The large dashboard with the road](docs/vehicle-dashboard-large.png)

- **ACC**, at the top. While it is active: its green symbol, the bars of the chosen distance, the car ahead and the set speed. All of it is
  gray while the driver drives faster than it wants. Otherwise it says **ready**, **off** or **fault**. Below the bars is the **time gap τ
  that the driver has set**, such as `1.8 s`, or `Level 3` if the car sends only a number. It is the input **ACC**, **Set time gap**. The
  bars show the same: the level, or one for 1 s and one more for each 0.4 s. Below the car that it follows are its
  distance and the **time gap now**, `31 m · 1.1 s`: the distance through the own speed, as ISO 15622 defines it. The large one shows them
  on the road, with a blue line.
- **The road**, in the middle of the large one: your car from behind, in its lane, with the others that the sensors see. Far away everything
  is drawn closer than it is, so that it can still be seen. The brake lights, turn signals and headlights are those of the car.
- **Warnings** stand in a red or orange box, and light up where they belong: waves in front of the car, beside it for the blind spot, the
  line that is crossed, and arrows for traffic that crosses behind. A line is green while the lane keeping assist steers.
- **Symbols.** Left: the lamps. Right: collision (FCW, AEB, EBA), lane (LDW, LKA), blind spot (BSW, LCA, DOW) and rear (RCTA, RCW). Green
  is active, orange a warning or a fault, red a strong warning or braking.
- **Engine speed**, on the right. An **electric car** has none, so it shows the **power** of its motor instead: blue while it drives, green
  while it charges the battery. A hybrid shows the power, with the engine speed as a number. Without a signal for either, the dial shows
  the acceleration: red while the car gets slower. That is the signal **Acceleration ahead** in m/s² or g, or else calculated from the
  speed. Below it are the steering wheel and the temperature of the **coolant**, or of the battery of an electric car.
- **BRAKE** is red while the car brakes. The bar below it is the **brake pressure**, from 0 to 120 bar, and the white mark is the pressure
  **from the pedal**. So a long bar without a mark means that the car brakes by itself, and a bar that is longer than the mark means that
  it brakes harder than the driver. In an electric car the bar can also be shorter, because the motor brakes too.
- **Speed of the steering wheel**, below its angle in the large one, while it is turned with at least 10 °/s. The values of these
  three signals are always in the list beside the picture.
- **Speed**, on the left, as the label at the car: calculated, so it can differ a bit from the speed signal. The dial always goes to
  240 km/h. The sign and the red mark are the speed limit that the camera or the map says. At the bottom is the **fuel**, or the
  **battery**. It is orange below 10 %, or when the lamp for low fuel is on.
- **Below**: range, outside temperature, date and time, and mileage. The date and the time are those of the recording at P1, so they need no
  signal.
- **Warning lamps**: parking brake, brakes, seat belt, airbag, doors, oil pressure, coolant, 12 V battery, engine, ABS, ESC, tyre pressure,
  low fuel, and for an electric car: ready to drive, power limited (the turtle) and its electric system. Their symbols and colors follow
  UN R121. In the large one, those with a signal are gray while they are off.
- **Doors, trunk and hood.** The lamp for the doors shows which ones are open, and a message says it: `Door open, rear right`. It is orange
  while the car stands, and red while it drives faster than 3 km/h. Only a strong warning, such as emergency braking, comes before it. The
  car in 2D and in 3D shows them open too. With one signal for all doors, there is only the lamp and `Door open`.
- **Gear.** The text of the number, in short: `Gear_Reverse` is R. A number without a text is shown as it is.

The signals for it are suggested by their names. Check and change them under **Signals**, **Dashboard**, or with a mapping. A few things to
know:

- The power must be positive while the motor drives the car. If your signal has it the other way round, as the power of the battery often
  does, set its factor to -1. The power of the battery is not suggested for this reason.
- Fuel in litres: set the unit to `%` and the factor to 100 / size of the tank.
- The pressure of the master cylinder (`pMC`, `Hauptbremszylinderdruck`) is taken for the one from the pedal. A pressure needs a unit, because
  `BrakePress` can also be a switch. That of a single wheel, such as `BrakePressureFL`, is not suggested.
- A lamp with numbers but without texts: 0 is off, everything else is on. If 1 means "belt fastened", set the texts of the values.
- For a door, 1 is open. If 1 means "closed" in your car, set the texts of the values. `DriverDoor` is taken for the front left one, and
  `PassengerDoor` for the front right one. In a car with the steering wheel on the right, swap them.
- A signal with a wrong unit is left out of the dashboard, and a note says so.
- The engine speed has no red range, because it is different in each car. The red range of the coolant begins at 120 °C, which is only a
  typical value.

![Two doors and the trunk are open](docs/vehicle-doors.png)

It does not look exactly like the dashboard of your car.

#### What the numbers mean

A gear can be 7, 14 or -1 when the car drives backwards. This is different in each car, and the same is true for the brake, the types of
objects, signs and lines, the color of a light, and every other state.

1. **By itself.** The viewer reads the texts of the DBC or MF4 file, however they are written: `Gear_Rear`, `R-Gang` and `REVERSE` are all
   the reverse gear, `OBJ_HGV` and `Lkw` are a truck, and `Dist_SNA` is no distance. A text that is not clear, such as
   `Between_R_and_N`, is not used.
2. **By you.** Click the pencil next to a signal under **Signals**. It lists the numbers in this recording, with their text and what the
   viewer understands. Choose another meaning where it is wrong or **Unknown**. What you choose always wins.

- For all objects of a sensor, and for all its lines, you choose it once.
- **Another text…** is for states that are only shown, such as a zone.
- Signals that are measured have a **factor**, an **offset** and a **unit** there, and numbers that are **invalid**, such as 4095.
- **A wrong unit** is never guessed. It is marked in red, with the units that are possible. A signal that is measured, such as a speed, is then not
  used. A brake counts as pressed above 0 instead of above 2 bar, how sure a sensor is is read as 0 to 1, and an age as cycles of the sensor.
  Without any unit the usual one is used, which is shown there. `mph` where it should be `km/h` is a unit that fits, so it is not marked.
- **The reverse gear without a text.** With a yaw rate and a steering wheel, the viewer looks for the gear in which the car turns against
  its steering wheel, and suggests it. It needs at least 2 s of turning backwards. It is only used after you click it.
- **Keep these signals** remembers it for other recordings, and **Save mapping** writes it in the column `values`.

A number without a text is never guessed. For the color of a light, the reference point of an object and measured or predicted, the signal
is not used until you choose a meaning, and a note says so. Notes and errors of the view can be closed: the same ones stay away until the
recording is opened again. Without a picture of the car, a line still says that other signals are needed.

#### Several sensors

![A radar, a camera and a corner radar see the same cars](docs/vehicle-sensors.png)

Radars and cameras can be shown together. Each one has a name that you choose, such as `front_radar`, its own place on the car and its
own signals. Add them with **New sensor** under **Signals**, or in the mapping file. The usual ones at the rear are `rear_left_radar` and
`rear_right_radar`, for the blind spots and the traffic that crosses behind the car, `rear_radar` and `rear_camera`.

- **Colors.** Each sensor has a color, also for its lane lines. The small mark on the car shows where it is and where it looks. Switch
  sensors off under **Around the car**.
- **The same thing.** What several sensors see at the same place is listed together, with how far their places are **apart**. **One
  sensor** means that no other one sees it. This can be right: a corner radar cannot see everything that the front radar sees.
  Things in the next lane are never put together, but close to each other, such as in a group of pedestrians, it can be wrong.
- **Place.** `x` is ahead of the rear axle, `y` to the left, and the angle says where the sensor looks. A new sensor starts at the usual
  place for its name: `rear_left_radar` at the left rear corner, turned by 130°. This is only a guess, so enter the real place. Many corner radars already
  send their values in the directions of the car: then the angle is 0. If a thing is seen twice at different places, check these first.
- **Distances** are from the own car, not from the sensor, so that they can be compared. A sensor that does not send the type or the
  size gets it from the others that see the same thing, and also the direction. It is the distance to the closest side: for a truck
  that crosses the road, this is its long side.
- A turned sensor needs both parts of the speed, ahead and to the side. Otherwise its speed is not shown.

#### 3D

![The same traffic in 3D](docs/manual/pictures/vehicle-3d.webp)

**3D** shows the same as **Around the car**, with the same signals. P1, playing and switching sensors off work in the same way.

- **Camera.** **Behind**, **Driver**, **Side** and **Above** are fixed places. Drag to look from another side, drag with the right
  mouse button to move, and turn the wheel to zoom. **Fit** goes back. The camera stays with the car. The button with the four corners
  shows everything on the full screen.
- **What is measured:** the boxes, in the color of each sensor, the lane lines, and the path. **What is not:** the car, truck, bicycle
  or person inside of a box is only a shape for the type. A thing without a type is a plain block.
- **Arrows** on the road show where something is in one second at its speed. **Arcs** are 10, 25, 50 and 100 m from the front bumper.
- **Own speed.** The dark label is the speed of your car: on its roof, or at the bottom in the view of the driver. The other views show it above the car.
  It is the calculated speed, so it can differ a bit from the speed signal.
- **Height.** `base.dimension.height` is optional. Without it, a usual height for the type is drawn, and the list does not show one.
  `base.position.z` is optional too, for things above the road such as a bridge. As in OSI, it is the middle of the thing above the
  sensor, and the place of the sensor is needed for it: `mounting_position.position.z`, above the middle of the rear axle.
  Without it, everything stands on the road.
- **Signs and lights** without a height hang at a usual one: 2.2 m and 2.9 m.
- The road is flat. Hills and buildings are not drawn, because no signal describes them.
- It needs a browser with WebGL. On a computer without a graphics card it is slow: use **Around the car** there.

#### Car parts

![The signal of a wheel speed, and a line to its wheel](docs/vehicle-parts.png)

**Car parts** shows the car alone, in parts. A click on a signal draws a line to the part that it is about, and a click on a part lists its signals.
**Take apart** moves the parts away from each other.

- **Which signals.** Those that are chosen under **Signals**: of the own car, of its functions, and of its sensors. The list is by message:
  first those of the own car, then of its functions, then of its sensors. It shows up to 400 signals at once. The search finds names of signals, messages and parts.
- **Which part.** A fixed table in `frontend/src/features/analysis/carParts.ts`, by the input for which a signal is chosen. A sensor is found by its
  name in the mapping, such as `rear_left_radar`, then by its place, or without a name by that of its message, such as `CrRL_Obj1`.
- **Functions** point at the driver assistance unit and at the sensors that such a function usually uses, for example FCW at the front radar and the
  front camera. No recording says it, so this is an assumption. Where the parts sit in the picture is not measured in your vehicle either.
- **Not in this car** is for parts that the shown car does not have, such as the high voltage battery in a car with an engine only, or a rear camera.

##### The car as a file

Without a file, Meadas draws a simple car that has all parts. An administrator can put another one on the server, as a binary glTF file with the name `car.glb`
in the data folder (`DATA_DIR`). It can be packed with gzip, and keeps its name then:

```bash
docker compose cp car.glb backend:/data/car.glb
```

**Car parts** and **3D** use it when the page is loaded again, without a restart. Everybody who is signed in gets this file, so **check that its license allows this, and
name its authors if it asks for it**. No such file is in this repository. Browsers keep it and only ask whether it has changed. A file that cannot be read is
not used: **Car parts** says so, and the simple car is shown.

- **Place.** In metres, x ahead, y to the left and z up, with the middle of the rear axle above 0 and the road at z = 0. This is not the usual y up of glTF.
- **Parts** are nodes with these names. All of them are optional, and everything that belongs to none of them is a part of `body`.

| Nodes | Parts |
|---|---|
| `body`, `structure`, `cabin`, `windshield`, `hood`, `trunk`, `bumper_front`, `bumper_rear`, `door_fl`, `door_fr`, `door_rl`, `door_rr`, `mirror_l`, `mirror_r` | Body |
| `headlight_l`, `headlight_r`, `taillight_l`, `taillight_r` | Lights |
| `wheel_fl` … `wheel_rr`, `brake_fl` … `brake_rr`, `susp_fl` … `susp_rr`, `subframe` | Wheels, brakes, suspension |
| `engine`, `alternator`, `gearbox`, `mounts`, `cooling`, `exhaust`, `tank`, `battery12`, `motor`, `hv_battery` | Drive |
| `brake_unit`, `pedals`, `accelerator`, `parkbrake`, `steering`, `cluster`, `dash`, `seat_fl`, `seat_fr`, `seat_rear` | Brake booster and inside |
| `radar`, `corner_fl`, `corner_fr`, `corner_rl`, `corner_rr`, `camera`, `uss_front`, `uss_rear`, `gps`, `adas`, `esp` | Sensors and control units |

- In **3D**, the front wheels turn, doors, hood and trunk open, a wheel that slips is red, and the lamps are lit. For the lamps, only the meshes with
  `bulb` (low and high beam) and `amber` (turn signal) in the name of their material are colored. Without them, the whole light is.
- **More light and shadow**, optional: the attribute `_SHADE` with four values from 0 to 1 says how dark each point is, on the front in the whole car and in the
  part alone, then the same for the back. `extras` of a material can have `shine` (strength of the reflections), `above` (paint that covers what lies in the same place) and
  `rim` (a black edge of a window, where the first shade is above 0.5).
- Larger files take longer to load. 1.5 million triangles, 23 MB with gzip, were tried, but not yet on many computers.

#### The mapping file

The mapping connects abstract signals with the signals of your car. Where those come from does not matter: from a bus, or from
inside a control unit in an MF4 file. **Save mapping** gives a CSV table for Excel with all inputs, and with the signals that are
chosen. Fill in the column `signal`, load it with **Load mapping**, check the picture, then click **Keep these signals**. Rows that do
not fit are listed with their line number. Rows without a signal are skipped.
There are empty ones to fill in without a recording: for [one sensor](docs/vehicle_mapping_template.csv), and for
[several sensors](docs/vehicle_mapping_template_sensors.csv). A [filled one](docs/vehicle_mapping_example.csv) fits to the sample [`vehicle.blf`](docs/example/vehicle.blf) with
[`vehicle.dbc`](docs/example/vehicle.dbc).

The names are those of [ASAM OSI](https://www.asam.net/standards/detail/osi/) 3.7.0, the Open Simulation Interface. `axle_0` is the front
axle, and `index` counts the wheels from the right to the left, as in OSI.

| Abstract signal | What it is | Unit, if the signal has none |
|---|---|---|
| `host_vehicle_data.vehicle_motion.velocity.x` | Speed: the most accurate one that you have | km/h |
| `host_vehicle_data.vehicle_motion.orientation_rate.yaw` | Yaw rate. Needed for good curves | deg/s |
| `host_vehicle_data.vehicle_motion.acceleration.x` | Longitudinal acceleration, for the speed while all wheels slip | m/s² |
| `host_vehicle_data.vehicle_motion.acceleration.y` | Lateral acceleration, for the curves without a yaw rate | m/s² |
| `host_vehicle_data.vehicle_wheels.wheel_data.axle_0.index_1.rotation_rate` | Front left wheel, in rpm, rad/s or km/h | km/h |
| `host_vehicle_data.vehicle_wheels.wheel_data.axle_0.index_0.rotation_rate` | Front right wheel | km/h |
| `host_vehicle_data.vehicle_wheels.wheel_data.axle_1.index_1.rotation_rate` | Rear left wheel | km/h |
| `host_vehicle_data.vehicle_wheels.wheel_data.axle_1.index_0.rotation_rate` | Rear right wheel | km/h |
| `host_vehicle_data.vehicle_steering.vehicle_steering_wheel.angle` | Steering wheel | deg |
| `host_vehicle_data.vehicle_steering.vehicle_steering_wheel.angular_speed` | Speed of the steering wheel | deg/s |
| `host_vehicle_data.vehicle_brake_system.pedal_position_brake` | Brake | |
| `host_vehicle_data.vehicle_brake_system.brake_pressure`, `.pedal_pressure` | Pressure in the brakes, and from the pedal | bar |
| `host_vehicle_data.vehicle_powertrain.gear_transmission` | Gear. Less than 0 is reverse | |
| `host_vehicle_data.vehicle_localization.geodetic_position.latitude`, `.longitude` | GPS, optional | deg |
| `host_vehicle_data.light_state.indicator_state` | Turn signal: left, right, both or off | |
| `host_vehicle_data.light_state.indicator_left`, `.indicator_right` | Lamp of the turn signal on each side, on or off | |
| `host_vehicle_data.light_state.hazard_lights` | Hazard lights | |
| `host_vehicle_data.light_state.head_light`, `.high_beam` | Low beam and high beam | |
| `host_vehicle_data.light_state.front_fog_light`, `.rear_fog_light` | Fog lights | |
| `host_vehicle_data.vehicle_automated_driving_function.automatic_emergency_braking.state` | What a [function of the car](#functions-of-the-car) does: `0=off\|1=unavailable\|2=standby\|3=active\|4=override\|5=fault` | |
| `….automatic_emergency_braking.requested_acceleration`, `.time_to_collision` | Values of this function | m/s², s |
| `….blind_spot_warning.warning_left`, `.warning_right` | `0=no warning\|1=warning\|2=strong warning` | |
| `sensor_data.moving_object.{n}.base.position.x`, `.y` | Distance ahead and to the side. Both are needed | m |
| `sensor_data.moving_object.{n}.base.velocity.x`, `.y` | Speed | m/s |
| `sensor_data.moving_object.{n}.base.dimension.length`, `.width`, `.height` | Size. The height is for 3D | m |
| `sensor_data.moving_object.{n}.base.position.z` | Height of its middle above the sensor, for 3D. Without it, it stands on the road | m |
| `sensor_data.moving_object.{n}.base.orientation.yaw` | Direction | rad |
| `sensor_data.moving_object.{n}.candidate.type` | Car, truck and so on | |
| `sensor_data.moving_object.{n}.valid` | Whether it is there. Not from OSI | |
| `sensor_data.moving_object.{n}.header.existence_probability` | How sure the sensor is. 0 is none | 0 to 1, or % |
| `sensor_data.moving_object.{n}.header.tracking_id` | ID. Often `0=invalid` in `values` | |
| `sensor_data.moving_object.{n}.header.measurement_state` | `0=measured\|1=predicted`, or the other way round in your car | |
| `sensor_data.moving_object.{n}.reference_point` | The point to which the distances are measured, such as `0=rear\|4=front\|5=front right` | |

The other functions are `adaptive_cruise_control`, `forward_collision_warning`, `automatic_emergency_steering`, `lane_departure_warning`,
`lane_keeping_assist`, `rear_cross_traffic_warning`, `reverse_automatic_emergency_braking` and `parking_collision_warning`, all from OSI.
`emergency_brake_assist`, `lane_change_assist`, `rear_collision_warning` and `door_open_warning` are not from OSI. The template has all values.

Objects have many more optional signals, for example `base.acceleration.x`, `radar_specifics.rcs`, `time_to_collision` and `selected`.
The templates have all of them, with a description.

| Things around the car | The most important signals |
|---|---|
| `sensor_data.traffic_sign.{n}.…` | `main_sign.candidate.classification.type`, `….value.value`, `main_sign.base.position.x`, `.y`, `.z` |
| `sensor_data.traffic_light.{n}.…` | `candidate.classification.color`, `base.position.x`, `.y`, `.z` |
| `lane.left`, `.right`, `.next_left`, `.next_right`, `.road_edge_left`, `.road_edge_right` | `c0` to `c3`, or `offset`, `angle`, `curvature`, `curvature_change`. `range`, `valid`, `type`, `color`, `confidence` |
| `free_space.{n}` | `x`, `y` |
| `speed_limit` | `value`, `valid`, `source` |
| `road` | `width`, `curvature`, `heading` |
| `health` | `status`, `blind`, `failed`, `too_hot`, `misaligned`, `object_count` |

The last five groups are not from OSI. OSI describes lane lines with points, but cameras send curves. `option.…`, with the sizes of the
car and the sides of positive values, is not from OSI either. OSI knows the lamps only of other road users, so `light_state` with its names is used
for the own car here. In OSI, the position of an object is always its middle. Here it is the
point that the sensor measures, because this is what the signals contain.

**Lines as a polynomial.** `c0` to `c3` are for `y = c0 + c1 x + c2 x² + c3 x³`. `c2` is half of the curvature, and `c3` is a sixth of its change.
The viewer calculates that. If the description of your signal says curvature, use `curvature`: otherwise curves are drawn two times too tight.

**Several sensors:** write the name of the sensor after `sensor_data`. For one more sensor, copy its rows and change the name.

| input | signal | unit | What it is |
|---|---|---|---|
| `sensor_data.front_radar.moving_object.{n}.base.position.x` | `Obj{n}_DistX` | | As above, for this sensor |
| `sensor_data.front_camera.lane.left.offset` | `LaneLeft_C0` | | A lane line |
| `sensor_data.front_left_radar.mounting_position.position.x` | `3.4` | | Place, in m ahead of the rear axle |
| `sensor_data.front_left_radar.mounting_position.position.y` | `0.8` | | In m to the left |
| `sensor_data.front_left_radar.mounting_position.position.z` | `0.2` | | In m above the middle of the rear axle. Only for `base.position.z` |
| `sensor_data.front_left_radar.mounting_position.orientation.yaw` | `50` | `deg` | Where it looks, to the left. The unit is needed |
| `sensor_data.front_left_radar.option.objects_positive` | `left` | | `left` or `right` |
| `sensor_data.front_left_radar.option.objects_speed` | `relative` | | `relative` or `ground` |
| `sensor_data.front_left_radar.option.objects_distance_to` | `side` | | `side` or `center` |
| `sensor_data.front_camera.option.lanes_positive` | `left` | | `left` or `right` |

Some rows as an example:

| input | signal | message | factor | unit | values |
|---|---|---|---|---|---|
| `host_vehicle_data.vehicle_motion.velocity.x` | `VehSpd` | | | | |
| `host_vehicle_data.vehicle_powertrain.gear_transmission` | `GearLvr` | | | | `7=reverse` |
| `sensor_data.moving_object.{n}.base.position.x` | `Obj{n}_DistX` | | | | |
| `sensor_data.moving_object.{n}.base.position.y` | `DistY` | `Object_{n}` | `-1` | | |
| `sensor_data.moving_object.{n}.candidate.type` | `Obj{n}_Class` | | | | `1=car\|2=truck\|5=pedestrian` |
| `lane.left.curvature` | `LL_C2` | | `2` | `1/m` | |
| `option.wheelbase` | `2.85` | | | | |

- `{n}` is the number of the object, in the name of the signal, of the message or both. `Obj01` and `Obj1` both work.
- `message` and `channel` are only needed when several messages have a signal with this name.
- `factor`, `offset`, `unit` and `values` are for what the DBC file does not say, or says differently: factor · value + offset, in this unit.
- `values` gives numbers a meaning, as [the pencil](#what-the-numbers-mean) does. Types are `car`, `truck`, `motorcycle`, `bicycle` and `pedestrian`.
- If all objects are in one message, leave out `{n}`: `sensor_data.moving_object.header.tracking_id` and so on.
- Tables with `;`, `,` or tabs can be read, and numbers with a decimal comma. Save them in Excel as **CSV UTF-8**.

### The same search in many recordings

![Hits in the recordings of two cars](docs/search.png)

Write the conditions in **Events**, click **Search in other recordings** and tick the files. The results have a row for each
recording, with the number of hits, their total and longest duration and the range of the signals. Below it are the hits of
the chosen recording. A click on one opens the recording with its signals in the graph, P1 on the hit, and the same
search in its **Events**.

- **Also show** adds signals that are not in the conditions, for example the gear or a temperature at that moment.
- **List up to** limits the hits of each recording, so that one bad file does not fill the table. All hits are counted.
- The table and the hits can be saved as CSV.

**Other names.** A signal is taken by itself when it has the same name. Otherwise the viewer suggests one, from its name
(abbreviations and German words are known: `VehicleSpeed` is like `VehSpd` or `v_Fzg`), its unit, its comment in the DBC and
its texts. It never decides that alone: you confirm it once, and it is remembered for every later recording with this name.
**Remembered names** lists what was confirmed, and forgets it again. For names that have nothing in common, there is
[**Ask the AI**](#ai-suggestions).

| | In your recording | In the other one | Searched there |
|---|---|---|---|
| Unit | `VehicleSpeed > 80 km/h` | `VehSpd` in mph | `VehSpd > 49.7` |
| Text | `BrakeActive = Pressed` (1) | `Bremse_St` with `Betaetigt` (2) | `Bremse_St = 2` |

All values in the results have the units of your search. If two units cannot be converted, you are asked too. Use `>` and `<`
for converted numbers, because `=` hardly ever finds exactly the same one.

**Recordings that cannot be searched** stay in the table and say why, for example because no DBC file is attached or the
signal has no samples. DBC files that you used before are attached first, as when a recording is opened.

**Saved searches** keep the conditions and also the results, so they are still there when the recordings have expired. Only
opening a hit then no longer works. A search does not count as opening: a recording still expires 14 days after it was last
opened, unless it is pinned.

![Bus health of a CAN log](docs/manual/pictures/bus-health.webp)

**Bus health** checks every frame of the recording. It reports:

| Finding | When |
|---|---|
| Frames missing | At least 2 frames in a row are missing while the bus is active. Choose 1, 2, 3, 5 or 10 with **Report from** |
| Late start, early stop | The first or last frame of a message is more than 1 s, and 2.5 cycles, away from that of its channel |
| Whole channel silent | No frame at all for 0.1 s, or 2.5 cycles of the fastest message if that is longer |
| Live counter | The counter stands still, jumps, or never changes. Where frames are missing: it skips as many values ("frames were lost"), or goes on at another value |
| Checksum | The checksum does not fit the rest of the frame |
| Invalid value | The DBC names the value as invalid, not available or error, or it is outside the limits of the signal. In J1939 also the reserved highest values |
| Unlike database | The message is sent in another cycle than the DBC or ARXML file says (more than 10% away), in no fixed cycle, or with another length. A checksum is calculated in another way than the ARXML file says. A message of the file with a cycle was never sent. An ID is in no file |
| Error frames | Grouped, like wrong counters and checksums, when they are less than 1 s apart. With the type and ID, if they were recorded |
| Controller | The CAN controller of the logger was in error warning, error passive or bus off, or in an unknown state |

**Above each list**, the numbers say how many rows there are of each kind or result, with the search and the channel. A click shows only these, and the CSV file has only these too. In
**Findings**, the marks next to them show where in the recording the findings are: a click goes to the closest one. Findings about more than 90% of the recording have no mark, because they say nothing about a time.

**Trace**, in the first column, shows only the frames of this message in the trace, at this time. Click the name of a
column to sort, for example **Duration** or, in **Messages**, **Findings** for the worst message. The arrow above the list saves
what it shows as a CSV file, for Excel or a report.

**Unlike database** uses the cycle time in the attribute `GenMsgCycleTime` of a DBC, or of the PDU in an ARXML file. `GenMsgCycleTimeFast` is allowed too. A message whose
`GenMsgSendType` is not cyclic can pause, so it is only reported when it has another cycle. Missing frames are always counted with
the cycle that the message really has. CAN FD frames can be filled up to the next possible length. The **Messages** view lists every
message of the file that was never sent, also those without a cycle.

The type of an error (bit, form, stuff, CRC, ACK) and the ID of the disturbed frame come from the CAN hardware. Not every
tool and interface records them; then only "Error" is shown. The ID can be wrong when the error was in the identifier
itself. Overload frames and statistics are not read.

**Controller** findings are about the CAN controller of the logger, not about each ECU: error warning, error passive or
bus off, with the error counters (TxErr, RxErr). ASC files name these states. BLF files only hold a driver code and the
counters. A counter of 128 or more is error passive. In all other cases the state is unknown and the code is shown,
because we found no public description of the codes. **A bus off in a BLF file therefore appears as "Unknown state"**;
save the log as ASC to see its name.

Counters, checksums and invalid values need a DBC or ARXML file. **Only its signals are checked**, at the place that it gives. An ARXML file
can also say how, see [below](#end-to-end-protection-in-an-arxml-file). Without that, the names decide:

| Signal | How it is found | What it is compared with |
|---|---|---|
| Live counter | Its name has `alive`, `rolling`, `MsgCnt`, `FrameCounter`, `SeqCtr`, `BZ` or similar | It goes up by one with every frame, in the range of the DBC. When the DBC only gives the size of the field, the highest value or 0 can be left out |
| Checksum | Its name has `CRC`, `Checksum`, `ChkSum`, `Pruefsumme` or similar | The rest of the frame, with one of the kinds below |

Signals with a less clear name, such as `EventCounter` or `CS`, are only checked when at least 80% of the frames fit.

A DBC file does not mark its counters and checksums, so other names, such as `HeartBeat` or `E2E_Check`, are not known.
Enter them with **Counter and CRC names**, one per line. A part of the name is enough; `HB*` starts and `*HB` ends the name.
The window lists the signals that this finds in the open recording. They are never taken for something else. The names belong to a workspace and hold for all recordings in it. Without
login there is one list for everyone.

**Counters and CRCs** lists every one of these signals with its result: OK, wrong, or why it cannot be checked. **Findings**
only lists faults, so a counter that is right does not appear there. A counter cannot be checked when it has a sign, does not
have 2 to 32 bits, or when there are too few frames. A counter that is only wrong where frames are missing is shown as "Frames
lost". These places are always reported, also when **Report from** hides the missing frames themselves.

**Draw**, next to **Trace** in **Findings** and **Counters and CRCs**, adds the signal of the row to the graph and goes to
the fault. A double-click on the row does the same. **Remove** takes it out again. Rows that are not about one signal, such as
missing frames, have no **Draw**.

**Multiplexed messages:** the DBC says which frames carry a signal. A counter can count all of these frames, those of each
multiplexer value on their own, or together with the counters that the DBC has at the same place. The viewer takes the way
that fits most frames. A checksum can have another data ID or length for each multiplexer value. "per" and the name of the
multiplexer shows that its values are checked on their own. Values with too few frames are counted as not checked.

A DBC file does not say how a checksum is computed. The viewer therefore tries the known kinds at its place, and takes the one
that fits at least 80% of the frames. The data ID is learned in the same way, so an ID that is wrong in every frame is not noticed,
unless you choose the algorithm and enter the Data ID (see below).
The **Messages** view shows "unknown" when no kind fits or a signal cannot be checked, and "no file" for messages that no DBC or ARXML
file has. Point at a cell to see the signal, its place and the kind of checksum. These are known:

| Checksum | Polynomials | AUTOSAR E2E profiles |
|---|---|---|
| CRC-8 | All. 0x1D, 0x2F, 0x07 and 0x31 are tried first | 1 and 11 (0x1D), 2 and 22 (0x2F) |
| CRC-16 | 0x1021, 0x8005, 0x3D65, 0x8BB7, 0xC867 | 5 and 6 (0x1021) |
| CRC-32 | 0xF4ACFB13, 0x04C11DB7, 0x1EDC6F41 | 4, 8 and 44 (0xF4ACFB13) |
| CRC-64 | 0x42F0E1EBA9EA3693 | 7 |
| Sum, inverted sum or XOR of all bytes | | |

### AI suggestions

The viewer can ask an AI for signals whose names its own rules do not know, such as `PsiPunkt` for the yaw rate. This is off until
an administrator of the server enters an AI in `.env`: an own endpoint with `AI_BASE_URL`, others that people ask with personal tokens with `AI_PROVIDERS`, or both. Each has to understand the chat
completions of OpenAI (`POST …/v1/chat/completions`), as vLLM, Ollama, LiteLLM, most gateways and many providers do.

| In `.env` | |
|---|---|
| `AI_BASE_URL` | Address without `/chat/completions`, for example `http://ai.example.com:8000/v1`. It is the `base_url` of the OpenAI SDK. Empty: there is no Meadas token. Without `AI_PROVIDERS` too, there is no AI, and the buttons are not there |
| `AI_MODEL` | Name of the model, as the endpoint calls it |
| `AI_API_KEY` | The **Meadas token**, only if the endpoint wants one. It is used for the teams that have chosen it and for administrators without a team, stays on the server and is never sent to a browser |
| `AI_PROVIDERS` | More AIs, each with `name`, `url` and `model`, that people and teams can choose for their [tokens](#tokens-and-other-ais). `[]`, if not set: only the one of `AI_BASE_URL` |
| `COPILOT_CLIENT_ID`, `COPILOT_CLIENT_SECRET`, `COPILOT_MODEL` | For [GitHub Copilot](#github-copilot). Empty, if not set: it is not there. The model is `auto`, if not set |
| `AI_LIST_CHARS` | Length of the list of signals in one question. 40,000 characters are about 15,000 tokens. Use less for a model with a small context |
| `AI_MAX_TOKENS` | Most tokens of one answer, 4,000 if not set. More for a model that thinks before it answers. 0: no limit |
| `AI_TIMEOUT` | Seconds that one answer may take, 90 if not set, 10 to 270. More for a slow model. The report of the assistant is much longer than all other answers, so it always has 270 |
| `AI_DAY_TOKENS` | Tokens that each member can use in a day with the Meadas token, questions and answers together. 0, if not set: no limit. With [prices](#prices-and-bills), the limits of a team in money do the same |
| `ASSISTANT_CONTAINERS` | Containers that only work on the questions to [the assistant](#the-assistant), so that they do not make the recordings of others slow: 2 if not set. More of them answer more people at once. `ASSISTANT_MEMORY` is what each may take, `2500m` if not set. 0: no such container, and the processes of the API do it |
| `AI_BACKGROUND` | Questions to [the assistant](#the-assistant) that each of these containers works on at once, also when the browser is closed: 4 if not set, 8 at most. 0: only while the person who asked has the recording open, so a closed browser costs no tokens |
| `AI_FIRST_LOOK` | Whether the server looks at the time of the question, the trouble codes and the bus health before [the assistant](#the-assistant) begins: `true` if not set |
| `AI_CORRECTIONS` | How often the assistant may correct an answer in which the server has found something wrong: 2 if not set, 0 to 5. 0: the first answer counts. More is better and costs more |
| `JIRA_URL` | The names of the Jira servers, such as `["example.atlassian.net", "jira.example.com"]`, if people can ask the assistant [about a ticket](#jira-tickets). Its text goes to the AI that the person uses. Empty, if not set: no tickets |
| `AI_SOURCE_CODE` | Whether [the assistant may read source code](#source-code), and the changes that [tickets](#knowledge) have a link to, and send parts of it to `AI_BASE_URL`: `off` (if not set), `server` only with the Meadas token, or `all` also with personal and team tokens, so also to `AI_PROVIDERS` |
| `BACKEND_NO_PROXY` | Host of the endpoint, if it is reached without the [proxy](#proxy) but `BACKEND_HTTPS_PROXY` is set |

Then run `docker compose up -d`. `localhost` is the container itself there: for a server on the same PC, use the name of the PC, or
`host.docker.internal` with Docker Desktop. A certificate of an own authority is trusted with [`ROOT_CA_FILE`](#proxy).

**A limit for each member:** with `AI_DAY_TOKENS`, one person cannot use up the budget of all. One question to the assistant about a cause needs about 200,000 tokens, as measured with a small model, so 1,000,000 are about 5 questions. The
day begins at 00:00 UTC. A question to the AI that has begun is finished, so somebody can get a bit over the limit. The assistant then stops, says why, and goes on with **Continue** the next day or
with a personal token. The limit is the same for administrators. It needs an endpoint that says how many tokens a question had: the log has `the endpoint does not say the tokens` otherwise.

#### Tokens and other AIs

Each question to the AI uses one of three tokens:

| Token | Entered by | Kept | On the [bill](#prices-and-bills) |
|---|---|---|---|
| **Personal token** | Each person, under the name at the top right, **AI** | [Until the sign-out](#how-personal-tokens-are-protected) | No |
| **Team token** | A manager, on the page of the team, **Settings**, **AI token** | Encrypted in the database, with a key from `TOKEN_KEY` | No |
| **Meadas token** | `AI_API_KEY` | In `.env` | Yes, when there are prices |

- **The manager of a team chooses** what its members use. Until then, they use personal tokens, or the Meadas token when personal ones are not possible (no HTTPS). Each member can take a personal token instead. Administrators without a team use the Meadas token.
- **No token is replaced by another one,** when it fails or a limit is reached. Otherwise there would be costs that nobody has wanted.
- **A team token** needs a `TOKEN_KEY`. It is tried before it is saved, and nobody can read it again in the tool, only its last letters. When the provider refuses it, the managers get a notification. It works without an open browser, as the Meadas token. Who controls the server
  could decrypt it. With another `TOKEN_KEY`, managers enter it again. Teams cannot use GitHub Copilot, because each plan belongs to a person.

With `AI_PROVIDERS`, people and teams can take a token of another provider, for example:

```
AI_PROVIDERS=[{"name": "OpenAI", "url": "https://api.openai.com/v1", "model": "name-of-the-model"}, {"name": "Claude", "url": "https://api.anthropic.com/v1", "model": "name-of-the-model"}]
```

| Which AI | `url` |
|---|---|
| OpenAI | `https://api.openai.com/v1` |
| Claude | `https://api.anthropic.com/v1` |
| Gemini | `https://generativelanguage.googleapis.com/v1beta/openai` |
| Azure OpenAI | `https://<name of the resource>.openai.azure.com/openai/v1` |
| A gateway, such as LiteLLM | Its address, mostly with `/v1` |

- `model` is what the provider calls it. People can enter another one that their token may use. The assistant needs a larger model that follows a JSON schema.
- **Only these AIs:** people choose from the list and cannot enter an address. So an administrator decides which providers can get names of signals, questions, tickets and passages of the knowledge, and nobody can use the
  server to reach other addresses. Only add providers with which this is allowed.
- **No Meadas token:** leave `AI_BASE_URL`, `AI_MODEL` and `AI_API_KEY` empty.
- **GitHub Copilot** has no such address. People sign in with GitHub instead, see [GitHub Copilot](#github-copilot).
- The server has to reach the addresses, if needed through the [proxy](#proxy).

#### GitHub Copilot

People who have GitHub Copilot can use their own plan: they choose **GitHub Copilot** under their name, **AI**, and click **Sign in with GitHub**, as in VS Code. Nobody needs a token. To switch it on:

1. Register a GitHub App, best in your **organization** on GitHub: **Settings**, **Developer settings**, **GitHub Apps**, **New GitHub App**.
   - **GitHub App name**: people see it when they sign in, for example `Meadas Example`.
   - **Homepage URL**: the address of this tool, such as `https://meadas.example.com`.
   - **Callback URL**: the same with `/github`, such as `https://meadas.example.com/github`. It has to be exactly what people have in their browser. GitHub does not have to reach it.
   - Keep **Expire user authorization tokens** on. The server renews them by itself.
   - **Webhook**: switch **Active** off.
   - **Permissions**: none for repositories or the organization. If there is **Copilot Requests** under the permissions of the account, choose **Read-only**.
   - **Where can this GitHub App be installed?** **Only on this account**: then only members of this organization can sign in. Everybody else needs **Any account**.
2. Click **Generate a new client secret**, and write both into `.env`. `COMPOSE_PROFILES` starts the container `copilot`. With the backup, it is `backup,copilot`.

   ```
   COPILOT_CLIENT_ID=Iv23…
   COPILOT_CLIENT_SECRET=…
   COMPOSE_PROFILES=copilot
   ```
3. Run `docker compose up --build -d`, then `docker compose exec backend python -m app.check_ai`. It says whether the container answers and GitHub knows the app.
4. Sign in with GitHub yourself, before you tell the others.

What to know before:

- **The plan has to allow it.** With Copilot Business or Enterprise, the organization decides in its policies where members can use Copilot. Copilot then gets the same as every other AI: names of signals, questions, tickets and passages of the
  knowledge, and source code only with `AI_SOURCE_CODE=all`.
- **It uses the plan of each person.** One question to the assistant is usually 5 to 13 requests, sometimes more. `COPILOT_MODEL=auto` lets Copilot choose the model. People can enter another one of their plan.
- **Copilot only answers.** GitHub only offers Copilot to other tools through its [SDK](https://github.com/github/copilot-sdk), with the program of Copilot. This program can normally run commands and change files. Here it has no tools, and is in the
  container `copilot`, which has no data, no database, no settings of the others and no rights, and can only write into its memory. Each question starts a new one, which is gone after the answer, so nothing of one person is there for the next.
- **Memory:** about 120 MB for each question at the same time. `COPILOT_MEMORY` is the limit, `4g` if not set.
- **Network:** the backend has to reach `github.com`. The container `copilot` has to reach `api.github.com` and `*.githubcopilot.com`. Both use the [proxy](#proxy) and its certificate.
- **Only GitHub.com**, not GitHub Enterprise Server or an own address at `ghe.com`.
- **The SDK is still young** and changes often. Its version is in `infra/copilot.lock`. The program of Copilot belongs to this version, and its download is checked with the list of GitHub. After another version, try a question.
- The sign-in is kept and protected as personal tokens, see below. GitHub ends it after 8 hours, and the server renews it, until the person signs out of Meadas.

#### How personal tokens are protected


- **Only with HTTPS:** each `url` has to start with `https://`, or be on the same computer (`localhost`, `host.docker.internal`). The server does not start otherwise. If this is not so for `AI_BASE_URL`, people cannot enter a
  token for it. When it is the only AI, all members use the Meadas token.
- **Only until the sign-out**, at most 12 hours, and only in this browser. The token is encrypted in the database, with a key that is made from the cookie of the sign-in. The server has only a hash of
  this cookie, so nobody can read the token from the database, the data folder or a [backup](#backup).
- **What this does not prevent:** the server has to open the token for each question. Who controls the running server, or a proxy that looks into HTTPS, can read it then.
- It is only sent to the AI for which it was entered. It is tried with a very short question first, and nginx only allows 10 tries a minute. After you change the address of this AI, it
  has to be entered again.
- It is not in the log, and no copy of the memory is written after a crash.
- When a token fails, is deleted or is gone after a sign-out, the person is told. No other token is used instead, also not for work in the background.
- The report in **Administration** shows for each model with whose token it was used.
- **Token usage:** people see what their personal tokens have used under their name, and with **Show the token usage** for each day, use and model, up to 365 days. It is what the endpoint says in `usage`, summed up for each UTC day and
  kept for 400 days, also after the token is deleted. It has no question and no recording. `GET /api/v1/ai/usage?days=30` returns the same, only for the person who asks. An answer without `usage` counts as a request, and the window says so.
- **Which tokens:** they should be for work. With a token of a private account, names of signals and passages of the knowledge go to the AI under a private contract. A separate token for this
  tool with a spending limit keeps the damage small if it is stolen.

**A model router** works too. If it is only reached through the proxy, and needs its certificate:

```
BACKEND_HTTPS_PROXY=http://proxy.example.com:8080
ROOT_CA_FILE=./certs/root-ca.crt
AI_BASE_URL=https://router.example.com/api/v3
AI_MODEL=name-of-the-model
AI_API_KEY=the token
AI_MAX_TOKENS=16000
```

- The viewer runs in a container, so it does not see the certificates of Windows. It needs the file.
- Models that think before they answer need more than 4,000 tokens, because the thinking counts too.
- All users share the token on the server. Ask for one that belongs to the service: a personal one is charged to that person, and ends with it.
- A router can pass the names of the signals on to an outside provider. Check that this is allowed, and use **Look only in** for what must stay inside.

**To check it**, run this on the server. It asks two questions with made-up signals, a short one and one of full length:

```bash
docker compose exec backend python -m app.check_ai
```

**To measure how good its answers are**, for example before you change the model, let it answer 31 questions about the
[sample recordings](#try-it-without-real-data) as [the assistant](#the-assistant):

```bash
docker compose exec backend python -m app.benchmark_ai
```

It prints **RIGHT**, **WRONG** or **FAILED** for each question, with its seconds, steps and tokens, then how many are right. For a wrong answer it also shows what was wanted, the answer, the causes and the steps.

There are four kinds of questions, and each has its own result at the end:

| Kind | Example | Right when |
|---|---|---|
| `find` (12) | When does the ACC status change from standby to active? | The answer has the right numbers and names |
| `why` (13) | At 66.5 s, the speed of the front left wheel falls for a moment. Is its sensor broken, or is there another cause? | The **first** cause of the report is the right one |
| `made` (`--made N`) | At 56.8 s, the ACC and the FCW report a fault. What is the cause? | The first cause is the part whose fault was made |
| `code` (6) | From 60 to 66 s, FCW_Status is Fault, but the camera works. Is the software right? | The first cause is the right one, and names a line of the right file |

The questions of the kind `why` only tell what somebody has noticed. The AI has to find the cause in other signals. Often there is a wrong one that looks
right, such as another fault some seconds before, or there is no fault at all. For one question the recording does not show the cause:
there the answer is wrong when the AI gives one a high likelihood. Two questions belong together: in one the wheel really locks, and in the other its sensor is broken.
An AI that always gives the same answer has only one of them right.

The questions of the kind `made` are about sample recordings that the script gives a fault, with a cause that is known for sure. The fault happens 3 times, and next to the one of the question, another part has a problem too, a moment before. So an AI that only looks
at this moment names the wrong one. For these questions, the script also counts in how many a step with the signal of the cause is named, because a right cause can be a guess.

The questions of the kind `code` are about the invented software in `docs/example/software`, which the AI gets whatever `AI_SOURCE_CODE` says. One is about a fault in it, and in another one it works as it was meant. In
two of them, three scenarios set the same state, and only the line of the right one counts.

| Option | What it does |
|---|---|
| `--model NAME` | Another model at the same address, to compare it with `AI_MODEL` |
| `--repeat 3` | Asks everything 3 times. The answers differ a little each time, so one or two right answers more or less say nothing |
| `--only acc-active hood` | Only these questions. `--list` shows all of them, and asks nothing |
| `--kind why` | Only the questions of this kind: `find`, `why`, `code` or `made` |
| `--made 30` | Also 30 questions about recordings with a made fault, at most 60. They are the same each time |
| `--hard 30` | Also 30 questions about recordings whose fault is harder to find, at most 60: the cause begins only 0 to 50 ms earlier, its message comes late, it happens only once, it is not in the recording at all, or it is not the one that everybody thinks of. When it is not in the recording, an answer that gives a cause a high likelihood is wrong |
| `--save before.json` | Keeps the results in a file |
| `--compare before.json` | Compares each question with the same one of another run, and says whether the difference can be luck |
| `--asks` | The AI can ask back. This also adds 4 questions that are not clear on purpose, such as "Why did it not work?". The script knows what the person means, and answers for them. To the 31 clear questions it says that it does not know more. At the end, it says how often the AI has asked back when it should, and how often when it was not needed |
| `--without-first-look` | The server does not look at the obvious places before the AI |
| `--without-corrections` | The first answer of the AI counts |
| `--without-code` | Does not give the source code to the AI. This shows how much it helps |
| `--without-skills` | Does not give the [skills](#skills) that come with Meadas to the AI. This shows how much they help |
| `--at-once 1` | One question after the other, for an endpoint that is slow or refuses many requests. Usually 4, at most 8 |

- The script looks for words and numbers, and no other AI judges the answers. A cause in unusual words can count as wrong, and whether the reasons for a right one are good is not checked. So read some of the answers too.
- Meadas was improved with some of these questions, so good results here do not mean that it is as good with your recordings. **Standard questions** in the [knowledge](#knowledge) show that.
- To compare two models or settings, run it twice with `--made 60 --save` and `--compare`. For example, does the correcting of answers help with your model? Inside the container, `/tmp` is a place for the file:

  ```bash
  docker compose exec backend python -m app.benchmark_ai --made 60 --without-corrections --save /tmp/before.json
  docker compose exec backend python -m app.benchmark_ai --made 60 --compare /tmp/before.json
  ```

- Below **Right**, the script says between which shares the real one is with 95%. With 31 questions, this is a wide range: 25 right ones mean between 64% and 91%.
- Each question is up to 20 requests to the AI, or 24 with source code, which cost tokens. They are not in the **AI usage** of the [administration](#administration).
- Only invented recordings are sent. The script has a database and files of its own, deletes them at the end, and does not touch the data of the server.
- For your own recordings and knowledge, use **Standard questions** in the [knowledge](#knowledge).

#### Measure the evidence without an AI

The AI can only find what the steps show. How often they show the cause can be measured without an AI, for free and in some minutes:

```bash
docker compose exec backend python -m app.benchmark_causes
```

It makes recordings with known faults, 6 of each of the 6 kinds, and says for each kind how often **What goes with it** has the true cause as one of the first 3 of its list, whether **Test a cause** says that it fits and that another part does not,
and how often **Check a sensor** finds a broken wheel sensor, or says something wrong. Each recording takes about 7 s of one processor.

| Option | What it does |
|---|---|
| `--each 12` | Recordings of each kind, at most 60 |
| `--kind once late` | Only these kinds: `usual`, `fast`, `late`, `once`, `hidden` or `innocent` |
| `--seed 5` | Other recordings. Use a new number after a change, so that it is not measured with those that it was made with |
| `--least 0.8` | Fails when the cause is shown less often than this. GitHub does this for each change |
| `--show` | Also what the AI would read about each recording |

With 72 recordings that no rule was made with (`--each 12 --seed 11`):

| Kind | The cause is one of the first 3 of its list | The first one |
|---|---|---|
| `usual`: it begins 0.2 to 0.5 s before the problem, three times | 12 of 12 | 12 |
| `fast`: only up to 50 ms before | 11 of 12 | 4 |
| `late`: its message comes after the problem | 12 of 12 | 2 |
| `once`: it happens only once | 10 of 12 | 8 |
| `innocent`: the one that everybody thinks of is not the cause | 11 of 12 | 11 |
| `hidden`: the recording does not show it | – | – |

In the 4 others, the cause is a broken wheel sensor, and **Check a sensor** finds it. It found all 42 of them, and said nothing in the 30 recordings without one. **Test a cause** said of 59 of 60 true causes that they fit, and of none of the innocent ones.
All of these faults are made by the same script, so real ones can be harder. And a list that begins with the right cause does not prove that the AI chooses it: only `benchmark_ai` shows this.

#### Measure the search with your own questions

```bash
docker compose exec backend python -m app.benchmark_search
```

It takes the questions whose cause people have confirmed with a case that was there before, and counts how often the search finds this case. It asks no AI, changes nothing and prints no texts. From 200 questions about 50 cases on, it also tries whether an order that is learned from them is better, on cases that it has not learned from. It also counts whether the cases that [fit better](#knowledge) to the recording should come first. That needs 200 such questions whose recording is still there. It never uses this order: with the 148 invented questions, the gain was so small that it can be chance. It also says when there would be enough questions to think about training a model: 2,000, with 10 % of the right cases not found.

Members have **Ask the AI** in three places. It only suggests, and you decide. While it works, a moving bar and the seconds show that it still
goes on. Where the system is set to show no animations, the bar only fades:

- **Search in other recordings**, when it asks which signals are the same. The suggestions are marked with `AI` and say why. None is chosen
  by itself: choose it if it is right, then click **Use and continue**. After that it is remembered.
- **Signal list:** describe what you look for in your own words, in any language that the model knows, such as `how hard the driver brakes`, then click
  **Ask the AI**. It shows up to 5 signals of this recording and what they measure. **+** adds one to the graph. The search by name works as before,
  and the AI is only asked when you click. It finds signals, not events: for "when did the driver brake", use **Events**. In the fields under
  **Vehicle → Signals** it works too: type a description, then choose **Ask the AI for …** at the end of the list.
- **Vehicle → Signals**, for the car and for what is around it. Only inputs without a signal are filled, and a list says what was
  added. Check it, then click **Keep these signals**. The AI does not set what the numbers mean, for example which side is positive.
  Sensors with a name are left to you too, because no name says where they are on the car.

The AI can be wrong and still give a good reason, small models more often than large ones. It can only choose signals that are in the
recording, and signals whose unit does not fit are left out. A description has no unit, so there you check this yourself: if the recording
does not have what you describe, a small model may still show something similar. A question waits up to `AI_TIMEOUT` for its answer, 90 s if not set, so the model should run on a GPU.

**Look only in** limits which signals the AI gets, by their message or channel. Write names with commas between them, with the same
wildcards as in the signal list: `ESP*, CAN 1` only sends these, and `-Diag*` leaves these out. The viewer keeps it for you, for all
recordings and on every PC. It is only for what the AI is shown: the signals that you search for are always sent, because they are the question.

For [the assistant](#the-assistant) there are other rules. For these suggestions:

**What is sent:** the description that you type, fitting [learned signals](#learned-signals), and names, messages, units, comments and the texts of states of the signals, and their channels
if there are several.
**What is not sent:** samples, names of files and users. Signals that only differ in a number, such as those of 40 objects, are sent as
one line. If the list is still too long, the viewer compares all signals and the AI only gets those that fit best. The viewer says how many. It
looks for typical parts of names, such as `yaw`, `gier` and `psi`, in the names, messages and comments. For an input of the vehicle view it knows
them, for other signals it asks the AI first. It also looks for whole words, in English or German, in the name, message, comment (the description in a DBC, ARXML or measurement file) and
texts of the states, also when only all of them together say it: `xK_7` with the comment “Wheel speed front left”, or with the states “Low beam off” and
“Low beam on”. Of a long comment or a long list of states, the AI gets the part that fits. Signals with a cryptic name and nothing else that says
what they are cannot be found this way. Every wanted signal gets the same share of the list, and signals whose unit does not
fit are left out. This also works with a million signals: in a test, the viewer needed up to 17 s for 276,000 signals and 40 s for a million.

**From an MF4 or MDF file** the viewer takes, for each signal: its name (`cn_tx_name`), its other name if it has one (`<display>`), its unit (`cn_md_unit`,
or that of the conversion), its description (`cn_md_comment`, only the text in `<TX>` if it is XML), and the texts of its states (from the conversion).
The message is the name of the channel group (`cg_tx_acq_name`, or the first line of its comment), and the channel is the name of its source (`cg_si_acq_source`).
Tables with more than 100 states are only read when the signal is opened. When a text stands for a range, such as 4 to 255, all whole numbers in it get this
text, up to 256, but until the signal is opened only the first one of a long range. For numbers with decimals or a unit, such as a speed with
254 = Error, the ranges are written into the description, so that the signal stays a curve. The source of a single signal (`cn_si_source`), such as its
control unit, is shown when you point at it in the signal list. It counts for the search in comments and for **Look only in** too, but not for saved searches and
learned signals, where only the message and the channel are known.

**What it costs:** with the 40,000 characters, a question has at most about 15,000 tokens, however many signals the recording has.
A search is one question for each recording or description, or two if the AI has to say how the names could look. **Ask the AI** in the vehicle view is two.
Administrators see the tokens per day, person and use under [Administration](#administration). The log of the server has those of each question,
without the person: `docker compose logs backend | grep "AI question"`.

### Learned signals

What people confirm in a workspace helps the others there, with or without an AI. For example: one person chooses `KBI_angez` as the speed and
clicks **Keep these signals**. When somebody else opens a recording of that workspace with this signal, it is suggested as the speed at once.

| When | What happens |
|---|---|
| The recording has a signal that was confirmed | **Vehicle → Signals** suggests it, says how many people have confirmed it, and also takes over what its numbers mean, such as which side is positive. A search in other recordings puts it first, marked with `confirmed before` |
| It has none of them, such as a new car | **Ask the AI** gets fitting ones as examples, so it can read the names of your team better. This is up to 4 for each input, about 1,300 tokens in all at most |
| Somebody replaced or removed a suggestion, then clicked **Keep these signals** | It is not suggested for this input again, not by the AI either |
| People do not agree | It is not suggested. What more people say counts |

An example fits if a signal of the recording has a similar name or message and such a unit. When less than 3 inputs have one, the AI gets
none: names of another maker lead it to wrong signals. So a memory with cars of several makers does no harm, but it helps most
for cars whose names are alike.

It stays a suggestion: nobody's own choice is changed, and only what somebody keeps or answers is learned. Numbers of objects are learned once
for all: after three objects, `Z{n}_lx` stands for the distance of every object. The signals of [sensors with a name](#several-sensors) are not
learned, because the names are your own.

**What is stored** in the database of the viewer: the names, messages, units and channels of the signals, what they are, what their numbers and
states mean, and who said so and when. No samples and no names of files. The list only shows how many people said something, not who.
It stays when recordings are deleted, and is deleted with the workspace. The AI gets the names, messages and units, never people,
and nothing that **Look only in** leaves out.

**Who can do what:** everybody in the workspace gets the suggestions and sees the list. Only people who can edit the workspace teach it and
delete from it. Someone who can only open one recording, because it is shared with everyone, does not see it. Workspaces never share it.

**To see, correct or move it**, click **Learned signals** under **Share** of the workspace, or in **Vehicle → Signals**. You can search it, take
back what you said, or delete a signal for everyone. **Save as CSV** writes a file for Excel, and **Load CSV** adds one, for example
from another workspace or a list that you already have. It needs the columns `meaning` and `signal`:

```
meaning,signal,message,unit,answer
speed,KBI_angez,FZ_01,km/h,right
yaw_rate,LRW_Geschw,LW_1,deg/s,wrong
object.{n}.distance_x,Z{n}_lx,Ziel_{n},m,right
```

Under [Administration](#administration), **AI usage** also shows how many suggestions in the vehicle view were kept or changed, by the learned signals, by the
names and by the AI. This tells you if the suggestions are good.

### The assistant

**AI Assistant** in the lower panel, or `Shift` `K`, answers a question about the open recording, such as "Why does the front left wheel lock?". It needs the
[AI endpoint](#ai-suggestions), and only members can ask. The AI does not get the recording. It chooses one step after the other, the server carries it out
on the original samples, and the AI gets the result. After 12 steps at most, or 16 with [source code](#source-code), or when it knows enough, it writes the answer.
How it is built, and why, is in [the design](docs/design/ai-assistant.md).

| Step | What it does |
|---|---|
| **What changed**, **Trouble codes**, **Bus health** | At the beginning of a conversation, the server does these by itself: what has changed at the time that the question names, or in a part of up to 30 s that the person looks at, and the other two if the recording has frames. They do not count as one of the 12. One that finds nothing to look at, or takes more than a minute, is left out. `AI_FIRST_LOOK=false` switches this off |
| **Read the ticket** | Only for a question about a [Jira ticket](#jira-tickets): its text. Each ticket is a step at the beginning, and does not count as one of the 12 |
| **Search the requirements** | Only when the knowledge has [requirements](#requirements) with the tags under **Knowledge for**: those that fit the question. The server does it by itself before the first step of the AI, and it does not count as one of the 12 |
| **Use a skill** | The whole text of one [skill](#skills), which says how to work on this kind of question. It does not count as one of the steps. Up to 3 for a question, or only the one that a person has chosen |
| **Search the knowledge** | Up to 6 workspace passages and 3 published organization passages matching **Knowledge for**, those of the [domain](#knowledge) of the problem first, and up to 5 fitting [automatic checks](#automatic-checks) with their conditions |
| **Read a solved case** | One case of the knowledge with all its texts, the steps that have proved it, which of its signals this recording has too, so that the same can be checked here, and [how well it fits](#knowledge) to the recording. Of a case of another team only what is published, found by its ID, and the access is checked again at each reading |
| **Check a requirement** | One [requirement](#requirements) of the knowledge, on the whole recording or a part of it: whether something is always true when its situation is there. Needs no source code |
| **Ask back** | Asks the person who has asked: what the question means, or what no signal shows. See **Asking back** below. It does not count as one of the 12 |
| **Find signals** | Up to 30 signals by their names, messages and comments, also with [learned signals](#learned-signals) |
| **Statistics** | Minimum and maximum with their times, mean and deviation, or the share of each state, of up to 10 signals. For a part of up to 30 s, also [how the value goes](#the-assistant) |
| **Changes of states** | When each state began, up to 30 for each of up to 10 signals. Only of signals with states |
| **What changed** | A moment compared with the same length of time before it, at least 1 s: up to 15 new states, 15 values that have moved in an unusual way, with how they go if they rise and fall, and 6 numbered signals, such as objects of a radar |
| **What goes with it** | While up to 5 conditions are true, or in a part of the time: the up to 15 signals that are most different from the rest of the recording, with the values. In lists of their own: what clearly begins before it and can be the cause, what begins at the same time, the rest, and numbered signals such as objects of a radar |
| **Check a sensor** | The speeds of the wheels and of the car, the accelerations, the yaw rate and the steering: whether they fit to each other, and whether a real wheel can change its speed so fast. Finds these signals by itself, as the vehicle view does. The server does it before the first step of the AI, and only shows it when something cannot be right |
| **Test a cause** | A formula for a cause, such as `Radar_Fail == 1`, and up to 5 conditions for its effect: at how many of the effects the cause was there when they began, during which part of their time, which of both began first, and how often it was there without the effect. It also says when something that fits as well begins earlier. The first 5 effects without it are listed |
| **Search events** | Up to 5 conditions. The times of the first 20 events, with the values of other signals during the first 10, and how they go around the first 4 |
| **Search other recordings** | The same conditions in up to 10 other recordings of the workspace that have these signals, [those like this one](#the-assistant) first |
| **Usual values** | The range or the states of up to 10 signals, compared with up to 10 other recordings of the workspace that have them in the same unit, also those like this one first |
| **Frequencies** | The strongest frequencies of up to 4 signals, also in a part of the time, and up to which frequency the samples can show one. The same as **Spectrum** |
| **Compare the files** | Only with [several files in the window](#bus-log-and-measurement-file-together): whether two signals of different files say the same, or all signals with the same name in A and another file, up to 20. For each pair: how much later one is (up to 1 s), the largest and the mean difference, and the first 5 times when they differ |
| **Bus health**, **Trouble codes** | What the panels with these names find, without the raw bytes. Only of the open recording |

- **Find signals** ranks names first that the words explain well, and words that only few signals have count more. A comment with several of the words counts as much as
  a name, so `xK_x7` with the comment "Wheel speed front left" is found too. Names and such comments take turns, so neither fills all 30 places. The AI only gets these, however many signals the recording has.
  With a million signals, a search took 7 to 22 s in a test, and below 1 s with **Look only in** for a few messages.
  Signals that only differ in a number are listed once, but `Cam_Obj2_Class` or "class of object 2" finds this one.
- **Formulas:** in **Statistics**, **Changes of states** and the conditions, a formula can stand for a signal, such as `WheelSpeedFL - VehicleSpeed`, and a condition can compare two signals. They are
  calculated for this step only, with the functions of [computed signals](#computed-signals-displays-and-export), from at most 10 million samples. The pattern of a case and the proposed event searches cannot have them.
- **Compare the files** takes names as the same without upper and lower case, `_`, the path and endings such as `_f32`: `AEB_DecelRequest` is `Aeb_DecelRequest_f32`. Units are converted, and states are compared by their texts.
  A difference counts if it is more than 2% of the range of the signal and more than one step of its values, and lasts at least 50 ms and two samples. When most pairs are apart by the same time of 0.1 s or more, the result says that the files are not aligned.
- **How a value goes** is told in words, such as "from 29.7: rises to 52 at 66.31 s, falls to 39.8 at 66.51 s". A range alone does not say that a pressure falls at the moment when a wheel locks. It has the points where the value turns, 8 at most,
  only of a time up to 30 s, and an event is looked at from 0.3 to 1 s before until as long after it. Moves of less than 15% of the range in this time are left out, or of less than 35% if there are too many of them. A value that swings, or is only noise, has no such text.
- **Search the knowledge** is possible once when the knowledge is still empty, and then the AI goes on with the signals.
- **What changed** compares all signals, or the up to 300 that fit to some words if the assistant may see more than 2,000. It says how a signal differs from what it does in the 5 minutes before and after, so
  a value that always moves like this is left out. It took 2 to 9 s for 1,500 signals in a test, most of it for reading signals for the first time.
- **What goes with it** compares the same signals as **What changed**. For each signal it looks for the state, or the range of values with one or two limits, that is true most of the time during the events and rarely else. Both shares have to differ by at least 50 percentage points.
  A signal that drifts can differ by chance, so the same events are also put at up to 40 other places of the recording: a signal that is as different at more than 10% of them is left out. Events that are less than 0.2 s apart count as one. What is true for more than 90% of the recording has no rest to compare with.
  **Begins before** means: at 90% of the events or more, it begins earlier by more than 100 ms and by more than one cycle of the message of the event. What is closer is **at the same time**, because the bus sends one after the other. The first list begins with what is there most seldom without the events.
  Weaker signals, and with fewer than 3 events those that only fit with two limits, are at the end, because at so few moments many signals are different by chance.
  It took 0.3 to 1.4 s for 300 signals with 60,000 samples each in a test, and found all 4 signals that were made to fit. 2 to 3 of the 300 others were left by chance, so the result says that it is no proof.
- **Test a cause** says **Fits** when the cause was there at the beginning of each effect, and for at least 90% of its time. A cause can begin up to 0.3 s after its effect, because the bus sends both one after the other, and can end up to 1 s before it, because what comes later also ends later.
  It **Fits only partly** when it was missing at some of the effects. This can also mean that the conditions for the effect find two different problems, so the test can be limited to a part of the time. It **Does not fit** when it was there at less than 20% of the effects. What is there for more than 90% of the recording **Not conclusive**. Two effects of the same cause also fit to each other, so it is no proof.
- **Check a sensor** compares each sensor with those that measure the same movement: a wheel with the other wheels, the speed of the car with the wheels, the acceleration ahead with the change of the speed, and the yaw rate, the acceleration to the side and the steering with each other.
  When three of them are there, the one that stands alone is named. With two, nobody can know which one is wrong, and the result says so. A sensor that is turned round or has a wrong factor the whole time is named too.
  A wheel is **impossible** when its speed changes with more than 50 g, or falls with more than 10 g while the brake is known to be released: no brake and no road can do this. A slower change can be real, such as a wheel that locks or spins, and the result says so.
  In 72 made recordings it was wrong in none, see [below](#measure-the-evidence-without-an-ai). These faults are all of one kind, a wheel whose speed falls to 0 at once. Nothing is said while the car stands still or drives below about 15 km/h.
- **Other recordings like this one:** what is normal for one vehicle can be a fault of another one. So recordings of the same folder come first, then those of folders that have all of its tags, then those that share the most tags, and of each the newest.
  When at least 3 recordings of the same folder, or with all of its tags, have a signal, **Usual values** compares only with these. The result says which others can be of other vehicles. A recording outside of all folders is compared with the newest ones.
- **Trouble codes** say their status in words: whether the fault is there now, or was only stored earlier. The time when a tester has read a code is not the time of the fault, and the AI is told so.
- **Asking back:** **Clarifying questions** in a new question says when the AI may do it, and is remembered for each user.

  | Choice | What the AI can do |
  |---|---|
  | **When needed** (usual) | Once in a question, up to 3 questions at the same time |
  | **Always ask first** | One question at a time, up to 6. The first turn of the AI can only be a question. After 4 steps of its own, it cannot ask any more. The next question of the conversation is **When needed** again |
  | **Never ask** | Nothing. The rules do not even tell it that this is possible |

  The server first looks at the obvious places, so the AI knows them when it asks. Each question has a reason and up to 5 answers to click, and people can write up to 1,000 letters. Meanwhile, the question has the state **Waits for an answer**, and nobody works on it.
  After 10 minutes, it goes on without an answer. With a personal token, the 10 minutes count while the recording is open in a tab, because nothing can go on without the browser. Only who has asked can answer.
  An answer is never evidence for a cause, but it can name the time at which **What changed** looks. What was not answered is listed in the answer under **Assumptions**, also when the AI forgets it. **Stop** works too, and **Continue** then asks the same again.
  What a person writes under **Open points** or **Assumptions** becomes the next question of the conversation. The tests with standard questions never ask back.
- **Notes:** with each step, the AI writes down what speaks for and against each cause, and gets these notes back with the next one. They are only for the AI, and are kept with the question.
- **The answer** has possible causes with how likely they are, fixes, further tests, what it has assumed, what is still open, and up to 5 things to do with one click: show signals, search
  events, add a bookmark, or create a computed signal. Each cause names its steps (`E1`, `E2`), and each step shows its result and its sources.
- **This was not it** below a cause, with a reason, rules it out. The AI gets the 20 newest of these causes with the next questions about the same recording, but not
  about others, where the same cause can be right. After a question with **Look only in**, only what was ruled out under the same limit is told. Who can edit the workspace can rule out.
- **An answer that takes too long**, or cannot be read, is asked for a second time, and the AI is told which field was wrong. Only when this fails too, the question ends with a message, and **Continue** goes on with it. The log of the server has a line for each of them, such as `The answer of the AI cannot be read (conditions.0: Input should be …; finish_reason: 'stop')`. It says where the mistake is, and never what the AI wrote. A few of these lines are normal for a small model, above all when the endpoint does not enforce the schema (`response_format`). They cost one more question each.
- **What the server checks:** only steps, signals, formulas and times that exist are taken from the answer. A cause whose test does not fit is at most **Less likely**, and one that fits only partly at most **Possible**.
  Numbers and names with an underscore have to be in one of the steps. They may be rounded, in another common unit, or the difference of two numbers of the same line. Whole numbers up to 12 are not checked, because they mostly count something. With made-up numbers next to real steps,
  the check found 98% of times such as 47.31 s, 87% of those such as 47.3 s, and 59% of whole numbers, and reported none of the real ones. It cannot check whether a conclusion is right, and small models are wrong more often.
- **Correcting an answer:** when the first cause does not fit, was not tested, begins after its effect or later than something else that fits, or names no step, or a number is in no step, the AI gets its answer back with what is wrong. It can take up to 3 more steps then, once, and writes the answer again.
  This happens up to `AI_CORRECTIONS` times, 2 if not set, and ends earlier when an answer is not better than the one before. The best answer counts, not the last one. If the AI cannot be reached then, the answer that is already there counts. Numbers that are still in no step are named below the answer.
- **Nothing is changed by itself.** A bookmark, signal or case is only made when somebody clicks.
- **It has no internet.** It only knows the recording, the workspace, and what the model has learned in its training.
- **Report** opens the answer as one page, to read, **Print** or save with **Save report**: what people have confirmed, the causes, curves, fixes and all steps. The file is HTML with its pictures inside,
  without scripts and without anything from other servers. Its only link to a server is the one that opens the recording in Meadas. The curves are up to 4 pictures with up to 8 signals each: first the signals that the AI wants to show,
  then the events that a cause relies on, if they are not visible yet. They are read when the report is opened, for at most 60 s, and the AI does not get them. If they cannot be read, the report says why.
- **With the team token or the Meadas token, it works without the browser:** the server does the steps, so people can close the recording or the browser. Two containers of their own (`assistant`) share the questions, and each works on `AI_BACKGROUND` of them at once, 4 if not set, with the steps in turn. More questions wait, and so do all of them while no container runs. After a restart, they go on within seconds, or within 5 minutes when the container was not stopped as planned. A question during which the server has stopped 3 times ends with a message.
  The access is checked before each step: when the person who asked cannot open the recording any more, is no member any more, or the recording is deleted, it ends and nothing more is sent.
- **With a personal token, the browser asks for each step**, because the server alone cannot open the token. So the assistant works while the recording is open in a tab, and else waits as **Paused** until the person who asked opens it. The token that was chosen when the question was asked, or at **Continue**, counts. The same holds for all questions with `AI_BACKGROUND=0`, for questions from before this version, and for the test of the standard questions.
- **The list of files** says next to a recording who has asked and at which step the assistant is, or that it waits for an answer, for everybody who can open the workspace. Administrators see it in each workspace that they open.
- Everybody in the workspace can read the questions. Only who asked can stop and continue. Who asked, and who can edit the workspace, can delete a question, or a whole conversation. Of a conversation, others then only delete their own questions if they cannot edit the workspace.
- **Conversations:** a question can go on with another one. Each is an answer of its own, with its causes, report and case, and knows its conversation by the ID of the first question, also when that one was deleted. The AI gets the earlier questions and answers, and the results of their steps, each up to a fifth of `AI_LIST_CHARS`
  and the newest in full. The short names of the signals and the numbers of the steps go on, so an answer can rely on `E4` of the answer before. Such a step is kept with the new answer too. The settings (knowledge, source code, **Look only in**) are those of the conversation, because the AI is told again what was found with them.
  Source code that was deleted, or that the person who asks may not see, is left out. There is one question at a time, and each counts for the 100 of a recording.
- A recording has up to 100 questions. When it is deleted for good, the answers go into the [archive](#knowledge) of the workspace as text.
- **Not confirmed:** an answer with causes waits until somebody says what it was, rules out all causes, or clicks **No case needed**. Until then the list of files says so for people who can edit,
  and the overview of the knowledge lists it. The case and the answer are linked. When the case is deleted, the answer waits again.
- The list of questions can be made wider with the line next to it, up to 70% of the panel. It shows three lines of a question, and all of it under the mouse. The width is
  kept until the page is loaded again.

**What is sent:** the question, what the person answers when the AI asks back, the format, length and number of signals of the recording and of the other files in the window with their offsets, the time that is visible, signals in the graph with names, messages, units, comments and states, the texts
of the first 20 bookmarks, causes that were ruled out with their reasons, the names of automatic checks with a hit, up to 5 solved cases whose pattern is in the recording (title, pattern and all its texts), the title and **When to use it** of each skill that can be used, with the tags and the domain of an own one, the whole text of those that are used, and the results in the table above. So, unlike the suggestions, it also sends single computed values, such as a maximum, and the times when states change.
**What is not sent:** curves, except for the few points of **how a value goes** above, and other lists of samples, frames, names of files (other recordings are called `R1`, `R2`), of folders and of users. But the text of a bookmark, a document or
a comment in the DBC file can have names in it. **Look only in** also holds for all steps: signals that it leaves out are not found, and findings about them are not told or counted.
The AI is told how many signals are hidden, but not the text of the field, so that it does not take them for missing. A question is refused when no message and no channel of the recording fits.
The answer and its report show the text of the field.

**What it costs:** usually 5 to 13 questions to the AI, up to 5 more when it corrects its answer, and one more for each skill that it chooses itself, each with up to `AI_LIST_CHARS` characters of results. Old results are shortened when all together are longer. The
[administration](#administration) lists it as **AI Assistant**. The model needs to follow a JSON schema and should be a larger one: small ones choose poor steps.

### Jira tickets

A question to [the assistant](#the-assistant) can begin with up to 3 tickets of Jira. The assistant gets their description, history and comments, looks for the problem in the recording, and checks what people have written there. It needs the
[AI endpoint](#ai-suggestions) and `JIRA_URL` in `.env`:

| Jira | `JIRA_URL` | What people enter |
|---|---|---|
| Jira Cloud | `["example.atlassian.net"]` | The e-mail address of their Atlassian account, and an API token with the scope `read:jira-work`, or until the sign-out also one without scopes |
| Jira Data Center 8.14 or newer | `["jira.example.com"]`, or with a path such as `["example.com/jira"]` | A personal access token |

- **Each person enters an own token.** So Jira decides which tickets somebody can read. There is no token of the server, because with it everybody could read all tickets that it can read. Meadas only sends requests that read.
- **The token** is one of the [tokens of people](#tokens-of-people). It is only used when somebody reads a ticket, looks for its issues or asks a question. The steps do not need it, so a question about a ticket goes on without the browser like others.
- **The address** is written like those in `GITHUB_HOSTS`, and Meadas adds `https://`. A full address with `https://`, and one without brackets, work too. Only a Jira on the same computer can be `http://`, which has to be written.
- **Several Jira:** `JIRA_URL=["example.atlassian.net", "jira.example.com"]`. The link of a ticket says which one is asked. A key alone is enough for somebody with a token for only one of them. Two tickets with the same key cannot be in one question.
- **Several Jira on one server:** write each with its path, such as `JIRA_URL=["example.com/server01", "example.com/server02"]`. Each needs an own token, and **My tokens** and the messages show the path too. A link has to begin with one of these addresses. With only one Jira on a server, a link without its path works too.
- **Only these Jira:** of a link, only the server and the key are used. A link to another server is refused.
- **What is read:** the project with its category and its description (at most 800 characters, and once for several tickets of a project), type, status, priority, resolution, dates, components, labels, versions, environment, description, own fields with texts, numbers, dates or choices, other tickets that are linked (only key, status and title), the kinds and number of the attachments,
  the history, and the comments. Of more than 200 comments, or changes in Jira Cloud, only the first 100 and the last 100 are looked at.
- **Several issues in a ticket:** **Find the issues** asks the AI for a list of at most 10, each with at most 140 characters and in English. A person ticks some of them, and Meadas writes them into the question. The AI gets the same text as **Content sent to the AI** shows, and nothing about the recording. It is one request, or two if the first answer cannot be read, and its tokens count like those of the assistant. The list is not saved. The AI can miss an issue, or call one solved that is not.
  Without the list, the AI is told to collect the issues in its notes first. In both cases it is told to check one after the other, and to say for each whether the recording shows it. All issues of a question share its steps.
- **Several tickets:** Meadas offers those that Jira links with the chosen ones, and those of the same projects that are named in the texts, but only reads them when somebody adds them. In the question, each is a step of its own, and the AI is told to compare them and to say for each whether the recording shows its problem.
- **How the text is made clear:** with fixed rules, without an AI. So nothing is written anew, no AI gets more than what **Content sent to the AI** shows, and the same tickets always give the same text:
  - Marks for colors, headings, panels and links are taken out. Pictures and attached files in a text are only “(picture)” and “(attached file)”, because their names can say who a customer is.
  - Of a log or code in `{noformat}` or `{code}` with more than 30 lines, the first 8 and the last 6 stay, and up to 12 between them with a word such as error, fault, warning, timeout or invalid, also in German, Chinese, Japanese and Korean. The text says how many are left out.
  - Of comments with the same words, only the newest stays. For a program in Jira Cloud, such as a build server, other numbers do not count as other words. A quote of a text in the same ticket is cut to 160 characters.
- **How much:** all tickets of a question together have at most a quarter of `AI_LIST_CHARS`, 10,000 characters if not set. Each can have the same part, and what a short one does not need is for the others. Of the text of a ticket, the description can have two fifths, and the history a sixth. The comments get the rest, the newest first, and the text says how many are left out. The AI gets it with each step, so a question costs up to about 50,000 tokens more, also with several tickets.
- **What is left out:** comments that are limited to a role or group, internal comments of a service desk, attachments and their names, work logs, own fields with people, and changes of the assignee, the rank and the like.
- **Names of people** in the fields for them, in mentions, and full names of these people in the texts are replaced by Reporter, Assignee, Person 1 and so on, and e-mail addresses are taken out. This also works for Chinese, Japanese and Korean names, which have no spaces around them, and for both spellings of a name such as 王小明 (Wang Xiaoming). Meadas does not find other names in a text, such as that of a customer, a nickname, or a family name alone. Only a Japanese one is found, as in 田中さん, when Jira has a space in the name. **Content sent to the AI** shows the text before the question is asked.
- **Who can read it:** the text of each ticket is a step at the beginning of the answer, **Read the ticket**. So everybody who can open the workspace can read it, also without access to the ticket in Jira. It stays in the archive and in the report. In the workspace **Examples** a question cannot have a ticket.
- **Languages:** a ticket can be in every language that the model knows, and is not translated. The AI is told to search for the English words too, because signals mostly have English names, and to answer in the language of the question. How well this works depends on the model.
  A Chinese or Japanese text costs more tokens than an English one with the same number of characters.
- **It is no evidence.** A cause that only the ticket names is never more than **Less likely**, and the ticket is not copied into a case.
- **On the screen,** the key of a ticket is a badge with a link to Jira: in the question, the answer, its first steps and the archive. In the list of questions it has no link. The color of the status follows its category in Jira, so it also works for the own words of a project. An answer shows the status as it was when the question was asked.
- **Follow-up questions** know the tickets as they were at the first question. They are not read again.
- The server has to reach Jira, if needed through the [proxy](#proxy). For a server inside of your network, add it to `BACKEND_NO_PROXY`.

### Tokens of people

Everybody can save an own token for each Jira in `JIRA_URL` and each server in `GITHUB_HOSTS`, under **My tokens** in the account. The other server then decides what this person can read. There is no token of the server for them.

| Kept | Needs | Encrypted with |
|---|---|---|
| Until the sign-out, only in this browser | Nothing | A key from the cookie of the sign-in, which the server does not keep. Like the [personal token for the AI](#how-personal-tokens-are-protected) |
| For all browsers, until it is deleted | `TOKEN_KEY`, the agreement of its owner, and a token that can only read. For Jira Data Center, its owner confirms that it can write | A key from `TOKEN_KEY`, the user and the server. So a line of the table is worth nothing for another user or another server |

To allow the second way, make a key and put it into `.env`, then run `docker compose up -d`:

```bash
openssl rand -base64 32
```

| In `.env` | |
|---|---|
| `TOKEN_KEY` | The key, at least 32 characters. Empty, if not set: tokens are only kept until the sign-out, and teams cannot have a [token for the AI](#tokens-and-other-ais) |

- **Keep the key away from the backups of the database.** Somebody with both can open the tokens. Somebody who controls the running server can do so too: no program can prevent that. So only tokens that can only read are kept, except for Jira Data Center, which has none.
- **Jira Data Center:** its tokens have all rights of their owners. So with a `TOKEN_KEY`, somebody who controls the server, or has the key and the database, could change tickets in the name of everybody who keeps one. Each person sees a warning, has to tick that the token can also change tickets, and can still choose to keep it only until the sign-out, which is chosen at first.
- **A lost or changed key** opens no old token. People see **Enter it again**. Nothing else is lost. To stop all saved tokens at once, change the key.
- **Agreement:** the window says what is kept, and people tick that they agree and that the token can only read, or for Jira Data Center that it can also change tickets. The number of the text is kept with the token (`TERMS` in `services/access_tokens.py`). Raise it when the text changes, and everybody is asked again.
- **What Meadas checks:**

| Server | Before a token is saved | What it cannot check |
|---|---|---|
| GitHub, GitHub Enterprise | Only fine-grained tokens. With one repository of the person, whether the token can read it, and that it cannot write into it | The other repositories, and other rights such as issues |
| Bitbucket Cloud and Data Center | The same check with one repository | The same |
| Jira Cloud, for all browsers | Only tokens with scopes: one that works at the address of the Jira itself has all rights, and is refused | Which scopes it has. The person confirms it |
| Jira Data Center | A token has all rights of its owner, and there are none that can only read. To keep it for all browsers, the person confirms that it can write | |

- **The check with a repository** asks the server for the first step of a `git push`, and sends nothing after it. If the answer is not clear, the token is refused. The same check runs before each import with a saved token, for the repository itself but not for its submodules. If the token can write there, it is not used.
- **Where they go:** only to their own server, with `https://` (or to a Jira on the same computer), and never to another address by a redirect. Tokens with scopes for Jira Cloud only work at `https://api.atlassian.com`, so the server has to reach it too, if needed through the [proxy](#proxy). They are never sent to the AI or a browser, and never in the log.
- **When they are deleted:** with **Delete**, after 90 days without use, and when the account is disabled. The last two happen in the daily cleanup. When a server is taken out of the settings, its tokens are not used any more, and their owners can delete them.

### Source code

**Source code** above the list of files, or in **AI Assistant**, has the software of the control units of a workspace. With it, the assistant can say whether a problem is in the software, and in which line.
It works as in an editor with an own AI: nothing is sent anywhere when the code is imported, and the AI that the person uses searches it and only gets the parts that it asks for. This is off until an
administrator sets `AI_SOURCE_CODE`. Without it, or without an AI, people can still import, search and read code.

| Step | What it does |
|---|---|
| **Search the code** | Up to 20 functions with these names or words, also a part of a name with `*`, or an ID as `0x501` and `1281`. Functions that write the name come first. Without a hit, names with the same words, such as `Aeb_State_en` for `AebStateEn` |
| **Read the code** | A function by its name or the one around a place such as `Aeb/Aeb.c:27`, with the comment above it, who calls it, and the values of its constants |
| **Check the logic** | Up to 10 conditions of the code at one moment. The AI writes each one as a formula with signals, and the server calculates it on the original samples: true, false, unclear or not known, the values of the signals, and when it was true |
| **Where it is set** | All places that set a variable, up to 200, found by the server and not by the AI. Each one with all conditions to get there, from `if`, `else`, `switch` and an earlier `return`, and with the conditions under which its function is called, two calls up. With a value, such as `ASSIST_ACTIVE`, the ones that set another value are only named |
| **Origin of the value** | The conditions of all these places at the moment when the state changed, up to 60, calculated as in **Check the logic**. Each place can have set it, is ruled out, is not known, or was not checked |
| **Check a rule** | Up to 10 conditions of the code, and what the recording shows when they are true, over the whole recording or a part of it. The conditions are as in the code, as a requirement wants them, or as in an older version, and the answer says which. Lists the 20 longest differences with the values of all signals, and says how many there are, for how long both are the same, and for how long it is not known |
| **Compare the versions** | What has changed since another version of the project: constants with both values, and functions with their old and new lines, as many as fit into a step. With names, only the changes that have them |

- **Check a rule** finds a fault without its time. A condition that was not recorded is not known, but one that is false still decides an "and", as in the code. A signal counts for 1 s after its last frame, or 10 cycles if this is longer. Differences of up to two cycles
  of the slowest signal (0.1 to 1 s), or as long as a debounce time that the AI has found in the code, are left out. It fits to states that are decided anew in each cycle. For a state that is kept, the AI also has to say what ends it.
- **Origin of the value** in the answer has all places, also those that the AI has not checked. A place is ruled out when one of its conditions is never true within one cycle around the moment, or when they are not true together. When more than one is left, the server does not choose.
  What is written through a pointer, with `memcpy` or as a part of a copied structure is not found. Conditions in a macro, and those of another branch of an `#if`, are not known, and the answer says so.
- **What the server checks:** the AI can only check and name lines that it has read. The text of the line comes from the file and not from the AI, so people can compare it with the formula. A cause in the software without such a line is never **Likely**.
  Whether the formula says the same as the line, the server cannot check.
- **Unclear** is a condition that changes within one cycle of its slowest signal (200 ms at most) before or after the moment. The software has calculated with values that are a bit older than those on the bus.
- **Import:** a folder in the browser, in parts of up to 200 files, or a ZIP file of up to 50 MB. A version has up to 50,000 files and 500 MB of text, and a workspace 50 versions. Files over 2 MB, folders such as `.git`, files that are no source code, and
  those whose names say that they have passwords or keys in them are left out. From a folder, they are not even sent to the server. The files of a version do not change after its import. People who can edit the workspace can rename a version, and a project with all its versions: shares and the links of variables to signals stay, answers of the assistant keep the name that they had. It counts for the storage of the owner of the workspace.
- **From GitHub or Bitbucket:** the address of a repository, or the link of a folder, and a branch, tag or commit if it is not the usual branch. Meadas shows its source files as a tree, and people tick the folders
  and files that they need, because a repository often has many projects. Only these are loaded, with `git` on the server. The paths begin at the folder that has all ticked ones in it, also when rules leave out some of them. The commit does
  not change between choosing and loading. Repositories with up to 200,000 source files can be shown.
  - Rules leave out ticked files: **Include only** and **Exclude** take names with `*`, `?` and `**`. Without a `/`, a rule fits to a file or folder anywhere, else from the top of the repository. Upper and lower case are the same. **Exclude** is stronger.
    The browser applies them (`features/code/patterns.ts`) and sends the list of files. They are not saved: the next version needs them again.
  - `GITHUB_HOSTS` in `.env` has the servers that are allowed, `["github.com", "bitbucket.org"]` if not set. For GitHub Enterprise, add its name. `[]` switches it off. All others are refused, so that nobody can reach addresses in the own network with it.
  - **Bitbucket Data Center,** on an own server: add its name, for example `GITHUB_HOSTS=["github.com", "bitbucket.org", "bitbucket.example.com"]`, with the port if the address of its web pages has one other than 443 (`"bitbucket.example.com:8443"`). It needs HTTPS. Meadas takes the address to
    clone (`https://bitbucket.example.com/scm/project/name.git`, also `ssh://git@...:7999/project/name.git`, which it then reads with HTTPS) and the links of the browser (`/projects/PROJECT/repos/name/browse/folder?at=branch`), also when the server has a path before them. Versions before 7.13, and those where an
    administrator has switched partial clones off, send all files of the commit. These have to fit into the 500 MB below. The server is usually in the own network, see `BACKEND_NO_PROXY` below and [`ROOT_CA_FILE`](#proxy) for its certificate.
  - The last 100 addresses and versions that somebody has listed are in a dropdown list of the two fields. The server keeps them with the settings of the user, for this user only. A name or token inside an address is taken out before.
  - A private repository needs a token that can read its contents: for GitHub a fine-grained one with **Contents: Read-only**, for Bitbucket an API token with the scope `read:repository:bitbucket`, or an access token of the repository, and for Bitbucket Data Center an HTTP access token with **Repository read**. When the organization uses single sign-on, a classic token
    of GitHub has to be allowed for it. A token that is entered here is only in the memory for the two requests, never on the disk, in the log or in a command, and it does not follow a redirect to another address.
  - People can also [save a token](#tokens-of-people) for each of these servers. It is used when the field for the token is empty.
  - `git` can load up to 500 MB (compressed) in 9 minutes for one import. When the files have more text than a version can have, the message names the largest folders and types. Each process of the API reads 3 repositories at once. Links and files of Git LFS are not loaded.
  - Submodules are in the tree at their place, also those inside of others, up to 100. Meadas reads the commit that the repository uses, from the address in `.gitmodules`, and loads only the submodules with chosen files. The tree shows the first 8 characters of this commit. The servers in `GITHUB_HOSTS` count for them too.
    A submodule that could not be read is in the tree without files, and the window says why. If a token can help, it has a field for one, because the token of one repository often cannot read those of another owner. It is used like the first token, for the same commit, and not kept.
    Saved tokens are tried last.
    For each submodule, Meadas first tries the token that was entered for it, then those for the same owner, then the others for this server, and then none. A token is never sent to another server than the one that it was entered for. Up to 100 tokens can be entered.
  - The server has to reach github.com or bitbucket.org, if needed through the [proxy](#proxy). For a server inside of your network, add it to `BACKEND_NO_PROXY`.
- **In an answer:** lines of code have the colors of the viewer, and lead to their file. A step keeps its result as the text that the AI has got, and the browser finds the code in it again by the places and numbers of the lines (`features/code/blocks.ts`). So old answers have the colors too.
  In its own texts, the AI can write a place such as `Fcw.c:10`. It becomes a link when a step has found this file, and only one file has this name. Lines of an old version have no link. Colors are only for C and C++.
- **Reading:** the page only has the lines that are in view, so files with thousands of lines are fast. Meadas therefore has its own search in a file (`Ctrl` `F`, a text or `:120` for a line) and its own way to copy, which also takes the lines that are not in view.
  The search does not tell capital letters from small ones. The files are a tree. The letters and the color of a file come from its name (`frontend/src/features/code/fileKinds.ts`). All folders are open at first when a version has up to 40 files. What was open is kept by workspace in the memory of the page, until it is loaded again.
- **Next to the graph:** the button at the top right of the window moves the code to the right of the graph, from 1,100 px on. The choice is the setting `code-beside` of the user. The legend of the graph is then narrower, unless somebody has dragged it. On the page with all files there is no graph, so the code is always in a window.
- **Full screen:** the window with the code, the comparison and the import can fill the whole screen. The button is only there when the browser allows it. A question of the browser, such as before a version is deleted, can end it.
- **Languages:** functions and constants are found in C and C++, also with the macros of AUTOSAR such as `FUNC(void, BRK_CODE)`. This is a scanner and no compiler: it does not know which `#if` was built, and a function that is made by a macro is not found.
  Other texts, such as A2L, XML, Python and Markdown, can be searched and read.
- **Speed:** in a test, the server read 76 MB of C and C++ (5,600 files) in 14 s, and a search in them took 0.4 to 1.7 s. All places of a variable took 0.3 s, and 3 to 6 s for a name that is in very many files, such as `status_`.
  With 500 MB (42,000 files), the import took 100 s after the download, a search 3 to 8 s, and the comparison with a version where 2 % of the files were different 2 s. Such a version needs 800 MB on the disk.
- **Names in the viewer:** a click on a name shows its definition and up to 300 lines that use it. Meadas knows functions, constants, variables, members and types, and that a parameter or a `static` variable is only known in its function or file. It has no headers of the
  compiler and does not know types, so members with the same name in two structures are shown together. In a test with 5,600 files, it found the definition of 9 of 10 names, usually in 0.2 s. Names that are in very many files, such as `get`, took up to 5 s.
- **Which signal a variable is:** first what people have said, then what the code says itself, then a variable that was recorded with its own name. The code says it with `Com_SendSignal` and `Com_ReceiveSignal` of AUTOSAR, whose first parameter has the name of the signal, also with the message
  behind it (`ComConf_ComSignal_FCW_Status_oBrakeAssist`). From there it is followed over one port of the RTE, so `FCW_Status` becomes `Fcw_State_en`. Other software needs the same names, or people who choose the signal once. What fits to several signals is left out.
  What people say is kept by project and name, for all versions, and for one file if the variable is only known there. The steps of the assistant say which of their variables are signals, so it does not have to search for them. The values in the viewer are those of the bus at P1,
  which are a bit younger than those in the control unit.
- **Two versions:** files are compared by their paths, and a file or a function that has moved is found again by its name if there is only one. Comments and spaces do not count. The version before is the next lower number, so 2.10 is after 2.9, also when it was imported later.
  A list has up to 2,000 changes. In a test with 5,600 files, of which 917 were different, it took 1 s. Lines of files with more than 6,000 lines are not compared.
- **Nothing of it is ever built or run**, and names of files are never used as paths. Each version is one SQLite file in `DATA_DIR/code`, which is in the backup.
- **Choosing it:** the question lists the software of the workspace by project, with the time of each import, and that of all others where the person can edit. Choosing one of those shares its project with this workspace, after a question. When the AI may not read code, the line says why, and an administrator has to set `AI_SOURCE_CODE`
- **Several projects in one question:** up to 5, each in one version. `services/code_files.py` opens them together, each in a folder with the name of its project, without a copy. So a search, the callers of a function and the values of constants go over all of them. Which signal a variable is only counts in its own project,
  because two control units can have the same name for something else. A step takes as long as for all of them one after the other: in a test with 125 MB each, **Where it is set** took 1.7 s for one and 5.6 s for three. The steps of a question stay the same. When somebody may not see one of the projects any more, or it is
  deleted, the code of all of them is gone from the answer.
- **In several workspaces:** a project can be shared with up to 50 other workspaces, by who can edit both. All of its versions can be used there, also later ones, without a second copy. Who can edit the other workspace can search, read, compare and ask, but not import, delete, link signals or
  share it again. Both sides can stop it. Then, or while the workspace of the code is among the deleted ones, nobody from the other one sees the code any more, also not in old answers. It counts for the storage of the workspace where it was imported. When the last version of a project is deleted, it is not shared any more.
- **Who can see it:** only who can edit the workspace, or one that it is shared with. The one exception is the invented software in **Examples**, for everybody. Others can read the answers, but instead of the code in the steps they see why it is not there. **Save report**, the archive and the comparison of standard questions have no code. The AI can speak about the code in its own texts, and everybody
  in the workspace can read these.
- **Deleting a version** also deletes its code from all answers, also from those that have compared another version with it. The places and results stay.
- **What is sent to the AI:** the project and version, and with each step the lines that it has found or read, with the names of the files, also of another version that it compares. **Look only in** limits the signals, not the code.
- **To try it:** `docs/example/software` has the invented software of a control unit, which fits to the [sample recordings](#try-it-without-real-data), and the version 2.3 before it. It is already in the workspace **Examples**. Open `country_road.blf` there, choose **Driver assistance 2.4.1** under **Source code** in **AI Assistant**, and ask:
  "The camera works. Why does the FCW report a fault from 60 s on?" or "The FCW warns at 53.7 s, but nothing is ahead. Which place in the software has set it?"

### Knowledge

See the [organization knowledge architecture](docs/design/knowledge-hub.md) for publication, classification, access checks, feedback and retrieval. An entry is only for its workspace until somebody who can edit the workspace shares it. Before people share content, administrators should configure **Knowledge Center** → **Organization policy** and lock sensitive workspace contexts. No new environment settings are needed.

- **Confidential text:** the title, the labels and all passages of a shared entry are searched on the server, by rules and without an AI (`processing/sensitive.py`). E-mail addresses, vehicle identification numbers, passwords, private IP addresses, network paths and marks such as “confidential” in English, German, Vietnamese, Chinese and Japanese need an approval. Private keys and tokens of GitHub, GitLab, Slack, Atlassian and AWS are never shared. Administrators add up to 200 words of their own. Until a text was checked, only an approval publishes it: a request checks up to 300,000 letters itself, and the job that also makes the vectors does the rest, about 20,000 short entries in half a minute.
- After an update from a version without this check, entries that were shared before and have such a text wait for an approval too. Those that an administrator has approved stay shared.

Every workspace has a **Knowledge**: under **Share**, or in **AI Assistant**. It works without an AI.

| Kind | Content |
|---|---|
| **Document** | PDF, Word (`.docx`), Markdown or text (UTF-8), up to 50 MB and 5,000 pages, or [requirements](#requirements) as Excel (`.xlsx`) or CSV. Many at once, or a whole folder |
| **Case** | Symptom, cause, how it was proved, what it was not, fix and lesson learned, with a link to the recording, and the steps and signals that prove it. **This was it** below a cause makes it from an answer of the assistant, with one click. Names of people who ruled out a cause are left out |
| **Rule** | A limit, or anything else that is good to know |
| **Term** | What an abbreviation or a word means |
| **Skill** | How to find the reason for a kind of problem, see [Skills](#skills) |

**Case, rule or skill?** A case says what the cause of one problem was, a rule what is normal or must be true, and a skill how to find a cause. The assistant searches for cases and rules and names them as sources. It works as a skill says, but never takes it as proof. A limit that counts for many problems belongs into a rule, not into each skill.

![A new recording with the pattern of a solved case](docs/manual/pictures/known-problem.webp)

**What is saved, and what the assistant learns from:**

| What | Where | Does the assistant use it for other questions? |
|---|---|---|
| Documents, cases, rules and terms | Table `knowledge`, until somebody deletes them | Yes, except what is **outdated** |
| The steps, signals and places in the source code that prove a case | In the case, column `evidence` | Yes, with **Read a solved case** |
| The code of the fix of a case that was found in tickets | Table `case_fixes`, until the case is deleted | Yes. It helps to find the case, and **Read a solved case** gives the code to the AI, if `AI_SOURCE_CODE` allows it |
| The pattern of a case | In the case | Yes, and each new recording is searched for it |
| Own [skills](#skills) | Table `knowledge` | Yes, as the way to work, but never as evidence. Not drafts and what is **outdated** |
| Conversations: questions, all steps with their results, signals, answers and what people have ruled out | Table `analyses`, up to 100 questions for each recording. After it was deleted: table `kept_analyses`, the **Archive** | No, only in the same conversation, because nobody has checked them |
| Curves and samples | Only in the recording | No |

- **Evidence of a case:** when a case is written for an answer, up to 12 steps of its conversation are copied into the case, each with up to 2,000 letters of its result, and up to 20 signals with their names, units and messages, and up to 10 places in the source code
  (file, line and function, never the lines). At first these are the steps that the cause names. With **What proves it** in the form, a person chooses others. They stay when the recording is deleted, and the search of the knowledge finds a case by its signals too.
- **Collecting without a form:** most people never fill in a form after their problem is solved, so one click is enough.
  - **This was it** below a cause, or a few words in **Other cause**, saves a case at once: the question, the cause, its evidence, what was ruled out, and an event search that is evidence as its pattern. Fixes are only named as proposals, because nobody has confirmed them.
    Then the server lets the AI write better texts in the background, as with **Write it with AI**. This is one more question to the AI for each click. If the AI cannot be reached, or the limit of the day is used up, the simple texts stay. It never writes over what a person has changed meanwhile.
    When the case has a pattern, the 100 newest recordings of the workspace are searched for it at once. Older ones wait for **Check all recordings again**.
  - Such a case says **Not reviewed** until somebody clicks **Confirm text** or saves its form. The assistant uses it, but is told that people have confirmed the cause and nobody has read the text.
  - **For the next time:** each answer proposes up to 3 rules and terms, without another question to the AI. Only those that a step shows, and whose title is not in the knowledge yet. **Keep** saves one, **No** is remembered. **Similar in the knowledge** shows up to 3 rules and terms that say nearly the same or the opposite, also in the forms of rules and terms and below **Find rules and terms**.
    It compares their words and numbers as the search does, without an AI, so the same in quite other words is not found. What is outdated is shown too, because somebody has decided against it. The overview lists those that nobody has decided on, from the 300 newest answers and the 300 newest ones of the archive.
  - **Actual cause** asks who has asked the assistant for the real cause of an earlier answer, above the list of files and below a new question: from 12 hours after the answer on, for 90 days, one answer at a time, also from the archive, and only in workspaces that this person can edit. **Still unknown** asks again after 7 days.
    After each answer, and when the question was closed, the browser does not show the next one for 12 hours.
    When the user has already written in the conversation what it was, the answer notes it, and these words are filled in.
- **Write it with AI** in the form of a case sends the whole conversation to the AI: the questions and answers, the results of the steps, up to three quarters of `AI_LIST_CHARS`, causes that were ruled out with their reasons, what the person has already typed, and up to 6 entries of the knowledge about it.
  It proposes all texts of the case, the steps that prove it, and up to 5 rules and terms that may help with other recordings. **Find rules and terms** below an answer, and in the archive, only asks for the latter. It is one question to the AI, and counts for `AI_DAY_TOKENS`.
  Nothing is saved until a person does it. Names of files are not in the proposals. Source code that this person may not see is not sent.
- **Why conversations are not used by themselves:** an answer can be wrong, and the assistant would take its own mistakes for facts. So a person decides what is kept, and the tool makes this as little work as possible: one click.
- **Overview** is for new colleagues: entries that are marked with **Start here**, the 10 cases whose pattern was found in the most recordings, the 10 newest cases with a lesson,
  proposed rules and terms, cases that nobody has checked, and answers that nobody has confirmed. It also says how many answers people have checked, and in how many of them the assistant had named the cause,
  and **What is saved**: how full the knowledge is, how many cases have steps that prove them, and how many answers are kept.
- **Seen in** a case, and the frequent problems, count each file once, also when it was uploaded again. They are kept in the table `case_sightings` when a recording is deleted, and
  begin again when the pattern of the case is changed.
- **Archive:** when a recording is deleted for good, its finished answers are kept as text in the table `kept_analyses`: the question with its tags, who asked and when, name, format, start and length of the
  recording, the answer, all steps with their results, causes that were ruled out, and the names, units and messages of the signals. Not kept are the recording, curves, frames, videos, bookmarks,
  questions without an answer, and questions that somebody has deleted. One answer with 6 steps needs about 30 kB. There is no limit of time. If you have a rule about this, for example for
  names of people, set `ARCHIVE_DAYS`. The archive is deleted with its workspace. The assistant never reads it, so that it does not take its own mistakes for facts.
  Everybody in the workspace can read it. Who can edit can mark an answer as outdated, and say what it was. Who asked, and who can edit, can delete it.
- **Download template** gives a Word file with the fields of cases, rules and terms, for people who write without Meadas. Its texts are copied into the forms by hand:
  the file itself can only be added as a document, which has no pattern.
- **Known problems:** a case can have a **pattern**, which is a search for events (up to 10 conditions, and how long they last). **Save as case** in **Events** takes the
  search there, and **This was it** an event search that is evidence of the cause. The [automatic checks](#automatic-checks) search every new recording of the
  workspace for up to 200 patterns, on all original samples and without an AI. A hit shows the case with its cause and fix above the graph, and
  the list of files says **1 known problem**. The recording in which the case was found is left out.
- **How well it fits to this recording:** a case that is opened from a recording is compared with it by vehicle, control unit, version, signals and trouble codes, without an AI
  (`services/fit.py`). Each line has its reason, and the assistant gets the same lines with **Read a solved case**. The **vehicle** is the same with the same VIN (service 0x22, 0xF190), or if both
  recordings are in one folder or in folders with the same tags. The **version** is that of the identifiers 0xF189, 0xF195, 0xF188 and 0xF194, if a tester has asked for one of them alone in both
  recordings, or that of the source code that was chosen for a question. Trouble codes and versions are only known after **Diagnostics** was opened once. What is not known is said, and does not count. A case of
  another team has only its text, so its signals and codes are looked for there, and its recording is never compared. The order of a search does not change by it: `benchmark_search` counts whether that would be better.
- Signals of a pattern are found by name, as in the checks. When one is missing, the case is counted as not searched. Curves are not compared by their shape.
- After a pattern was added, changed or removed, older results are outdated until **Check all recordings again**. A changed pattern is not suggested before that. **Outdated** cases are not searched.
- The assistant gets up to 5 of these cases, if their tags fit and **Look only in** allows their signals. It is told to check whether the cause fits here too.

- Only the text of a document is kept, in the database, not the file. A scanned PDF has no text, so it needs text recognition first. Files with a password cannot be read.
- The text is cut into passages of up to 1,200 letters, with their page or chapter. The search ranks them by words (BM25) and also finds other endings
  and parts of long words. It uses the same words in English and German for common parts, such as `brake` and `bremse`.
- Search also compares meanings on the CPU with the quantized ONNX export of `intfloat/multilingual-e5-small` (MIT, Xenova revision `761b726d`).
  The backend build downloads the two files from `researchbook-e5-multi@1.0.0` on registry.npmjs.org and verifies their SHA-256 hashes. In local development run
  `python install_models.py` in `backend` and restart the server. No API key or setting is needed. Compose runs the models once for all, in the container `models`.
  The model reads up to 512 tokens of the title, the heading and the passage together. A periodic job fills missing vectors.
  Word search works immediately and remains available if the model cannot run. Only the original passages go to the assistant.
- PostgreSQL 18 needs pgvector. Compose includes it. For an external server install the extension and have an administrator run
  `CREATE EXTENSION IF NOT EXISTS vector` in the application database before migration if the migration role lacks permission.
  PostgreSQL compares 384-dimensional vectors with cosine distance. SQLite uses NumPy. Both scan the eligible passages.
  The top 100 results per ranking contribute to reciprocal rank fusion (RRF, k = 60), and those by meaning count three times. They need a cosine similarity of at least 0.79.
  When no word of the question is anywhere, as with a question in another language, the closest passages count from 0.75 on, up to 0.01 behind the best one. The assistant is told that they are uncertain.
  Exact requirement IDs still come first.
- **The best passages are read again:** a second model on the CPU, `cross-encoder/mmarco-mMiniLMv2-L12-H384-v1` (Apache 2.0, 118 MB, quantized), reads the question together with each of the best 12 passages (`processing/reranking.py`).
  Its order and that of the search count the same. When it finds that none of them is about the question, nothing is shown. Passages with the exact name of a signal or a code of the question always stay. This is only for the assistant and the search in the **Knowledge Center**, because it takes about 0.3 s. The search while you type in **Knowledge** does not wait for it.
  - `install_models.py` loads it from huggingface.co at a fixed revision and verifies its SHA-256 hash. The files come from `us.aws.cdn.hf.co`, so a firewall has to allow both. `HF_ENDPOINT` can name a mirror. If it cannot be loaded, the script only prints a warning, and the search works as before.
  - A search that would wait more than 5 s for it, because many people search, does not wait at all: the order of the first search stays. `MODELS_AT_ONCE` lets more of them be read again,
    see [Many people at once](#many-people-at-once).
- **How good the search is:** `python tests/search_quality.py` in `backend` asks 148 questions with known answers, about the user manual and about 45 invented entries of a vehicle. Nothing is trained: the model stays as it is. How often the right passage is among the first five:

  | Questions | Only words | Words and meanings | Read again |
  |---|---|---|---|
  | Exact names and codes (12) | 100 % | 100 % | 100 % |
  | With words of the text (23) | 78 % | 87 % | 91 % |
  | With other words (80) | 49 % | 74 % | 75 % |
  | In German, Vietnamese, Chinese or Japanese, about English texts (33) | 6 % | 79 % | 85 % |
  | **All (148)** | **48 %** | **79 %** | **82 %** |
  | **All, on the first place** | **34 %** | **53 %** | **63 %** |

  The other side: of 36 questions about something else, such as the weather, 94 % found something, because the first model gives nearly every English sentence a similarity above 0.8. With the second one it is 56 %, and more than half of these are marked as uncertain. Of 28 questions about vehicles that nothing in there answers, it is 68 % and not 100 %. So a hit is still no answer, and the assistant has to check it. A search takes about 10 ms, and 0.2 to 0.3 s with the second model. The user manual is one of the texts, so the numbers change a little with each version of it.

  A question about something that is not there can still find passages, because the model finds most texts a little similar. Run the script again when you change the search.
- **Tickets of Jira** can be added as the CSV or Excel file that Jira exports (`services/ticket_export.py`). A table is one if it has a column for the key, the type and the summary, in English, German, Chinese or Japanese, and most types are not `Requirement`. It needs no `JIRA_URL` and no token.
  - Each ticket becomes a chapter with its key and title: the facts, up to 6,000 letters of the description, own fields, and up to 4,000 letters of its comments, the newest first. IDs, times, votes and links to files are left out. Of one file, a search finds up to 5 passages and not 2.
  - Links in the texts stay in the ticket (`services/ticket_links.py`), up to 10 for each: first pull requests, merge requests and commits, then other pages. Passwords, tokens in the address, attachments and pages of people are left out. Only a change of the source code can be opened, when somebody wants it, see below. Jira does not export its web links and its development panel ([JRACLOUD-76598](https://jira.atlassian.com/browse/JRACLOUD-76598), [JRASERVER-67299](https://jira.atlassian.com/browse/JRASERVER-67299)).
  - The names of the reporter, the assignee and other people of a ticket become Person 1 and so on, in all of its texts. Comments only have the user name of who wrote them, so a full name in the text of another person can stay.
  - 20,000 tickets (14 MB) are read in about 3 s on one core. They can be found by words at once, and by meaning after the vectors were made: about 70 passages/s with two threads, for up to 20 s of every 30 s, so after about 8 minutes. A file can have 50,000 rows and 50 MB, and a workspace 150 million letters.
- **Cases from tickets:** **Find cases in tickets** (`knowledge/ticket_groups.py`, `services/ticket_cases.py`) needs the AI, and somebody who can edit the workspace.
  - When a file is read, rules leave out tickets without a resolution, those that were refused (duplicates, “won't fix”, “cannot reproduce”), wishes and plans, and those with less than 80 bytes of text. This needs no AI. If the table has no column for the resolution, open tickets are not left out.
  - Tickets about the same problem are put together by their rare words. With the invented tickets of `python tests/ticket_groups_quality.py`, 94 % of the pairs are right, and 54 % of all pairs are found. Tickets that a script has written, which nearly all have the same words, are put together less well.
  - Each problem is one question to the AI, with up to 5 whole tickets (6,000 letters each) and the beginning of 30 others. The AI says which ones do not belong to it, and these wait again. The browser asks for one after the other, so closing the page or **Stop** ends it. It works with an own token too.
  - The AI has to quote the ticket for the cause and for the fix. The server looks for the quotes in the text. Without that of the cause there is no case, and without that of the fix the case has none. Names of signals and trouble codes that no ticket has are shown as a warning. This finds invented facts, but not each wrong conclusion, so a person decides.
  - **Changes of the source code:** with **Also read the changes in the source code**, or **Read the change** for one problem, the AI also gets up to 2 changes that the tickets have a link to (`services/ticket_changes.py`). This needs `AI_SOURCE_CODE`, a server in `GITHUB_HOSTS`, and for a private repository the token of who clicks, under **My tokens**.
    - Meadas only uses git and the right to read the contents, for GitHub, GitHub Enterprise, Bitbucket Cloud and Data Center. It loads the commits without their files, finds what belongs to the pull request, and then loads only the files that are different. That took 1 to 2 s for a repository with 522 commits. The most is 2 minutes and 500 MB. The files are deleted then, and only what the AI has got is kept, see below.
    - GitHub and Data Center have a reference to each pull request. If it was not merged, or was squashed, the change begins where it has left the closest lasting branch: the default one, or one whose name begins with `main`, `master`, `trunk`, `dev`, `develop`, `integration`, `release`, `rel`, `support` or `stable`. For 25 pull requests of a repository, these were exactly the files that GitHub names.
    - Bitbucket Cloud has no such references. There, Meadas looks for the message that Bitbucket writes when it merges, such as `Merged in fix/radar (pull request #12)`. If somebody has changed it, or if the commits were only put on top of the branch, the change is not found. A link to a commit always works. GitLab is not read.
    - The AI gets the messages of up to 20 commits without the names of their authors, the names of up to 100 files, and the lines that are different in up to 40 of them, 15,000 letters in total. Tests come last. Files that could have passwords in them are only named.
    - It can take the words for the cause and the fix from the messages too, but not from the code: the code shows what was changed, not that it has helped. The case says it in words under **Fix**, after “In the source code:”, with names of functions and values. Everybody in the workspace reads this, also people who may not see the source code, and other teams if the case is shared. A line of the code in the text is replaced by “(code)”.
    - **The code of the fix:** with **Keep**, the messages and the changed lines that the AI has read go into the table `case_fixes` (`knowledge/fixes.py`), in up to 60 parts of 1,500 letters. If the AI has not used a change for the fix, its code is not kept. Until then they wait with the proposal, which does not show them. Imported [source code](#source-code) is not embedded, only such changes.
      - Each part gets a vector in the same job as the passages, before anybody asks. It is made from the words in the names of the code, its comments and the name of the file: of 2,404 functions in C, this found the right one among the first five for 50 % of 54 questions about what it does, and the code as it is for 41 %. For 12 questions in another language than the code it was the other way round, 25 % and 42 %. The names in the changed lines are also words of the case.
      - In `python tests/search_quality.py`, ten invented cases have such a code. For 16 questions about what it does, the right case comes first for 88 %, and for 50 % without the code. For 8 names in the code, it is 100 % and 50 %. The other questions about the entries are answered as well as before. These questions were written together with the code, so real ones can be harder.
      - **Who sees it:** who can edit the workspace, in the case under **Code of the fix**, and in the steps of the assistant. It goes to the AI with **Read a solved case**, up to 8,000 letters, only if `AI_SOURCE_CODE` allows it. Others find the case, but nothing of the code. That also counts for teams that see a shared case, for the archive, and for the steps that prove a case. Who guesses a name can see that a case has something to do with it.
      - It is deleted with the case.
    - If a change cannot be read, the problem gets a case without it, with the reason.
  - Nothing is in the knowledge before somebody clicks **Keep**. The case has the keys of its tickets in its text, so other teams see them if it is shared. The links are only shown in the workspace.
- Chinese and Japanese have no spaces between words. There, each two letters next to each other are a word of the index, and each single one too, so `制动灯` is found inside of a sentence. Word search uses the original language. The local model can also find text in another language. The assistant is told to try the language of the team.
- Everybody in the workspace can search and read it. Who can edit the workspace can add, change and delete. The source stays in its workspace. The Knowledge Center only shows other teams the entries that somebody has shared. Deleting a workspace removes its contributions.
- A workspace has up to 5,000 entries with 150 million letters together, about 60,000 pages. The same document is only added once.
- The browser sends the files, and the page has to stay open until then. A worker reads them (`checks`, when no recording is waiting) and goes on
  after a restart. A file waits in `DATA_DIR/knowledge` until it was read. **Not readable** lists what had a problem. A folder that is chosen again
  only sends what is missing.
- An index in the database (table `knowledge_words`) has the passages of each word, so BM25 only reads its own words. Measurements for word search alone with 1,000 generated
  documents (77 million letters) on PostgreSQL: below 0.1 s for a search, about 80 s to send and read all of them, and 280 MB in the database.
- An entry has one **domain**, the part of the vehicle that it is about. Nobody has to choose it. A workspace starts with ADAS, Chassis and brakes, Powertrain, Battery and charging, Body and comfort, Infotainment, Network and diagnostics, and **General**,
  which is for all parts or not clear, and is always there. Who can edit changes the list under **Domains**: up to 20 names of 40 characters. A new name moves its entries, and the entries of a removed domain have none.
  - **Who says it:** the AI, in the same answer in which it writes a case or proposes a rule or a term. An entry that somebody has typed is sorted in the background after it was saved, and documents after a worker has read them, up to 40 in one question.
    For this, the AI gets the title, the tags, the first 600 letters, up to 12 headings of a document, and up to 10 names of signals of a case. It counts for `AI_DAY_TOKENS` of who has added the entry.
    With a personal token, documents wait for **Sort with AI**, because a worker cannot open the token. When the AI is busy or cannot be reached, the entry has no domain until then. The AI never changes a domain that a person has chosen.
  - **Sort with AI** proposes a domain for each entry that has none, for example documents that were added without an AI. Nothing is saved until a person does it with one click.
  - **What it changes:** only the order in which the assistant finds something. Passages of the domain in which it looks count fully, those of **General** or without a domain three quarters, and those of others half. The last of the 6 places is for the best passage of another domain
    when none has come so far, because a cause is often in another part of the vehicle. Nothing is hidden. What is only true for one vehicle or version needs a tag.
  - Without an AI, people choose the domain in the form, in the entry, or for many entries at once.
- An entry has up to 10 **tags** of 30 characters, for the project, the vehicle and the version. When a folder is added, the names of its inner folders can
  become tags. A filter finds the entries with all chosen tags. The assistant also uses those without a tag, but never what is marked as **outdated**.
- **Connections** shows which causes, signals, trouble codes, requirements, fixes, tickets, symptoms, methods, versions of the software, domains and tags belong together, in all entries and all finished answers of the assistant (`extraction.py`, `graph.py`). Each line says how, such as **is solved by**.
  - A worker reads each source once, and again when it has changed: queue `checks`, each minute, up to 20 s, or every 30 s in development. It needs no AI and no tokens. Tests, the workspace **Examples** and skills are left out.
  - Of an answer, it takes the causes with the signals of their steps (only those that the answer names, if it names some), trouble codes, requirements and tickets. A conversation counts once: with its confirmed answer, else those with causes that were ruled out, else the last one. Up to 200 facts for each source, and the first 300,000 letters of a document. A name in a text is only a signal when a recording or a case has it.
  - Each fact has a trust: confirmed, written down, only proposed, or ruled out. **The assistant only gets confirmed causes of cases**, up to 4 lines in a search, with the fix and the version of the software when the same case says them, and never what it has only proposed itself.
  - What a person can see is checked at each request. Of what other teams have published, only names from the shared text are shown, not those from its recording. Up to 8 connections of each kind, from up to 400 sources of a point.
- **How sure an entry is** (`hub.LEVELS`): unchecked AI text, written down, shown by signals, confirmed cause, confirmed in several recordings, checked by an expert. Each step counts more in the search than all votes together. What became of the fix counts up to one step more or less, and an expert who says that it is wrong puts it down by about two.
  - **Results of the fix** (`knowledge/attempts.py`): who can edit a workspace can say for each case that they can read, also for their own ones, whether the fix worked, did not work, or the problem came back, with up to 300 letters for the conditions, and up to 300 for what was done instead. Up to 30 times for a case and workspace.
    - The last result of each team counts once. It does not count when something else was done than the case says, or when the case was changed since.
    - When the problem came back, the fix counts nothing, **Connections** does not give it to the assistant any more, and the case is in the overview of its team, until this team has changed the case or has said something new about the fix.
    - Other teams see the conditions without who has written them, and not at all when the check for confidential text finds something in them. The assistant gets the last 12 results.
  - Experts are up to 200 user names under **Organization policy**. An expert cannot check an own entry, and has to say where it is right. When two experts do not agree, it is not checked. All of it is for one text: after a change of the entry, it does not count any more.
- **Recurring problems** (`knowledge/issues.py`) compares each new or changed case with the 8 most similar ones of the organization, in the background and without an AI. The second model reads both causes. With invented cases, it finds 13 of 14 pairs about the same problem, and takes 1 of 15 others for the same. Without this model it finds 8 of 14.
- **Experience** (`knowledge/experience.py`): for a recurring problem with at least 3 confirmed cases, experts and administrators can let the AI propose one text: what the cases have in common, where it holds, how to look for it, what has helped, and what is different. The AI reads up to 12 cases with 2,500 letters each. Every point has to name its cases, and what is common needs two, or the server leaves it out. It is a proposal until an expert or an administrator has checked it. Then the assistant gets it with **Search the knowledge** and **Read a solved case**. Only who can open all of its cases can read it. It does not count any more when one of them changes or is another problem, and it is deleted with a case, at the latest after one hour.
  - Only pairs are saved. The groups are made at each request from the cases that this person can see, so a case that was withdrawn is in none of them. The assistant only gets what a person has confirmed, and similar cases with another cause as something to rule out.
- **Numbers** (`knowledge/insights.py`) count problems by domain and language, for one workspace, or for all teams if an administrator asks. They never have names of people or of workspaces. The time until a cause was confirmed is only known for causes that were confirmed after this update.
- **Contradictions** compares each case, rule and term with the 8 most similar entries of the workspace and up to 4 published ones, when it is new or has changed (`comparing.py`, `clash.py`). Documents are among the similar ones, but two documents are never compared with each other.
  - **Without an AI:** two different limits or values for the same thing, also in other units, one text that says the opposite of the other, and a case that has ruled out the cause of another one with the same symptom. English, German, Chinese and Japanese. They are marked as **Possible**.
  - **With an AI:** one question for each entry that was written in the last day, with up to 2,000 letters of each. It counts for `AI_DAY_TOKENS` of who has added the entry. With a personal token, only the rules are used, because a worker cannot open it. Older entries are only compared by the rules, unless somebody clicks **Compare all again**.
    A verdict only counts with a quote from both texts, which the server checks. Where the AI says that two entries fit, the rules do not report them again.
  - A decision (**Both are correct**) counts until one of the two texts or tags changes. The assistant gets it with the entry, and gets a warning for those that nobody has decided. Nothing is changed or deleted by itself. A contradiction with an entry of another team is only shown in the workspace whose entry was compared.
- **Open questions** lists the newest 100 questions to the assistant that the knowledge could not answer: it was searched, but no cause or advice relies on
  a passage of it, or people have ruled out all causes. A question leaves the list with a case or rule that is written for it, with **Close question**, or when it is deleted.
- **Standard questions** are up to 100 questions about recordings of the workspace with the confirmed answer. **Test the assistant** asks all of them, and keeps the result with the AI
  model, the number of entries and a note. Up to 50 tests are kept. The AI compares each answer with the confirmed one: **Correct** is the first cause or the summary, **Among the
  causes** a later one. People can correct this. So a test shows whether documents, another `AI_MODEL` or a new version make the answers better.
  In a test, the assistant does not get cases from the same recording, its bookmarks and causes that were ruled out. The confirmed answer is only sent for the comparison.
  Each question needs about 5 to 13 questions to the AI, one after the other, while the page is open. Who can edit the workspace and is a member can test.
- The assistant sends the passages that fit its search to the AI. Do not add documents that your AI endpoint must not see.

#### Requirements

An Excel (`.xlsx`) or CSV file with requirements is one entry of the [knowledge](#knowledge), with one passage for each requirement and its ID as the heading.

- **Columns:** one of the first 20 rows has the names. The ID and the text (or a title) are needed. Known names are in `app/decoders/requirements.py`, in English, German, Chinese and Japanese, such as `ID`, `Req ID`, `Object Identifier`, `Key`, `需求编号` and `要件ID`.
  Other columns become lines below the text. Those with people and dates are left out, because the assistant does not need them. A row without an ID is a chapter for the next ones, or goes on with the text above if it is longer than 200 letters.
- **CSV:** with `;`, `,`, tab or `|`, as UTF-8, UTF-16 or Windows-1252. **Excel:** all sheets with such columns. Values of formulas are those that Excel has saved. Up to 50,000 rows, 200 columns and 100 MB when it is unpacked. ReqIF is not read.
- **Search:** a word with a letter and a digit, or the whole search, can be an ID. The requirement with exactly this ID comes first, in small or capital letters. The other places go to the best matches by words and meaning, up to 5 requirements of one file.
- **Status:** the column is found by its name (`Status`, `State`, `状态`, `ステータス` and others, `named_status` in the same file), and its words by lists (`meaning_of`). Rejected, obsolete, deleted: the assistant does not get the requirement, unless it searches with the ID. Then it is told that it does not count, and another one with the same ID that counts is taken instead. Draft, new, in review:
  it counts half in the ranking of the assistant. Approved, agreed, or empty: it counts. People find all of them, with a mark.
- **Other columns and words**, such as `Supplier Status` with `Not agreed` or `30`: nothing is guessed. The requirement counts, and the file is marked as **Status unclear** (when a value is not known, or a column looks like a status by its name or by half of its values) until a person who can edit the workspace has chosen the column and what each value means (table `status_rules`). This counts for all files of the workspace with the same names of columns, in any order. Without such a rule, the newest one
  whose column is in the file is used, so one more column in the next version changes nothing. A column can be the status when it has up to 50 different values of up to 100 letters. Up to 30 such columns are kept with each requirement, so nobody has to add the file again.
- **For every question:** the server looks for fitting requirements before the first step of the AI, without a request to the AI (`knowledge.fitting`). IDs come first: those in the question and in the text of its tickets, up to 10 requirements. Without one, the words of the question and of the titles of its tickets, up to 5 requirements that fit at least half as well as the
  best one. Numbers are no words here, because they are mostly times. One single word that more than 20% of at least 50 requirements have, such as "vehicle", finds nothing. Rejected ones are left out, except by their ID. A question that goes on with a conversation only gets what is new. These texts are sent with every step of the question.
- **Many requirements:** the assistant never gets the whole file, only up to 6 passages for a search. Measured with 20,000 generated requirements in one file on SQLite: 4 s to read it, about 0.1 s for a search of the assistant, and 0.03 s for the one before each question.
- **New version:** a file with the same name and the same tags, and at least half of the IDs of the smaller one, marks the older one as outdated. The new entry keeps how many are new, changed and removed. Deleting the new one does not bring the older one back: click **Not outdated**.
- **Check a requirement** is a step of the assistant, only when the knowledge has requirements with the chosen tags. The AI gives the ID, a formula for the situation, a formula for what must be true then, and the time that is allowed. The server takes the text of the requirement from the knowledge, never from the AI, calculates both
  on the original samples, and shows them together, so that a person can see whether they say the same.

| Result | When |
|---|---|
| **Not met** | At least once, the situation was there and the other formula was not true, however short this was. The 20 longest times are kept with the values of the signals |
| **Met** | The situation was there at least once, and it was true each time |
| **Not tested** | The situation was never there, or it always ended within the time that is allowed |
| **Cannot be checked** | The AI has found no signal for it, or the signals are missing at these times |

- **Time:** it counts from the beginning of the situation, and is at least 0.1 s or 2 cycles of the slowest signal, because signals come one after the other. For the same reason, a difference of this length at the end of the situation is no violation. Without a situation, nothing is added: the time is how long it may be untrue at a time, 0 s if the
  requirement does not say more. Where a signal is missing for more than 1 s or 10 cycles, nothing is known.
- **In the answer:** the last check of each requirement, those that are not met first, also in **Save report** and in the archive. Each check takes one of the 12 steps.
- **Limits:** the AI can misunderstand a text. **Met** is only about this recording. Requirements about pictures, sounds or anything else that is not a signal cannot be checked. The texts that the assistant reads are sent to the [AI endpoint](#ai-suggestions).

### Skills

A case says what the cause was. A skill says how to find one: what to look at, in which order, and which result means what. They are under **Skills** in the **Knowledge** of a workspace.

| Comes with Meadas | Skills |
|---|---|
| **For recordings** (12) | A function acts although it should not, does not act or reports a fault, a signal or sensor that may be wrong, communication on the bus, trouble codes, what a radar or a camera has seen or missed, supply voltage, a request and its actual value, vibration, problems that come and go, a good and a bad case, a value on its way through a control unit |
| **For source code** (5) | Why the software has decided something, what a new version has changed, wrong numbers, timing, the code against its requirement |

- **How the assistant uses them:** at first it only gets the title and **When to use it** of each skill, about 3,600 letters for the 17 of Meadas. When one fits, it asks for the whole text with **Use a skill**, and has it in full until the answer is written. This costs no step. It can have 3 for a question,
  which together fill at most half of `AI_LIST_CHARS`. When there is no room for another one, the assistant is told so and goes on with those that it has.
- **Skill** in a new question chooses one. The list has the skills of the team first, then those of Meadas, and shows the whole text of the one under the pointer beside it, or only **When to use it** when the window is narrower than 716 px. The assistant then begins with it, and uses no other. With **The assistant chooses**, it decides itself. In a conversation it decides anew for each question, and can then also take the one that was chosen for the question before.
- **Those for source code** are only offered when the question has some.
- **Search in the skills** looks for all words in the title, **When to use it**, the domain, the tags, the author and the state, not in the other texts. **Your team** and **Meadas** show only the skills of one of them.
- **Who can write them:** everybody who can edit the workspace. Up to 50 own ones, each with up to 6,000 letters in all fields together and 400 in **When to use it**. **When to use it** and **How to do it** are needed.
- **Drafts:** a new skill is a draft unless its author says otherwise, and an imported one always is. The assistant only uses it when a person chooses it for a question. **Try it in this recording** does this, and **Release for everyone** ends the draft.
- **Learn from incorrect answers** lists up to 100 answers that did not name the cause, or named a wrong one too, and whose case is written. The AI reads 1 to 5 of them with their steps, the reasons why causes were ruled out, and the cases, and proposes a skill. Together they are as long as `AI_LIST_CHARS` at most. Only the names of real steps stay bold, short names such as `S1` are replaced by the names of the signals, and tags that all of the cases have are taken over.
  Nothing is saved before a person clicks **Save**, and then it is a draft. Whether such a skill helps can only be seen with **Standard questions** before and after.
- **An own version** is a copy of a skill that comes with Meadas. As soon as it is no draft any more, it is used instead, and the other one is **Replaced**. If it has tags and **Knowledge for** has others, the one of Meadas is used. **Switch off** takes a skill of Meadas out of the whole workspace.
- **Has it helped?** The page of a skill says in how many answers it was used, also those in the archive, for how many of them people have said what the cause was, and in how many the assistant had named it. This counts answers that a skill was used in. It does not prove that the skill was the reason. For that, use **Standard questions** before and after.
- **Files:** **Save as file** and **Import files** use Markdown with a head, the format `SKILL.md` that other AI tools have too. Up to 100 kB each. **Download template** gives an empty one with all parts, what to write into each, and the names of the steps. The lines of its head that begin with `#` are not imported. A folder with skills can be kept in git, and imported by hand:

  ```markdown
  ---
  name: who-brakes
  title: "Find out who brakes the car"
  area: recording
  description: "The car brakes, and the question is whether the driver, the ACC or the AEB wants it."
  tags: ["Model A"]
  ---

  ## What it needs

  LongAccel, BrakePedalPressure and ACC_AccelRequest.

  ## How to do it

  1. **Find signals** for the acceleration and the brakes.
  2. **What goes with it** while LongAccel is below -1 m/s²: what begins before it?

  ## How to decide

  - The pedal comes first: the driver brakes.

  ## What to watch out for

  The EBA adds pressure. This is no fault.
  ```

  `name` and `description` are needed, `description` is **When to use it**, and `area` is `recording` or `code`. Text under other headings stays in the part before it, and without any of these headings all of it is **How to do it**. Scripts and other files of a skill are not taken.
- **What a skill cannot do:** it is text for the AI, like the rest of the knowledge. It gives the assistant no new steps and no more rights, it is never evidence for a cause, and the limits and checks of [the assistant](#the-assistant) stay. The AI is told so. But a wrong skill leads to wrong answers for the whole workspace, so somebody else should read it before everybody uses it.
- **A step that is there already:** before the first step, the server has looked at **Trouble codes** and **Bus health**. A skill can still name them. The assistant is then told that the result is there, and goes on.
- The texts that come with Meadas are in `backend/app/skills`. A new file there is a new skill in every workspace after the next start, and the tests check its format and the names of its steps.

### End-to-end protection in an ARXML file

An ARXML file can say how a message or PDU is protected: the E2E profile, the Data ID or the list of 16 IDs, the protected bytes, and where the
checksum and the counter are. The viewer reads this from the settings of the E2E transformer and from the older end-to-end protection sets,
for profiles 1, 2, 4, 5, 6, 7, 8, 11, 22 and 44, and for the variants 4m, 7m, 8m and 44m. Then nothing is guessed: names do not matter, and also a Data ID
that is wrong in every frame is noticed. **(ARXML)** behind the algorithm in **Counters and CRCs** marks these checksums.

![Counters and checksums of the PDUs in containers, with the profile from the ARXML file](docs/container-checks.png)

- **What counts first:** the algorithm that you chose for a signal, then the ARXML file, then the names and the search for a usual kind.
- **When the file does not fit:** if the settings fit less than 80% of the frames, but a usual kind does fit, that kind is used and
  **Unlike database** reports "is not calculated as the ARXML file says". When nothing fits, the frames are wrong.
- **When the file says too little**, for example no Data ID, the checksum is searched as usual, at the place that the file gives.
- **No signals for the checksum and the counter:** they are read at their place all the same, and are named `…_E2E_CRC` and `…_E2E_Counter`.
- Profiles of a manufacturer are not known. The length and Data ID that some profiles send in the frame are part of the checksum, but are not
  compared with the file.

### Algorithms for checksums

**Algorithm**, in the row of a checksum in **Counters and CRCs**, shows how it is calculated, and takes another
algorithm. While you type, it is tried with up to 2,000 frames of the open recording: you see what stands in the frame and what the
algorithm gives. There are three kinds:

- **Automatic**: the viewer looks for a usual kind by itself, as described above.
- **Standards**, which cannot be changed, but copied: AUTOSAR E2E profiles 1 (all four Data ID modes), 2, 4, 5, 6, 7, 8, 11, 22 and 44, SAE J1850,
  CRC-16 CCITT, CRC-32, sums, XOR and TSC1 of J1939. The profiles are from the AUTOSAR E2E Protocol Specification (R20-11), and are
  tested with its examples.
- **My algorithms**, which you add, for example one for each customer. Choose **New algorithm …** or **Change a copy**, and give it a name. A
  change holds for all signals that use it.

An algorithm can have names of your own, such as `DataID`. Each one gets a field, so that one algorithm can be used for many messages:

| Value | Example |
|---|---|
| A number, or several of them | `0x1234`, `1234h`, `0x01, 0x02, 0x03` |
| The name of a signal of the message | `AliveCounter`. The name `Counter` is the live counter of the message, if you enter nothing |
| A number for each message, for example two columns from Excel | `EngineStatus 0x1234`, one message per line |

**Apply an algorithm**, above the list, does this for many messages at once. It tries the algorithm with up to 500 frames of each checksum of
the recording, and shows how many fit. Then you select some messages, all of them, or with **Select those that fit** those that it is right for: at
least 80 % of the frames fit, and these frames are different enough to prove it. A message on several channels, or a J1939 message from
several senders, has one row, and the algorithm must fit everywhere. Each selected message gets a choice of its own, which comes before
those with a wildcard, and from a table of values only its own number is saved. An algorithm can be chosen for up to 1,000 checksums.
**Automatic** removes the choices of the selected messages again.

**Protected bytes** says which bytes `data` stands for, when it is not the whole frame. Everything belongs to a user, as the names above, and
is listed in **Counter and CRC names**. The server never runs code from users. An algorithm can only have these parts:

| Part | Meaning |
|---|---|
| `data` | All protected bytes without the checksum. In a byte that also has other signals, the bits of the checksum are 0 |
| `frame[0]`, `frame[1:8]`, `bytes(1, 7)` | One byte, or byte 1 to 7. The first one is byte 0, and the checksum counts as 0 |
| `id`, `length` | ID of the message, and how many bytes the frame has |
| `AliveCounter` | Any other signal of the message, as it is sent (without factor and offset) |
| `crc8(0x1D, 0xFF, 0xFF, data)` | Polynomial, start value, final XOR, then the bytes in their order. Also `crc16`, `crc32`, `crc64`, and `crc8r` … with reflected bits |
| `sum(…)`, `xor(…)`, `nibbles(…)`, `reversed(…)`, `len(…)` | Of bytes and numbers. `nibbles` splits every byte into its two halves |
| `T = [1, 2, 3]`, `T[x]` | A table, and one of its numbers. `T[0]` is the first |
| `where(a == b, x, y)` | `x` if the condition is true, otherwise `y` |
| `+ - * // % & \| ^ << >> ~`, `== < and or not` | Whole numbers with 64 bits. `^` is XOR |
| `name = …`, `for`, `if`, `else`, `#` | Several steps, one after the other. The last line is the result |

For example, a CRC-8 as it is often given in a customer specification:

```python
c = 0xFF
for b in data:
    c ^= b
    for i in range(8):
        if c & 0x80:
            c = (c << 1 ^ 0x1D) & 0xFF
        else:
            c = c << 1
c ^ 0xFF
```

The result is cut to the size of the signal, whose byte order comes from the DBC. All frames are checked with a chosen algorithm, also
those of an unusual length. One frame can take 20,000 steps, which is enough for the example above with 64 bytes.

A CAN FD frame can hold several protected parts, each with its own counter and checksum. A checksum protects either
everything from the first byte on or what follows it; bytes that only fill the frame are left out. SecOC cannot be
checked, because that needs the secret key. With **Automatic**, only frames with the usual length of their message are checked.

Messages without a fixed cycle have no missing frames. A message is cyclic when at least 80% of its distances are
within 50% of the median. The bus load needs the bit rate:

| In the log | Bit rate | Length of a frame |
|---|---|---|
| CAN FD objects of CANoe and CANalyzer with a bit timing | Read, with the sample point | As measured by the logger |
| Classic CAN frames with their length in time and in bits | Calculated from both, when it is a usual rate | As measured by the logger |
| Neither | Choose it in the **Bus load** view | Estimated. The stuff bits are a guess, so the load can be off by about a tenth |

A measured length that does not fit its frame is not used. A log has the sample point only as whole percent, and does not
say the synchronization jump width (SJW).

### Diagnostics (UDS)

![Diagnostics of a tester and four ECUs](docs/manual/pictures/diagnostics.webp)

**Messages** lists each request of a tester with the response of one ECU, for UDS (ISO 14229-1) on CAN, CAN FD and [Ethernet](#diagnostics-over-ethernet-doip). No DBC or ARXML
file is needed.

| Step | How |
|---|---|
| Find the identifiers | An identifier counts when at least 95% of its frames fit the transport protocol and begin with a service of UDS, and when its responses fit the requests before them: at least half of the responses need a request, at least a fifth of the requests a response, and more than a single service number has to fit. Other messages that are sent regularly without an answer are taken for normal ones, except "tester present". The usual ones (0x7DF, 0x7E0 to 0x7EF, 0x18DAxxxx, 0x18DBxxxx) count without an answer too, if their messages make sense. **Identifiers** changes them, for this recording only |
| Belongs together | A response belongs to a request up to 10 s after it, or 60 s after the ECU has asked for more time (NRC 0x78). Frames that are more than 5 s apart are never put together to one message |
| Put messages together | ISO 15765-2 with normal addressing, also longer than 4095 bytes. When a frame is missing, only its own message is damaged |
| Request and response | A response must repeat the service and, where the standard says so, the sub-function or the identifier. NRC 0x78 ("response pending") only announces the final response. **After** is the time from the end of the request to the beginning of the final response |
| Meaning | ISO 14229-1:2020, and the reports of service 0x19 that it has withdrawn, because older ECUs still use them |

| Service | What is read |
|---|---|
| 0x19 ReadDTCInformation | All sub-functions: DTCs, status, severity, counters and masks. Snapshots and extended data as far as they can be split |
| 0x22, 0x2E, 0x2F | Identifiers with the names of the standard (0xF180 to 0xF19F) or of [your file](#names-and-units-of-dids-and-dtcs). The data as values, if the file describes them, as text, if they are text, otherwise as bytes |
| 0x10, 0x11, 0x14, 0x27, 0x28, 0x31, 0x34 to 0x37, 0x3E, 0x85 | Every field |
| Others, and OBD (0x01 to 0x0A) | The name and the bytes |

- **Columns:** as in [all tables](#columns-of-the-tables). **Request data** and **Response data** have the bytes of the messages without those of the transport protocol, at most the first 64.
  **Request length** and **Response length** are hidden at first. The border between the list and the details can be dragged too, and a double-click there goes back to the usual width.
- **Data that cannot be split:** a message does not say how long the data of an identifier or of a record are. They are only split where it is
  certain, for example after a VIN, or when a file in **Names** has the lengths. Otherwise the rest stays together, and a text says why.
- **Status bits:** an ECU says which of the 8 bits it supports. **Status bits of the ECU** lists those that it does not, so a missing bit there does not mean "no".
- **Results:** **Negative**, **No answer** and **Damaged** above the list show only these rows. Their numbers follow the search and the other filters. A message can be in two of them.
- **DTCs:** the list has the same numbers above it: **With a fault**, **Failed at the end**, **Confirmed at the end**, **Status changed**, **Cleared** and **Back after clearing**. A DTC can be in several of them.
- **Damaged** are messages with lost frames, too few or too many bytes, and responses that nobody has asked for.
- **Details:** a click on a row or a DTC opens them on the right. The list has the whole width while they are closed.
- **Limits:** the first 100,000 messages of a recording, and the first 64 bytes of each block of a download.
- Diagnostics with an address in the first byte of each frame (extended and mixed addressing) are not found.

#### Diagnostics over Ethernet (DoIP)

DoIP (ISO 13400-2) is found in the Ethernet frames of BLF and ASC files, together with diagnostics on CAN in the same recording. The channel
**DoIP 1** (`IP1`) is what the TCP connections of **Ethernet 1** contain.

| Part | Details |
|---|---|
| Which frames | TCP with the port 13400, in IPv4 and IPv6, with and without VLAN. The side with this port is the vehicle |
| Put messages together | By the sequence numbers of TCP, so frames that come twice or in another order do no harm, and a message can begin anywhere in a frame. When a frame is missing, only the messages with bytes in it are damaged or missing. It is given up after 100 later frames |
| Who | The logical addresses in each message. An ECU has one address for requests and responses, also with several testers |
| Request and response | A response belongs to a request of the same tester, to this ECU or to a group (0xE000 to 0xEFFF). Then the same rules as on CAN are used |
| Not delivered | The vehicle has refused the message (type 0x8003), with the reason: unknown source or target address, too large, out of memory, target unreachable, unknown network, transport protocol error |
| Names | ODX files: `CP_DoIPLogicalEcuAddress`. CSV files: the address in `ecu`. An address is never taken for a CAN ID of an ODX or CDD file |
| Not shown | Finding vehicles, routing activation, "alive" checks and positive acknowledgements. Their frames are in the trace |
| Not possible | Encrypted connections (TLS, port 3496), of which the panel tells, other ports, and fragments of IP packets. A gateway that passes requests on to CAN gives two rows, one for each bus, if both were recorded |

**Identifiers** is only for CAN. ECUs on Ethernet are listed in any case.

#### Names and units of DIDs and DTCs

**Names** in the panel **Diagnostics** attaches files to a recording: descriptions of ECUs (PDX, ODX-D and CDD), and CSV files that you
write yourself. For each DID and DTC, a CSV file goes before an ODX file, that before a CDD file, and that before the names of the
standard. Below the bytes of a message, **Names from** says which file and which variant was used.

At most 20 files are possible for each recording. When two of the same kind say different things, the one that was added last wins. A
file with the same name replaces the one before, and the chosen variants stay when the new file has them too.

Files belong to the workspace and are used like DBC files: a later recording gets them by itself, with the chosen variants, when it has
one of their CAN IDs or logical addresses, or when a CSV file is for all ECUs, until somebody removes them. They go along when a recording is moved. Only who
can edit the workspace changes them, and a file can be deleted when no recording uses it. The list is made again when the files change.

##### Signals of DIDs

Each number that a tester reads with service 0x22 is a signal too, when a file in **Names** describes it. In the signal list they are below
**Diagnostics**, one heading for each ECU, and the details of a response have a button for each of its DIDs. They work like all other signals.

| Part | Details |
|---|---|
| Time | The beginning of the response |
| Which responses | Complete positive ones, also of several DIDs together when their lengths say where each one begins. What does not fit the file is left out. When nothing fits, the signal says why |
| Values | Numbers with factor and offset or the conversion of the file. A value that has only texts is drawn with its number on the bus, and its texts. In a value with numbers and texts, such as "not available", a text is a gap, and so is a number that the file does not describe |
| Names | The one of the DID. With several values in it: the DID, the structure and the value, such as "Wheels: Wheel 2: Speed" |
| Other files or variants | The signals change with them. One with the same name stays in the graph with its new values, and computed signals are calculated again |
| No signals | Texts, bytes, DTCs, constant values, lists without a fixed length, more than 200 values of one DID, data that were written (0x2E), snapshots, and ECUs that only your own **Identifiers** have |
| When | After the upload when files with names are used by themselves, otherwise when the recording is opened, or as soon as a file is chosen |

##### ODX-D and PDX

Tested with files of ODX 2.2 (ISO 22901-1). An example is [`diagnostics_vehicle.pdx`](docs/example/diagnostics_vehicle.pdx), which is invented.

| Part | Details |
|---|---|
| Which ECU | The ECU in the file with the CAN IDs or the logical address of the recording. When none or several fit, nothing is used until you choose one |
| Variants | A variant can have other values than its ECU. It is never found automatically: a recording rarely has all that is needed for it, and a wrong one gives wrong values without an error. **Automatic** uses what the ECU has for all variants. For a file with only variants, it uses one only if no other fits |
| What is read | DIDs (0x22, 0x2E, 0x2F), also from tables, routines (0x31), snapshots and extended data (0x19 with 0x04, 0x06, 0x10, 0x18, 0x19), and the texts of DTCs |
| Values | Numbers, texts, bits, structures, lists and multiplexers, with linear, rational, stepwise and text conversions. A value that the file calls invalid or not available is shown with these words |
| Data that do not fit | When the length or a fixed value is another one than in the file, the bytes are shown with a note, and nothing is calculated |
| Not read | Conversions with program code (`COMPUCODE`), lists that end with a special value, `DYNAMIC` parameters, and jobs in Java. The dialog says how many parts of a file cannot be read. Their data stay as bytes |
| Mistakes in the file | An element with a mistake is left out and counted. The rest of the file is used |
| Limits | 50 MB, 100 MB unpacked, and 50 seconds for reading. Files with a password are refused |

The files are read with [`odxtools`](https://github.com/mercedes-benz/odxtools) in a process of its own, once for each upload.

##### CDD

For files of CANdelaStudio. An example is [`diagnostics_gateway.cdd`](docs/example/diagnostics_gateway.cdd), which is invented. The format is
not public: what is read follows from the few example files that anybody can get. So compare some values with another tool before you rely
on them, and use a PDX or ODX-D file when you can choose.

| Part | Details |
|---|---|
| Which ECU | As above. A file has CAN IDs when they were entered as attributes of the ECU (`ReqCanId` and `ResCanId`, or `idPhysReq` and `idPhysRes`). The default values of the template are not used. Logical addresses for Ethernet are not read. Otherwise choose the ECU |
| Variants | A variant has everything of the common diagnostics (base variant), and its own. **Automatic** uses only the common diagnostics |
| What is read | DIDs (0x22, 0x2E, 0x2F), routines (0x31), extended data (0x19 with 0x06), and the texts of DTCs with 3 bytes, or with 2 bytes for all failure types. Snapshots are split with the DIDs in them. English texts go first |
| Values | Numbers with and without sign, BCD, floating point, texts, lists, gaps, structures, bits, and data that depend on a value before them. With factor, offset, divisor, limits, tables of texts, and special values such as "not available" |
| Bits | The first bit in the file is the lowest one. In a number of several bytes with the highest byte first, the files do not say where the first bit is, so only the whole number is shown |
| Not read | A divisor together with an offset, masks, other types of data, snapshots that are different for single DTCs, and identifiers with one byte (KWP2000). Their data stay as bytes, and the dialog says how many parts there are |
| Limits | 50 MB, and 50 seconds for reading |

##### CSV

**Save a file to fill in** makes one with the DIDs and DTCs of the recording that no ODX or CDD file describes, with the length where it is certain. Lines without a name are left out when it is read. Example:
[`diagnostics_names.csv`](docs/example/diagnostics_names.csv), and with bits: [`diagnostics_layout.csv`](docs/example/diagnostics_layout.csv).

```csv
type,id,ecu,name,length,factor,offset,unit,signed
DID,0xF40C,0x7E8,Engine speed,2,0.25,0,rpm,no
DID,0xF189,,Software version,4,,,,
DTC,P0301,,Cylinder 1 misfire,,,,,
DTC,C0030-62,0x77C,Brake pressure signals do not agree,,,,,
```

| Rule | Details |
|---|---|
| Format | Separated by commas, semicolons or tabs, in UTF-8, UTF-16 or the code page of Windows. The columns can be in any order, and `type`, `id` and `name` are needed. Other columns, empty lines and lines with `#` at the start are ignored. A decimal comma is possible, except in files separated by commas |
| `id` | Hexadecimal with or without `0x`. Write `0x1E05`, because Excel makes another number of `1E05`. A DTC is `P0301-00`, `0x030100`, or `P0301` for all failure types. The exact one goes first |
| `ecu` | The CAN ID of its requests or its responses, or its logical address on Ethernet. What is for one ECU goes before what is for all |
| Values | Whole numbers of 1 to 64 bits. A line with `factor`, `offset`, `unit`, `signed`, `bit`, `bits`, `order` or `texts` is a number, without them it is text or bytes. Floating point numbers, and a layout that depends on another value, are not possible |
| `byte`, `bit`, `bits` | Where a value is: its first byte (0 is the first one after the DID), its lowest bit (0 is the lowest one of its bytes together), and how many bits it has. Without `byte`, it comes after the value in the line before. Values with bits need `byte`. Without `length`, it has as many bytes as its bits need. Values can share bytes |
| `order` | `motorola` (usual, also `big`): the highest byte first. `intel` (also `little`): the lowest byte first |
| `texts` | `0=Off\|1=On`, with decimal or hexadecimal numbers, up to 1,000. Without `factor`, `offset` and `unit`, the value is a state in the graph. With one of them, numbers without a text are numbers, and those with a text are gaps in the curve |
| Several lines with one DID | The values in it, one after the other, or where `byte` and `bit` say. Only the last one can be without a length |
| A wrong length | The bytes are shown with a note, and nothing is calculated. In a response with several DIDs, the length must fit the next one |
| Limits | 10 MB and 200,000 lines. A file with a mistake is refused, with the number of the line |

#### Trouble codes (DTCs)

![The history of a DTC that was cleared and came back](docs/manual/pictures/dtcs.webp)

**DTCs** puts all responses to service 0x19 together: one row for each DTC of an ECU and of a memory (the usual one, the mirror memory, or
one of the maker). DTCs that had a fault at any time come first. The history only has what is new:

| Entry | When |
|---|---|
| A status | It is another one than before, or the first one after clearing. All sub-functions with a status count, also those for snapshots |
| Not reported any more | A complete list (0x02, 0x0F or 0x17) does not have the DTC, although the tester has asked for a status bit that was set before and that the ECU supports |
| Cleared | A positive response to 0x14 for all DTCs, or for this one, in the same memory |
| A group was cleared | Emissions, safety or a group of the maker. A recording does not say which DTCs belong to it, so they do not count as cleared |

- **Not asked for:** a list for other status bits says nothing about a DTC, and is no change. The same is true when the
  request is not in the recording. Of a damaged response, only the DTCs in it count.
- **With a fault**, and **Back** after clearing: one of the bits testFailed, testFailedThisOperationCycle, pendingDTC, confirmedDTC or testFailedSinceLastClear is set. The bits
  testNotCompleted… are no fault: they are normal after clearing.
- **Limits:** 10,000 DTCs, and of each one 200 entries (fewer when there are very many DTCs) and the last 20 different snapshots and extended data. DTCs without a status
  (0x03 and 0x14 of service 0x19) and those of the OBD services 0x01 to 0x0A are only in **Messages**.

## How it works

![The technology of Meadas](docs/design/pictures/technology.png)

```text
Browser ── Nginx ── FastAPI ── PostgreSQL   files, signals, jobs
                       │  └─── Redis ── Celery workers
                       │                  heavy: unpacking, MF4 and ByteSoup conversion, BLF/ASC indexing
                       │                  checks: automatic checks and documents of the knowledge, by the same workers when nothing heavy waits
                       │                  light: DBC decoding, computed signals, bus health, cleanup
                       └── DuckDB ── Parquet on the local disk
```

| Folder | Content |
|---|---|
| `backend/app/parsers` | MF4/MDF, ByteSoup and BLF/ASC reading. `mdf_frames.py` reads the frames in MF4 files. `bus_frames.py` reads the buses other than CAN |
| `backend/native` | reading and writing of BLF and ASC files, and finding invalid values, in [Rust](backend/native/README.md) |
| `backend/app/decoders` | DBC, ARXML, KCD and SYM files, matching and comparing them, J1939, fast NumPy decoder |
| `backend/app/processing` | indexing, conversion, decoding, formulas, histograms, spectra, bus health, display downsampling |
| `backend/app/query` | charts, probes, statistics, events, tables of samples, trace and export from Parquet |
| `backend/app/services` | uploads, unpacking of ZIP files, jobs, computed signals, automatic checks, folders, sessions of people who work together, trash and cleanup, DBC and ARXML files, the assistant, the source code and the knowledge, feedback, roles, the membership and the numbers for the report |
| `frontend/src/features` | file list and uploads, workspaces, databases, checks, administration, feedback, graph window, workspace, analysis (events, bus health, formulas, table, histogram, spectrum, XY plot, vehicle), assistant and knowledge, source code, trace, working together, guide, user manual, login |

### Uploads

```text
Browser                                        API
fingerprint of the file ──── start ──────────▶ same file ready? → "duplicate"
                                               started before?  → its parts and their checksums
part 1, alone ────────────── PUT + SHA-256 ──▶ checks format and checksum, writes to disk (fsync), then answers
the other parts, in parallel ────────────────▶ the same
                       ───── complete ───────▶ moves the file into place once, queues the job
```

- A part counts only after its checksum was right and it is safely on the disk. Every request can be repeated without harm.
- The fingerprint is the SHA-256 of the size and 1 MiB from the start, middle and end, so it takes no time for 10 GB. It
  only finds candidates: before an upload continues, the browser compares the checksum of every part.
- A video is a row in `measurements` until its `video` job is done. Then it is a row in `videos` with the ID of the upload, and its MP4 file
  is next to the converted data of its recording. `WAITING` means that there is no recording for it yet: the end of each `ingest` job looks for
  such videos. ffmpeg comes with the package `imageio-ffmpeg`, and `IMAGEIO_FFMPEG_EXE` names another one.
- A ZIP is a row in `measurements` until its `unpack` job is done. Each file in it appears as a new row together with its
  `ingest` job, and remembers the ZIP in `archive_id`, `archive_path` and `archive_fingerprint`. A repeated job skips what is there.
- A duplicate is only reported among the files of the same user, so nobody can find out what others have.
- In the browser, the uploads live outside of the pages (`features/files/uploads.ts`). `transfer.ts` moves one file and
  knows nothing about the interface.

Rules worth knowing before changing code:

- Charts may show reduced data. **Probes, statistics, events, tables, histograms, spectra, computed signals and exports always read the original samples.**
- Every color in the interface says something; the list is at the top of `frontend/src/styles.css`. The series colors are only for signals, and those
  of people only for who works together in a session. Those of folders are chosen by people, and only on the page with all files. Those of the feedback say its state and its kind, and are only on its pages. Teal is the color of the tool: the main button, the initials and news of the user, and what is switched on, chosen or on its way. Violet is only for the membership. In the answers of the assistant, four colors say where something comes from: this recording (teal), knowledge (violet), other recordings (dark pink) or source code (olive), always with an icon. They were chosen so that people with a color vision deficiency can tell them apart. Teal and violet have the same hue in both themes. Any other button that only does something has no color, and no color stands without a text or symbol.
  Text has a contrast of 4.5:1 or more, and curves, icons, fields and filled buttons 3:1, as in WCAG 2.2. `frontend/src/colors.test.ts` measures it in both themes.
- **Many requests at once** wait for their turn before they take a thread or a database connection (`core/db.py`), so they cannot block each other. A request gives its
  connection back before its answer is sent. One that receives for long calls `give_back`. A search that only reads gives both back while it waits for the search models (`without_turn`). Each process of the API opens at most 40 connections, so PostgreSQL
  allows 200 (`POSTGRES_CONNECTIONS`).
- **An endpoint that reads many samples** is marked with `@shared` and returns a `Read` (`api/reads.py`): what it does with the database comes first, also the
  check of the access, and the rest is only done once for all who ask the same. `Read.facts` has to name everything that the answer depends on.
- **Unpacked samples** (`query/unpacked.py`) are only a copy for the charts. `series.view` has to give the same with and without them, which `test_unpacked.py` compares.
- **Several PCs can share the data folder.** What only one of them needs is in `storage.unpacked` and `storage.local_tmp`, see [`LOCAL_PATH`](#more-than-one-pc). A file that is then moved to the recordings
  has to be in `storage.tmp`, because this only works on the same disk. `services/ready.py` says whether this PC can answer requests, and `storage/check.py` whether the database and the
  data folder belong together. `test_servers.py` has the tests.
- An API request never opens an original file. If a signal is not converted yet, a job is queued and the API answers 202.
- BLF times are read relative to the start. Absolute epoch seconds in a float are only accurate to about 238 ns.
- **BLF and ASC files are read and written by Rust** (`backend/native`). Where that is not installed, `parsers/can_log.py` and `parsers/can_writer.py` do the same
  with python-can. Change both together. `test_native.py` compares them, also with damaged files.
- **Invalid values are found by Rust too** (`backend/native/src/invalid.rs`). `_Signal` in `processing/checks.py` does the same with NumPy, for the rare signals that Rust leaves out, and where it
  is not installed. Change both together. `processing/native_values.py` decides who checks a signal, and `test_native.py` compares them with random messages.
- **One read for many messages:** most of the time to decode a message is spent on finding its frames in the recording. So a worker that decodes one takes the other
  messages of the recording that wait along (`conversion.take_along`), up to 5 million frames together, and reads their frames at once. Each keeps its own job, so one that fails does not stop the
  others. After a lost worker, each one is read alone.
- **DuckDB does not always keep the order of a file.** `list_contains` with five or more values of `buses.KEY` becomes a join, which mixes the rows. Sort by `frame` or `t_ns` where the order matters.
- `scan.batches` returns the row groups of the frames one by one, and `scan.large_parts` several together, which is faster for work on each message.
- What the AI answers is only a suggestion. It chooses from a numbered list, `ai_signals.py` checks every choice, and nothing is saved before the user confirms it.
- Skills are in `knowledge/skills.py`: those that come with Meadas (`app/skills`), those of a workspace (entries of the knowledge with the kind `skill`), which of them a question can use, and their files. The [design](docs/design/ai-assistant.md#skills) says why they work like this.
- The assistant is in `app/agent`: `runs.py` (questions), `loop.py` (one step after the other), `prompts.py` and `told.py` (what the AI is told), `report.py` (the answer), `asking.py` (when it may ask back, and what it does with the answer), `runner.py` (doing the steps without a browser) and `tools` (what a step can find, one definition for each). Nothing in `services` may import it, which `tests/test_borders.py` checks. `query/contrast.py` compares the time of events with the rest and says what begins first, `query/cause.py` tests a cause, `processing/sensor_check.py` compares the sensors with each other and with physics, `services/evidence.py` keeps what proves a case, `agent/case_draft.py` proposes a case, rules and terms, `agent/skill_draft.py` proposes a skill from wrong answers, `knowledge/domains.py` has the domains of a workspace, and `knowledge/sorting.py` lets the AI choose one. The [design](docs/design/ai-assistant.md) shows how they fit together. A new tool returns text for the AI, and must
  respect **Look only in** and send no samples, frames or names of files. Texts of documents and names are data: the AI can only choose from these steps, and none of them writes anything.
- Tickets are read in `services/jira.py`, and made clear in `services/ticket_text.py`, with the tokens in `services/access_tokens.py`. `tests/fake_jira.py` stands in for Jira, also for the pictures of the manual.
- Source code is in `services/source_code.py` (import, search, reading, who may see it), `services/repositories.py` and `services/git.py` (import from GitHub and Bitbucket), and `processing/code_scan.py` (functions and constants), which signal a variable is in `services/code_links.py`, and what is different between two versions in `services/code_changes.py`. A step of the assistant with code has to put its lines into `places` and `logic`: `hidden` and `without_code` find it there, for people who may not see it.
- Every API endpoint requires a login, set once in `app/main.py`. New queries must go through `find_measurement` or `editable_measurement`.
- Bus findings are counted in the backend (`processing/findings.py`) and listed in the browser (`features/analysis/bus.ts`). The tests of
  both use `findings.fixture.json`, so change them together.
- All buses share the columns of a CAN frame. `domain/buses.py` says what channel and ID mean for each of them, and `shared/buses.ts` does it for
  the browser, so change them together.
- How the signals of the things around the car are found by their names is in `services/around.py`.
- What sensors can say in the vehicle view is listed in `processing/vocabulary.py`, and its names in the mapping file in
  `features/analysis/vehicleInputs.ts`. A test compares both. After a change, write the templates in `docs` again.
- The `jobs` table is the source of truth. Redis only carries job IDs, so a lost or repeated message does no harm. A job that no worker has started after 10 minutes
  is sent again when its queue is empty.
- `cantools` is the reference for the NumPy decoder; the tests compare both on random DBC layouts.

- A session of people who work together is two tables, `live_sessions` and `live_people`, because the API runs in several processes. Every window asks twice a second
  (`features/live/engine.ts`), and each request checks the access again. The engine does not know what people work on: `features/live/live.ts` describes it for a recording,
  and `features/databases/together.ts` for a comparison. What a recording shows is in `features/live/look.ts`, by the names of the
  signals, as in a display. The server does not look into it, so another choice that all should see is only added there. A pointer is a
  part of its lane and the IDs of the signals (`features/live/pointer.ts`), because no two windows have the same size.

Settings are environment variables, listed in `backend/app/core/config.py`: `expire_days` there is `EXPIRE_DAYS` in `.env`.

The tests use their own SQLite database, or the one in `TEST_DATABASE_URL`. They delete all tables in it.

## Not included yet

- A token for the AI that belongs to a team, prices, and a monthly bill for each cost center. The [design](docs/design/teams.md) says how they will work
- Searching for tickets, reading their attachments, and writing the answer into a ticket
- More than one PC. Meadas itself is [prepared](#more-than-one-pc). The [design](docs/design/load-balancer.md) says how to build the rest: a storage of local SSDs that can grow, a reserve, and a load balancer
- Source code from GitLab. Warnings when the version of the code is not the one in the recording
- Several videos of one recording, for example from more than one camera, and their sound
- Files other than pictures in the feedback
- Parking sensors that send one distance for each zone, such as ultrasonic ones. A warning of them can be shown
- A map in the vehicle view, lane lines that are sent as points, and an export as ASAM OSI
- XY plots and formulas over signals of different recordings, and conditions that combine signals of several recordings
- Searching new recordings for a curve that looks similar
- Frames of FlexRay and Ethernet inside MF4 files. Those of CAN and LIN are [read](#frames-in-mf4-files)
- J1939 messages longer than 8 bytes
- LDF and FIBEX files. LIN and FlexRay need an ARXML file for their signals
- Diagnostics on LIN and FlexRay, encrypted DoIP, and extended and mixed addressing on CAN
- Raw Ethernet recordings (PCAP), and the parts of Ethernet that are listed [above](#lin-flexray-and-ethernet)
- MOST and K-Line, and the events of LIN and FlexRay that are no frames, such as wake-up and sleep
