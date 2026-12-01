# Deploying to a cloud VM

This guide is for a single small Linux VM (Hetzner Cloud, or AWS EC2 on the free tier). The honeypot must be isolated, so give it a dedicated VM that holds nothing else.

## 1. Create the VM

- Ubuntu 24.04 LTS, 2 vCPU and 4 GB RAM at minimum (OpenSearch needs about 2 GB on its own).
- Add only your SSH public key. Do not enable password login.
- Assign a static public IP.
- Put the VM in a region that matches your GDPR review (for example an EU location).

## 2. Firewall

Allow SSH from your own IP, and the honeypot ports from anywhere. Nothing else.

| Port | Source | Purpose |
|---|---|---|
| 22/tcp | your IP only | SSH |
| 8000-8002/tcp | any | Decoys (via the edge) |
| 5601/tcp | **closed** | Dashboards stay on loopback; use an SSH tunnel |

On Ubuntu with `ufw`:

```bash
sudo ufw default deny incoming
sudo ufw allow from <your-ip> to any port 22 proto tcp
sudo ufw allow 8000:8002/tcp
sudo ufw enable
```

## 3. Harden the host

```bash
sudo apt update && sudo apt -y upgrade
sudo apt -y install unattended-upgrades
# In /etc/ssh/sshd_config: PasswordAuthentication no, PermitRootLogin no
sudo systemctl restart ssh
```

OpenSearch needs a larger memory map limit:

```bash
echo 'vm.max_map_count=262144' | sudo tee /etc/sysctl.d/99-opensearch.conf
sudo sysctl --system
```

## 4. Install Docker and start the stack

```bash
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker "$USER"   # log out and back in afterwards

git clone https://github.com/sandesh-saidapur/ai-agent-honeypot.git
cd ai-agent-honeypot/deploy
cp .env.example .env
python3 -c "import secrets; print(secrets.token_hex(32))"   # paste into CANARY_SEED
```

Then edit `.env`:

- `HONEYPOT_BIND=0.0.0.0` so the edge accepts internet traffic.
- Keep `CANARY_SEED` secret and stable.

Start the stack with the SIEM:

```bash
docker compose --profile siem up -d --build
docker compose ps
```

## 5. Check it works

From your own machine:

```bash
curl -s http://<vm-ip>:8000/healthz   # the edge forwards to chat-api
```

From the VM, look at the logs:

```bash
docker compose logs -f edge
ls /var/lib/docker/volumes/deploy_honeypot-logs/_data/
```

## 6. Open the dashboards through an SSH tunnel

Dashboards are never exposed publicly. From your laptop:

```bash
ssh -N -L 5601:127.0.0.1:5601 <user>@<vm-ip>
```

Then open http://localhost:5601. Create an index pattern `honeypot-events-*` with `@timestamp` as the time field.

## 7. Operating rules

- **Rate limits** are set in `edge/nginx.conf` (5 requests per second per IP, burst 20). Tune them to your traffic.
- **No IP addresses are logged in raw form.** The edge disables its access log, and the decoys store only /24 and /48 networks.
- **Canary alerts** appear as `alert` events in OpenSearch with `rule: canary_reuse`.
- **Do not** add outbound connections from the decoys. The honeypot must not reach out to other hosts.
- **Snapshot the VM** before you change anything, so you can roll back.
- **Keep the seed**: losing or changing `CANARY_SEED` changes every canary token.
