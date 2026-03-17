# Kubernetes Deployment

These manifests deploy OCI Tenancy Explorer into Kubernetes with:

- a dedicated namespace
- a `Deployment`
- a `ClusterIP` service
- a PVC for `report-output`
- secrets for app auth and OCI config

## Prerequisites

- Build and push the Docker image to a registry your cluster can pull from.
- Update [deployment.yaml](/Users/rahulmr/LocalMaster/GENAI/my_genai/cd_experiments/ocitenancyexplorer/k8s/deployment.yaml) with that image reference.
- Ensure your cluster has a default storage class, or adjust [pvc.yaml](/Users/rahulmr/LocalMaster/GENAI/my_genai/cd_experiments/ocitenancyexplorer/k8s/pvc.yaml).

## Create secrets from local OCI config

From a machine that has the real OCI config in `~/.oci`:

```bash
kubectl create namespace oci-tenancy-explorer

kubectl create secret generic oci-tenancy-explorer-auth \
  -n oci-tenancy-explorer \
  --from-literal=OCI_EXPLORER_USERNAME=oci \
  --from-literal=OCI_EXPLORER_PASSWORD='change-me'

kubectl create secret generic oci-tenancy-explorer-oci-config \
  -n oci-tenancy-explorer \
  --from-file=config=$HOME/.oci/config \
  --from-file=oci_api_key.pem=$HOME/.oci/oci_api_key.pem
```

If your OCI private key uses a different filename, adjust both:

- the `--from-file=...` command above
- the `key_file=` path inside your OCI `config`

## Deploy

```bash
kubectl apply -k k8s
```

## Access the app

Port-forward locally:

```bash
kubectl port-forward -n oci-tenancy-explorer svc/oci-tenancy-explorer 8501:8501
```

Then open `http://localhost:8501`.

## Example secret manifests

Example YAMLs are included for reference:

- [auth-secret.example.yaml](/Users/rahulmr/LocalMaster/GENAI/my_genai/cd_experiments/ocitenancyexplorer/k8s/auth-secret.example.yaml)
- [oci-config-secret.example.yaml](/Users/rahulmr/LocalMaster/GENAI/my_genai/cd_experiments/ocitenancyexplorer/k8s/oci-config-secret.example.yaml)

Use `kubectl create secret generic ...` for real deployments so credentials are not committed.
