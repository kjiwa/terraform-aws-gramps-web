function handler(event) {
  var request = event.request;
  var uri = request.uri;
  if (uri === '/_privacy' || uri === '/_privacy/') {
    request.uri = '/_privacy/index.html';
  }
  return request;
}
