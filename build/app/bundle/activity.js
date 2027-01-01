// The subject of the request's bearer token, for the activity log, or "-". The
// signature is not checked: only lines the app answered 200 are counted. The
// header must be one whole token: given any other, the app may accept a token
// from the query string instead. The pattern also keeps a forged subject from
// adding fields to the line.
function subject(r) {
  try {
    const payload = /^Bearer [A-Za-z0-9_-]+\.([A-Za-z0-9_-]+)\.[A-Za-z0-9_-]+$/.exec(r.headersIn.Authorization)[1];
    const sub = JSON.parse(Buffer.from(payload, "base64url").toString()).sub;
    return typeof sub === "string" && /^[A-Za-z0-9-]{1,64}$/.test(sub) ? sub : "-";
  } catch (e) {
    return "-";
  }
}

export default { subject };
