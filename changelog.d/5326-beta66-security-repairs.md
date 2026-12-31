### Security

- A token that this controller never signed is refused at the door, before any part of taOS works on the request.
- Household members see only the browser sessions of agents they may use. Administrators still see all.
- An agent can ask only for the list of its own tools, not for that of another agent.
- The optional image server for machines without a graphics card (`sdcpp_server`) listens on the machine itself, unless `SDCPP_HOST` names another address.
- The browser worker listens on the one address the controller calls, no longer on all of them, and does not start on a network address without a shared secret.

### Upgrade notes

- Nothing to set on a normal install.
- Only if you start the browser worker by hand: set `TAOS_BROWSER_WORKER_TOKEN` to the same long random secret (plain letters and digits) for the worker and for the controller, then restart both. Leave `--auth-token` out of the command, it would be used in place of the variable.
- Only if you start `sdcpp_server` by hand for other machines: set `SDCPP_HOST`, and put a firewall in front of it.
