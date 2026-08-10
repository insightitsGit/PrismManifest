# Azure ops: Key Vault + CMake/OpenSSL

PrismManifest’s production key path for this deployment is **Azure Key Vault** envelope wrap (not AWS). CMake and OpenSSL are **build tools** — install them on the Azure VM / DevOps agent that compiles `cpp/gate`, not inside Key Vault.

---

## 1. Azure Key Vault (attestation keys)

### Create a wrap key

```bash
# Example: RSA or AES key in Key Vault with wrap/unwrap
az keyvault key create \
  --vault-name <your-vault> \
  --name prismmanifest-wrap \
  --kty RSA \
  --size 2048 \
  --ops wrapKey unwrapKey
```

Key ID looks like:

`https://<your-vault>.vault.azure.net/keys/prismmanifest-wrap/<version>`

### Install SDK + generate PrismManifest signing key

```powershell
python -m pip install -e ".[kms-azure]"

# Auth: az login, or Managed Identity on the VM / Container App
$env:PRISMMANIFEST_KMS_MODE = "azure"
$env:PRISMMANIFEST_AZURE_KEY_ID = "https://<vault>.vault.azure.net/keys/prismmanifest-wrap/<version>"

prismmanifest-gate gen-kms-key `
  --out .kms `
  --key-id kms-key-2026-prod-fin-01 `
  --mode azure `
  --kms-key-id $env:PRISMMANIFEST_AZURE_KEY_ID
```

Grant the identity **Key Vault Crypto User** (or custom wrap/unwrap) on that key.

### Sign / verify in code

```python
from prismmanifest.keys import resolve_signing_backend
from prismmanifest.attestation import sign_manifest, verify_manifest

signer = resolve_signing_backend("kms://.kms", key_id="kms-key-2026-prod-fin-01")
sign_manifest(manifest, signer)
verify_manifest(manifest, signer)
```

Ed25519 private material is AES-GCM encrypted at rest; the AES data key is wrap/unwrapped by Azure Key Vault.

---

## 2. CMake + OpenSSL on Azure (C++ gate build)

Yes — run these on an **Azure VM**, **Azure DevOps Microsoft-hosted / self-hosted agent**, or a **build container** in ACR/ACI.

### Option A — Azure Ubuntu VM / DevOps Ubuntu agent

```bash
sudo apt-get update
sudo apt-get install -y cmake g++ libssl-dev pkg-config
cmake -S cpp/gate -B cpp/gate/build
cmake --build cpp/gate/build -j
export PRISMMANIFEST_GATE_ENFORCE=$PWD/cpp/gate/build/prismmanifest_gate_enforce
python -m pytest -q tests/test_cpp_gate_enforce.py
```

### Option B — Windows Azure VM / Windows agent

```powershell
winget install Kitware.CMake
winget install ShiningLight.OpenSSL
# Or use vcpkg: vcpkg install openssl:x64-windows
powershell -File scripts/build_cpp_gate.ps1
python -m pytest -q tests/test_cpp_gate_enforce.py
```

### Option C — Azure Pipeline snippet

See [`../../azure-pipelines.yml`](../../azure-pipelines.yml) for a ready template (Python tests + optional C++ job).

---

## 3. What goes where

| Component | Azure service |
|-----------|----------------|
| Wrap key for Ed25519 envelope | **Azure Key Vault** |
| App identity | Managed Identity / Service Principal |
| Build CMake + OpenSSL | VM / DevOps agent / build container |
| Run gate service | ACA / AKS / App Service / VM |
| Secrets for local-dev only | Key Vault secrets (optional) |

Key Vault does **not** replace CMake/OpenSSL; those compile the C++ FlatBuffer gate binary.
