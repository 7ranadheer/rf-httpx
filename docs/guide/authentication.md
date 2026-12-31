# Authentication and secrets

Authenticate calls and keep credentials out of logs.
{ .lead }

| Need | How |
| --- | --- |
| A bearer token on every call | `Set Bearer Token    client=api    token=$TOKEN` |
| HTTP Basic on every call | `Set Basic Auth    client=api    username=admin    password=$PASSWORD`, or `auth=` when creating the client |
| An API key header | `Set API Key    client=api    api_key=$API_KEY` (header `X-API-Key`), or `header=Authorization` |
| A different login for one call | `auth=('user', '$PASSWORD')` on that call |
| OAuth2 (client credentials, password or refresh token) | `Set OAuth2 Auth    client=api    token_url=/oauth/token    client_id=$CLIENT_ID    client_secret=$CLIENT_SECRET    scope=read`. The token is fetched on the first call, kept, renewed 30 seconds before it expires, and replaced once if the server answers 401. |
| The token itself, or a forced renewal | `Get OAuth2 Token    client=api` (returns a `Secret`), `Refresh OAuth2 Token    client=api` |
| AWS Signature V4 | `Set AWS SigV4 Auth    client=api    access_key=$ACCESS_KEY    secret_key=$SECRET_KEY    region=us-east-1    service=execute-api`, plus `session_token=` for temporary keys |
| A webhook or partner HMAC signature | `Set HMAC Signing    client=api    secret=$SECRET    header=X-Signature    algorithm=sha256` with a `message=` template such as `{timestamp}.{body}` and `header_format=t={timestamp},v1={signature}` |
| Remove the credentials again | `Clear Client Auth    client=api`, which also removes an `Authorization` header |

**Keep secrets out of the log.** Robot logs every argument as you wrote it. Write a secret as `$TOKEN` with no braces and the log shows the name, not the value. `%TOKEN` reads an environment variable instead. A name that cannot be found is an error, so the literal text `$TOKEN` is never sent as a credential. A Robot `Secret` object also works anywhere a credential or header value is accepted, including inside a `json` or `data` dictionary.

```robotframework
Set Bearer Token    client=api    token=$API_TOKEN       # a Robot variable
Set Bearer Token    client=api    token=%API_TOKEN       # an environment variable
Set Basic Auth    client=api    username=admin    password=$PASSWORD
```

Plain text such as `${TOKEN}` also works but appears in the log. Credentials are masked in `Log Response` output, in error messages and in HAR files.

OAuth2 tokens, secrets and signatures never reach the log, the HAR file or `Log Request`. The token request goes through the same client, so TLS, proxy and HAR settings apply to it. Signed uploads are read into memory so the signature covers the file bytes.

A typical flow logs in, then authenticates the client for the tests that need it, and clears it afterwards so the next test is not silently logged in:

```robotframework
${resp}=    POST    url=/login    client=auth    json=${creds}    expected_status=200
${token}=   Get Response JSON    response=${resp}    path=access_token
Set Bearer Token    client=api    token=$token
```
