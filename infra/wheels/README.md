# Internal packages

Put the wheel of the ByteSoup reader here before you build the images:

```
infra/wheels/bytesoup_reader-<version>-cp314-cp314-linux_x86_64.whl
```

- `backend.Dockerfile` installs every wheel in this folder, with the libraries that this one needs. The build fails when it cannot be
  loaded.
- Without it, the build works too. The server then refuses `.bs` and `.bytesoup` files and says why.
- For a new version, replace the file, so that only one is here, and build again.
- Git ignores wheels, so that an internal package does not leave the company by accident.

It needs Python 3.14, Linux on x86_64 and glibc 2.38 or later (Debian 13, Ubuntu 24.04).
