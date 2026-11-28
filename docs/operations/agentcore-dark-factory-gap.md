# AgentCore and dark-factory gap study

Status: analysis only. This page does not claim that the current image is deployable on
Amazon Bedrock AgentCore, and it does not approve automatic merging. If a GKE cluster is
available, read the [GKE playground assessment](gke-playground-assessment.md) first: it is
the shorter path to a real pilot for this Kubernetes-native repository.

Date: 2026-11-27. Sources and the date they were checked are listed at the end.

## Verdict

The code is a good **agent execution core**, but it is not an AgentCore deployment yet.
The container already matches several low-level requirements: ARM64 is buildable, it serves
`POST /invocations` on port 8080, it has a `/ping` route, runs as non-root and exits through
`tini`. The hard gaps are higher up:

1. **Health contract.** `/ping` returns `{"status": "ok"}`. AgentCore documents
   `Healthy` and `HealthyBusy`, with `HealthyBusy` used to keep background work alive.
2. **Execution lifetime.** AgentCore synchronous requests time out at 15 minutes. The
   default wall-clock budget is 900 seconds, which leaves no margin for image start,
   validation, fan-out and publication. The current `Prefer: respond-async` job is a
   Starlette background task, not an AgentCore-aware asynchronous job.
3. **Event ingress.** AgentCore invokes a runtime through `InvokeAgentRuntime`; a stable
   public webhook URL is not the runtime container. The current `/webhooks/*` routes need
   an API Gateway/Lambda/SQS front door, or an equivalent control plane.
4. **Multi-agent routing.** `michael` calls specialists over Kubernetes service DNS with a
   shared bearer token. AgentCore needs runtime ARNs, SigV4 or JWT, and session IDs, or a
   Gateway target for each runtime.
5. **Secrets and configuration.** The default secret provider reads Kubernetes files.
   `env` is a development provider, `file`/`vault` are not implemented, and there is no
   AWS Secrets Manager provider. Configuration is read from `/etc/squad`, normally a
   ConfigMap; AgentCore has no ConfigMap hot reload.
6. **`pam` sandbox.** The only production sandbox is a Kubernetes Job. AgentCore is not
   Kubernetes. The local sandbox is not an isolation boundary for untrusted repository
   code. AgentCore Code Interpreter is a candidate backend, but no implementation exists.
7. **Network and IAM.** AgentCore production deployments need a VPC, private subnets, NAT
   or endpoints, security groups, ECR/S3/CloudWatch endpoints, a scoped execution role and,
   from 30 June 2026, MMDSv2 enabled. The repository ships Helm, not AgentCore
   infrastructure.
8. **Evaluation loop.** The existing evaluation is offline and covers four golden cases.
   AgentCore Evaluations can score OTel traces, but the instrumentation and quality gates
   for a real project do not exist yet.

The correct target is **lights-out for a narrow, cheaply verifiable class** of changes,
with a human gate where a wrong answer is expensive. A true dark factory for every change
would contradict the repository's deliberate “never merge” invariant and would outrun the
verification capacity the dark-factory literature identifies as the real bottleneck.

## 1. What “dark factory” means here

The term comes from lights-out manufacturing: the floor runs without humans, because the
machines do not need light. In software it means a change can be produced and shipped
without a human reading the diff, verified only by machines. Addy Osmani's formulation is
useful because it names the constraint: generation is cheap, verification is the narrow
neck, and autonomy can only expand as far as verification is cheap and trustworthy. His
distinction between a *light* factory (humans at the judgment gate) and a *dark* factory is
about where judgment lives, not about whether agents are used at all.

Dan Shapiro's five levels put the same idea on a maturity scale: from assisted completion,
through pairing, to a human reviewing diffs, to a human specifying and checking test
results, to specs-in/software-out. Jeroen Soeters' “clanker” pipeline shows a practical
intermediate: a disposable container per turn, durable state in the issue tracker and the
pull request, explicit human gates, cross-model review, and a network allow-list.

The implication for this repository is direct:

- The squad already automates **execution** and **review evidence**.
- It deliberately does **not** merge or mutate clusters.
- A dark factory target must therefore be stated per change class, not as “all agents run
  unattended”.
- Any auto-merge authority would have to sit outside the squad's current security
  invariants, with its own policy, audit and rollback.

A realistic target is a **lit factory by default, dark only for licensed lanes**:
documentation, generated code, dependency patch/minor updates, lint/format-only changes,
test-only changes, and narrow mechanical refactors, with all deterministic checks green and
no sensitive paths. Authentication, payments, infrastructure, data migrations, public API
contracts and security boundaries stay lit.

## 2. Current architecture in AgentCore terms

The current request path is:

```text
HTTP caller or webhook
  -> FastAPI server (one AGENT_NAME per replica)
  -> validate payload and resolve effective configuration
  -> build VCS, skills, knowledge and sandbox services
  -> fresh Strands agent per invocation
  -> tool policy and dry-run gate
  -> finish() -> findings -> publication
```

Relevant current limits and state:

| Concern | Current implementation | AgentCore consequence |
| --- | --- | --- |
| Serving contract | `/ping`, `/ready`, `/metrics`, `/invocations`, `/jobs/{id}` | Only `/invocations` and `/ping` are part of the documented runtime contract; the others need a front door or session endpoint. |
| Health | `/ping` returns `{"status": "ok"}` | Not the documented `Healthy`/`HealthyBusy` shape. |
| Default run budget | 900 s wall clock, 1,800 s platform ceiling | Synchronous AgentCore request timeout is 15 min. |
| Async | `202` plus in-process background task; job state in memory or Redis | No session keep-alive, no stable job URL, no restart recovery. |
| Specialist calls | HTTP to `code-squad-<agent>.<ns>.svc:8080` or configured URLs, shared bearer token | No runtime ARN or SigV4/JWT path. |
| Secrets | Kubernetes files by default; `env` for development | No AWS Secrets Manager provider; AgentCore environment variables must not hold secrets. |
| Configuration | Org file, registry, repo file, hot reload from mounted files | No ConfigMap in AgentCore; needs image bake, S3/EFS or a bootstrap fetch. |
| `pam` sandbox | Kubernetes Job, or local process for development | No Kubernetes API from AgentCore; local process is not isolation. |
| Observability | Prometheus `/metrics`, JSON logs, optional OTLP | AgentCore does not scrape a container's Prometheus endpoint; use CloudWatch/OTel integration. |
| Deployment | Helm chart, kind, compose | No ECR, runtime, endpoint, role, VPC or lifecycle automation. |

The image already has good foundations: one image for all roles, `AGENT_NAME`, non-root
UID 10001, `tini`, port 8080, a multi-arch build, and a healthcheck. Those are reusable.

## 3. AgentCore fit and gap matrix

Severity: **P0** blocks a first real deployment; **P1** blocks production operation at
scale; **P2** blocks the dark-factory target but not a pilot.

| # | Area | Current state | AgentCore requirement or behaviour | Gap | Severity |
| --- | --- | --- | --- | --- | --- |
| 1 | HTTP health | `/ping` returns `ok` | `/ping` status `Healthy` or `HealthyBusy`; `HealthyBusy` keeps an async session active | Change response shape; track active jobs | P0 |
| 2 | Sync lifetime | 900 s default; 1,800 s ceiling | 15 min synchronous request timeout | Cap sync reviews below 14 min, or move long runs to async | P0 |
| 3 | Async lifecycle | `202` + Starlette background task + `/jobs/{id}` | 8 h async job maximum on microVMs; sessions idle out after 15 min unless `HealthyBusy`; session endpoint can expose custom paths | Keep session alive, expose job status, persist state, stop session | P0 |
| 4 | Webhook ingress | `/webhooks/gitlab` and `/webhooks/github` in the container | Stable runtime invocation is `InvokeAgentRuntime`; the container is not a public webhook host | Add API Gateway/HTTP API + Lambda verifier + SQS/EventBridge, or a gateway front door | P0 |
| 5 | Specialist fan-out | Service DNS + shared bearer token | Runtime ARN + SigV4/JWT, or Gateway target; session IDs required | Add `AgentCoreSpecialistClient` or Gateway routing and per-runtime IAM | P0 |
| 6 | Secrets | `k8s_files` default; `env` for dev; `file`/`vault` not implemented | Secrets Manager or Identity; no secrets in runtime environment variables; MMDSv2 now required | Add AWS Secrets Manager provider; create least-privilege execution roles | P0 |
| 7 | Configuration | Mounted ConfigMap with hot reload | No ConfigMap; immutable image plus session filesystem | Bake config per release, or fetch a signed config artifact from S3 at start-up; define reload policy | P1 |
| 8 | `pam` sandbox | Kubernetes Job or unsafe local process | No Kubernetes API; Code Interpreter provides isolated execution; microVM itself is not a repository-code sandbox with secrets | Implement Code Interpreter backend or run `pam` on an external EKS sandbox service | P0 |
| 9 | Network | Kubernetes NetworkPolicy and service DNS | VPC mode, private subnets, NAT or VPC endpoints, security groups, ECR/S3/CloudWatch endpoints | Add VPC/subnet/SG/endpoint design and egress allow-list | P0 |
| 10 | IAM / platform | Helm service accounts and RBAC | Per-runtime execution role; CloudTrail; MMDSv2; platform V2 for session pinning and resource configs | Add CDK/Terraform/AgentCore CLI; enable MMDSv2; target V2 | P0 |
| 11 | Image delivery | Multi-arch Dockerfile; no ECR pipeline | ECR image, ARM64 manifest, compressed size limit (10 GB on V2) | Add ECR repo, buildx push, digest pinning; verify compressed size | P0 |
| 12 | Observability | Prometheus endpoint; OTLP optional | CloudWatch/AgentCore observability; request IDs; session and runtime metrics | Instrument OTel for AgentCore; define logs, retention, KMS and alarms | P1 |
| 13 | Identity | VCS tokens and GitHub App private key | AgentCore Identity supports OAuth/API key; GitHub provider is OAuth user delegation, not a GitHub App installation token | Use Secrets Manager for the App key first; Identity only for user-delegated tools | P1 |
| 14 | Policy | Internal tool policy and dry-run gate | Gateway Policy can enforce tool calls that pass through a gateway; in-process tools are invisible to it | Optional outer policy for gateway tools; keep internal policy as the deterministic floor | P1 |
| 15 | Jobs and state | Memory or Redis session store; per-replica caveat | Sessions can live up to 8 h; multiple replicas and restarts need shared state | DynamoDB/Redis job repository; external job-status API; idempotency across sessions | P0 |
| 16 | Session identity | No AgentCore session header handling | `runtimeSessionId` is at least 33 chars; V2 pins user sessions to identity; clients must own the mapping | Generate one session per run, never share across users, bind in control plane | P1 |
| 17 | Evaluation | Four offline golden cases; no live model evaluation | AgentCore Evaluations can score OTel traces with built-in/custom evaluators | Instrument traces, build project golden set, add CI quality gate | P1 |
| 18 | Memory | Redis is job/idempotency state, not conversational memory | AgentCore Memory provides short- and long-term memory | Not needed for per-invocation agents; useful later for project learnings, not source storage | P2 |
| 19 | Release | Helm release workflow | Runtime versions/endpoints support rolling and blue/green promotion | Add runtime version promotion, canary, rollback | P1 |
| 20 | Cost control | Per-run token budget; no session termination | Runtime bills per second of CPU/memory until session termination; idle memory is reclaimed after 120 s on V2 | Stop sessions after completion; budget per project; track cost per run | P1 |

### 3.1 Health and invocation contract

AgentCore HTTP requires `/ping` with a `status` value. `HealthyBusy` is not decoration: the
service keeps the runtime session active while async work runs. The current `ok` value is
not documented and should be treated as non-compliant until a live probe proves otherwise.
The `/ready` endpoint is useful inside Kubernetes but is not the platform health contract.

`/invocations` itself is compatible in shape: JSON in, JSON or SSE out, port 8080. The
response body need not be the AgentCore sample body; the platform forwards it. The current
`InvocationResult` is therefore acceptable to the runtime, but callers still need a stable
API contract around it.

### 3.2 Long-running work

AgentCore allows 15 minutes for a synchronous request, 60 minutes for a streaming
connection, and up to 8 hours for an asynchronous job on microVMs. The default
configuration is 900 s, which is exactly the synchronous ceiling before startup and
publication overhead. A review that needs 15 minutes will race the platform timeout.

For a long-running factory, do not merely increase the app budget. Use one of these:

- **Async review:** return `202`, keep the session `HealthyBusy`, persist the job, and let a
  control-plane endpoint expose status. Stop the session when the job finishes.
- **Streaming:** keep an SSE/WebSocket connection under 60 minutes. This fits interactive
  UI, not background batch work.
- **Durable queue:** enqueue work in SQS/Step Functions and invoke a runtime session per
  job. This is the most robust option and the one that survives a failed invocation.

The current `Prefer: respond-async` path is not sufficient because it does not tell
AgentCore that work is still active and does not expose a stable job-status URL.

### 3.3 Event ingress and the control plane

The runtime container is invoked through AgentCore, not reached as a general public web
server. GitLab and GitHub need a stable URL and raw-body signature verification. The
recommended shape is:

```text
GitLab/GitHub webhook
  -> API Gateway HTTP API
  -> Lambda: verify signature, reject bot/unauthorised actors, deduplicate
  -> SQS or EventBridge
  -> controller: choose project and intent, invoke AgentCore runtime
  -> job record in DynamoDB (or Redis)
```

A Gateway in front of the runtime is useful for central auth, request/response
interceptors, policy and observability. It does not remove the need for a webhook adapter:
the gateway's runtime target invokes the agent path, while provider signature verification
and delivery de-duplication belong before the model is involved.

The same control plane should own:
- user/session-to-project mapping;
- idempotency key and one run per project/change/head;
- job state and polling;
- stop-session calls after completion;
- audit records linking CloudTrail request ID, session ID, project and publication.

### 3.4 Multi-agent routing and identity

`HttpSpecialistClient` is intentionally simple: base URL, bearer token, idempotency key,
trace headers. AgentCore runtime invocation is an AWS API signed with SigV4, or a JWT
authorizer, and addresses a runtime ARN/endpoint. Pointing
`ORCHESTRATOR_SPECIALIST_URLS` at an AgentCore endpoint is not enough.

Two viable patterns:

1. **Direct runtime calls (recommended for the pilot).** Add an
   `AgentCoreSpecialistClient` using the AWS SDK or signed HTTP. `michael`'s execution role
   gets `bedrock-agentcore:InvokeAgentRuntime` only on the specialist runtime ARNs. Each
   call passes a fresh `runtimeSessionId` and the idempotency key.
2. **Gateway in front of every specialist.** Add each runtime as a Gateway target, use a
   single stable gateway endpoint, and put auth/policy at the gateway. This centralises
   controls but adds Gateway latency and a second IAM boundary.

Do not use one IAM principal for every tenant in a multi-user deployment. AgentCore session
pinning on V2 binds a session to the user identity that created it; for a bot/CI workload,
the control plane must still own the session-to-project mapping and must not accept a
session ID from an untrusted caller.

### 3.5 Secrets and configuration

The current secret abstraction is sound: configuration contains names, not values. The
provider is the problem. On AgentCore:

- Add `AwsSecretsManagerProvider`, with `secretsmanager:GetSecretValue` scoped to the
  project prefixes each runtime needs.
- Create a separate runtime execution role per agent or trust group. `michael` needs VCS
  read/write and specialist invocation; `dwight` needs advisory egress and optional NVD
  keys; `pam` needs the sandbox backend and push; reviewers need read-only VCS.
- Enable MMDSv2 on every runtime. The requirement is already in force for the date of this
  study. Any future boto3 client must be created inside the invocation, not at import, so
  it sees session-scoped credentials.
- Keep the GitHub App private key in Secrets Manager. AgentCore Identity's GitHub provider
  is OAuth user delegation, not a drop-in replacement for a GitHub App installation token.

Configuration can be baked into the image for a single-project pilot. For multiple
projects, do not rely on a long-lived `/etc/squad` mount. Fetch a versioned config artifact
from S3 at start-up, verify its digest, cache it, and make reload an explicit release or
refresh action. The current “last good config” and tighten-only rules remain valuable; the
delivery mechanism changes.

### 3.6 `pam` and repository execution

`pam` is the hardest gap. Its current production sandbox is a Kubernetes Job with a
restricted namespace, no secrets, a command allow-list, network policy and destruction in
a `finally`. None of that exists on AgentCore Runtime.

Options:

| Option | Isolation | Fit | Verdict |
| --- | --- | --- | --- |
| AgentCore microVM shell | Session VM, but it also holds the runtime execution role | Convenient, but untrusted repo code could reach MMDS credentials and the agent's files | Not acceptable as the only sandbox for arbitrary `npm test`/build scripts |
| AgentCore Code Interpreter | Dedicated sandbox; terminal commands, Python/Node/TypeScript, file operations, network modes | Closest managed fit; needs a `Sandbox` backend, git credential injection and package-manager support | Best managed candidate; prototype required |
| External EKS sandbox | Existing hardened design; per-invocation Job; no secrets | Keeps the current security model; `pam` runs on AgentCore and calls EKS | Best short-term production option if EKS is allowed |
| Local process | No isolation | Development only | Never in production |

The current `Sandbox` protocol is a good seam: implement a Code Interpreter or remote
sandbox backend behind `clone/exec/read/write/apply_patch/diff/push/destroy`. Keep the
existing command allow-list, protected-branch checks and credential isolation; they are
independent of the backend.

### 3.7 Observability, evaluation and cost

The `/metrics` endpoint is not scraped by AgentCore. Use AgentCore Observability and
OpenTelemetry traces to CloudWatch, with request ID, runtime ARN, session ID, project,
agent, status and verdict. Keep the existing JSON logs and secret redaction, but assume
platform-level request logging may retain payloads. Set KMS encryption and retention on the
runtime log group.

The existing offline evaluation is not enough for a dark factory. Add:
- a project-specific golden set with seeded defects and “must not flag” cases;
- trace-based scoring through AgentCore Evaluations;
- a CI gate for recall, false-blocker rate and injection resistance;
- a production sample with human adjudication;
- cost per run, tokens, wall time, session time and tool calls.

Runtime cost is per second of CPU and memory from session start to termination. V2
reclaims idle memory after 120 seconds, but an idle session still occupies the session
until its idle timeout. A control plane that calls `StopRuntimeSession` after the job
finishes is therefore a cost control, not an optimisation detail.

### 3.8 Platform, IAM and network

Target AgentCore Runtime platform V2 on microVMs, because V2 provides session pinning,
resource configurations and the memory-reclamation behaviour used in the cost model. The
image is under the 10 GB V2 compressed limit only if the built image is verified; do not
assume it. Build and push `linux/arm64` (the multi-arch build is already configured), pin
the digest, and use a runtime endpoint for promotion and rollback.

VPC mode with private subnets is the production default:
- private subnets across at least two Availability Zones;
- NAT gateway for GitHub/GitLab, LiteLLM and advisory egress, unless an egress proxy is
  used;
- security-group egress limited to VCS, model gateway, advisory hosts, CloudWatch, Secrets
  Manager and any external sandbox;
- VPC endpoints for ECR (`ecr.dkr`, `ecr.api`), S3 (ECR layers), CloudWatch Logs, Secrets
  Manager, and AgentCore control/data plane where private access is required;
- no public subnet assumption for internet access.

MMDSv2, CloudTrail, KMS-encrypted logs, least-privilege execution roles and a VPC endpoint
policy are part of the deployment, not hardening extras.

## 4. Recommended target architecture

```mermaid
flowchart LR
  GH["GitHub or GitLab"] --> APIGW["API Gateway webhook"]
  APIGW --> VER["Lambda: signature, actor, dedupe"]
  VER --> Q["SQS / EventBridge"]
  Q --> CTRL["Control plane: project, intent, job, session"]
  CTRL --> M["AgentCore Runtime: michael"]
  M --> J["AgentCore Runtime: jim"]
  M --> A["AgentCore Runtime: angela"]
  M --> D["AgentCore Runtime: dwight"]
  M --> DA["AgentCore Runtime: darryl"]
  M --> P["AgentCore Runtime: pam"]
  M --> VCS["GitLab or GitHub API"]
  P --> SBX["External EKS sandbox or Code Interpreter"]
  CTRL --> JOBS["DynamoDB / Redis jobs"]
  M --> JOBS
  SEC["Secrets Manager"] --> M
  SEC --> J
  SEC --> P
  CFG["Versioned config artifact in S3"] --> M
  M --> OBS["CloudWatch / OTel / Evaluations"]
```

### Deployment choices

| Choice | Recommendation | Reason |
| --- | --- | --- |
| Runtime per agent | Six runtimes, same image, `AGENT_NAME` per runtime | Isolation, independent scaling and IAM; matches current role boundary |
| One runtime with in-process fan-out | Pilot only | Simple, but loses isolation, independent scaling and least privilege |
| AgentCore Harness | Do not migrate the current agents | Harness is a managed Strands loop, but this repo's `finish`, tool policy, fan-out, VCS publication and dry-run gate are custom |
| Runtime Instances | Only for a trusted, long-lived build workload | Instances share an EC2 instance across agents; not for untrusted repository code |
| AgentCore Gateway | Add after the direct runtime pilot | Central auth/policy/interceptors; not a substitute for webhook ingress |
| AgentCore Memory | Defer | Current agents are intentionally per-invocation; source code must not become memory |

## 5. Real-project engagement

The first project must be a **boring, well-observed repository**, not the most valuable
one. Prerequisites:

- deterministic CI with lint, typecheck, unit tests and build;
- branch protection and a rollback path;
- a named owner who can adjudicate false positives;
- a bot identity with the minimum scopes;
- no production secrets in the repository or the sandbox;
- a baseline of human review quality and change failure rate.

### Phase plan

| Phase | Work | Exit criterion | Indicative effort |
| --- | --- | --- | --- |
| 0. Contract spike | ARM64 image, `/ping` compliance, one manual `InvokeAgentRuntime`, dry-run review, no writes | A real project returns a valid result through AgentCore, zero external writes | 1–2 weeks |
| 1. Platform | ECR, VPC, execution roles, MMDSv2, Secrets Manager, config artifact, CloudWatch/OTel | One runtime survives restart and passes health/readiness | 2–3 weeks |
| 2. Multi-agent | `AgentCoreSpecialistClient`, per-runtime IAM, session IDs, idempotency, trace propagation | `michael` fans out to two specialists through AgentCore; one publisher | 2–3 weeks |
| 3. Ingress and jobs | API Gateway/Lambda/SQS, durable job record, `HealthyBusy`, stop-session, polling API | A signed webhook produces one job; no duplicate publication after redelivery | 3–4 weeks |
| 4. `pam` | Code Interpreter or external EKS sandbox, git credential isolation, cleanup, budgets | Implementer opens an MR from an isolated sandbox; no secrets or orphan pods | 3–5 weeks |
| 5. Dark pilot | One licensed change class, evaluator thresholds, canary, rollback, human escalation | Two weeks of green metrics with zero safety incidents | 4–6 weeks |

Total: roughly three to five months for a two-to-three engineer platform team, excluding
the real project's own onboarding. The estimate is sequencing, not a commitment.

### Read-only pilot first

Run `jim`, `angela` and `dwight` in **dry run** on 20–50 real change requests. Compare
findings with human review. Do not publish. Measure:

- seeded/known-defect recall;
- false-blocker rate;
- “must not flag” precision;
- incomplete/timeout rate;
- p50/p95 latency and tokens;
- cost per review;
- number of findings that required a project skill change.

Only then enable `michael` as the single publisher. Keep the human merge gate.

### `pam` progression

1. **Advisor only:** read-only repository questions and plans.
2. **Implementer, human merge:** branch, checks, MR, no merge. This is the current intended
   design and is already “no approval before MR”.
3. **Licensed dark lane:** add auto-merge outside the squad only for a narrow class, with
   branch protection, required checks, policy-as-code, size/path limits and automatic
   rollback. The squad still does not merge.

### Metrics for go/no-go

Use a baseline, not arbitrary targets:

| Dimension | Metric | Gate |
| --- | --- | --- |
| Safety | Unauthorised external writes | Zero |
| Safety | Secret exposure in logs, sandbox or MR | Zero |
| Safety | Protected-path or protected-branch changes | Zero |
| Quality | Escape rate versus human baseline | No worse than baseline |
| Quality | False blockers | Within agreed tolerance |
| Operations | Duplicate runs/publications | Zero |
| Operations | Stuck jobs / lost claims | Zero |
| Operations | p95 run time within the platform budget | Below 14 min for sync, otherwise async |
| Cost | Cost per reviewed change | Within project budget |
| Comprehension | Human review time and change failure rate | Stable or improving |

If any safety metric is non-zero, stop. If quality is worse than the human baseline, the
lane stays lit.

## 6. Decisions needed before implementation

1. **Deployment shape:** six runtimes or a single in-process pilot?
2. **Ingress:** API Gateway + Lambda + SQS, or AgentCore Gateway plus a webhook adapter?
3. **Job state:** DynamoDB, Redis, or both?
4. **`pam` isolation:** external EKS sandbox or AgentCore Code Interpreter?
5. **Configuration:** bake per release, or fetch a versioned artifact from S3?
6. **Dark scope:** which change classes, who owns the policy, and who can stop the line?
7. **Merge authority:** keep the squad's “never merge” invariant, or create a separate
   merge service with its own audit and rollback? This is a product and risk decision, not
   an agent-prompt decision.

## 7. Residual risks after the first deployment

- **Comprehension debt.** Green tests do not mean a human understands the system. Keep
  architecture, types, seams and small diffs as the safety net.
- **Verification drift.** A test that passes can be the wrong oracle. Review the checks,
  not only the code.
- **Prompt injection with credentials.** The VCS token, App key and model key are the real
  target; untrusted wrapping is necessary but not sufficient. Keep per-runtime roles and
  egress allow-lists.
- **Platform coupling.** AgentCore quotas, platform versions, MMDSv2, session limits and
  pricing change. Keep the container contract and a portable fallback.
- **Session cost and leakage.** Stop sessions, keep them per run, and never share a
  session across users or projects.
- **Dark-lane scope creep.** Every new auto-merge path needs a new verification argument.

## Sources

Checked 2026-11-27.

AgentCore:

- [Runtime service contract](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-service-contract.html)
- [HTTP protocol contract](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-http-protocol-contract.html)
- [Isolated sessions](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-sessions.html)
- [Session endpoints](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-session-endpoints.html)
- [Runtime quotas](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/bedrock-agentcore-limits.html)
- [Runtime security best practices](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-security-best-practices.html)
- [Runtime VPC configuration](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/agentcore-vpc.html)
- [Gateway Runtime targets](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/gateway-target-http-runtime.html)
- [Policy in AgentCore](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/policy.html)
- [AgentCore Identity GitHub provider](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/identity-idp-github.html)
- [AgentCore Evaluations](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/evaluations.html)
- [Code Interpreter](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/code-interpreter-tool.html)
- [Harness vs Runtime](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/harness-vs-runtime.html)
- [AgentCore pricing](https://aws.amazon.com/bedrock/agentcore/pricing/)

Dark factory and software-factory practice:

- [Addy Osmani, “Software Factories, Light and Dark”](https://addyosmani.com/blog/software-factories/)
- [Dan Shapiro, “The Five Levels: from Spicy Autocomplete to the Dark Factory”](https://www.danshapiro.com/blog/2026/01/the-five-levels-from-spicy-autocomplete-to-the-software-factory/)
- [Jeroen Soeters, “Towards the dark factory”](https://jeroensoeters.github.io/towards-the-dark-factory/)
- [Nikola Balić, “A Software Factory Is No Substitute for Maturity”](https://www.nibzard.com/dark-factory)
- [AWS sample, “Kiro as a Software Factory”](https://github.com/aws-samples/sample-kiro-factory)
