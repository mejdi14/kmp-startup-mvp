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
const api = [
  /^GET:\/api\/(library|status|progress)$/,
  /^GET:\/api\/(audio|jobs|lesson)\/[a-f0-9]{32}$/,
  /^GET:\/api\/lesson\/[a-f0-9]{32}\/transcript$/,
  /^GET:\/api\/voice\/[a-f0-9]{32}\/[0-9]{1,6}$/,
  /^(GET|DELETE):\/api\/take\/[a-f0-9]{32}\/[a-f0-9]{32}$/,
  /^(PATCH|DELETE):\/api\/lesson\/[a-f0-9]{32}$/,
  /^PATCH:\/api\/phrase\/[a-f0-9]{32}\/[0-9]{1,6}$/,
  /^POST:\/api\/(import|upload)$/,
  /^POST:\/api\/lesson\/[a-f0-9]{32}\/export$/,
  /^POST:\/api\/jobs\/[a-f0-9]{32}\/cancel$/,
  /^POST:\/api\/record\/[a-f0-9]{32}\/[0-9]{1,6}\/[a-f0-9]{32}$/,
  /^POST:\/api\/resplit\/[a-f0-9]{32}$/,
  /^POST:\/api\/phrase-restore\/[a-f0-9]{32}\/(edit|split)$/,
  /^POST:\/api\/take\/[a-f0-9]{32}\/[a-f0-9]{32}\/pin$/,
];

const noStore = { "Cache-Control": "private, no-store" };

function reject(status) {
  return new Response(null, { status, headers: noStore });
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
    const isApi = api.some(pattern => pattern.test(method + ":" + path));
    const isTheatre = method === "GET" && theatre.test(path);
    if (!isApi && !isTheatre && !(method === "GET" && anonymous.has(path))) return reject(404);

    const names = ["Range", "If-Range"];
    if (isApi || isTheatre) names.push("X-Shadow-Access");
    if (isApi) names.push("X-Shadow-Token", "Content-Type");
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
