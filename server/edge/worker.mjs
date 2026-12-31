// Keep the methods, path shapes and pinned guide bundle in sync with gateway/nginx.conf.
const anonymous = new Set([
  "/healthz",
  "/static/theme.css",
  "/web/guide.html",
  "/web/guide.js",
  "/web/practice-smile.glb",
  "/web/practice-smile.jpg",
  "/web/assets/practiceSmile-D5cfxstq.js",
  "/web/assets/three.module-CwpmOSEJ.js",
  "/web/assets/smileMouth-Cho5Xy1u.js",
  "/web/assets/smileSpeech-CkAJ6Lj2.js",
  "/web/assets/practiceSpeech-dBMr_TNh.js",
  "/web/assets/preload-helper-C6FXZGv_.js",
  "/web/assets/smileTongue-BSsInQj9.png",
  "/web/assets/smileGlitter-Dm-jhh26.png",
]);

const theatre = /^\/storage\/v1\/object\/public\/mobile-assets\/v1\/(manifest\.json|objects\/[0-9a-f]{64}\.(json|mp3|png|glb|usdz))$/;
// Keep each budget next to its route. Polls, cancellation and playback stay independent.
const api = [
  [/^GET:\/api\/library$/, "LIBRARY_BURST", "LIBRARY_LIMIT"],
  [/^GET:\/api\/status$/],
  [/^GET:\/api\/progress$/, "ANALYSIS_LIMIT"],
  [/^GET:\/api\/(audio|jobs|lesson)\/[a-f0-9]{32}$/],
  [/^GET:\/api\/lesson\/[a-f0-9]{32}\/transcript$/, "ANALYSIS_LIMIT"],
  [/^GET:\/api\/voice\/[a-f0-9]{32}\/[0-9]{1,6}$/, "ANALYSIS_LIMIT"],
  [/^(GET|DELETE):\/api\/take\/[a-f0-9]{32}\/[a-f0-9]{32}$/],
  [/^(PATCH|DELETE):\/api\/lesson\/[a-f0-9]{32}$/, "PRACTICE_LIMIT"],
  [/^PATCH:\/api\/phrase\/[a-f0-9]{32}\/[0-9]{1,6}$/, "PRACTICE_LIMIT"],
  [/^POST:\/api\/(import|upload)$/, "JOB_LIMIT"],
  [/^POST:\/api\/lesson\/[a-f0-9]{32}\/export$/, "JOB_LIMIT"],
  [/^POST:\/api\/jobs\/[a-f0-9]{32}\/cancel$/],
  [/^POST:\/api\/record\/[a-f0-9]{32}\/[0-9]{1,6}\/[a-f0-9]{32}$/, "PRACTICE_LIMIT"],
  [/^POST:\/api\/resplit\/[a-f0-9]{32}$/, "JOB_LIMIT"],
  [/^POST:\/api\/phrase-restore\/[a-f0-9]{32}\/(edit|split)$/, "PRACTICE_LIMIT"],
  [/^POST:\/api\/take\/[a-f0-9]{32}\/[a-f0-9]{32}\/pin$/],
];

const noStore = { "Cache-Control": "private, no-store" };

function reject(status) {
  return new Response(null, { status, headers: noStore });
}

// Only use Cloudflare's ingress address. Group rotating IPv6 addresses by /64.
function sourceKey(ip) {
  if (!ip || !/^[0-9a-f:.]{2,45}$/i.test(ip)) return null;
  if (!ip.includes(":")) {
    return /^(?:\d{1,3}\.){3}\d{1,3}$/.test(ip) && new URL("http://" + ip).hostname === ip ? ip : null;
  }
  const address = new URL("http://[" + ip + "]").hostname.slice(1, -1);
  const [left, right] = address.split("::");
  const prefix = left ? left.split(":") : [];
  const suffix = right ? right.split(":") : [];
  while (prefix.length + suffix.length < 8) prefix.push("0");
  return prefix.concat(suffix).slice(0, 4).join(":") + "::/64";
}

async function checkLimits(request, env, bindings) {
  try {
    const key = sourceKey(request.headers.get("CF-Connecting-IP"));
    if (key) {
      for (const binding of bindings) {
        const { success } = await env[binding].limit({ key });
        if (success === false) {
          const burst = binding === "LIBRARY_BURST";
          const detail = burst ? "Please wait ten seconds and try again." : "Please wait a minute and try again.";
          return Response.json({ detail },
            { status: 429, headers: { ...noStore, "Retry-After": burst ? "10" : "60" } });
        }
        if (success !== true) throw new Error("Invalid rate limit response");
      }
      return null;
    }
  } catch {
    // Missing or unavailable limiters must never fall through to the origin.
  }
  return Response.json({ detail: "The service is busy. Please try again shortly." },
    { status: 503, headers: { ...noStore, "Retry-After": "10" } });
}

function select(source, names) {
  const headers = new Headers();
  for (const name of names) {
    const value = source.get(name);
    if (value !== null) headers.set(name, value);
  }
  return headers;
}

export default {
  async fetch(request, env) {
    const origin = `https://${env.PUBLIC_HOST}`;
    const host = request.headers.get("Host");
    if (!env.PUBLIC_HOST || !request.url.startsWith(origin + "/") ||
        (host !== null && host !== env.PUBLIC_HOST)) return reject(421);

    // Check exactly the path we will send, without decoding or resolving relative URLs.
    const target = request.url.slice(origin.length);
    const path = target.split("?", 1)[0];
    const { method, body } = request;
    if (target.includes("#") || (method === "GET" && body !== null)) return reject(400);
    const route = api.find(([pattern]) => pattern.test(method + ":" + path));
    const isTheatre = method === "GET" && theatre.test(path);
    if (!route && !isTheatre && !(method === "GET" && anonymous.has(path))) return reject(404);
    if (isTheatre && target !== path) return reject(400);

    const names = ["Range", "If-Range"];
    if (route) {
      if (!/^[0-9a-f]{64}$/.test(request.headers.get("X-Shadow-Token") ?? "")) return reject(401);
      const [, ...bindings] = route;
      if (bindings.length) {
        const denied = await checkLimits(request, env, bindings);
        if (denied) return denied;
      }
      names.push("X-Shadow-Token", "Content-Type");
    }
    const headers = select(request.headers, names);
    headers.set("Accept-Encoding", "identity");

    try {
      // The VPC service selects port 8080. The URL supplies the exact, portless Host.
      const upstream = await env.ORIGIN.fetch("http://shadow-public-origin" + target, {
        method, body, headers, redirect: "manual", cache: "no-store",
      });
      if (upstream.status < 200 || (upstream.status >= 300 && upstream.status < 400)) {
        await upstream.body?.cancel();
        return reject(502);
      }
      const outgoing = select(upstream.headers, [
        "Content-Type", "Content-Length", "Content-Disposition", "Content-Encoding",
        "Content-Range", "Accept-Ranges", "ETag", "Last-Modified", "Retry-After",
        "X-Shadow-Engine", "Content-Security-Policy", "X-Content-Type-Options", "Referrer-Policy",
      ]);
      outgoing.set("Cache-Control", noStore["Cache-Control"]);
      return new Response(upstream.body, { status: upstream.status, headers: outgoing });
    } catch {
      return reject(502);
    }
  },
};
