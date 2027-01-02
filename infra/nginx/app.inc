# Shared by http.conf and https.conf.
server_tokens off;
root /usr/share/nginx/html;
access_log /var/log/nginx/access.log numbered;

# One upload chunk is 32 MiB, a DBC file at most 50 MB.
client_max_body_size 64m;
# The addresses of the trace name the messages that were chosen: 12 characters each.
large_client_header_buffers 4 32k;

gzip on;
gzip_types application/json application/javascript text/css image/svg+xml;

add_header X-Content-Type-Options nosniff always;
add_header Referrer-Policy same-origin always;
# The browser talks to Microsoft directly while signing in. blob: is a picture that was chosen for the feedback but is not sent yet.
add_header Content-Security-Policy "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' blob:; connect-src 'self' https://login.microsoftonline.com; frame-ancestors 'none'; base-uri 'none'; form-action 'self'" always;

location /api/ {
    proxy_pass http://api;
    # With the port: the API compares it with the Origin header.
    proxy_set_header Host $http_host;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_set_header X-Request-ID $request_number;
    proxy_read_timeout 120s;
    # Upload chunks go straight to the API instead of a temporary file here.
    proxy_request_buffering off;
    proxy_http_version 1.1;

    # Also the assistant, in ai/analyses and ai/standard, and what the AI writes for the knowledge. Each question to the AI can be asked twice, for up to AI_TIMEOUT each, and for up to 270 s when it writes a report.
    location ~ ^/api/v1/(measurements/[^/]+/ai/|ai/standard/tests/|skills/draft$|knowledge/(answers/[^/]+/draft|domains/propose)$) {
        proxy_read_timeout 600s;
        proxy_pass http://api;
    }

    # A repository with source code is loaded from GitHub or Bitbucket first. services/git.py gives up after 540 s,
    # and then up to 500 MB of text are read. The last step lists all names in them.
    location ~ ^/api/v1/code/(repository/folders|[^/]+/(repository|finish))$ {
        proxy_read_timeout 900s;
        proxy_pass http://api;
    }

    # Nobody should try out here which of many tokens work.
    location ~ ^/api/v1/((ai|jira)/token|ai/copilot/finish)$ {
        limit_req zone=aitoken burst=5 nodelay;
        limit_req_status 429;
        proxy_pass http://api;
    }

    location = /api/v1/auth/login {
        limit_req zone=login burst=10 nodelay;
        limit_req_status 429;
        proxy_pass http://api;
    }
}

location /assets/ {
    expires 1y;
}

# The page names the files of this version, so the browser has to ask for it every time.
# Without this it can go on with an old version after an update.
location / {
    expires -1;
    try_files $uri /index.html;
}
