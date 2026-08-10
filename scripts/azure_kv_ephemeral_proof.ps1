# Ephemeral Azure Key Vault proof: create → wrap key → PrismManifest sign → delete (cost control).
# Requires: az login, Contributor on subscription.
# Usage: powershell -File scripts/azure_kv_ephemeral_proof.ps1

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
Set-Location $Root

$suffix = Get-Random -Maximum 99999
$rg = "prismmanifest-ephemeral-rg-$suffix"
$loc = "eastus"
$vault = "pgkv$suffix"   # 3-24 chars, alphanumeric
$keyName = "prismmanifest-wrap"

Write-Host "Creating ephemeral RG=$rg vault=$vault (will delete at end)"

az group create --name $rg --location $loc -o none
az keyvault create --name $vault --resource-group $rg --location $loc --enable-rbac-authorization false -o none
az keyvault key create --vault-name $vault --name $keyName --kty RSA --size 2048 --ops wrapKey unwrapKey -o none

$keyId = az keyvault key show --vault-name $vault --name $keyName --query key.kid -o tsv
Write-Host "KEY_ID=$keyId"

python -m pip install -q -e ".[kms-azure]"
$out = Join-Path $Root ".kms-azure-ephemeral"
Remove-Item -Recurse -Force $out -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force -Path $out | Out-Null

$env:PRISMMANIFEST_KMS_MODE = "azure"
$env:PRISMMANIFEST_AZURE_KEY_ID = $keyId
prismmanifest-gate gen-kms-key --out $out --key-id azure-ephemeral-1 --mode azure --kms-key-id $keyId

python -c @"
from prismmanifest.keys import resolve_signing_backend
from prismmanifest.attestation import sign_manifest, verify_manifest
from prismmanifest.schema import ParameterManifest, QuorumProof, GateStatus
b = resolve_signing_backend(r'$out', key_id='azure-ephemeral-1')
m = ParameterManifest(dag_id='capital_gains_v3', dag_compatibility_hash='a'*64, fields=[], quorum=QuorumProof(1,0), gate=GateStatus.PASS)
sign_manifest(m, b)
assert verify_manifest(m, b)
print('AZURE_KV_PROOF_OK', b.backend_kind, m.attestation.key_id)
"@

$proofOk = $LASTEXITCODE -eq 0

Write-Host "Tearing down $rg to avoid ongoing cost..."
az group delete --name $rg --yes --no-wait
Remove-Item -Recurse -Force $out -ErrorAction SilentlyContinue

if (-not $proofOk) { exit 1 }
Write-Host "Ephemeral Azure KV proof succeeded; RG delete requested."
exit 0
