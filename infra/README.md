# Review-only Bicep starter

main.bicep defines an Azure Storage account with raw/checkpoint containers and an Event Hubs namespace with one event hub and consumer group. Shared keys and public access are disabled. It is intentionally incomplete: real private endpoints/DNS, scoped managed identity RBAC, Azure Functions, PostgreSQL, telemetry, and budget controls must be designed and added before deployment. No deployment command or pipeline is included.

If you already have the Bicep CLI, local syntax/type compilation does not require Azure access:
```
bicep build main.bicep --stdout
```
The CLI was not available in the build environment, so compilation has not been verified. Do not run cloud deployment commands against your subscription to test this sample.
