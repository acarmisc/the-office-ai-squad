# Kubernetes agent platform assessment

Status: comparison for deploying these agents on Kubernetes. Analysis only; no platform
migration is approved.

Date: 2026-11-27. Versions and project maturity were checked on that date.

## Verdict

**Do not replace the current Helm deployment with kagent for this repository.**

The current chart is already the shortest, best-documented Kubernetes deployment for the
six agents. kagent is a serious platform, but it is **CNCF Sandbox**, its 1.0 runtime model
is new, and its bring-your-own-agent contract is **A2A gRPC**, not the repository's HTTP
`POST /invocations`. Adopting it would add:

- a new A2A/gRPC adapter on port 80 and a `/readyz` endpoint on 8081;
- Agent Substrate, WorkerPools, gVisor/microVM sandboxes, snapshot storage and PostgreSQL;
- a new lifecycle model: Session, Actor, suspend/resume;
- either a rewrite of the agents as declarative templates with MCP tools, or a BYO image
  wrapper around the current FastAPI server.

That is a platform migration, not a deployment improvement.

For **stable, documented Kubernetes options**, the recommendation is:

| Need | Use | Why |
| --- | --- | --- |
| Run the six agents now | Current Helm chart + Deployments | Already matches the code, tests, probes, RBAC, NetworkPolicy and sandbox |
| Durable long-running jobs | Temporal, or Dapr Workflow if Dapr is already a platform standard | Durable execution; keeps the current agent code |
| Queue/worker autoscaling | KEDA + a queue | Event-driven scaling without moving the agent loop |
| `pam` sandbox at higher scale | Kubernetes SIG Apps Agent Sandbox, or the current Job backend | Sandbox orchestration with warm pools and RuntimeClass isolation |
| Batch/evaluation/DAG pipelines | Argo Workflows | Reproducible batch DAGs, not interactive agent serving |
| Agent UI/catalog/A2A | kagent spike only | Useful capabilities, but not stable and not compatible without an adapter |

## 1. Current baseline

The repository already provides:

- one image, `AGENT_NAME` selects the role;
- one Deployment and Service per agent;
- liveness `/ping`, readiness `/ready`, Prometheus `/metrics`;
- ConfigMaps and Kubernetes Secrets;
- NetworkPolicy, restricted Pod Security and per-agent ServiceAccounts;
- `michael` fan-out over Service DNS;
- Kubernetes Job sandbox for `pam`;
- Helm chart, HPA, PDB, Ingress for webhook paths;
- Redis session store for multi-replica `michael`;
- VCS publication, dry-run, tool policy and findings anchoring.

The missing production pieces are not an agent CRD. They are:

- durable job execution across pod restarts;
- a stable ingress/TLS profile;
- GKE-specific network/observability values;
- a queue/worker model for dark-factory throughput;
- stronger policy and evaluation gates.

kagent does not solve the last three by itself, and it replaces the first four with a new
platform.

## 2. kagent 1.0 assessment

### What it is

kagent is a Kubernetes-native agent platform. In 1.0 it separates:

- **Harness**: how an agent runs (runtime image, WorkerPool, snapshot storage);
- **AgentTemplate**: what an agent does (prompt, model, tools, skills);
- **Agent**: a pairing of one Harness and one AgentTemplate;
- **Session**: a conversation backed by an Actor on Agent Substrate.

Agent Substrate runs each Actor in a gVisor sandbox by default, or a microVM sandbox with
additional provisioning. Sessions are suspended between turns and resumed on demand.
PostgreSQL stores sessions and compiled revisions. WorkerPools provide compute. The egress
gateway is default-deny and derives destinations from model/tool configuration.

### Maturity

kagent is a **CNCF Sandbox project**. CNCF defines Sandbox as experimental and not yet
widely tested in production. kagent's own documentation says:

- only the latest release is supported;
- CI tests one Kubernetes minor version, currently 1.35;
- 1.0 is a clean break from 0.10.x, with no in-place upgrade;
- a default install uses a development PostgreSQL and needs production decisions for the
  database, controller replicas and WorkerPools.

That does not mean the project is bad. It means **it is not the stable dependency to put
under a production dark-factory pilot without a timeboxed evaluation**.

### BYO agent contract

The `byo` Harness runs an image of your own, but the image must:

- expose `lf.a2a.v1.A2AService` over **gRPC on port 80**;
- expose `GET /readyz` on **port 8081**;
- accept A2A messages and return A2A replies;
- optionally read the kagent bootstrap bundle and report task state to the control plane.

The current image instead exposes FastAPI on **port 8080**, with `/invocations`, `/ping`,
`/ready`, `/metrics`, `/jobs` and webhook routes. A BYO adoption therefore needs a gRPC A2A
adapter, a second readiness server, and translation between A2A tasks and
`InvocationRequest`/`InvocationResult`. kagent BYO also rejects structured output, which
would not replace the current `finish()` contract if structured output were the reason to
adopt it.

### Declarative alternative

kagent's declarative `kagent` Harness can define prompt, model, skills, tools and subagents
as Kubernetes resources. That is attractive for simple agents, but this repository's value
is in:

- deterministic tool policy and dry-run gates;
- `finish()` validation and budget enforcement;
- finding anchoring and deduplication;
- one idempotent publication path;
- VCS-specific tools and agent prompts;
- the `pam` sandbox and protected-path checks.

To use declarative kagent, those would need MCP tool wrappers or external services, plus a
new result/publication path. That is a rewrite of the platform's differentiating logic, not
a deployment change.

### Where kagent would help

If the goal is a **catalog, UI, session browser, A2A gateway and sandboxed agent runtime**,
kagent's direction is useful. A timeboxed spike could test:

1. an A2A adapter in front of one current agent;
2. kagent BYO Harness with the image pinned by digest;
3. one manual review through kagent Session;
4. comparison of traces, isolation and operations against the Helm deployment.

Do not make it the production path until the adapter, gVisor/WorkerPool operations,
PostgreSQL backup/restore, egress policy and upgrade path are proven.

## 3. Comparison

| Solution | What it runs | Maturity / documentation | Fit to current code | Recommendation |
| --- | --- | --- | --- | --- |
| Current Helm chart | Deployments, Services, Jobs | Repository-tested; Kubernetes primitives | Exact | **Primary** |
| kagent 1.0.x | Harness + AgentTemplate + Agent, Agent Substrate Actors | CNCF Sandbox; 1.0.x; single K8s version in CI; no 0.x in-place upgrade | A2A adapter or declarative rewrite | Timeboxed spike only |
| Agent Sandbox (SIG Apps) | `Sandbox` CRD, one stateful pod, warm pools, router | Kubernetes SIG Apps; v1.0.x; documented; young | Good for `pam` sandbox, not agent serving | Optional sandbox backend |
| Dapr Agents | `DurableAgent` on Dapr Workflow/actors | Dapr is a CNCF project; Dapr Agents docs declare v1.0 GA | Requires Dapr agent/workflow rewrite; Strands integration exists in Dapr Python SDK | Consider if Dapr is already standard |
| Temporal | Durable workflow service and workers | Mature, widely documented; not an agent platform | Wrap `run_task`/orchestrator as activities; keep HTTP deployment | **Best durable-job option** |
| Argo Workflows | Batch DAG workflows | CNCF project, widely used | Batch/eval/pipeline, not interactive agents | Optional for dark-factory batch |
| KEDA | Event-driven autoscaling | CNCF project, widely used | Complement queue workers | Complementary |
| OpenSandbox | Sandbox runtime with Firecracker/Kubernetes | AAIF project; very young, high activity | Sandbox only, not agent serving | Watch, not yet production |
| AgentCore | Managed AWS runtime | AWS-managed; 15-minute sync limit | Requires P0 port described in the AgentCore study | Separate AWS option |

### Why not Dapr Agents as the primary runtime?

Dapr Agents is the strongest **stable, documented** agent framework in this list if the
organisation already runs Dapr. It gives durable workflows, actors, state, pub/sub, MCP
discovery and observability. But adopting it means rebuilding the agent loop around
`DurableAgent` or wrapping the current `run_task` in a Dapr workflow. The current FastAPI
contract, `finish()` semantics, tool policy and publication pipeline would still need to be
preserved. That is more work than adding a durable queue/worker around the current runtime.

Use Dapr Workflow if Dapr is already a platform standard. Otherwise prefer Temporal for
durable execution, which does not require changing the agent framework.

### Why not Agent Sandbox as the agent runtime?

Agent Sandbox is a **sandbox orchestrator**, not an agent controller. It gives a stable
identity, persistent storage, pause/resume, warm pools and a Sandbox router. It is a good
candidate to replace `KubernetesJobSandbox` for `pam` when warm pools or long-lived
workspaces matter. It does not deploy the six agents, provide an agent API, or coordinate
findings and VCS publication.

The current `KubernetesJobSandbox` is simpler and already tested. Use Agent Sandbox only
when the measured pain is sandbox startup latency, sandbox persistence or warm-pool
density, not because it is Kubernetes-native.

## 4. Recommended platform shape

Keep the current Helm deployments and add only the missing durable layer:

```text
GitHub/GitLab
  -> nginx Ingress + TLS
  -> code-squad-michael Deployment
       -> code-squad-jim / angela / dwight / darryl Deployments
       -> code-squad-pam Deployment
            -> Kubernetes Job or Agent Sandbox
  -> LLM gateway
  -> VCS API

Webhook/CLI
  -> durable queue
  -> worker Deployment (Temporal / Dapr Workflow)
  -> code-squad-michael / specialist invocation
  -> job state in PostgreSQL or Redis
```

### Option A: shortest pilot

- Current Helm chart on GKE.
- One `michael` replica.
- Kubernetes Secret for credentials.
- nginx Ingress for one webhook.
- `pam` Kubernetes Job sandbox.
- No kagent, no Dapr, no Temporal.
- Use only for dry-run/read-only evidence.

### Option B: durable production pilot

- Current Helm chart, one or more `michael` replicas.
- Redis/Memorystore for session/claim state.
- Temporal (or Dapr Workflow) for durable review/implementation jobs.
- Queue + worker Deployment; KEDA for worker scaling.
- `pam` Kubernetes Job or Agent Sandbox.
- OTel/Cloud Monitoring and project evaluation gates.

This preserves all current agent logic. It adds exactly the capability GKE lacks: work
survives pod restarts and rollouts.

### Option C: kagent evaluation

Timeboxed, separate namespace, no production credentials:

1. Build an A2A gRPC adapter for one agent.
2. Deploy kagent 1.0.x with a development PostgreSQL and WorkerPool.
3. Run one review through a kagent Session.
4. Compare latency, isolation, trace detail, upgrade/restore effort and operational load.
5. Stop if the adapter or Agent Substrate operations exceed the value of UI/catalog/A2A.

Do not choose kagent because it has a UI. Choose it only if A2A, session management,
catalog and sandboxed runtimes are product requirements.

## 5. Decision rules

- **Need to run the current agents next week:** Helm. No new platform.
- **Need jobs to survive restarts:** Temporal or Dapr Workflow; keep Helm.
- **Need event-driven worker scale:** KEDA + queue.
- **Need stronger sandbox isolation/warm pools for `pam`:** Agent Sandbox behind the current
  `Sandbox` protocol.
- **Need batch evaluation or a multi-stage factory DAG:** Argo Workflows.
- **Need A2A/UI/catalog and accept a new runtime:** kagent spike, not production.
- **Need managed AWS runtime:** AgentCore study, not kagent.
- **Need a true dark factory:** none of these platforms supplies the verification and merge
  authority. That remains a product/policy problem.

## 6. Relationship to the GKE assessment

The [GKE assessment](gke-playground-assessment.md) recommends the current chart as the
shortest path to a real pilot. This page refines the platform layer:

- Helm remains the deployment mechanism.
- GKE remains the cluster target for the pilot.
- kagent is not a prerequisite for GKE.
- Temporal/Dapr is the missing durable execution layer, not an agent CRD.
- Agent Sandbox is optional for `pam`, not for the reviewers.

## Sources

Checked 2026-11-27.

kagent:

- [What is kagent?](https://kagent.dev/docs/kagent/latest/about/what-is-kagent/)
- [Core concepts](https://kagent.dev/docs/kagent/latest/about/core-concepts/)
- [Bring your own agent](https://kagent.dev/docs/kagent/latest/agents/bring-your-own-agent/)
- [Agent harness](https://kagent.dev/docs/kagent/latest/agents/agent-harness/)
- [Declarative agents](https://kagent.dev/docs/kagent/latest/agents/declarative-agents/)
- [Sandboxing](https://kagent.dev/docs/kagent/latest/about/substrate-runtime/sandboxing/)
- [Egress control](https://kagent.dev/docs/kagent/latest/about/substrate-runtime/networking-and-egress/)
- [Version support](https://kagent.dev/docs/kagent/latest/reference/versions/)
- [Operational considerations](https://kagent.dev/docs/kagent/latest/operations/operational-considerations/)
- [CNCF kagent page](https://www.cncf.io/projects/kagent/)
- [kagent GitHub](https://github.com/kagent-dev/kagent)

Alternatives:

- [Kubernetes SIG Apps Agent Sandbox](https://agent-sandbox.sigs.k8s.io/docs/)
- [Agent Sandbox GitHub](https://github.com/kubernetes-sigs/agent-sandbox)
- [Dapr Agents documentation](https://docs.dapr.io/developing-ai/dapr-agents/)
- [Dapr Agents GitHub](https://github.com/dapr/dapr-agents)
- [Temporal documentation](https://docs.temporal.io/)
- [Temporal GitHub](https://github.com/temporalio/temporal)
- [Argo Workflows](https://argo-workflows.readthedocs.io/)
- [KEDA documentation](https://keda.sh/docs/)
- [OpenSandbox](https://github.com/opensandbox-group/OpenSandbox)

Repository:

- [GKE playground assessment](gke-playground-assessment.md)
- [AgentCore gap study](agentcore-dark-factory-gap.md)
- [Helm chart](../deployment/helm.md)
- [RBAC](../deployment/rbac.md)
- [Scaling and upgrades](../deployment/scaling-upgrades.md)
