### Fixed

- The maintenance step that lets the memory service open its files no longer fails with "Operation not permitted" when that service runs under the installing person's account. It failed on fresh installs, was rolled back safely, and was tried again every time taOS asked for maintenance. Run the installer once more to get the repaired service file; a failed step is then repeated by itself.
