# BRS stable Cloudflare Workers address

This Worker forwards the complete existing app to the current HTTPS Quick Tunnel.
The laptop still runs Flask, the model and the database. No weights or credentials
are uploaded to Workers. Public creator routes are blocked.

## Deploy using the Cloudflare dashboard

### Recommended GitHub deployment

The files in this directory are included in the existing mohamed7aalif/BRS
GitHub repository. When connecting that repository to Cloudflare Workers Builds:

- Worker name: brs
- Production branch: main
- Root directory: brs/deploy/cloudflare-worker
- Build command: npm test
- Deploy command: npx wrangler deploy

Cloudflare installs the Node development dependency for this small Worker. It
must not try to build the Python application or upload the model. The public
address is assigned by Cloudflare after deployment, not by the GitHub repo name.
No paid plan, custom domain or model hosting is required for this arrangement.

The initial upstream is saved in wrangler.jsonc under vars.UPSTREAM_ORIGIN.
Before the first deployment, confirm this matches the live Quick Tunnel.
After a tunnel restart, update that value in GitHub and commit to main; the
connected Cloudflare build then redeploys the same stable Workers address.
The laptop app must also use that current tunnel hostname in --tunnel-host.
Dashboard-only variable changes may be replaced by a later Git deployment, so
keep wrangler.jsonc consistent with the intended upstream.

### Manual code deployment alternative

1. Sign in at https://dash.cloudflare.com/ and open Workers & Pages.
2. Create a Worker named brs using the Hello World starter. Stay on the free plan.
3. In Edit code, replace the starter with the contents of worker.mjs and deploy.
4. In Settings, Variables and Secrets, add a text variable named UPSTREAM_ORIGIN.
   Set it to the complete current tunnel origin, including https:// and excluding
   any path, for example https://YOUR-CURRENT-TUNNEL.trycloudflare.com.
5. Deploy the settings change, then open the generated brs.ACCOUNT.workers.dev URL.
6. Test the homepage, photo upload, confirmed crop prediction, clear-photo,
   catalogue, maps and blocked public creator sign-in. Verify phone access.

The actual ACCOUNT part comes from your Cloudflare account. No deployed address
is claimed until Cloudflare confirms deployment and its URL is tested.

## Keep running the laptop

From the project folder, keep the existing tunnel and app terminals open. The
app's --tunnel-host continues to use the trycloudflare.com hostname, not the new
Workers hostname: the Worker validates the external origin and translates it
for the already configured upstream without disabling Flask's CSRF check.

When restarting the Quick Tunnel, update UPSTREAM_ORIGIN in the Git configuration
or, for a manually deployed Worker, in the Worker settings
and restart the app with the matching --tunnel-host. The address visitors use
stays the same. In-memory photo sessions disappear on app restart; users should
refresh and upload again. Sessions at the old direct tunnel address are separate.

## Local verification

Run node test-worker.mjs in this folder. Tests use mocked upstream responses and
do not prove that a Cloudflare deployment is live. After deployment, test actual
session cookies, upload, prediction and mobile access before sharing the URL.

The Worker is not an always-on model backend. If the laptop sleeps, the app stops
or the tunnel expires, inference is unavailable. Free Workers account limits
still apply. The upstream app's existing public rate limits remain in effect.

Official references:
- https://developers.cloudflare.com/workers/examples/respond-with-another-site/
- https://developers.cloudflare.com/workers/configuration/environment-variables/
- https://developers.cloudflare.com/workers/configuration/routing/workers-dev/
