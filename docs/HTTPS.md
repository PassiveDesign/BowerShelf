# HTTPS

## Why a phone needs it

Browsers allow offline pages, the camera and installing to the home screen only over HTTPS, or on
`localhost`. BowerShelf works over plain HTTP on your own network in a browser tab, but a phone will
need HTTPS for those things. It also keeps your password and session private on the way.

The certificate must be one the phone trusts. A phone that shows a warning will not install the app.

BowerShelf does not do TLS itself. Put a reverse proxy in front of it.

## What the proxy must do

1. Hold a certificate for the name you use, here `bowershelf.example.test`.
2. Pass the `Host` header unchanged, **including the port**. Every change is checked against it, so a
   proxy that rewrites it gets `403` on each save.
3. Send `X-Forwarded-Proto` and `X-Forwarded-For`.
4. Allow request bodies of 30 MB, for photo upload.

A download of everything can take minutes on a large collection, so do not set the proxy a short time limit
for reading a reply.

## nginx

```nginx
server {
    listen 443 ssl;
    server_name bowershelf.example.test;

    ssl_certificate     /etc/nginx/certs/bowershelf.crt;
    ssl_certificate_key /etc/nginx/certs/bowershelf.key;

    # nginx allows only 1 MB by default, which refuses most photos.
    client_max_body_size 30m;

    location / {
        proxy_pass http://bowershelf:8485;
        # $http_host keeps the port; $host drops it and saves then fail with 403.
        proxy_set_header Host              $http_host;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header X-Forwarded-For   $proxy_add_x_forwarded_for;
    }
}
```

## Caddy

Caddy gets a certificate by itself, keeps `Host` and sends the forwarded headers already.

```caddy
bowershelf.example.test {
    request_body {
        max_size 30MB
    }
    reverse_proxy bowershelf:8485
}
```

## Tell BowerShelf about the proxy

Set `BOWERSHELF_TRUSTED_PROXIES` to the address or network the proxy connects from, as seen by the
container. Several are separated by commas.

Without it the forwarded headers are ignored. The session cookie is then not marked `Secure`, and
everyone appears to come from the proxy's one address, so a few wrong passwords by one person
limit sign-in for the whole house.

Set it to the proxy only. Anyone at a trusted address can claim to be anywhere else.

## Install it on a phone

1. Open `https://bowershelf.example.test` in the phone's browser and sign in.
2. In Chrome on Android, open the menu and choose **Add to Home screen** or **Install app**.
3. Open BowerShelf from the home screen and wait for **Up to date** on the home page.

## The camera

Scanning uses the browser's own barcode reader where there is one, as in Chrome on Android, and otherwise a
reader that BowerShelf supplies, as in Firefox. Nothing is fetched from anywhere else. The first time, the
browser asks to use the camera. If you refuse, or there is no camera, type the number under the bars. The
permission can be changed in the browser's site settings.

If your proxy sets its own `Content-Security-Policy`, it must allow `script-src 'self' 'wasm-unsafe-eval'`.

## Check it

1. `https://bowershelf.example.test/api/health` shows the version.
2. Sign in, change something and save. A `403` saying the request did not come from BowerShelf means
   `Host` is not passed unchanged.
3. In the browser's developer tools, the `bowershelf_session` cookie is marked `Secure`. If not,
   `BOWERSHELF_TRUSTED_PROXIES` does not match the proxy.
4. Upload a photo from a phone. A `413` means the proxy's body limit is too low.
