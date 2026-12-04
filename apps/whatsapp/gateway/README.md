# M0a — run OpenWA and link your number

Run these on your server. You need Docker with the compose plugin and about 1 GB of free RAM per linked account.

```bash
cd gateway
cp .env.example .env
sed -i "s/change-me/$(openssl rand -hex 32)/" .env     # macOS: sed -i ''
docker compose up -d
docker compose ps                                      # wait until STATUS says (healthy), ~30-60 s
curl -s http://127.0.0.1:2785/api/health/ready         # JSON with "status":"ok"
```

If the container keeps restarting, run `docker compose logs openwa`. OpenWA deliberately refuses to start when `API_MASTER_KEY` is still `change-me` or shorter than 32 characters.

Set the admin key in your shell (it's read from `.env`, never typed in a URL):

```bash
export KEY=$(grep API_MASTER_KEY .env | cut -d= -f2)
API=http://127.0.0.1:2785/api
```

## 1. Create and start a session

```bash
curl -s -X POST $API/sessions -H "X-API-Key: $KEY" -H 'Content-Type: application/json' \
  -d '{"name":"me"}'
# → note the "id" in the reply
SID=<id from above>
curl -s -X POST $API/sessions/$SID/start -H "X-API-Key: $KEY"
```

## 2. Link your phone (pick one)

**QR:** OpenWA's dashboard at `http://127.0.0.1:2785/` shows the QR (open it in a browser on the server, or through an SSH tunnel: `ssh -L 2785:127.0.0.1:2785 server`). On your modern phone: WhatsApp → Settings → Linked devices → Link a device.

**Phone number:**
```bash
curl -s -X POST $API/sessions/$SID/pairing-code -H "X-API-Key: $KEY" \
  -H 'Content-Type: application/json' -d '{"phoneNumber":"31612345678"}'
```
On your phone: WhatsApp → Linked devices → Link a device → *Link with phone number instead* → type the code.

Check the session state. It goes `initializing` → `qr_ready` → `authenticating` → `ready`:
```bash
curl -s $API/sessions/$SID -H "X-API-Key: $KEY"
```

## 3. Done when

```bash
# a message lands on another phone of yours (number + @c.us)
curl -s -X POST $API/sessions/$SID/messages/send-text -H "X-API-Key: $KEY" \
  -H 'Content-Type: application/json' -d '{"chatId":"31612345678@c.us","text":"hello from M0"}'

# your real chats come back
curl -s "$API/sessions/$SID/chats?limit=5" -H "X-API-Key: $KEY"
```

Both work → M0a is done. Exact field names can change between OpenWA versions; Swagger at `http://127.0.0.1:2785/api/docs` is the reference for your pinned version.
