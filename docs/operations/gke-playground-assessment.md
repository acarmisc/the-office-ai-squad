# GKE playground deployment assessment

Status: reassessment of the [AgentCore gap study](agentcore-dark-factory-gap.md). This page
does not approve a dark-factory deployment; it identifies the shortest path to a real pilot.

Date: 2026-11-27. Sources checked on that date.

## Verdict

**GKE playground is the better next target for this repository.**

The repository is already Kubernetes-native:

- one image, one Deployment and Service per agent;
- service DNS for `michael` to specialists;
- ConfigMaps and Secrets;
- Kubernetes-Job sandbox for `pam`;
- Helm chart, NetworkPolicy, RBAC, Pod Security, probes and HPA.

AgentCore required replacing or adding six platform layers. GKE requires **configuration
and a small number of chart additions**, not a new execution model.

The AgentCore P0 list mostly disappears:

| AgentCore P0 | GKE status |
| --- | --- |
| `/ping` must return `Healthy` / `HealthyBusy` | Kubernetes liveness accepts HTTP 200; current `/ping` works |
| 15-minute synchronous request timeout | No AgentCore timeout; Ingress timeout is configurable |
| Webhook ingress missing | Existing Ingress path for `/webhooks/*`; needs DNS, TLS and controller |
| Specialist runtime ARN/client missing | Existing service DNS and `ORCHESTRATOR_SPECIALIST_URLS` work |
| Secrets Manager provider missing | Kubernetes Secret provider already works |
| ConfigMap hot reload missing | ConfigMaps and hot reload already work |
| `pam` sandbox backend missing | Kubernetes Job sandbox already exists |
| ECR/runtime/endpoint IaC missing | Helm chart exists; only registry and values needed |

Remaining blockers are **deployment configuration and operational hardening**, not a
rewrite. The main ones are ingress/TLS, NetworkPolicy values, sandbox namespace/RBAC,
Artifact Registry, durable async jobs and GKE-specific observability.

A reasonable expectation is:

- **days** to a smoke deployment with `pam` sandbox disabled or local;
- **1–3 weeks** to a dry-run review pilot with one real project;
- **3–6 weeks** to a controlled `pam` implementer pilot;
- additional work before any dark lane: durable jobs, evaluation, policy and rollback.

These are indicative, not commitments.

## Validation boundary

No live GKE cluster was used for this assessment. The conclusions come from the chart and
application code in this repository, plus the GKE documentation listed at the end. The
chart has not been installed against a real GKE API server, and the NetworkPolicy,
Ingress and Autopilot resource behaviour must be verified in the first smoke. Treat the
values sketches below as starting points, not as tested deployment profiles.

## 1. Assumptions

Two GKE flavours are evaluated:

| Flavour | Assumption |
| --- | --- |
| GKE Standard | A normal zonal/regional cluster, node pools managed by the team, CNI can enable GKE Dataplane V2 or Calico |
| GKE Autopilot | GKE manages nodes; built-in Pod Security; Dataplane V2 network policy by default; `pods/exec` is available |

Playground means:

- disposable or low-criticality cluster;
- no production data or production credentials in the cluster;
- no SLA, no multi-tenant guarantees;
- one `michael` replica at first;
- public webhook endpoint only if it is protected by signatures and a test bot identity;
- no auto-merge.

If the cluster is GKE Autopilot, check the current Autopilot restrictions before installing
third-party ingress controllers or sandbox images. The chart workload is compatible with
restricted Pod Security: non-root, read-only root filesystem, no capabilities,
`RuntimeDefault` seccomp, no `hostPath`, no privileged containers. The sandbox Job uses
`pods/exec`, which Autopilot supports.

## 2. What works without application code changes

The following are already aligned with GKE:

| Concern | Current implementation | GKE fit |
| --- | --- | --- |
| Container contract | `POST /invocations`, `GET /ping`, port 8080, non-root, `tini` | Works |
| Health | `/ping` returns HTTP 200; `/ready` checks spec load | Kubernetes probes work as-is |
| Multi-agent routing | `michael` calls `code-squad-<id>` Services | Works; no AgentCore runtime client needed |
| Auth | Shared bearer token; webhook signatures | Works; replace with stronger identity later |
| Secrets | `/var/run/secrets/squad` from a Kubernetes Secret | Works natively |
| Config | ConfigMap mounted at `/etc/squad`; hot reload | Works natively |
| Findings/publishing | VCS API through `VcsProvider` | Works; needs egress |
| `pam` sandbox | Kubernetes Job with Role in sandbox namespace | Works if namespace, image, RBAC and egress are configured |
| `darryl` | Read-only Kubernetes API via ServiceAccount | Works in namespaced mode; avoid cluster-wide in playground |
| Metrics | Prometheus `/metrics` on every agent Service | Works with Prometheus Operator; GKE managed collection needs a `PodMonitoring` resource |
| Async job | `202` + in-process background task; memory or Redis | Works within one pod; restart/eviction still loses the job |
| Image | Multi-arch build, ARM64 and AMD64 | GKE nodes can run it; build/push to Artifact Registry or GHCR |

This is the important difference: AgentCore forced a **port** of the orchestration layer;
GKE keeps the existing one.

## 3. Gap matrix for GKE

Severity: **P0** prevents a first smoke; **P1** prevents a real pilot or production
operation; **P2** prevents a dark-factory lane.

| # | Area | Current | GKE requirement | Gap | Severity |
| --- | --- | --- | --- | --- | --- |
| 1 | Image registry | GHCR release images; chart defaults to GHCR | Artifact Registry or GHCR pull credentials; node/pod identity | Mirror or grant pull; pin digest | P1 |
| 2 | Ingress/TLS | Ingress template for webhook paths, disabled by default | Controller (`ingress-nginx` or GCE), public DNS, certificate | Install controller, set host/TLS, choose class | P1 |
| 3 | NetworkPolicy | Default deny; CIDR allow-lists; ingress selector defaults to `ingress-nginx` | Dataplane V2/Calico enforcement; LB health-check source; Kube API CIDRs | Configure CIDRs or use nginx; add health-check/metadata rules | P1 |
| 4 | Sandbox | Kubernetes Job, Role in sandbox namespace | Namespace must exist with restricted Pod Security; image; API-server egress; package/VCS egress | Create namespace, set sandbox values, allow API and registry egress | P1 |
| 5 | Secrets | One Secret mounted into every pod | Kubernetes Secret works; split by agent is still better | Keep for playground; split before production | P1 |
| 6 | `darryl` RBAC | Namespaced Role or cluster-wide ClusterRole | Playground may lack cluster-scoped permissions; target namespaces may not exist | Disable cluster-wide, set `allowedNamespaces: []` or create namespaces | P1 |
| 7 | Async durability | In-memory/Redis job store; Starlette background task | Pod restart/eviction loses the task; rollout terminates long jobs | External queue/worker or accept no durable jobs; Redis for multi-replica | P1 |
| 8 | `michael` replicas | Chart fails if replicas > 1 and no `sessionStore.url` | HPA/rolling updates need shared state | One replica for pilot, or Redis/Memorystore; durable queue later | P1 |
| 9 | Observability | ServiceMonitor for Prometheus Operator; OTLP optional | GKE managed Prometheus uses `PodMonitoring`; Cloud Logging/Monitoring | Install kube-prometheus-stack or add `PodMonitoring`; set retention | P1 |
| 10 | Workload Identity | ServiceAccount annotations supported globally | If Google APIs/Secret Manager CSI used, metadata-server egress must be allowed | Not needed for Kubernetes Secret pilot; add metadata egress later | P2 |
| 11 | Autopilot resources | Requests/limits set per agent and sandbox | Autopilot may adjust requests/ratios and adds defaults; pods can be evicted | Verify requests, ephemeral storage, burst settings, quotas | P1 |
| 12 | Long sync requests | `/invocations` not exposed through Ingress by default; webhooks return 202 | GCLB backend timeout is configurable; direct sync may hit default timeout | Keep `/invocations` internal; use async or BackendConfig timeout | P1 |
| 13 | Cluster lifecycle | One pod per agent; PDB/HPA available | Playground may be deleted; node upgrades/evictions interrupt jobs | Treat as disposable; no dark lane on playground | P1 |
| 14 | Dark-factory controls | No auto-merge; no external policy engine; evaluation is offline | Need durable queue, evaluator gate, policy, rollback, audit | Process/product work, not GKE work | P2 |

There is **no AgentCore-style P0 code gap**. The first smoke can fail on values, not on the
application contract.

## 4. Standard vs Autopilot

| Area | GKE Standard | GKE Autopilot |
| --- | --- | --- |
| Node management | Team manages node pools and upgrades | GKE manages nodes; per-Pod billing |
| NetworkPolicy | Must enable Dataplane V2 or Calico; verify enforcement | Dataplane V2 network policy by default |
| Pod Security | Configure namespace labels; chart is compatible | Built-in stricter admission; chart compatible |
| `pods/exec` for sandbox | Available | Available |
| Privileged/hostPath | Possible, but chart does not use them | Blocked by default; chart does not need them |
| Cluster-scoped RBAC | Team can create ClusterRole with permission | Namespaced roles are safer; cluster-wide may be constrained |
| Ingress | Install nginx or use GCE Ingress | Same; nginx install must fit Autopilot |
| Resource tuning | Full control | Autopilot may adjust requests/ratios; requests matter for cost |
| Best use | Controlled pilot, custom networking, `darryl` cluster reads | Fast, low-ops playground; pilot with `darryl` disabled or namespaced |

For a first pilot, **Autopilot + nginx Ingress + one `michael` replica + namespaced/disabled
`darryl`** is the least operational work. For a dark-factory candidate, use a dedicated
Standard cluster or a production-grade Autopilot cluster with explicit network, queue and
observability controls.

## 5. Recommended GKE pilot shape

```text
Internet
  -> nginx Ingress (TLS)
  -> code-squad-michael Service
       -> code-squad-jim / angela / dwight / darryl Services
       -> code-squad-pam Service
            -> sandbox Job in code-squad-sandbox
  -> LLM gateway (VPC or public HTTPS)
  -> GitLab/GitHub API
  -> Redis / Memorystore (optional, multi-replica)
  -> Prometheus/OTel (optional)
```

Use **nginx Ingress** for the first pilot. The chart's NetworkPolicy ingress selector
defaults to `ingress-nginx`. GCE Ingress works, but you must also allow the Google
HTTP(S) load-balancer health-check ranges in NetworkPolicy and configure a BackendConfig
for timeouts; that is more GKE-specific work than the pilot needs.

### Prerequisites

- GKE 1.30 or later for the sandbox exec protocol.
- Artifact Registry repository, or GHCR with an image pull Secret.
- `code-squad-secrets` Secret with the LLM key, VCS token/App key, webhook secrets.
- `code-squad-api` Secret with `api-token`.
- Namespace `code-squad-sandbox`, labelled `pod-security.kubernetes.io/enforce=restricted`.
- A test GitLab/GitHub bot identity, scoped to one repository.
- A DNS name for the Ingress and a TLS certificate; cert-manager is the simplest path.
- An LLM gateway reachable from the cluster.

### First smoke: no posting, no webhook

Use `kubectl port-forward` and a dry-run call. This validates image, ConfigMap, Secret,
model gateway and findings pipeline before exposing anything.

```yaml
# gke-smoke values sketch, not a tested values-example
image:
  repository: REGION-docker.pkg.dev/PROJECT/REPO/code-squad
  tag: "0.1.0"

llm:
  baseUrl: https://llm-gateway.example/v1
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

# Smoke only: the chart default deny would otherwise block every egress.
networkPolicy:
  enabled: false

sandbox:
  enabled: true
  namespace: code-squad-sandbox
  image: REGION-docker.pkg.dev/PROJECT/REPO/code-squad-sandbox-node:0.1.0
```

Commands:

```bash
kubectl create namespace code-squad
kubectl create namespace code-squad-sandbox
kubectl label namespace code-squad-sandbox \
  pod-security.kubernetes.io/enforce=restricted

kubectl -n code-squad create secret generic code-squad-secrets \
  --from-literal=llm-api-key="$LLM_API_KEY" \
  --from-file=github-app-key=./app-key.pem \
  --from-literal=github-webhook-secret="$GITHUB_WEBHOOK_SECRET"

kubectl -n code-squad create secret generic code-squad-api \
  --from-literal=api-token="$SQUAD_API_TOKEN"

helm upgrade --install code-squad deploy/helm/code-squad \
  --namespace code-squad -f gke-smoke.yaml --wait

kubectl -n code-squad port-forward svc/code-squad-michael 8080:8080
```

Then call a dry run through the port-forward. `networkPolicy.enabled: false` is for a
disposable smoke cluster only; never use it for a pilot with real credentials.

### Pilot: webhook and posting

Enable:

- `ingress.enabled: true`, `ingress.className: nginx`, host and TLS;
- one webhook provider first (`github` or `gitlab`);
- `webhooks.<provider>.enabled: true`;
- `networkPolicy.enabled: true` with real CIDRs;
- `api.tokenSecret`;
- `sandbox.enabled: true` with registry/VCS egress;
- `devops.clusterWide: false` and `devops.allowedNamespaces: []`, or the namespaces you
  really want `darryl` to read;
- `agents.michael.replicas: 1`, no HPA for `michael`;
- `pdb.enabled: false` on a one-replica playground.

For NetworkPolicy, at minimum fill:

- `llmGatewayCIDRs`;
- `vcsCIDRs`;
- `kubeAPIServerCIDRs` for `pam` and, if enabled, `darryl`;
- `sandbox.allowedEgressCIDRs` for the Git host and package registry;
- `ingressControllerNamespaceSelector` for the actual nginx namespace;
- `prometheusNamespaceSelector` if scraping is used.

In GKE Dataplane V2, Pod and Service IPs must not be used in `ipBlock.cidr`; use the
documented CIDR ranges or selectors. With GCE Ingress, also allow the Google HTTP(S)
load-balancer health-check ranges, which the current chart does not add by default. With
nginx, the load balancer reaches nginx pods, and the existing nginx-to-michael policy is
sufficient.

### Multi-replica `michael`

Keep **one replica** unless Redis or Memorystore is configured. The chart already fails
when `michael` has more than one replica or HPA enabled without `sessionStore.url`. A
shared store fixes job/claim visibility, not the in-memory webhook de-duplication or the
background-task durability. For a real pilot, one replica is acceptable; for production,
add a durable queue outside the pod.

## 6. GKE-specific additions worth making

These are small chart/platform changes, not a rewrite:

1. **GKE values example.** Add `values-examples/gke-pilot.yaml` with Artifact Registry,
   nginx Ingress, one `michael` replica, sandbox namespace and network policy placeholders.
2. **`PodMonitoring` template.** Add optional GKE managed Prometheus support alongside the
   existing Prometheus Operator `ServiceMonitor`.
3. **Ingress class/profile.** Document nginx as the pilot default and GCE Ingress as a
   production option, with health-check CIDRs and BackendConfig timeout.
4. **Metadata-server egress.** Add optional `169.254.169.252/32:988,987` and
   `169.254.169.254/32:80,8080` rules for Workload Identity / Google APIs.
5. **Per-agent ServiceAccount annotations.** Current `serviceAccount.annotations` applies
   the same annotations to every agent. A per-agent map is needed if each agent gets its own
   Google identity.
6. **Graceful termination.** Expose `terminationGracePeriodSeconds` and a drain policy for
   long `pam`/review runs.
7. **Durable jobs.** A controller/queue is still needed for a dark factory; GKE alone does
   not make Starlette background tasks durable.

## 7. Real-project engagement on GKE

The dark-factory model from the AgentCore study still applies. GKE removes platform
blockers; it does not remove the verification bottleneck.

### Phase A: smoke

- One namespace, one project, `michael` only, dry run.
- No webhook, no posting.
- Exit: a real change request returns findings; zero writes; `/ready` green.

### Phase B: read-only pilot

- Enable `jim`, `angela`, `dwight`; `darryl` only if you need CI/K8s review.
- Keep `pam` advisor-only.
- Webhook or CI trigger, `post: false`.
- Run 20–50 real change requests; compare with human review.
- Exit: false-blocker rate and recall are acceptable; no safety incident.

### Phase C: single publisher

- Enable `michael` as the only publisher.
- Keep human merge gate.
- Enable one provider webhook; TLS, signature, allowed commenters, bot identity.
- Exit: no duplicate comments/statuses; incomplete ratio and latency within budget.

### Phase D: `pam` implementer

- Enable Kubernetes sandbox; restricted namespace; sandbox image; registry/VCS egress.
- Keep `pam` branch/MR creation, no merge.
- Exit: checks run, MR created, sandbox destroyed, no secret leak, no orphan pod.

### Phase E: licensed dark lane

Only after Phase B–D evidence. Use a separate merge authority, not a prompt change:

- docs, generated code, lint/format, test-only, dependency patch/minor;
- protected paths and protected branches excluded;
- required checks, size/path limits, policy-as-code, rollback;
- automatic stop on any safety metric.

The squad's current “never merge” invariant stays intact unless the product explicitly
creates and audits that external authority.

## 8. Cost and operations

GKE playground is likely cheaper and simpler than AgentCore for this repository because
the cluster is already paid for and the chart already exists. The cost drivers are:

- six small agent pods, plus `pam` sandbox Jobs;
- one `michael` replica;
- optional Redis/Memorystore;
- ingress controller and load balancer;
- optional Prometheus/GMP and Cloud Logging;
- egress to LLM gateway, VCS and package registry.

Autopilot bills per Pod requests and may round or adjust them; set explicit requests and
verify the rendered Pods. A sandbox Job per `pam` run can be the largest transient cost.
Set `sandbox.resources`, `activeDeadlineSeconds`, namespace quota and concurrent-run limit.

Operational controls for the playground:

- delete the cluster or namespace after the experiment;
- no production credentials;
- dry run by default;
- one provider bot and one repository;
- label the namespace as non-production;
- keep `darryl.clusterWide: false`;
- keep `michael` at one replica;
- no auto-merge.

## 9. Decision

**Recommended immediate move:** deploy a GKE smoke profile with the existing Helm chart,
then a dry-run pilot on one repository. Do not spend the AgentCore integration effort
before that pilot unless AgentCore is a hard platform requirement.

**AgentCore remains relevant** if the organisation mandates a serverless AWS runtime,
needs per-session microVM isolation, or wants AgentCore Gateway/Policy/Identity as the
control plane. In that case, treat the AgentCore study as the migration backlog and use
GKE as the functional reference implementation.

**GKE is not a shortcut to a dark factory.** It is a shortcut to a **lit pilot** with
real agents, real findings and real operational evidence. That evidence is the prerequisite
for any dark lane. For the CES-specific placement, values and gaps, see the
[CES stack fit](ces-stack-fit.md). For kagent, Dapr Agents, Temporal, Agent Sandbox and the other platform
options, see the [Kubernetes agent platform assessment](kubernetes-agent-platforms-assessment.md).

## Sources

Checked 2026-11-27.

GKE:

- [GKE Autopilot overview](https://cloud.google.com/kubernetes-engine/docs/concepts/autopilot-overview)
- [GKE Autopilot security measures](https://cloud.google.com/kubernetes-engine/docs/concepts/autopilot-security)
- [Resource requests in Autopilot](https://cloud.google.com/kubernetes-engine/docs/concepts/autopilot-resource-requests)
- [GKE network policy](https://cloud.google.com/kubernetes-engine/docs/how-to/network-policy)
- [GKE Dataplane V2](https://cloud.google.com/kubernetes-engine/docs/concepts/dataplane-v2)
- [GKE Ingress configuration](https://cloud.google.com/kubernetes-engine/docs/how-to/ingress-configuration)
- [Workload Identity Federation for GKE](https://cloud.google.com/kubernetes-engine/docs/how-to/workload-identity)
- [Artifact Registry access control](https://cloud.google.com/artifact-registry/docs/access-control)
- [Google Cloud Managed Service for Prometheus: managed collection](https://cloud.google.com/stackdriver/docs/managed-prometheus/setup-managed)

Repository:

- [AgentCore and dark-factory gap study](agentcore-dark-factory-gap.md)
- [Helm chart](../deployment/helm.md)
- [RBAC](../deployment/rbac.md)
- [Scaling and upgrades](../deployment/scaling-upgrades.md)
- [Network and egress](../deployment/network-and-egress.md)

Dark factory:

- [Addy Osmani, “Software Factories, Light and Dark”](https://addyosmani.com/blog/software-factories/)
- [Dan Shapiro, “The Five Levels”](https://www.danshapiro.com/blog/2026/01/the-five-levels-from-spicy-autocomplete-to-the-software-factory/)
- [Jeroen Soeters, “Towards the dark factory”](https://jeroensoeters.github.io/towards-the-dark-factory/)
