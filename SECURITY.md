# Security and Credential Handling

This repository must not contain live provider credentials, Home Assistant tokens, or local endpoint secrets.

Local runtime configuration belongs in ignored files only:

- `middleware/.env`
- `middleware/.env.m1`
- `middleware/.env.m2`
- `ros_workspace/.env`
- `home_assistant/config/secrets.yaml`

Tracked example files must contain placeholders only. Required external secrets are:

- `HA_TOKEN` for Home Assistant route-actuation calls.
- `OPENAI_API_KEY` when `VLM_PROVIDER=remote_openai`.
- `RUNPOD_API_KEY`, `RUNPOD_POD_ID`, and `RUNPOD_BASE_URL` when `VLM_PROVIDER=remote_runpod`.

The concurrent dataset benchmark scripts may create `middleware/.env.m1` and `middleware/.env.m2` for isolated middleware instances. These files are local runtime artifacts and must remain untracked.

If a credential was ever committed or shared from this repository, rotate it at the provider before submission or publication. Removing it from the current working tree does not invalidate previously exposed credentials.
