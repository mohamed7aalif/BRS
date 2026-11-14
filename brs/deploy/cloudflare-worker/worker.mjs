/** Stable public address for the existing laptop BRS app. No model runs here. */
const WRITE_METHODS = new Set(['POST', 'PUT', 'PATCH', 'DELETE']);
const ALLOWED_METHODS = new Set(['GET', 'HEAD', ...WRITE_METHODS]);
const JSON_HEADERS = {'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store'};

function error(message, status) {
  return new Response(JSON.stringify({error: message}), {status, headers: JSON_HEADERS});
}

export async function forward(request, env, fetcher = fetch) {
  const publicURL = new URL(request.url);
  if (!ALLOWED_METHODS.has(request.method)) return error('Method not allowed.', 405);
  // The public site never exposes creator sign-in, export, or record modification.
  let path;
  try { path = decodeURIComponent(publicURL.pathname); }
  catch { return error('Invalid address.', 400); }
  if (/^\/api\/(?:login|logout|export-species)(?:\/|$)/.test(path) ||
      (WRITE_METHODS.has(request.method) && /^\/api\/species(?:\/|$)/.test(path))) {
    return error('Creator editing is available only on the host computer at localhost.', 403);
  }
  let upstream;
  try {
    upstream = new URL(env.UPSTREAM_ORIGIN);
    if (upstream.protocol !== 'https:' || upstream.username || upstream.password || upstream.port ||
        upstream.pathname !== '/' || upstream.search || upstream.hash ||
        !/^[a-z0-9-]+\.trycloudflare\.com$/.test(upstream.hostname)) throw new Error();
  } catch { return error('The recognition server address needs to be configured by the creator.', 503); }

  // Validate the visitor's original origin BEFORE translating it for Flask.
  const origin = request.headers.get('Origin');
  if (WRITE_METHODS.has(request.method) && origin !== publicURL.origin) {
    return error('Cross-site requests are not allowed. Open the BRS link directly and refresh.', 403);
  }
  if (WRITE_METHODS.has(request.method) && !request.headers.get('X-CSRF-Token')) {
    return error('Session expired. Refresh the page and try again.', 403);
  }
  if (request.method === 'POST' && path === '/api/upload') {
    const length = Number(request.headers.get('Content-Length'));
    if (length > 12 * 1024 * 1024) return error('Image is too large. Use a file smaller than 12 MB.', 413);
  }
  const headers = new Headers(request.headers);
  headers.delete('Host');
  headers.delete('Forwarded');
  headers.delete('X-Forwarded-Host');
  headers.delete('X-Forwarded-Proto');
  headers.delete('X-Forwarded-Port');
  if (origin) headers.set('Origin', upstream.origin);
  // Cloudflare forwards to the configured public tunnel host. Cookies remain
  // host-only on workers.dev; the Flask session and CSRF header pass through.
  const target = new URL(upstream.origin);
  target.pathname = publicURL.pathname;
  target.search = publicURL.search;
  let response;
  try {
    response = await fetcher(new Request(target, {
      method: request.method, headers,
      body: ['GET', 'HEAD'].includes(request.method) ? undefined : request.body,
      redirect: 'manual', duplex: 'half',
    }));
  } catch { return error('BRS is temporarily offline. The creator needs to start the laptop app and tunnel.', 503); }
  const returned = new Headers(response.headers);
  returned.set('Cache-Control', 'no-store');
  returned.delete('Access-Control-Allow-Origin');
  returned.delete('Access-Control-Allow-Credentials');
  // Preserve each Set-Cookie independently; never cache a visitor session.
  const cookies = response.headers.getSetCookie?.() || [];
  if (cookies.length) {
    returned.delete('Set-Cookie');
    for (const cookie of cookies) {
      let value = cookie.replace(/;\s*Domain=[^;]*/ig, '');
      if (!/;\s*Secure(?:;|$)/i.test(value)) value += '; Secure';
      returned.append('Set-Cookie', value);
    }
  }
  const location = returned.get('Location');
  if (location) {
    const redirect = new URL(location, target);
    if (redirect.origin === upstream.origin) {
      redirect.protocol = publicURL.protocol;
      redirect.host = publicURL.host;
      returned.set('Location', redirect.href);
    }
  }
  if (response.status >= 500) {
    return error('BRS is temporarily unavailable. Please try again when the creator has the laptop app and tunnel running.', 503);
  }
  return new Response(response.body, {status: response.status, headers: returned});
}

export default {fetch: (request, env) => forward(request, env)};
