function handler(event) {
  var request = event.request;
  var page = /^\/_([a-z]+)\/?$/.exec(request.uri);
  if (page) {
    request.uri = '/_' + page[1] + '/index.html';
  }
  return request;
}
