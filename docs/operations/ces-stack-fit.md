# CES stack fit: where to run the squad

Status: environment-specific recommendation. Based on the live GKE state and the
`ces-ai-kb` stack snapshot. A GKE playground smoke is deployed; no production deployment is
approved.

Date: 2026-11-28.

## Verdict

**Pilot on GKE playground `abs-ces-n8n`. Promote to GKE production `abs-ces-prod-gke`
only after evidence. Do not deploy this squad to AgentCore. Do not adopt kagent for it.**

Reasons:

- The CES platform is already GKE-first: Traefik, cert-manager, External Secrets, GitLab
  runners, Artifact Registry, LiteLLM, Langfuse, Backstage and Temporal.
- The repository already ships a Helm chart for exactly this shape.
- Playground has more spare CPU/memory than production and already hosts experimental agent
  platforms; it is the right place for a pilot.
- Production has Temporal 1.32.2, which is the durable execution layer the current squad
  lacks. It does not need kagent or AgentCore.
- AgentCore already hosts the existing CES fleet (`ces-ai-agents`, Richard). A second
  AgentCore fleet would duplicate orchestration, auth, telemetry and VCS publication.
- kagent 1.0 is installed in playground, but it is a CNCF Sandbox project, has no Ingress
  configured there, and its BYO contract is A2A gRPC, not this image's HTTP contract.

## 1. Live CES environment snapshot

Observed read-only on 2026-11-28.

| Item | Playground `abs-ces-n8n` | Production `abs-ces-prod-gke` |
| --- | --- | --- |
| Project | `abs-digital-playground` | `abstract-ces` |
| Kubernetes | 1.36.4, RAPID | 1.35.8, REGULAR |
| Nodes | 3× `e2-standard-2`-class XL + 1 CI spot; 8 vCPU / ~30 GiB each | 3× `n2-standard-4` general + NAP `e2-standard-4`; 4 vCPU / 16 GiB each |
| Ingress | Traefik, class `traefik`, static LB `34.79.180.243` | Traefik, class `traefik` |
| TLS | cert-manager, `letsencrypt-prod` | cert-manager, `letsencrypt-prod` |
| Secrets | External Secrets, `gcp-secret-manager` | External Secrets, `gcp-secret-manager` |
| LLM gateway | not local; use production `llm-gw.ces.abssrv.it` with a dedicated team key | LiteLLM in `litellm`, service `litellm.litellm.svc:4000`, public `llm-gw.ces.abssrv.it` |
| Observability | Langfuse decommissioned; do not use staging hostname | Langfuse + OTel collector `otel-collector.litellm.svc:4318` |
| Durable workflows | no Temporal namespace | Temporal 1.32.2 in namespace `temporal` |
| kagent | controller/UI 1.0.0, WorkerPool `kagent-default` (gVisor), no Ingress | not installed |
| Agent Sandbox | controller installed, CRDs `sandboxes.agents.x-k8s.io`, `RuntimeClass` `gvisor` and `microvm` | not installed |
| Existing agents | `agentsquad` namespace (agent-worker, index-service, Postgres, Redis) | existing CES fleet is on AWS AgentCore, not this cluster |
| CI runner | `ces-playground` | `gitlab-runner-prod` |
| Registry example | GitLab `cr.az.abssrv.it/innovation/ai-workspace/the-office-ai-squad` | `europe-west1-docker.pkg.dev/abstract-ces/containers/...` |

Notes:

- Production general capacity is small: three `n2-standard-4` nodes. Six agent pods with
  the chart defaults fit, but `pam` sandbox builds can trigger NAP scale-up and cost.
- Playground has a CI spot node and more headroom, but it is a shared experimental cluster
  with many unrelated workloads. Do not use it for production credentials.
- `kagent` 1.0.0 is installed in playground but has no Ingress and is not part of the
  production platform. Treat it as an experiment, not a dependency.

## 2. Where each piece fits

| Need | CES location | Notes |
| --- | --- | --- |
| Agent workloads | GKE playground, new namespace `code-squad` | First pilot; no production credentials |
| Production agents | GKE `abs-ces-prod-gke`, namespace `code-squad` | Only after dry-run/pilot evidence |
| LLM | LiteLLM | Playground uses production gateway with a scoped key; production uses in-cluster Service |
| Secrets | External Secrets + GCP Secret Manager | Create `code-squad-secrets`; do not commit values |
| Ingress / TLS | Traefik + cert-manager | `ingress.className: traefik`; issuer `letsencrypt-prod` |
| Image registry | GitLab Container Registry | Build/push in GitLab CI or locally; do not depend on GHCR |
| Durable jobs | Temporal in production | Not used by code yet; add worker/activity integration later |
| `pam` sandbox | Kubernetes Job; later Agent Sandbox/gVisor | Current Job backend is the shortest path |
| Observability | Langfuse/OTel in production | Playground has no active Langfuse; use production collector only if network allows |
| Catalog | Backstage production | Registration possible; the `http` invoker may need a plugin change |
| kagent | not used | No need for a second agent control plane |

## 3. Recommended deployment sequence

### Phase 1: playground smoke, no credentials

- Namespace `code-squad`, one `michael`, no webhook, no posting.
- Use `kubectl port-forward` for the request.
- Use a scoped LiteLLM virtual key; do not copy the production master key into the cluster.
- Use `networkPolicy.enabled: false` only on this disposable smoke, never with real
  credentials.
- Exit: real change request returns findings; `/ready` green; zero writes.

### Phase 2: playground dry-run pilot

- Enable `jim`, `angela`, `dwight`; keep `pam` advisor-only.
- Keep `post: false`; trigger manually or from a CI job.
- Use the `ces-playground` runner, GitLab Container Registry and a scoped LiteLLM team key.
- Run 20–50 real MRs; compare with human review.
- Exit: recall/false-blocker baseline acceptable; no safety incident; no duplicate comments.

### Phase 3: production publisher

- Namespace `code-squad` in `abs-ces-prod-gke`.
- Enable `michael` only as publisher; human merge remains.
- Use External Secrets for VCS/LLM/webhook secrets, Traefik Ingress with exact webhook
  paths and `letsencrypt-prod`.
- Keep one `michael` replica until Redis or a durable job layer is configured.
- Exit: no duplicate statuses/comments; incomplete ratio and p95 within budget.

### Phase 4: durable jobs and `pam`

- Add Temporal worker/activity or an external queue around invocation; do not rely on
  Starlette background tasks across pod restarts.
- Enable `pam` with the Kubernetes sandbox in a restricted namespace; then evaluate
  `RuntimeClass: gvisor` or Agent Sandbox for stronger isolation.
- Exit: restart/rollout does not lose a job; sandbox is destroyed; no secret exposure.

## 4. CES-specific values

### Playground smoke

```yaml
# sketch, replace placeholders and confirm the internal registry path
image:
  repository: europe-west1-docker.pkg.dev/abs-digital-playground/REPO/code-squad
  tag: "0.1.0"

llm:
  baseUrl: https://llm-gw.ces.abssrv.it/v1
  apiKeySecret:
    name: code-squad-secrets
    key: llm-api-key

secrets:
  existingSecret: code-squad-secrets

api:
  tokenSecret:
    name: code-squad-api
    key: api-token

webhooks:
  gitlab:
    enabled: false
  github:
    enabled: false

ingress:
  enabled: false

networkPolicy:
  enabled: false

sandbox:
  enabled: true
  namespace: code-squad-sandbox
  image: europe-west1-docker.pkg.dev/abs-digital-playground/REPO/code-squad-sandbox-node:0.1.0

agents:
  michael:
    replicas: 1
```

### Playground/production pilot

```yaml
image:
  repository: europe-west1-docker.pkg.dev/abs-digital-playground/REPO/code-squad
  tag: "0.1.0"

llm:
  baseUrl: https://llm-gw.ces.abssrv.it/v1

secrets:
  existingSecret: code-squad-secrets

vcs:
  provider: gitlab
  baseUrl: https://gitlab.az.abssrv.it

ingress:
  enabled: true
  className: traefik
  host: code-squad.ces.abstractstaging.it
  tls:
    - hosts:
        - code-squad.ces.abstractstaging.it
      secretName: code-squad-staging-tls
  annotations:
    cert-manager.io/cluster-issuer: letsencrypt-prod

networkPolicy:
  enabled: true
  ingressControllerNamespaceSelector:
    kubernetes.io/metadata.name: traefik
  llmGatewayCIDRs:
    - <LiteLLM load-balancer CIDR>
  vcsCIDRs:
    - <GitLab CIDR>
  kubeAPIServerCIDRs:
    - <GKE control-plane CIDR>

agents:
  michael:
    replicas: 1
```

Production changes:

- Use `ingress.host: code-squad.ces.abssrv.it`, production TLS secret, and the production
  GitLab Container Registry path for the image.
- Use `llm.baseUrl: http://litellm.litellm.svc:4000/v1` only after the NetworkPolicy can
  select the `litellm` namespace/pods. The chart currently exposes CIDR-only LLM egress;
  until that is extended, use the external gateway URL plus its CIDR, or disable the
  NetworkPolicy for the pilot. Do not use a broad Pod/Service CIDR in GKE Dataplane V2.
- Use `otel.endpoint: http://otel-collector.litellm.svc:4318` only with an equivalent
  namespace selector; the chart's `otlpCIDRs` is CIDR-only.
- Use External Secrets, not a plain Secret, for production. The existing
  `gcp-secret-manager` store is the pattern to follow.
- Keep `michael` at one replica unless Redis is added. The chart already fails on
  `michael` replicas > 1 or HPA without `sessionStore.url`.
- Do not enable both this squad and Richard on the same MR. Use one publisher path, or run
  this squad in dry-run while the existing fleet remains authoritative.

## 5. Gaps to close before production

1. **GitLab Container Registry CI.** `.gitlab-ci.yml` builds but does not push. Add a push
   to `cr.az.abssrv.it` and pin the digest. Use the `ces-playground` or `ces-prod` runner.
2. **Traefik profile.** Set `ingress.className: traefik`, cert-manager issuer, and
   `networkPolicy.ingressControllerNamespaceSelector` to the `traefik` namespace.
3. **In-cluster LLM/OTel selectors.** The chart's `llmGatewayCIDRs` and `otlpCIDRs` cannot
   express “allow the `litellm` namespace” and GKE Dataplane V2 forbids Pod/Service IPs in
   `ipBlock`. Add namespace/pod selector support, or use external endpoints with CIDRs.
4. **Temporal integration.** Temporal 1.32.2 exists in production but the squad still uses
   in-process background tasks. Add a worker/activity path before promising durable jobs.
5. **Sandbox isolation.** `pam` uses a Kubernetes Job. GKE has `RuntimeClass: gvisor`; the
   chart/backend does not expose `runtimeClassName`. Agent Sandbox is installed in
   playground but not wired into the `Sandbox` protocol. Add one only after measuring the
   need for stronger isolation or warm pools.
6. **Observability.** Playground Langfuse is decommissioned. Use production Langfuse/OTel
   only if cross-environment traffic is allowed; otherwise deploy a local collector.
7. **Backstage.** Catalog registration is possible, but the current `http` runtime is not
   an invoker in the existing plugin. Do not promise a Backstage invoke button without the
   backend module.
8. **Duplicate fleet.** Existing `ces-ai-agents` covers review, merge gate, issue quality,
   autonomous development and KB work. Decide whether this squad is a challenger,
   replacement, or a narrow experiment before enabling production webhooks.

## 6. What not to do

- **Do not deploy this squad to AgentCore.** The existing CES fleet is already there;
  duplicating it means two auth paths, two trace stores, two publication paths and two
  operational models. The AgentCore migration also still has the HTTP/A2A, secret,
  specialist and sandbox gaps.
- **Do not use the playground kagent 1.0 as the runtime.** It is a CNCF Sandbox project,
  installed in playground without an Ingress; its BYO contract is A2A gRPC on port 80 and
  `/readyz` 8081, not this image's HTTP `/invocations`.
- **Do not run `pam` with the local sandbox in a shared cluster.** Use the Kubernetes Job
  sandbox and a restricted namespace.
- **Do not let this squad and Richard both publish to the same MR.** Pick one publisher.
- **Do not use the production LiteLLM master key in playground.** The CES KB records that
  the production gateway rejects the playground project master key; use a scoped team key.

## 7. Recommendation in one line

Run the **pilot in `abs-ces-n8n`**, keep it **internal and dry-run**, promote to
**`abs-ces-prod-gke`** only after evidence, and use **Temporal** there for durable work.
Keep the current Helm chart and the existing CES LiteLLM/External Secrets/Traefik stack.
Do not add AgentCore or kagent for this squad.

## 8. Validation performed

The playground smoke is live, not just planned:

- six Deployments ready in `code-squad` on image `code-squad:0.1.3`;
- images pulled from GitLab Container Registry with `code-squad-registry` pull Secrets;
- TC-001 (`ai-code-quality-demo!2`) passed: `status=complete`, `verdict=comment`, two
  minor `darryl` findings, zero external writes;
- fixes found during the test: GitLab diff pagination at `per_page=20`, strip of the
  Secret-derived LLM key newline, release of `failed` idempotency claims;
- the large `abs-test-flow!61` remains a long-context stress case: it produced three real
  `dwight` findings but hit the 400k token ceiling and 600s timeout before a complete result.

Not done: production namespace, Traefik Ingress, strict NetworkPolicy, Temporal worker,
`pam` implementer, Backstage invocation. Those remain pilot/production work.

## Sources

- CES KB: [production environment](https://gitlab.az.abssrv.it/innovation/ces-ai-kb/-/blob/main/ambienti/produzione.md),
  [playground environment](https://gitlab.az.abssrv.it/innovation/ces-ai-kb/-/blob/main/ambienti/playground.md),
  [agent fleet](https://gitlab.az.abssrv.it/innovation/ces-ai-kb/-/blob/main/agenti/flotta-agentcore.md),
  [Richard](https://gitlab.az.abssrv.it/innovation/ces-ai-kb/-/blob/main/agenti/richard.md).
- Live read-only cluster inspection on 2026-11-28: GKE contexts
  `gke_abs-digital-playground_europe-west1_abs-ces-n8n` and
  `gke_abstract-ces_europe-west1_abs-ces-prod-gke`; no Secret values read.
- Repository: [GKE playground assessment](gke-playground-assessment.md),
  [Kubernetes agent platform assessment](kubernetes-agent-platforms-assessment.md),
  [AgentCore gap study](agentcore-dark-factory-gap.md),
  [Helm chart](../deployment/helm.md).
