# Daily Gospel

Fetches the Catholic gospel for each day, drafts a Monday to Sunday week of messages, and sends each one to WhatsApp or Messenger chats after you approve it. You can also write your own messages.

## Run it on your computer

Needs [uv](https://docs.astral.sh/uv/) and Node 24.

```bash
cd backend && cp .env.example .env && uv run manage.py migrate_safely
```

```bash
cd backend && uv run manage.py createsuperuser
```

```bash
cd frontend && npm ci && npm run build
```

```bash
cd backend && uv run manage.py runserver
```

Open http://localhost:8000. Add more users at `/admin/`. There is no public sign-up.

While changing the frontend, run `npm run dev` in `frontend/` next to the backend and open http://localhost:5173. Set `BACKEND_URL` if the backend isn't on port 8000.

Tests: `cd backend && uv run manage.py test`

With Docker instead: `docker compose up --build`, then `docker compose exec web python manage.py createsuperuser`, and open http://localhost:8080.

## How sending works

Meta decides what can be automated, so each chat uses one of two modes.

| Chat | You press send | Automatic, through Meta's API |
|---|---|---|
| WhatsApp group | Opens WhatsApp with the text filled in; you pick the group | Only groups of up to 8 created through the API by an Official Business Account |
| WhatsApp person | Opens their chat with the text filled in | Only within 24 hours of them messaging your business number |
| Messenger group | Copies the text and opens the chat; you paste | Not offered by Meta |
| Messenger person | Copies the text and opens the chat; you paste | Only within 24 hours of them messaging your Page |

- Only approved text can be sent. Editing an approved message turns it back into a draft.
- A message goes to each chat once, even if two people press send together.
- WhatsApp templates, which are needed to start a conversation outside the 24 hours, are not supported.

## Gospel source

Readings come from [Evangelizo / dailygospel.org](https://dailygospel.org), 30 days either side of today. The English text is copyright of the Confraternity of Christian Doctrine, so the notice stays in each message. Check their terms before sending to a large audience. When a day has several Masses (Christmas Eve, for example) the feed picks one, so check those days.

Each draft has a blank for one reflection question about the gospel, "This is our reflection for today", the gospel, and a blank for a reflection of about 100 words. Fill in both blanks before approving; a draft that still has one can't be approved.

Next week is drafted every Saturday at 06:00. You can also press "Prepare this week" at any time.

## Deploy to AWS Lightsail (one small server)

The cheapest way to run this on AWS: the app, PostgreSQL and HTTPS share one server. Needs Docker and the AWS CLI signed in to your account (`aws login`).

```bash
AWS_REGION=us-east-1 DOMAIN_NAME=gospel.example.com TIME_ZONE=America/Toronto infra/lightsail/deploy.sh
```

1. The first run shows the monthly price, asks before creating the server, then prints a DNS record.
2. Add that record where your domain is managed. On Cloudflare, choose "DNS only".
3. Run the same command again. It builds the app, sends it to the server and starts it.
4. Create your user with the command it prints.

- **Updating:** run the same command again. The site is down for a few seconds.
- **More memory:** `BUNDLE=small_3_0` creates a 2 GB server. It only applies when the server is created.
- **Automatic sending:** fill in `/opt/daily-gospel/.env` on the server, then deploy again.
- **SSH:** the key is `~/.ssh/lightsail-daily-gospel`. Keep a copy; new deploys need it. The Lightsail console can also open a terminal in the browser.
- **Backups:** the database is dumped every night to `/opt/daily-gospel/backups` (14 days), and Lightsail takes a daily snapshot of the whole server (the last 7). Deleting the server deletes its automatic snapshots, so make a manual one first.
- **Scheduled jobs' output:** `sudo journalctl -t daily-gospel` on the server.

## Deploy to AWS with autoscaling (Docker on ECS Fargate)

Needs Docker and the AWS CLI signed in to your account (`aws login`). This creates a load balancer, HTTPS certificate, PostgreSQL database and autoscaling containers, all of which are billed.

```bash
AWS_REGION=us-east-1 DOMAIN_NAME=gospel.example.com HOSTED_ZONE_ID=Z123 infra/deploy.sh
```

- **Domain in Route 53:** pass `HOSTED_ZONE_ID` and DNS is set up for you.
- **Domain elsewhere:** leave it out. The first deploy waits until you add the validation record shown in AWS Certificate Manager. Afterwards, point the domain at the `LoadBalancerAddress` output with a CNAME.
- **Scaling:** `MIN_TASKS` and `MAX_TASKS` (default 1 and 4).
- **Updating:** run the same command again.
- **Automatic sending:** fill in the secret shown as `MetaSecretArn` in Secrets Manager, then deploy again.
- **Deleting:** turn off deletion protection on the database first. A final snapshot is kept.

Create the first user (needs the AWS CLI Session Manager plugin), using the names the deploy printed:

```bash
aws ecs execute-command --interactive --cluster CLUSTER --container web --task "$(aws ecs list-tasks --cluster CLUSTER --service-name SERVICE --query 'taskArns[0]' --output text)" --command "python manage.py createsuperuser"
```

## Deploy to Kubernetes (EKS or any cluster)

Use this instead of the section above if you already run a cluster. It needs a PostgreSQL database, metrics-server, and the AWS Load Balancer Controller for `ingress.yaml`.

1. Build the image for your nodes' architecture and push it to a registry.
2. Copy `k8s/secret.example.yaml` to `k8s/secret.yaml` and fill it in.
3. Set the image in `kustomization.yaml`, the domain in `config.yaml` and `ingress.yaml`, and the certificate in `ingress.yaml`.
4. Run `kubectl apply -k k8s`.

It scales from 2 to 10 pods on CPU use.
