# Private multi-site deployment

These optional systemd templates keep the [interactive console](../../docs/fleet.md) on loopback. The publishing timer sends a site's aggregate counts, recorded energy, backlog and timestamp to a separate collector over HTTPS. The collector has no remote equipment control endpoint. Use the dedicated hub database on a protected network. Keep raw measurements and individual work orders on the site host.

## Installation assumptions

Use separate Linux hosts with a local `ecu` service account, the repository in `/opt/ecu`, and its Python environment in `/opt/ecu/.venv`. The units expect systemd credential support, a synchronized clock, and a private `/var/lib/ecu` directory owned by the service account. The installed copy must include the built native tools if the interactive console will run there. Replace the sample names and addresses with the approved private site configuration. Keep the two private keys outside the checkout and out of source control.

1. On the hub, use the same service account for the commands below. Provision the displayed per-site secret into the sending host's protected `/etc/ecu/peer.key` as a single line. The secret is distinct from the TLS private key. The hub needs its certificate chain at `/etc/ecu/hub.pem` and its private key at `/etc/ecu/tls.key`. Give only the service manager access to the two key files. Provide the private bind address as `LISTEN=127.0.0.1` in `/etc/ecu/hub.conf` for a same-host trial. Use a private interface approved by your network administrator for cross-host trials.

   ```sh
   python -m lab fleet --db /var/lib/ecu/hub.sqlite user supervisor admin
   python -m lab fleet --db /var/lib/ecu/hub.sqlite peer West
   ```

2. On the site, point the console and the timer at the same existing `/var/lib/ecu/fleet.sqlite`. Register assets under the exact site ID. Put the trusted issuing CA in `/etc/ecu/trust.pem`. Write `/etc/ecu/site.conf` using the actual certificate hostname. The example below is deliberately non-routable.

   ```ini
   SITE=West
   COLLECTOR=https://hub.example.invalid:8843/sites
   ```

3. Verify the units with `systemd-analyze verify deployment/fleet/*.service deployment/fleet/*.timer`. Install `ecu-hub.service` only on the hub. Install `ecu-site-publish.service` and its timer on the sending host. The collector shares the device receiver implementation. Restrict network access to trusted senders. Keep the hub free of device credentials.
4. When approved, reload the service manager on each host, start the hub service, and run one site publish service invocation. Inspect both service journals. Open `python -m lab fleet --db /var/lib/ecu/hub.sqlite serve` locally on the hub, sign in and inspect **Pilot & devices → Site monitoring**. Check the count, time and energy against the sender before enabling the five-minute publishing timer. The displayed energy is a rolling sum across machine windows. Do not add successive summaries together.
5. Stop the timer before removing a site. Revoke with `python -m lab fleet --db /var/lib/ecu/hub.sqlite peer West --revoke`. Enrol a fresh key if restoring the relationship. Protect backups as credentials.

The console flags summaries older than 15 minutes. The collector rejects repeated timestamps, reports more than five minutes old, and reports more than ten seconds ahead. A failed timer run sends a fresh summary at its next interval. It does not reconstruct intermediate snapshots. Tests use loopback TLS, generated keys and a mocked credential-file submission. The unit files were syntax checked. Deployment to a live network remains a site responsibility.
