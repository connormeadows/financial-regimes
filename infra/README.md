# Regimes production infrastructure

OpenTofu 1.11.x provisions a dedicated Google Cloud project. Cloud Run,
Cloud Run Jobs, and zonal Cloud SQL run in `us-central1`. Encrypted
off-site backup copies use a second region in the same project.

## Prerequisites

- A globally unique project ID and GCS state bucket name, a billing account,
  and an organization or folder ID if required.
- Google Application Default Credentials for the bootstrap and deployment
  principals. Bootstrap needs project creation and billing attachment access.
  Deployers need access to their state objects and permissions for the relevant
  resources, including permission to attach the API and worker service accounts.
  Image publishers receive Artifact Registry write access only.
- A backup region supported by Cloud SQL backups and Cloud Storage. Example
  inputs use `us-east1`. Select the location before applying foundation.
- An HTTP MCP and worker image, matching the runtime contract below, and an
  MCP-compatible OAuth provider configured for Google sign-in.

Optional GitHub publisher federation uses stable numeric repository and owner
IDs and an exact branch or tag ref. The federation output contains the provider
resource name and publisher service account for the CI authentication step.
The calling workflow needs GitHub `id-token: write`. Use a separate reviewed
deployment identity to apply plans. Existing publisher identities can instead
be passed through `publisher_members`.

## Apply order

Run commands from the repository root. Keep real variable files private and
review each saved plan before applying it. State can contain operationally
sensitive metadata.

1. **Bootstrap.** Supply `project_id`, `billing_account`, and `state_bucket`
   in `infra/bootstrap/production.tfvars`. Optionally supply `folder_id` or
   `organization_id`, and `state_operators` as IAM member strings. Run

   ```sh
   tofu -chdir=infra/bootstrap init
   tofu -chdir=infra/bootstrap plan -var-file=production.tfvars -out=production.tfplan
   tofu -chdir=infra/bootstrap apply production.tfplan
   ```

   Bootstrap initially has local state. Store this state securely and back it
   up independently. The bucket is versioned and private. Bootstrap cannot
   initialize against a bucket it has yet to create.

2. **Foundation.** Set `project_id` and `backup_region` in
   `infra/foundation/production.tfvars`. Set optional `secret_ids` for the
   secret containers the application needs. Add secret versions separately.
   Never pass secret payloads through OpenTofu. Set `STATE_BUCKET` to the
   bucket output.

   ```sh
   tofu -chdir=infra/foundation init \
     -backend-config="bucket=${STATE_BUCKET}" -backend-config="prefix=production/foundation"
   tofu -chdir=infra/foundation plan -var-file=production.tfvars -out=production.tfplan
   tofu -chdir=infra/foundation apply production.tfplan
   ```

   The instance enables Cloud SQL IAM database authentication for both service
   identities. Database migrations and PostgreSQL schema grants run separately.
   Grant each role only the database access it needs. Keep budget and project
   billing oversight with the existing account administrators.

3. **Runtime.** CI builds and pushes an immutable release image. Copy the
   non-secret `runtime` foundation output into the runtime inputs. Use the
   image digest resolved from Artifact Registry. For example, set
   `REGIMES_IMAGE` to the full image reference and construct the input file
   with jq. Before running the commands, provide `oauth` in a separate
   ignored file such as `infra/runtime/settings.auto.tfvars`. It contains
   the HTTPS `issuer`, MCP resource `audience`, and authorized Google-linked
   `owner` subject. Configure optional `secret_env` and
   `notification_channels` there. Each secret entry uses an ID and explicit
   version.

   ```sh
   tofu -chdir=infra/foundation output -json runtime |
     jq --arg image "${REGIMES_IMAGE}" '{foundation: ., image: $image}' \
       > infra/runtime/release.auto.tfvars.json
   tofu -chdir=infra/runtime init \
     -backend-config="bucket=${STATE_BUCKET}" -backend-config="prefix=production/runtime"
   tofu -chdir=infra/runtime plan -out=production.tfplan
   tofu -chdir=infra/runtime apply production.tfplan
   ```

## Image contract and public ingress

The approved image must implement `serve-http` on Cloud Run's `PORT` and
`work` for Cloud Run Jobs. The API receives the job resource name via
`REGIMES_JOB_NAME` and may pass a run identifier in execution overrides.
Workers must process retries idempotently. Both modes receive the database name,
Cloud SQL connection name, IAM database username, and artifact bucket in
`REGIMES_*` variables. Build and test private-IP connections with IAM login
and encrypted transport in the application. The current stdio server needs
these entry points and integrations before runtime deployment.

Cloud Run invoker IAM is enabled by default. Use an authorized test principal
to verify the private endpoint and application OAuth, including denial of an
unauthorized owner. Set `public_endpoint = true` only once the application
authenticates MCP calls itself and Google Cloud organization policy allows the
change. This makes the endpoint reachable by ChatGPT. OpenTofu does not create
the external OAuth client or configure its consent screen.

Promote a new image by planning and applying the digest to both resources.
The changes are separate Google Cloud operations, so use a compatible rollout
window and confirm both resources use the intended digest. To roll back, apply
the prior digest after checking database migration compatibility.

## Backups and verification

Cloud SQL has automated backups in the secondary region, seven days of
transaction-log retention for point-in-time recovery, and fourteen retained
automated backups. The daily Storage Transfer job copies live artifact objects
to a private, versioned bucket in the same secondary region. It never
overwrites destination objects or mirrors source deletes. The application must
use immutable object names. Backups use Google-managed encryption at rest and
inherit no access from the API or worker bucket grants.

The SQL backup and the 02:00 UTC artifact copy run independently. An artifact
transfer may lag behind the latest database restore point. Rehearse recovery
using a restore point with complete referenced object coverage. Verify exact
keys and checksums against the backup bucket before serving restored studies.
For a planned recovery test, finish an on-demand transfer after quiescing
writes and take a matching database backup. Verify backup success separately
from the optional runtime log alerts. Retention for artifact copies is open
ended until an application-aware retention policy is adopted.

Local verification uses `tofu fmt -check -recursive infra`, followed by
`tofu init -backend=false` and `tofu validate` for each root. Run `tofu test`
in foundation and runtime for credential-free mock plans. Live verification
requires a reviewed production plan and includes a second plan for drift,
OAuth success and rejection, worker execution and retries, restore, and rollback.
