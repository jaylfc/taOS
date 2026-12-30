### Fixed

- The maintenance step that lets the memory service open its files no longer fails with "Operation not permitted" when that service runs under the installing person's account. It failed on fresh installs, was rolled back safely, and was tried again every time taOS asked for maintenance. Run the installer once more to get the repaired service file; the failed step then runs the next time taOS asks for maintenance, at the earliest ten minutes after the last attempt. To run it at once after that time: `sudo systemctl start taos-maint.service`.
